import pickle, numpy as np, pandas as pd
from . import config as C, store, indicators as I, signals as S, candidates as K, corpact as CA
from .universe import load_universe
from .errors import NoDataError

import datetime as _dt
def trim_incomplete(df):
    """Drop today's daily bar if the NSE session (closes 15:30 IST) has not finished -> prevents signals on partial candles."""
    if df.empty: return df
    now = _dt.datetime.utcnow() + _dt.timedelta(hours=5, minutes=30)
    if df.index[-1].date() == now.date() and (now.hour, now.minute) < (15, 50): return df.iloc[:-1]
    return df

CACHE = C.ROOT / "data" / "panel.pkl"

def build(force=False, live=False):
    """Builds the analysis panel for ALL universe constituents. Symbols that cannot be analysed are kept and flagged
    in d['coverage'] (status OK / SHORT_HISTORY / NO_DATA) instead of being dropped."""
    c = store.conn()
    latest = c.execute("select max(fetched_at) from bars where tf='1d'").fetchone()[0]
    if latest is None:
        raise NoDataError("NO_DATA: the historical price database is empty. Run `python -W ignore -m qt.daily` (or `python -m qt.ingest`) to download market data first.")
    if CACHE.exists() and not force and not live:
        d = pickle.loads(CACHE.read_bytes())
        if d.get("built_from") == latest and d.get("v") == 4: return d
    try: uni = load_universe().set_index("symbol")
    except FileNotFoundError: raise NoDataError(f"NO_DATA: universe file {C.UNIVERSE_CSV} is missing; run `python -m qt.daily` to download the Nifty 500 list.")
    raw = {s: (store.load_bars(c, s) if live else trim_incomplete(store.load_bars(c, s))) for s in uni.index}   # live=True keeps today's PROVISIONAL bar (intraday run only)
    raw = {s: CA.adjust_volume(s, r) for s, r in raw.items()}          # verified splits/bonus: pre-ex-date volumes restated in post-action shares (price history is already restated by the feed)
    bench_raw = store.load_bars(c, C.BENCHMARK_SYMBOL)
    if bench_raw.empty: raise NoDataError(f"NO_DATA: benchmark {C.BENCHMARK_SYMBOL} has no price history, so relative strength and the market regime cannot be computed.")
    bench = bench_raw.adj_close
    usable = {s: r for s, r in raw.items() if len(r) >= 30}          # enough rows to compute anything at all
    if not usable: raise NoDataError("NO_DATA: no constituent has even 30 daily bars; the data provider returned nothing usable.")
    feats = {s: I.features(r) for s, r in usable.items()}
    closes = pd.DataFrame({s: f.close for s, f in feats.items()}).sort_index()
    bser = bench.reindex(closes.index).ffill()
    rs = S.rs_rank_panel(closes, bser)
    reg = S.breadth_regime(closes, bser)
    sig = {s: S.add_signals(f, rs[s]) for s, f in feats.items()}
    sig = K.augment(sig, uni)                       # + six RESEARCH setups (not validated; see PREREGISTRATION.md)
    asof = str(closes.index.max().date())
    cov = {}
    for s in uni.index:
        n = len(raw[s]); last = str(raw[s].index[-1].date()) if n else None
        if n == 0: st, note = "NO_DATA", "no price history returned by the data provider"
        elif n < C.MIN_HISTORY_BARS: st, note = "SHORT_HISTORY", f"only {n} daily bars (<{C.MIN_HISTORY_BARS}); indicators partly unavailable, signals disabled"
        elif last != asof: st, note = "STALE", f"last bar {last} is older than market as-of {asof}; signals disabled"
        else: st, note = "OK", ""
        cov[s] = dict(status=st, bars=n, last=last, note=note)
    n50 = store.load_bars(c, C.NIFTY50_SYMBOL)
    d = dict(v=4, sig=sig, regime=reg, bench=bench, nifty50=n50.adj_close, uni=uni, coverage=cov,
             built_from=latest, asof=asof)
    if not live: CACHE.write_bytes(pickle.dumps(d))     # a provisional panel is never cached
    return d
