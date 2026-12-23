"""Parallel ingestion with validation. Usage: python -m qt.ingest [--limit N] [--intraday]"""
import sys, time, argparse, concurrent.futures as cf
import numpy as np, pandas as pd
from . import config as C, store
from .universe import refresh_universe
from .providers import YahooProvider

P = YahooProvider()

def validate(df: pd.DataFrame) -> list[str]:
    issues = []
    if len(df) < 250: issues.append(f"short_history:{len(df)}")
    bad = ((df.high < df[["open", "close"]].max(axis=1) * 0.999) | (df.low > df[["open", "close"]].min(axis=1) * 1.001)).sum()
    if bad: issues.append(f"ohlc_inconsistent:{bad}")
    r = df.adj_close.pct_change().abs()
    if (r > 0.4).sum(): issues.append(f"jumps>40%:{int((r > 0.4).sum())}")
    return issues

def one(sym, ysym, tf, rng):
    cands = ysym if isinstance(ysym, (list, tuple)) else [ysym]
    err = None
    for y in [c for c in cands if c]:
        try:
            df, q, meta = P.fetch(y, rng, tf, retries=3 if len(cands) == 1 else 2)
            return sym, df, q
        except Exception as e:
            err = e
    raise err

def run(symbols: list[tuple[str, str]], tf="1d", rng="10y", workers=6):
    c = store.conn(); ok = fail = 0; t0 = time.time()
    with cf.ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(one, s, y, tf, rng): s for s, y in symbols}
        for i, f in enumerate(cf.as_completed(futs), 1):
            s = futs[f]
            try:
                sym, df, q = f.result()
                issues = validate(df) if tf == "1d" else []
                store.save_bars(c, sym, tf, df, P.name)
                c.execute("INSERT INTO ingest_log VALUES (?,?,?,?,?,?)", (sym, tf, int(time.time()), len(df), "OK", ";".join(issues)))
                ok += 1
            except Exception as e:
                c.execute("INSERT INTO ingest_log VALUES (?,?,?,?,?,?)", (s, tf, int(time.time()), 0, "FAIL", str(e)[:200])); fail += 1
            if i % 50 == 0:
                c.commit(); print(f"  {i}/{len(symbols)} ok={ok} fail={fail} {time.time()-t0:.0f}s", flush=True)
    c.commit(); c.close(); print(f"done tf={tf} ok={ok} fail={fail} in {time.time()-t0:.0f}s"); return ok, fail

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--limit", type=int); ap.add_argument("--intraday", action="store_true"); a = ap.parse_args()
    u = refresh_universe()
    syms = [(s, [y, alt]) for s, y, alt in zip(u.symbol, u.yahoo, u.yahoo_alt)]
    if a.limit: syms = syms[:a.limit]
    if a.intraday: run(syms, "15m", "60d")
    else:
        run([(C.BENCHMARK_SYMBOL, C.BENCHMARK_SYMBOL), (C.NIFTY50_SYMBOL, C.NIFTY50_SYMBOL)], "1d", "10y")
        run(syms, "1d", "10y")
