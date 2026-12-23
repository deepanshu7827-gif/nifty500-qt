"""Research track record: an append-only archive of every published recommendation snapshot, and what happened afterwards.

Nothing here changes a trading rule, threshold, filter or position size. It only READS the hash-chained ledger, the stored daily bars
and the published research files, and it WRITES (a) data/snapshots.jsonl, which is append-only (a snapshot id is never rewritten) and
(b) docs/data/track_record.json, which is fully recomputed from those inputs on every run.

Honesty rules enforced in code:
  * original prices, stops, targets, ranks and reasons are copied verbatim from the ledger / snapshot and never recomputed from today's data;
  * a field that cannot be established is the string "UNAVAILABLE" (never a guess);
  * a trade whose defined entry never happened is NO FILL, never a loss;
  * stock performance since the recommendation and paper-trade performance are separate blocks;
  * only EOD-confirmed bars up to the dashboard's data-as-of date are used, so nothing depends on a half-finished session."""
import datetime as dt, hashlib, json, math
import numpy as np, pandas as pd
from . import config as C, plan as P, store

UNAV = "UNAVAILABLE"
SNAP = C.ROOT / "data" / "snapshots.jsonl"
OUT = C.ROOT / "docs" / "data" / "track_record.json"
MIN_CLOSED = 30           # below this many closed paper trades no win-rate / equity curve is shown as evidence
FLAT_PCT = 0.25           # |return| below this is "flat"
NEAR_PCT = 1.5            # "near" a level = within this % of price
LIFECYCLE = ["NEW RESEARCH", "WATCHLIST", "ENTRY PENDING", "PAPER ENTRY FILLED", "PAPER POSITION ACTIVE", "T1 HIT", "T2 HIT", "T3 HIT",
             "STOP HIT", "EXIT / INVALIDATED", "EXPIRED", "NO FILL", "SUPERSEDED", "CLOSED"]


# ---------------------------------------------------------------- snapshots (append-only, hash-chained)
def _sha(o): return hashlib.sha256(json.dumps(o, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


def read_snapshots(path=SNAP):
    if not path.exists(): return []
    return [json.loads(l) for l in path.read_text().splitlines() if l.strip()]


def verify_snapshots(path=SNAP):
    prev = "GENESIS"
    for s in read_snapshots(path):
        body = {k: v for k, v in s.items() if k not in ("hash",)}
        if s["prev_hash"] != prev or _sha(body) != s["hash"]: return False, s.get("snapshot_id")
        prev = s["hash"]
    return True, None


def build_snapshot(top3: dict, overview: dict, provenance: str, captured_utc=None):
    """Complete record of what the dashboard published on one date. Fundamental and broker views are private (owner-only) and are
    therefore NOT copied into this public file; the field says so explicitly instead of pretending they were captured."""
    asof = top3["asof"]
    recs = []
    for c in top3.get("research_candidates", []):
        g = c.get("gap_risk") or {}
        recs.append(dict(rank=c["rank"], symbol=c["symbol"], name=c.get("name"), sector=c.get("sector"), setup=c["setup"], status=c.get("status"),
                         evidence_class=c.get("evidence_class", UNAV), evidence_class_reason=c.get("evidence_class_reason", UNAV),
                         tests_passed=c.get("tests_passed", UNAV), reference_close=c.get("latest_close"), entry=c.get("entry"), entry_lo=c.get("entry_lo"),
                         entry_hi=c.get("entry_hi"), stop=c.get("stop"), t1=c.get("t1"), t2=c.get("t2"), t3=c.get("t3"), rr_targets=c.get("rr_targets", UNAV),
                         downside_pct=c.get("downside_pct"), hold_days=c.get("hold_days"), capital_allocation=c.get("capital_allocation"),
                         technical_rating=c.get("technical_rating", UNAV), technical_note=c.get("technical_rating_note", UNAV),
                         why_selected=c.get("why_selected", UNAV), failed_validation=c.get("failed_validation", []), gap_stress_pct=g.get("stressed_loss_pct"),
                         gap_level=g.get("level"), entry_trigger=c.get("entry_trigger"),
                         fundamental_assessment="NOT_CAPTURED (private, owner-only; no historical fundamental snapshot existed on this date)",
                         broker_summary="NOT_CAPTURED (private, owner-only; no historical broker snapshot existed on this date)"))
    sect = {k: dict(quadrant=v.get("quadrant"), rs=v.get("rs"), above50=v.get("above50")) for k, v in (overview.get("sectors") or {}).items()}
    body = dict(snapshot_id=f"EOD-{asof}", kind="EOD_RESEARCH_TOP3", data_as_of=asof, captured_utc=captured_utc or dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
                provenance=provenance, data_quality=overview.get("data_quality", UNAV), top_state=top3.get("top_state"), research_state=top3.get("research_state"),
                state_reasons=top3.get("top_state_reasons", []), model=dict(selection=top3.get("version", UNAV), settings=top3.get("settings"),
                rules=top3.get("rules"), methodology_ref=top3.get("methodology_ref", UNAV)),
                market=dict(regime_on=overview.get("regime_on"), breadth_above50=overview.get("b50"), breadth_above200=overview.get("b200"), net_advancing=overview.get("ad"),
                            nifty500_close=overview.get("bench"), nifty50_chg_pct=overview.get("nifty50_chg"), sectors=sect),
                funnel=top3.get("funnel"), pool=[dict(rank=p.get("rank"), symbol=p.get("symbol"), setup=p.get("setup"), sector=p.get("sector")) for p in top3.get("pool", [])],
                recommendations=recs)
    return body


def append_snapshot(body, path=SNAP):
    """Write-once: an existing snapshot id is never touched. Returns True only if a new line was appended."""
    ex = read_snapshots(path)
    if any(s["snapshot_id"] == body["snapshot_id"] for s in ex): return False
    prev = ex[-1]["hash"] if ex else "GENESIS"
    rec = {**body, "prev_hash": prev}; rec["hash"] = _sha({k: v for k, v in rec.items() if k != "hash"})
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as fh: fh.write(json.dumps(rec, sort_keys=True, default=str) + "\n")
    return True


# ---------------------------------------------------------------- paper-trade replay (mirrors plan.simulate, with event dates)
def replay(plan, idx, o, h, l, c, i_sig):
    """Same execution model as plan.simulate (next-session open, no-fill rule, targets anchored on the fill, scale-out thirds, stop to break-even
    after T1 and to T1 after T2, 20-bar limit, stop first if both inside a bar). Adds event dates. plan.simulate stays the single source of truth:
    the caller compares both and flags any disagreement."""
    n = len(o); j = i_sig + 1; sl, cs = C.SLIPPAGE_PER_SIDE, C.COST_PER_SIDE
    if j >= n: return dict(status="PENDING")
    if o[j] > plan["hi"] or o[j] <= plan["stop"]: return dict(status="NO_FILL", fill_date=str(idx[j].date()), open=float(o[j]))
    fill = o[j] * (1 + sl); R = fill - plan["stop"]
    if R <= 0: return dict(status="NO_FILL", fill_date=str(idx[j].date()), open=float(o[j]))
    T = P.targets_for_fill(fill, plan["stop"]); last_bar = j + P.MAX_HOLD - 1; end = min(last_bar, n - 1)
    stp = plan["stop"]; rem = 1.0; hits = 0; proceeds = 0.0; ev = []; reason = None; exit_i = None
    for k in range(j, end + 1):
        raised = stp
        if o[k] <= raised:
            px = o[k] * (1 - sl); proceeds += rem * px; rem = 0.0; reason = P._stop_reason(hits); exit_i = k; ev.append((str(idx[k].date()), "STOP", float(px)))
        elif l[k] <= raised:
            px = raised * (1 - sl); proceeds += rem * px; rem = 0.0; reason = P._stop_reason(hits); exit_i = k; ev.append((str(idx[k].date()), "STOP", float(px)))
        else:
            while hits < 3 and h[k] >= T[hits]:
                px = max(o[k], T[hits]); fr = P.FRACS[hits]; proceeds += fr * px; rem -= fr; hits += 1; ev.append((str(idx[k].date()), f"T{hits}", float(px)))
            if hits >= 1: stp = max(stp, fill if hits == 1 else T[0])
            if hits == 3: rem = 0.0; reason = "T3"; exit_i = k
        if rem <= 1e-12: break
        if k == last_bar:
            px = c[k] * (1 - sl); proceeds += rem * px; rem = 0.0; reason = "TIME"; exit_i = k; ev.append((str(idx[k].date()), "TIME", float(px))); break
    complete = rem <= 1e-12; entry_cost = fill * (1 + cs)
    out = dict(status="FILLED", complete=complete, fill=float(fill), fill_date=str(idx[j].date()), open=float(o[j]), R=float(R), targets=[float(x) for x in T], hits=hits,
               events=ev, entry_i=j, exit_i=exit_i, reason=reason if complete else "OPEN", open_stop=float(stp), last_i=end)
    if complete:
        net = proceeds * (1 - cs); out.update(r_net=float((net - entry_cost) / R), ret=float(net / entry_cost - 1), exit_date=str(idx[exit_i].date()))
    else:
        mark = (proceeds + rem * c[end]) * (1 - cs)           # unrealised: open remainder valued at the last close, costs as if closed
        out.update(r_net=None, ret=None, r_unreal=float((mark - entry_cost) / R), ret_unreal=float(mark / entry_cost - 1))
    ex = [e for e in out["events"] if e[1] != "TIME"]
    return out


def lifecycle_of(rep, is_latest_day):
    if rep["status"] == "PENDING": return "ENTRY PENDING"
    if rep["status"] == "NO_FILL": return "NO FILL"
    if not rep["complete"]:
        if rep["hits"] >= 2: return "T2 HIT"
        if rep["hits"] == 1: return "T1 HIT"
        return "PAPER ENTRY FILLED" if rep["last_i"] == rep["entry_i"] else "PAPER POSITION ACTIVE"
    return {"T3": "T3 HIT", "TIME": "EXPIRED"}.get(rep["reason"], "STOP HIT")


# ---------------------------------------------------------------- build
def _pct(a, b): return None if (a in (None, 0) or b is None) else (b / a - 1) * 100


def _near(px, lvl):
    return lvl is not None and px is not None and abs(px / lvl - 1) * 100 <= NEAR_PCT


def build(ledger_rows, overview, snapshots, universe_csv=None, conn=None, cut=None):
    c = conn or store.conn()
    cut = pd.Timestamp(cut or overview["asof"])
    sector_of = {}
    if universe_csv is not None:
        u = pd.read_csv(universe_csv); sector_of = dict(zip(u["Symbol"], u["Industry"]))
    bench = pd.read_csv(C.ROOT / "data" / "nifty500_tri.csv", parse_dates=["date"]).set_index("date")["tri"] if (C.ROOT / "data" / "nifty500_tri.csv").exists() else None
    pxidx = store.load_bars(c, C.BENCHMARK_SYMBOL); pxidx = pxidx[pxidx.index <= cut] if len(pxidx) else pxidx
    snap_rank = {}
    for s in snapshots:
        for r in s["recommendations"]: snap_rank[(s["data_as_of"], r["symbol"], r["setup"])] = (r["rank"], s["snapshot_id"], r)
    sv = {}
    try:
        for r in pd.read_csv(C.ROOT / "data" / "signal_versions.csv").itertuples():
            sv.setdefault((r.asof_date, r.symbol, r.setup), r)
    except Exception: pass
    cache = {}
    def bars(sym):
        if sym not in cache:
            b = store.load_bars(c, sym); cache[sym] = b[b.index <= cut] if len(b) else b
        return cache[sym]
    # equal-weight sector benchmark: mean adjusted return of every Nifty 500 member of that industry over the same window
    members = {}
    for s_, ind in sector_of.items(): members.setdefault(ind, []).append(s_)
    def sector_ret(ind, d0, d1):
        rs = []
        for m in members.get(ind, []):
            b = bars(m)
            if len(b) and d0 in b.index and d1 in b.index and b.loc[d0, "adj_close"] > 0: rs.append(b.loc[d1, "adj_close"] / b.loc[d0, "adj_close"] - 1)
        return (float(np.mean(rs)) * 100, len(rs)) if len(rs) >= 3 else (None, len(rs))
    out, mismatches = [], 0
    for r in ledger_rows:
        sym = r["symbol"]; b = bars(sym); asof = pd.Timestamp(r["asof_date"]); missing = []
        orig = {k: r.get(k) for k in ("entry", "entry_lo", "entry_hi", "stop", "t1", "t2", "t3", "rr", "hold_days", "pos_pct", "tier", "score", "reasons", "data_quality", "method", "prob_kind")}
        rank, sid, srec = snap_rank.get((r["asof_date"], sym, r["setup"]), (UNAV, UNAV, None))
        v = sv.get((r["asof_date"], sym, r["setup"]))
        rec = dict(id=f"REC-{int(r['id']):05d}", ledger_id=int(r["id"]), row_hash=r["row_hash"], origin="ACTUAL (hash-chained ledger row written at the time)",
                   recorded_utc=dt.datetime.fromtimestamp(int(r["created_at"]), dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), data_as_of=r["asof_date"], symbol=sym,
                   sector=sector_of.get(sym, UNAV), setup=r["setup"], side=r["side"], original=orig, rank=rank, snapshot_id=sid,
                   model_version=dict(ledger_method=r["method"], engine_sha=getattr(v, "engine_sha", UNAV), data_sha=getattr(v, "data_sha", UNAV), selection=UNAV if srec is None else "selection-v1"),
                   validation_status=r.get("tier") or UNAV, research_status="RESEARCH ONLY" if not r.get("actionable") else "ACTIONABLE",
                   evidence_class=(srec or {}).get("evidence_class", UNAV), technical_view=(srec or {}).get("technical_rating", r.get("reasons") or UNAV),
                   fundamental_view="NOT_CAPTURED (no historical fundamental snapshot; private, owner-only)", broker_view="NOT_CAPTURED (no historical broker snapshot; private, owner-only)",
                   reasons=r.get("reasons") or UNAV, market_conditions=UNAV)
        if srec is None: missing += ["rank", "evidence_class", "market_conditions"]
        for k in ("fundamental_view", "broker_view"): missing.append(k)
        if len(b) == 0 or asof not in b.index:
            rec.update(stock=None, paper=None, lifecycle="UNAVAILABLE", missing=missing + ["price_history"], completeness="INCOMPLETE", is_open=None, bars=[]); out.append(rec); continue
        i0 = b.index.get_loc(asof); ref = float(b["close"].iloc[i0]); last_i = len(b) - 1; last = float(b["close"].iloc[-1]); d_last = b.index[-1]
        adj0, adj1 = float(b["adj_close"].iloc[i0]), float(b["adj_close"].iloc[-1]); ret = (adj1 / adj0 - 1) * 100 if adj0 else None
        if abs(ref - float(r["entry"])) / max(ref, 1e-9) > 0.01: missing.append("reference_price_differs_from_ledger_entry")
        lo_b, hi_b = r["entry_lo"], r["entry_hi"]; tb = None
        if bench is not None and asof in bench.index and d_last in bench.index: tb = (bench[d_last] / bench[asof] - 1) * 100; bname = "Nifty 500 TRI"
        elif len(pxidx) and asof in pxidx.index and d_last in pxidx.index: tb = (pxidx.loc[d_last, "close"] / pxidx.loc[asof, "close"] - 1) * 100; bname = "Nifty 500 price index (TRI not available for the window)"
        else: bname = UNAV
        sret, sn = sector_ret(sector_of.get(sym), asof, d_last) if d_last > asof else (None, 0)
        after = {}
        for nn in (5, 10, 20):
            after[f"r{nn}"] = (b["adj_close"].iloc[i0 + nn] / adj0 - 1) * 100 if i0 + nn <= last_i else None
        stock = dict(reference_close=ref, latest_close=last, latest_date=str(d_last.date()), abs_change=last - ref, ret_pct=ret, sessions=last_i - i0,
                     benchmark_name=bname, benchmark_ret_pct=tb, excess_vs_benchmark=None if (ret is None or tb is None) else ret - tb,
                     sector_ret_pct=sret, sector_members_used=sn, excess_vs_sector=None if (ret is None or sret is None) else ret - sret, after_sessions=after,
                     position=dict(vs_reference="ABOVE" if last > ref else "BELOW" if last < ref else "AT", vs_entry_range="ABOVE" if last > hi_b else "BELOW" if last < lo_b else "INSIDE",
                                   near_stop=_near(last, r["stop"]), near_t1=_near(last, r["t1"]), near_t2=_near(last, r["t2"]), near_t3=_near(last, r["t3"]),
                                   below_stop=last <= r["stop"], above_t1=last >= r["t1"]),
                     adj_vs_raw_gap_pct=None if ref == 0 else abs((adj1 / adj0) / (last / ref) - 1) * 100,
                     bars=[[str(ix.date()), float(x.open), float(x.high), float(x.low), float(x.close), float(x.volume)] for ix, x in b.iloc[max(0, i0 - 5):].iterrows()])
        plan = dict(hi=r["entry_hi"], stop=r["stop"])
        o, h, l, cl = (b[k].values for k in ("open", "high", "low", "close"))
        rep = replay(plan, b.index, o, h, l, cl, i0); ref_sim = P.simulate(plan, o, h, l, cl, i0, len(b))
        ok = rep["status"] == ref_sim["status"] and (rep["status"] != "FILLED" or (rep["hits"] == ref_sim["hits"] and rep["complete"] == ref_sim["complete"] and
             (not rep["complete"] or (abs(rep["r_net"] - ref_sim["r_net"]) < 1e-9 and rep["exit_i"] == ref_sim["exit_i"]))))
        if not ok: mismatches += 1
        paper = dict(entry_rule="Market buy at the NEXT session's open, only if that open is inside the entry range and above the stop (no chasing, no fill otherwise).",
                     status=rep["status"], audit_ok=bool(ok), costs=dict(slippage_per_side=C.SLIPPAGE_PER_SIDE, fees_per_side=C.COST_PER_SIDE))
        if rep["status"] == "FILLED":
            if rep["complete"]: pe = dict(realised_r=rep["r_net"], return_pct=rep["ret"] * 100, exit_reason=rep["reason"], exit_date=rep["exit_date"], unrealised_r=None)
            else: pe = dict(realised_r=None, return_pct=None, exit_reason="OPEN", exit_date=None, unrealised_r=rep["r_unreal"], unrealised_pct=rep["ret_unreal"] * 100, open_stop=rep["open_stop"])
            seg = slice(rep["entry_i"], (rep["exit_i"] if rep["complete"] else rep["last_i"]) + 1)
            mfe = float((b["high"].values[seg].max() - rep["fill"]) / rep["R"]); mae = float((rep["fill"] - b["low"].values[seg].min()) / rep["R"])
            paper.update(fill_price=rep["fill"], fill_date=rep["fill_date"], open_on_fill_day=rep["open"], risk_per_share=rep["R"], targets_on_fill=rep["targets"], targets_hit=rep["hits"],
                         events=[dict(date=e[0], event=e[1], price=e[2]) for e in rep["events"]], complete=rep["complete"], mfe_r=mfe, mae_r=mae, **pe)
        elif rep["status"] == "NO_FILL":
            paper.update(note=f"Next-session open {rep['open']:.2f} on {rep['fill_date']} was outside the entry range or at/below the stop, so no order was filled. This is NOT a paper loss.")
        else: paper.update(note="Entry session has not been completed yet.")
        life = lifecycle_of(rep, False)
        rec.update(stock=stock, paper=paper, lifecycle=life, is_open=bool(rep["status"] == "PENDING" or (rep["status"] == "FILLED" and not rep["complete"])),
                   missing=missing, completeness="INCOMPLETE" if any(m for m in missing if m not in ("fundamental_view", "broker_view")) else "COMPLETE (price history and original levels); fundamental and broker views not captured")
        out.append(rec)
    return out, mismatches


# ---------------------------------------------------------------- aggregates (always with n)
def _grp(recs, key):
    g = {}
    for r in recs: g.setdefault(key(r), []).append(r)
    return {k: stats(v) for k, v in sorted(g.items(), key=lambda kv: str(kv[0]))}


def stats(rs):
    st = [r for r in rs if r.get("stock") and r["stock"].get("ret_pct") is not None and r["stock"]["sessions"] >= 1]
    rets = [r["stock"]["ret_pct"] for r in st]
    pap = [r["paper"] for r in rs if r.get("paper")]
    filled = [p for p in pap if p["status"] == "FILLED"]; closed = [p for p in filled if p.get("complete")]; openp = [p for p in filled if not p.get("complete")]
    nf = [p for p in pap if p["status"] == "NO_FILL"]; resolved = [p for p in pap if p["status"] in ("FILLED", "NO_FILL")]
    ex = [r["stock"]["excess_vs_benchmark"] for r in st if r["stock"]["excess_vs_benchmark"] is not None]
    pct = lambda a, b: None if b == 0 else round(100 * a / b, 1)
    cr = [p["realised_r"] for p in closed]
    return dict(
        recommendations=len(rs), unique_securities=len({r["symbol"] for r in rs}),
        stock=dict(n_measured=len(st), positive=sum(x > FLAT_PCT for x in rets), negative=sum(x < -FLAT_PCT for x in rets), flat=sum(abs(x) <= FLAT_PCT for x in rets),
                   mean_return_pct=None if not rets else round(float(np.mean(rets)), 2), median_return_pct=None if not rets else round(float(np.median(rets)), 2),
                   n_vs_benchmark=len(ex), pct_outperforming_benchmark=pct(sum(x > 0 for x in ex), len(ex)),
                   after_5=_after(st, "r5"), after_10=_after(st, "r10"), after_20=_after(st, "r20")),
        paper=dict(n_resolved=len(resolved), n_filled=len(filled), n_no_fill=len(nf), no_fill_rate_pct=pct(len(nf), len(resolved)), n_closed=len(closed), n_open=len(openp),
                   n_entry_pending=sum(p["status"] == "PENDING" for p in pap),
                   t1_reached=sum(p["targets_hit"] >= 1 for p in filled), t2_reached=sum(p["targets_hit"] >= 2 for p in filled), t3_reached=sum(p["targets_hit"] >= 3 for p in filled),
                   pct_t1=pct(sum(p["targets_hit"] >= 1 for p in filled), len(filled)), pct_t2=pct(sum(p["targets_hit"] >= 2 for p in filled), len(filled)), pct_t3=pct(sum(p["targets_hit"] >= 3 for p in filled), len(filled)),
                   stopped=sum(p.get("exit_reason", "").startswith("STOP") for p in closed), pct_stopped=pct(sum(p.get("exit_reason", "").startswith("STOP") for p in closed), len(closed)),
                   expired=sum(p.get("exit_reason") == "TIME" for p in closed), pct_expired=pct(sum(p.get("exit_reason") == "TIME" for p in closed), len(closed)),
                   avg_realised_r=None if not cr else round(float(np.mean(cr)), 3), avg_unrealised_r_open=None if not openp else round(float(np.mean([p["unrealised_r"] for p in openp])), 3),
                   avg_mfe_r=None if not filled else round(float(np.mean([p["mfe_r"] for p in filled])), 3), avg_mae_r=None if not filled else round(float(np.mean([p["mae_r"] for p in filled])), 3),
                   sufficient_closed_sample=len(closed) >= MIN_CLOSED, min_closed_required=MIN_CLOSED,
                   win_rate_pct=pct(sum(x > 0 for x in cr), len(cr)) if len(closed) >= MIN_CLOSED else None,
                   evidence_note=("Closed paper sample of %d is below the %d needed before a win rate or equity curve is treated as evidence." % (len(closed), MIN_CLOSED)) if len(closed) < MIN_CLOSED else "Sample large enough to show a win rate (still paper, still survivorship-affected)."))


def _after(st, k):
    v = [r["stock"]["after_sessions"][k] for r in st if r["stock"]["after_sessions"].get(k) is not None]
    return dict(n=len(v), mean_pct=None if not v else round(float(np.mean(v)), 2), median_pct=None if not v else round(float(np.median(v)), 2))


def transitions(snapshots):
    t = []
    for a, b in zip(snapshots, snapshots[1:]):
        A = {r["symbol"]: r for r in a["recommendations"]}; B = {r["symbol"]: r for r in b["recommendations"]}
        pool = {p["symbol"]: p for p in b.get("pool", [])}
        for s, r in A.items():
            if s not in B:
                p = pool.get(s)
                t.append(dict(from_snapshot=a["snapshot_id"], to_snapshot=b["snapshot_id"], symbol=s, was_rank=r["rank"], event="REMOVED FROM TOP 3",
                              reason=f"Still in the research pool at pool rank {p['rank']} but displaced by higher-ranked names." if p else "No longer passed the selection rules on the later date (not in the later research pool)."))
        for s, r in B.items():
            if s not in A: t.append(dict(from_snapshot=a["snapshot_id"], to_snapshot=b["snapshot_id"], symbol=s, now_rank=r["rank"], event="NEW IN TOP 3", reason="Entered the Top 3 on the later date."))
    return t


def run(ledger_rows, overview, top3, universe_csv, conn=None, capture=True, provenance="CAPTURED_AT_PUBLICATION"):
    """Append today's snapshot (if new), then recompute the whole track record. Returns the JSON dict."""
    if capture: append_snapshot(build_snapshot(top3, overview, provenance), SNAP)
    snaps = read_snapshots()
    recs, mism = build(ledger_rows, overview, snaps, universe_csv, conn)
    measured = [r for r in recs if r.get("stock")]
    inc = [r for r in recs if str(r.get("completeness", "")).startswith("INCOMPLETE")]
    by_month = _grp(recs, lambda r: r["data_as_of"][:7]); by_year = _grp(recs, lambda r: r["data_as_of"][:4])
    doc = dict(built_utc=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC"), data_as_of=overview["asof"], price_basis="End-of-day closes up to the data-as-of date only (unofficial Yahoo feed; adjusted for splits/dividends for returns, raw prices for fills and levels).",
               snapshot_chain_ok=verify_snapshots()[0], paper_replay_disagreements=mism,
               definitions=dict(stock_performance="Change in the stock's adjusted close since the recommendation-date close. Says nothing about whether a trade would have been filled.",
                                paper_trade="Replay of the original rules: next-session open entry inside the range, targets anchored on the fill, scale-out thirds, structural stop, 20-session limit, 0.10% slippage and 0.11% fees per side. NO FILL is not a loss.",
                                near_level=f"Within {NEAR_PCT}% of the price level.", flat=f"Absolute return below {FLAT_PCT}%.", sector_benchmark="Equal-weighted mean adjusted return of all Nifty 500 members in the same industry (needs 3 or more members).",
                                not_live="Everything here is hypothetical paper research. It is NOT account performance and NOT a validated strategy result."),
               coverage=dict(records=len(recs), with_price_history=len(measured), incomplete_records=len(inc), snapshots=len(snaps), actual_ledger_rows=len(recs),
                             reconstructed_records=0, first_record=min((r["data_as_of"] for r in recs), default=None),
                             top3_rank_known=sum(1 for r in recs if r["rank"] != UNAV), top3_rank_unavailable=sum(1 for r in recs if r["rank"] == UNAV),
                             note="Ledger rows exist from 2026-12-18. Complete Top-3 snapshots exist only from the first stored snapshot; earlier Top-3 membership is UNAVAILABLE and was not reconstructed from today's ranking."),
               lifecycle_statuses=LIFECYCLE, summary=stats(recs), by_strategy=_grp(recs, lambda r: r["setup"]), by_sector=_grp(recs, lambda r: r["sector"]), by_month=by_month, by_year=by_year,
               by_evidence_class=_grp(recs, lambda r: r["evidence_class"]), by_model_version=_grp(recs, lambda r: r["model_version"]["ledger_method"]),
               by_lifecycle={k: sum(1 for r in recs if r["lifecycle"] == k) for k in LIFECYCLE + ["UNAVAILABLE"]},
               snapshots=[dict(snapshot_id=s["snapshot_id"], kind=s["kind"], data_as_of=s["data_as_of"], captured_utc=s["captured_utc"], provenance=s["provenance"], top_state=s["top_state"],
                               research_state=s["research_state"], top3=[dict(rank=r["rank"], symbol=r["symbol"], name=r["name"], setup=r["setup"], reference_close=r["reference_close"]) for r in s["recommendations"]],
                               hash=s["hash"]) for s in snaps],
               transitions=transitions(snaps), records=sorted(recs, key=lambda r: (r["data_as_of"], r["ledger_id"]), reverse=True))
    OUT.write_text(json.dumps(_clean(doc), separators=(",", ":"), allow_nan=False))
    return doc


def _clean(o):
    if isinstance(o, dict): return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)): return [_clean(v) for v in o]
    if isinstance(o, (np.floating, float)): return None if not math.isfinite(float(o)) else float(o)
    if isinstance(o, np.integer): return int(o)
    if isinstance(o, np.bool_): return bool(o)
    if isinstance(o, (pd.Timestamp, dt.date)): return str(o)
    return o
