"""Hourly intraday refresh during NSE hours. NEVER writes the ledger or signal_versions (only the end-of-day run does).

What it does, every run:
  1. Gate: weekday + NSE session window (09:15-15:30 IST) AND the Nifty 50 index feed must carry a bar dated TODAY (otherwise
     the day is a holiday/closed and nothing is scanned or published). No hard-coded holiday list is relied on.
  2. Downloads, for ALL constituents (+ the two indices): 10y daily history whose LAST row is today's PROVISIONAL bar
     (open / running high / running low / live price / partial volume) and the real 60-minute bars of the last 5 sessions.
  3. Runs the SAME pre-registered signal, selection and risk code on history + provisional bar (no rule is changed).
  4. Classifies every opportunity into READY TO ENTER / WAIT FOR ENTRY / ACTIVE TRADE / EXIT-INVALIDATED / NO TRADE.
  5. Writes docs/data/live.json (+ append-only data/intraday_log.csv). Provisional signals are paper-only, never ledgered.
Prices are never invented: a stock whose feed has no bar for today is reported STALE and excluded from signals."""
import csv, datetime as dt, json, sys, time, concurrent.futures as cf
import numpy as np, pandas as pd
from . import config as C, store, ingest, plan as P, pipeline, scan, top3 as T3, corpact as CA
from .providers import YahooProvider
from .universe import refresh_universe
from .errors import NoDataError

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
OPEN, CLOSE = dt.time(9, 15), dt.time(15, 30)
LOG = C.ROOT / "data" / "intraday_log.csv"            # LIVE records only: the sole input allowed for forward-performance statistics
DEMO_LOG = C.ROOT / "data" / "intraday_demo_log.csv"   # DEMO_AFTER_CLOSE records: kept apart, never used for statistics
OUT = C.ROOT / "docs" / "data" / "live.json"
PROV = YahooProvider()
FIELDS = ["mode", "run_utc", "trade_date", "symbol", "setup", "state", "status", "live_price", "anchor_entry", "anchor_lo", "anchor_hi", "anchor_stop", "stop_now", "note"]
STATES = ("READY TO ENTER", "WAIT FOR ENTRY", "ACTIVE TRADE", "EXIT / INVALIDATED", "NO TRADE")


def now_ist(): return dt.datetime.now(IST)

def session_open(t):
    return t.weekday() < 5 and OPEN <= t.time() <= dt.time(15, 35)

def fetch_hourly(sym, ysym):
    cands = ysym if isinstance(ysym, (list, tuple)) else [ysym]; err = None
    for y in [c for c in cands if c]:
        try:
            df, q, meta = PROV.fetch(y, "5d", "60m", retries=2)
            return sym, df, meta
        except Exception as e: err = e
    raise err

def hourly_stats(df, meta, today):
    """Real 60m bars only. The zero-volume pseudo-bar Yahoo appends at the current instant is dropped (it is only a live tick)."""
    d = df[df.volume > 0].copy()
    d["t"] = pd.to_datetime(d.ts, unit="s", utc=True).dt.tz_convert("Asia/Kolkata")
    td = d[d.t.dt.date == today]
    out = dict(bars_today=int(len(td)), live_price=meta.get("regularMarketPrice"), quote_time_utc=meta.get("regularMarketTime"))
    if len(td):
        out.update(day_open=float(td.open.iloc[0]), day_high=float(td.high.max()), day_low=float(td.low.min()), last_bar_start=str(td.t.iloc[-1].strftime("%H:%M")),
                   last_hour_ret_pct=float((td.close.iloc[-1] / td.open.iloc[-1] - 1) * 100), vol_so_far=float(td.volume.sum()))
    return out


def _log_path(mode): return LOG if mode == "LIVE" else DEMO_LOG

def _anchors(today, mode="LIVE"):
    """First time each (symbol, setup) was seen TODAY -> its trigger zone. Append-only log; later runs never rewrite it."""
    a = {}
    lp = _log_path(mode)
    if lp.exists():
        for r in csv.DictReader(open(lp)):
            if r["trade_date"] == today and r["anchor_entry"] and (r["symbol"], r["setup"]) not in a: a[(r["symbol"], r["setup"])] = r
    return a

def _append_log(rows, run_key, mode="LIVE"):
    lp = _log_path(mode); lp.parent.mkdir(exist_ok=True); new = not lp.exists(); seen = set()
    if not new:
        for r in csv.DictReader(open(lp)): seen.add((r["run_utc"][:13], r["trade_date"], r["symbol"], r["setup"]))
    n = 0
    with open(lp, "a", newline="") as fh:
        w = csv.DictWriter(fh, FIELDS)
        if new: w.writeheader()
        for r in rows:
            k = (run_key[:13], r["trade_date"], r["symbol"], r["setup"])
            if k in seen: continue                    # same hour, same signal: no duplicate line
            w.writerow({f: r.get(f) for f in FIELDS} | {"run_utc": run_key, "mode": mode}); n += 1
    return n


def classify_pending(d, live_px):
    """Paper positions already in the ledger (signals from earlier sessions) replayed read-only with the SAME simulator on the provisional bar."""
    c = store.conn(); cur = c.execute("select asof_date,symbol,setup,entry_lo,entry_hi,stop,status from recs where status in ('PENDING','ACTIVE')")
    out = []
    for asof, sym, setup, lo, hi, stop, st in cur.fetchall():
        f = d["sig"].get(sym)
        if f is None or d["coverage"][sym]["status"] != "OK": out.append(dict(symbol=sym, setup=setup, signal_date=asof, state="NO TRADE", note="no fresh bar today; position not evaluated")); continue
        pos = f.index.get_indexer([pd.Timestamp(asof)])[0]
        if pos < 0: continue
        fx = CA.factor_after(sym, asof, f.index[-1]); hi_c, stop_c = hi / fx, stop / fx                  # verified corporate action: today's units
        res = P.simulate(dict(hi=hi_c, stop=stop_c), f.raw_open.values, f.raw_high.values, f.raw_low.values, f.raw_close.values, pos, len(f))
        px = live_px.get(sym, float(f.raw_close.iloc[-1]))
        base = dict(symbol=sym, setup=setup, signal_date=asof, entry_lo=lo, entry_hi=hi, stop=stop, live_price=px, paper=True, **({} if fx == 1 else dict(corporate_action_factor=fx, entry_hi_today_units=round(hi_c, 2), stop_today_units=round(stop_c, 2))))
        if res["status"] == "PENDING": out.append(base | dict(state="WAIT FOR ENTRY", note="no session bar after the signal yet"))
        elif res["status"] == "NO_FILL": out.append(base | dict(state="EXIT / INVALIDATED", note="today's open was above the entry range or at/below the stop: the order is void (no position)"))
        elif res["complete"]: out.append(base | dict(state="EXIT / INVALIDATED", fill=res["fill"], r_now=res["r_net"], note=f"paper position closed ({res['reason']}) on today's running bar; provisional until the close is confirmed"))
        else: out.append(base | dict(state="ACTIVE TRADE", fill=round(res["fill"], 2), targets=[round(x, 2) for x in res["targets"]], stop_in_force=round(res["open_stop"], 2),
                                     targets_hit=res["hits"], r_now=round((px - res["fill"]) / res["R"], 2), note="paper position filled at today's open (+0.1% slippage); R shown on the live price"))
    return out



def _indices(c):
    """Today's provisional index bars (already ingested this run) vs the previous close. Display only; used by no rule."""
    out = {}
    for key, sym in (("nifty50", C.NIFTY50_SYMBOL), ("nifty500", C.BENCHMARK_SYMBOL)):
        df = store.load_bars(c, sym)
        if len(df) > 1: out[key] = dict(last=round(float(df.close.iloc[-1]), 2), prev_close=round(float(df.close.iloc[-2]), 2), chg_pct=round(float((df.close.iloc[-1] / df.close.iloc[-2] - 1) * 100), 2), bar_date=str(df.index[-1].date()))
    return out

def run(force_demo=False):
    t0 = time.time(); t = now_ist(); today = t.date(); mode = "LIVE"
    if not session_open(t):
        if not force_demo:
            print(json.dumps(dict(status="SKIPPED", reason=f"NSE closed at {t:%a %H:%M} IST; no scan, nothing published"))); return None
        mode = "DEMO_AFTER_CLOSE"          # real bars of today's session, but the market is shut: labelled, never presented as live
    u = refresh_universe(); syms = [(s, [y, a]) for s, y, a in zip(u.symbol, u.yahoo, u.yahoo_alt)]; N = len(syms)
    ingest.run([(C.BENCHMARK_SYMBOL, C.BENCHMARK_SYMBOL), (C.NIFTY50_SYMBOL, C.NIFTY50_SYMBOL)], "1d", "10y")
    c = store.conn(); n50 = store.load_bars(c, C.NIFTY50_SYMBOL)
    if n50.empty or n50.index[-1].date() != today:
        print(json.dumps(dict(status="SKIPPED", reason=f"index feed has no bar dated {today} (holiday or no data); nothing scanned, nothing published"))); return None
    ok, fail = ingest.run(syms, "1d", "10y")
    if ok < 0.95 * N: raise SystemExit(f"intraday ingest too incomplete ({ok}/{N}); live.json NOT updated")
    hs, hfail = {}, []
    with cf.ThreadPoolExecutor(6) as ex:
        futs = {ex.submit(fetch_hourly, s, y): s for s, y in syms}
        for f in cf.as_completed(futs):
            s = futs[f]
            try: _, df, meta = f.result(); hs[s] = hourly_stats(df, meta, today)
            except Exception as e: hfail.append(s)
    d = pipeline.build(live=True)
    cov = d["coverage"]; processed = sum(1 for v in cov.values() if v["status"] == "OK")
    stale = [s for s, v in cov.items() if v["status"] != "OK"]
    live_px = {s: float(d["sig"][s].raw_close.iloc[-1]) for s in d["sig"]}
    run_utc = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    qt_ = [v["quote_time_utc"] for v in hs.values() if v.get("quote_time_utc")]
    lag_all = [(time.time() - q) / 60 for q in qt_]; lag = [x for x in lag_all if x < 24 * 60]; old_quotes = len(lag_all) - len(lag)   # quotes older than a day = stale/illiquid, reported separately
    v, reasons, tiers = scan.verdict(d); cands = scan.candidates(d); R = scan._load("research2.json")
    top = T3.build(d, [x for x in cands], R, reasons)
    anchors = _anchors(str(today), mode); rows = []; states = []
    picked = {(p["symbol"], p["setup"]): "TOP" for p in top["top_trading_opportunities"]} | {(p["symbol"], p["setup"]): "PAPER_TOP" for p in top["research_candidates"]}
    for k, kind in picked.items():
        sym, setup = k; x = next(c_ for c_ in cands if c_["symbol"] == sym and c_["setup"] == setup); px = live_px[sym]; a = anchors.get(k)
        lo, hi, st, en = (float(a["anchor_lo"]), float(a["anchor_hi"]), float(a["anchor_stop"]), float(a["anchor_entry"])) if a else (x["entry_lo"], x["entry_hi"], x["stop"], x["entry"])
        if px <= st: state, note = "EXIT / INVALIDATED", "live price is at/below the stop set when the signal first appeared today"
        elif px > hi: state, note = "WAIT FOR ENTRY", f"price {px:.2f} is above the entry range high {hi:.2f}; the rule would void an open above {hi:.2f}. Do not chase; wait for price to return into the range"
        else: state, note = "READY TO ENTER", "setup is valid and price is inside the entry zone and above the stop. EXECUTION: the rule buys at the NEXT SESSION'S OPEN (only if that open is inside the zone), not at the current price; the signal is confirmed or dropped by the end-of-day run"
        states.append(dict(execution="NEXT SESSION OPEN (not the current price)", symbol=sym, setup=setup, name=x["name"], sector=x["sector"], status=x["status"], kind=kind, state=state, note=note, live_price=round(px, 2), first_seen=bool(a) is False,
                           anchor=dict(entry=round(en, 2), lo=round(lo, 2), hi=round(hi, 2), stop=round(st, 2)), now=dict(entry=x["entry"], lo=x["entry_lo"], hi=x["entry_hi"], stop=x["stop"], t1=x["t1"], t2=x["t2"], t3=x["t3"], stop_pct=x["stop_pct"]),
                           paper=x["status"] != "VALIDATED", allocation_pct=0.0 if x["status"] != "VALIDATED" else x["pos_pct"],
                           provisional="Signal is evaluated on today's running bar; it is confirmed or dropped by the end-of-day run. Entry per the pre-registered rule is the NEXT open."))
        rows.append(dict(trade_date=str(today), symbol=sym, setup=setup, state=state, status=x["status"], live_price=round(px, 2), anchor_entry=round(en, 2), anchor_lo=round(lo, 2), anchor_hi=round(hi, 2), anchor_stop=round(st, 2), stop_now=x["stop"], note=note))
    # anchored names that were seen earlier today but are no longer selected -> invalidated (signal lapsed), not silently dropped
    for k, a in anchors.items():
        if k not in picked:
            states.append(dict(symbol=k[0], setup=k[1], state="EXIT / INVALIDATED", live_price=round(live_px.get(k[0], 0), 2), note="signal or selection filters no longer met on the latest data (lapsed); first seen earlier today", paper=True))
            rows.append(dict(trade_date=str(today), symbol=k[0], setup=k[1], state="EXIT / INVALIDATED", live_price=round(live_px.get(k[0], 0), 2), note="lapsed"))
    held = classify_pending(d, live_px)
    # ranking of the whole universe on live data (technical score is the existing pre-registered measure)
    uni = d["uni"]; rank = []
    for s, f in d["sig"].items():
        if cov[s]["status"] != "OK": continue
        r = f.iloc[-1]; h = hs.get(s, {})
        rank.append(dict(symbol=s, sector=uni.sector.get(s, ""), live=round(float(r.raw_close), 2), day_pct=round(float((r.raw_close / f.raw_close.iloc[-2] - 1) * 100), 2) if len(f) > 1 else None, hr_pct=None if h.get("last_hour_ret_pct") is None else round(h["last_hour_ret_pct"], 2),
                         rs=round(float(r.rs_rank), 2), score=round(float(r.score), 1), rsi=round(float(r.rsi14), 0), vol_ratio_partial=round(float(r.vol_ratio), 2)))
    rank.sort(key=lambda z: -z["score"])
    for i, z in enumerate(rank, 1): z["rank"] = i
    verdict_state = "NO TRADE" if not [s for s in states if s["state"] in ("READY TO ENTER", "WAIT FOR ENTRY", "ACTIVE TRADE") and not s.get("paper")] else "TRADE ALLOWED"
    prov = {s: dict(quote_time_ist=(dt.datetime.fromtimestamp(h["quote_time_utc"], IST).strftime("%Y-%m-%d %H:%M:%S") if h.get("quote_time_utc") else None),
                    last_bar_start_ist=h.get("last_bar_start"), bars_today=h.get("bars_today", 0), quote_age_min=(round((time.time() - h["quote_time_utc"]) / 60, 1) if h.get("quote_time_utc") else None)) for s, h in hs.items()}
    cur = sum(1 for z in prov.values() if z["bars_today"] > 0)          # current-SESSION hourly data, judged by the provider's own bar timestamps
    info = dict(indices=_indices(c), mode=mode, provenance=prov, current_session_hourly=cur, live_verified=bool(mode == "LIVE" and cur >= 475 and ok >= 475), strategy_scope="Hourly monitoring of the 3-20-day swing strategy (cash equity, long only, entry at the next session open). It is NOT an intraday trading strategy; no intraday entries or exits are generated or validated.", used_for_statistics=(mode == "LIVE"), status="SUCCESS", refreshed_at_utc=run_utc.replace("T", " ").replace("Z", " UTC"), refreshed_at_ist=t.strftime("%Y-%m-%d %H:%M IST"), trade_date=str(today),
                provider="Yahoo Finance chart API (free, unofficial)", provider_note="Quotes were measured within about a minute of real time on the test sample but this is an unofficial, unlicensed feed: treat as indicative, with possible delays; not an exchange feed.",
                universe=N, daily_ok=int(ok), hourly_ok=len(hs), hourly_with_today_bars=sum(1 for v in hs.values() if v.get("bars_today", 0) > 0), quotes_within_20min=sum(1 for x in lag if x <= 20), quotes_counted=len(lag), hourly_failed=hfail, scanned=len(cov), signal_eligible=processed, not_eligible=[dict(symbol=s, status=cov[s]['status'], note=cov[s]['note']) for s in stale], not_eligible_n=len(stale),
                quote_age_min=dict(median=round(float(np.median(lag)), 1) if lag else None, p90=round(float(np.percentile(lag, 90)), 1) if lag else None, max=round(float(max(lag)), 1) if lag else None, quotes_older_than_1_day=old_quotes),
                partial_volume_note="Today's volume is partial until the close, so volume-based setups are under-detected intraday; they are fully tested in the end-of-day run.",
                regime_on=bool(d["regime"].regime_on.dropna().iloc[-1]), verdict=verdict_state, setup_verdict=v, verdict_reasons=reasons, funnel=top["funnel"],
                states=states, held=held, ranking=rank, top3=dict(validated=top["top_trading_opportunities"], research=top["research_candidates"]),
                counts={s: sum(1 for z in states + held if z["state"] == s) for s in STATES}, duration_s=round(time.time() - t0, 1),
                ledger_writes=0, note="Intraday runs never write the ledger or signal versions; those are written only by the end-of-day run after the close.")
    OUT.parent.mkdir(parents=True, exist_ok=True); OUT.write_text(json.dumps(info, default=float))
    (OUT.parent / "live_top3.json").write_text(json.dumps(top, default=float))     # full pick structure (incl. pool) from the provisional panel, same shape as top3.json
    nlog = _append_log(rows, run_utc, mode)
    print(json.dumps({k: info[k] for k in ("mode", "refreshed_at_ist", "universe", "daily_ok", "hourly_ok", "scanned", "signal_eligible", "not_eligible_n", "quote_age_min", "verdict", "counts", "duration_s")}, default=float), "log_rows+", nlog)
    return info

if __name__ == "__main__":
    run(force_demo="--demo" in sys.argv)
