"""Daily routine after NSE close: ingest -> rebuild panel -> backtest report -> scan -> ledger outcomes -> static export.
Writes data/refresh_log.txt and docs/data/refresh.json (only after EVERYTHING succeeded, so the dashboard's
'last successful refresh' is never ahead of its data). No trading rule, threshold or assumption lives here."""
import datetime as dt, json, sys, time, traceback
from . import ingest, reports, scan, export_static, store, ledger, research2, topn, config as C
from .universe import refresh_universe

LOG = C.ROOT / "data" / "refresh_log.txt"

def log(msg):
    line = f"{dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')}Z  {msg}"
    print(line, flush=True)
    with open(LOG, "a") as fh: fh.write(line + "\n")

def ledger_state():
    c = store.conn(); n = c.execute("select count(*) from recs").fetchone()[0]
    ids = c.execute("select count(distinct symbol||'|'||setup||'|'||asof_date) from recs").fetchone()[0]
    ok, bad = ledger.verify_chain(c); return dict(rows=n, distinct_signals=ids, chain_ok=bool(ok), chain_bad_id=bad)

def main():
    t0 = time.time(); log("=== refresh start ===")
    export_static.load_ledger(); before = ledger_state(); log(f"ledger before: {before}")
    u = refresh_universe(); syms = [(s, [y, alt]) for s, y, alt in zip(u.symbol, u.yahoo, u.yahoo_alt)]
    log(f"universe: {len(syms)} constituents")
    ingest.run([(C.BENCHMARK_SYMBOL, C.BENCHMARK_SYMBOL), (C.NIFTY50_SYMBOL, C.NIFTY50_SYMBOL)]); ok, fail = ingest.run(syms)
    log(f"ingest: {ok}/{len(syms)} ok, {len(fail) if hasattr(fail, '__len__') else fail} failed")
    if ok == 0: raise SystemExit("NO_DATA: the data provider returned nothing for any constituent (network blocked or provider down); keeping previous site untouched")
    if ok < 0.9 * len(syms): raise SystemExit(f"ingest too incomplete ({ok}/{len(syms)}); keeping previous site untouched")
    reports.build(); log("backtest report built")
    research2.run_all(); log("research round 2 rebuilt (9 strategies, promotion tests, probability models)")
    topn.run(); log("top-1/2/3 point-in-time portfolio backtest rebuilt")
    v, r, c, a = scan.run(); log(f"scan: verdict={v}; {len(c)} candidates; {a} new ledger rows")
    after = ledger_state(); log(f"ledger after: {after}")
    from . import report_md; report_md.build()
    export_static.dump_ledger(); export_static.export()
    tr_ok, tr_err = True, None
    try:
        from . import track_record as TR
        D = lambda n: json.loads((C.ROOT / "docs" / "data" / f"{n}.json").read_text())
        tr = TR.run(D("ledger")["rows"], D("overview"), D("top3"), C.ROOT / "data" / "ind_nifty500list.csv")
        log(f"track record: {tr['coverage']['records']} records, {tr['coverage']['snapshots']} snapshots, chain_ok={tr['snapshot_chain_ok']}, replay disagreements={tr['paper_replay_disagreements']}")
    except Exception as e:   # an add-on must never block the core refresh, but its failure is recorded, never hidden
        tr_ok, tr_err = False, f"{type(e).__name__}: {e}"; log("track record FAILED: " + tr_err)
    asof = json.loads((C.ROOT / "docs" / "data" / "overview.json").read_text())["asof"]; now = dt.datetime.now(dt.timezone.utc)
    info = dict(status="SUCCESS", refreshed_at_utc=now.strftime("%Y-%m-%d %H:%M:%S UTC"), data_as_of=asof, constituents=len(syms), ingested_ok=int(ok), ingest_failed=int(len(syms) - ok),
                verdict=v, new_ledger_rows=int(a), ledger_rows=after["rows"], ledger_chain_ok=after["chain_ok"], track_record_ok=tr_ok, track_record_error=tr_err, duration_s=round(time.time() - t0, 1))
    (C.ROOT / "docs" / "data" / "refresh.json").write_text(json.dumps(info, indent=1)); log(f"=== refresh SUCCESS {info} ===")

if __name__ == "__main__":
    try: main()
    except SystemExit as e: log(f"=== refresh ABORTED: {e} ==="); raise
    except Exception: log("=== refresh FAILED ===\n" + traceback.format_exc()); raise
