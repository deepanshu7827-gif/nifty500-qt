"""Reusable corporate-action layer (splits, bonus issues) for every Nifty 500 stock.

WHY: Yahoo restates the whole price history in post-action units on the ex-date, but its volumes stay in the old share counts, and the paper ledger keeps the
ORIGINAL recommendation prices (they are never edited). Without a unit bridge a ledger row recommended before the ex-date is replayed against bars in other units and is
wrongly voided (BOSCHLTD, ex-date 2026-12-23, 1 old share = 20 new).

HOW: qt/corporate_actions.csv lists VERIFIED actions (symbol, ex-date, kind, factor, official source). factor = new shares per old share (5:1 split = 5; 3:1 bonus = 4).
  * levels   : an original level recorded before the ex-date is converted to today's units by dividing by the cumulative factor. The stored original is untouched.
  * volume   : bars before the ex-date are multiplied by the factor (share counts expressed in today's shares).
  * guard    : suspects() compares each ledger row's recorded entry with the bar close on its signal date; a unit mismatch with no verified table entry is reported, never guessed.
No strategy rule, indicator, threshold or ranking logic is touched; this only keeps units consistent."""
import csv, pathlib
import pandas as pd

TABLE = pathlib.Path(__file__).with_name("corporate_actions.csv")
_cache = {}


def load(path=None):
    p = pathlib.Path(path) if path else TABLE
    if str(p) not in _cache:
        with open(p, newline="") as f: _cache[str(p)] = [dict(r, factor=float(r["factor"])) for r in csv.DictReader(f)]
    return _cache[str(p)]


def factor_after(symbol, date, last_bar=None, path=None):
    """Cumulative factor of verified actions with ex_date AFTER `date` and already in the data (ex_date <= last_bar). 1.0 when none."""
    d = str(pd.Timestamp(date).date()); lb = str(pd.Timestamp(last_bar).date()) if last_bar is not None else "9999-12-31"; f = 1.0
    for r in load(path):
        if r["symbol"] == symbol and d < r["ex_date"] <= lb: f *= r["factor"]
    return f


def to_current_units(symbol, date, value, last_bar=None, path=None):
    """Original recorded price level -> equivalent level in today's (post-action) units. The original value itself is never modified."""
    return None if value is None else float(value) / factor_after(symbol, date, last_bar, path)


def adjust_volume(symbol, df, path=None):
    """Copy of a bar frame whose volume before each ex-date is restated in post-action shares (Yahoo leaves volume in old shares)."""
    acts = [r for r in load(path) if r["symbol"] == symbol]
    if not acts or df.empty or "volume" not in df: return df
    g = df.copy(); last = df.index[-1]
    for r in acts:
        ex = pd.Timestamp(r["ex_date"])
        if ex <= last: g.loc[g.index < ex, "volume"] = g.loc[g.index < ex, "volume"] * r["factor"]
    return g


def suspects(rows, frames, path=None, tol=0.35):
    """rows: ledger dicts (asof_date, symbol, entry). frames: {symbol: frame with raw_close}. Returns rows whose recorded entry, converted with the VERIFIED table, still
    disagrees with the bar close on the signal date by more than `tol` -> an unverified corporate action (or bad data) that a person must look at."""
    out = []
    for r in rows:
        f = frames.get(r["symbol"])
        if f is None: continue
        ts = pd.Timestamp(r["asof_date"])
        if ts not in f.index: continue
        close = float(f.raw_close.loc[ts]); ent = to_current_units(r["symbol"], r["asof_date"], float(r["entry"]), f.index[-1], path)
        if close > 0 and abs(ent / close - 1) > tol:
            out.append(dict(symbol=r["symbol"], asof_date=r["asof_date"], recorded_entry=float(r["entry"]), equivalent_entry=round(ent, 2), bar_close=close, ratio=round(ent / close, 3)))
    return out
