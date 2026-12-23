"""Integrated research scorecard. SIX SEPARATE scores per stock (A technical, B fundamental quality, C broker/analyst sentiment, D ownership trend,
E news/event risk, F evidence quality). They are never silently added. A documented, UNVALIDATED weighted view is shown only so each factor's
contribution can be read; it does not feed the Top-3 selection, entry, stop, target or sizing (see METHODOLOGY_RESEARCH.md).
Thresholds are fixed constants below, chosen for readability, not fitted to returns."""
import json, datetime as dt, statistics
from . import store, staleness as S, news as N
from .mapping import Mapper
from .paths import public_data_dir
from .. import config as C

T = dict(sales_g=15, profit_g=15, eps_g=10, roe=15, roce=15, opm=15, de=0.5, icr=4, pledge_ok=5, pledge_bad=20, high_g=20, compounder_g=12, strong_de=0.3, strong_icr=6, pe_rich_x=1.5, pe_abs_rich=60, det_qtr=-10, det_drift=2.0)
WEIGHTS = dict(technical=0.35, fundamental=0.25, broker=0.10, ownership=0.10, news_safety=0.10, evidence=0.10)    # UNVALIDATED: informational only
FIN = {"Financial Services"}                       # D/E and interest coverage are not meaningful for lenders: skipped, not scored as zero

def _v(m, f): x = m.get(f); return None if not x else x["value_num"]
def _clip(x): return max(0.0, min(100.0, x))

def fundamental(sym, m, sector, today):
    pts = []; avail = 0; got = 0; flags = []; labels = []
    def chk(name, val, ok, w=1):
        nonlocal avail, got
        if val is None: return
        avail += w; got += w if ok else 0; pts.append(dict(test=name, value=val, passed=bool(ok), weight=w))
    chk(f"sales growth >= {T['sales_g']}%", _v(m, "sales_growth_3y"), (_v(m, "sales_growth_3y") or 0) >= T["sales_g"])
    pg = _v(m, "profit_growth_3y"); chk(f"profit growth >= {T['profit_g']}%", pg, (pg or 0) >= T["profit_g"])
    chk(f"EPS growth >= {T['eps_g']}%", _v(m, "eps_growth"), (_v(m, "eps_growth") or 0) >= T["eps_g"])
    chk(f"ROE >= {T['roe']}%", _v(m, "roe"), (_v(m, "roe") or 0) >= T["roe"]); chk(f"ROCE >= {T['roce']}%", _v(m, "roce"), (_v(m, "roce") or 0) >= T["roce"]); chk(f"operating margin >= {T['opm']}%", _v(m, "opm"), (_v(m, "opm") or 0) >= T["opm"])
    if sector not in FIN:
        chk(f"debt/equity <= {T['de']}", _v(m, "debt_to_equity"), (_v(m, "debt_to_equity") if _v(m, "debt_to_equity") is not None else 9) <= T["de"]); chk(f"interest cover >= {T['icr']}x", _v(m, "interest_coverage"), (_v(m, "interest_coverage") or 0) >= T["icr"])
    chk("operating cash flow > 0", _v(m, "cfo"), (_v(m, "cfo") or 0) > 0); chk("free cash flow > 0", _v(m, "fcf"), (_v(m, "fcf") or 0) > 0)
    pl = _v(m, "promoter_pledge"); chk(f"promoter pledge <= {T['pledge_ok']}%", pl, (pl if pl is not None else 0) <= T["pledge_ok"])
    score = round(100 * got / avail, 1) if avail >= 4 else None
    total = 13 if sector not in FIN else 11; coverage = round(100 * avail / total)
    # period freshness: the OLDEST period among the financial ratios used
    fin = [m[f] for f in S.ANNUAL_TYPE | S.QUARTER_TYPE if f in m]; sts = [S.metric_status(x["field"], x["data_date"], x["period"], today)[0] for x in fin]
    pstat = "NO_DATA" if not fin else "PERIOD_UNKNOWN" if "PERIOD_UNKNOWN" in sts else "STALE_PERIOD" if "STALE_PERIOD" in sts else "FRESH"
    if pstat in ("PERIOD_UNKNOWN", "STALE_PERIOD") and fin: flags.append(f"financial period {pstat.replace('_', ' ').lower()}: ratios are annual/quarterly data, not current market data")
    sg, p3, p5 = _v(m, "sales_growth_3y"), pg, _v(m, "profit_growth_5y")
    if sg is not None and pg is not None and sg >= T["high_g"] and pg >= T["high_g"]: labels.append("HIGH_GROWTH")
    if all(x is not None for x in (_v(m, "sales_growth_5y"), _v(m, "roe"), _v(m, "roce"), p5)) and _v(m, "sales_growth_5y") >= T["compounder_g"] and p5 >= T["compounder_g"] and _v(m, "roe") >= T["roe"] and _v(m, "roce") >= T["roce"]: labels.append("CONSISTENT_COMPOUNDER")
    for f in ("opm", "roce"):                       # improving / deteriorating = change versus the previous import with a different period
        h = [x for x in store.history(sym, f) if x["value_num"] is not None]
        if len(h) >= 2 and h[0]["period"] != h[1]["period"]:
            d = h[0]["value_num"] - h[1]["value_num"]
            if d >= 1: labels.append(f"IMPROVING_{f.upper()}")
            if d <= -T["det_drift"]: labels.append(f"DETERIORATING_{f.upper()}")
    if _v(m, "profit_growth_qtr_yoy") is not None and _v(m, "profit_growth_qtr_yoy") <= T["det_qtr"]: labels.append("DETERIORATING_EARNINGS")
    if (sector in FIN or ((_v(m, "debt_to_equity") is not None and _v(m, "debt_to_equity") <= T["strong_de"]) and (_v(m, "interest_coverage") or 0) >= T["strong_icr"])) and (pl or 0) <= 2 and (_v(m, "debt_to_equity") is not None or sector in FIN) and sector not in FIN: labels.append("STRONG_BALANCE_SHEET")
    if (_v(m, "cfo") or 0) > 0 and (_v(m, "fcf") or 0) > 0: labels.append("CASH_GENERATIVE")
    pe, ipe, ev = _v(m, "pe"), _v(m, "industry_pe"), _v(m, "ev_ebitda")
    if pe and ((ipe and pe > T["pe_rich_x"] * ipe) or pe > T["pe_abs_rich"]): labels.append("EXCESSIVELY_VALUED")
    if pl is not None and pl > T["pledge_bad"]: labels.append("HIGH_PLEDGE"); flags.append(f"promoter pledge {pl:.1f}%")
    return dict(score=score, coverage_pct=coverage, tests=pts, labels=sorted(set(labels)), period_status=pstat, flags=flags,
                formula=f"score = 100 x passed / available over the {len(pts)} tests shown (needs >= 4 tests); missing data is excluded, never counted as a pass or a fail")

def broker_view(sym, price, today, db):
    from . import trendlyne as TL
    rows = [dict(r) for r in db.execute("SELECT * FROM broker_reports WHERE symbol=? ORDER BY COALESCE(report_date,'') DESC", (sym,))]; calls = []
    ex = {}; meta = {}
    try: meta = {r["report_id"]: dict(r) for r in db.execute("SELECT report_id,pdf_url,post_url,tl_id,retrieved_at FROM tl_meta")}
    except Exception: pass
    try:
        for r in db.execute("SELECT report_id,read_level,pages,pages_read,rating,target,pub_date,price_ref,thesis,valuation,risks,drivers,catalysts,horizon,estimates,eps,note FROM tl_extract"):
            d = dict(r)
            for k in ("risks", "drivers", "catalysts", "estimates", "eps"):
                try: d[k] = json.loads(d[k]) if d[k] else None
                except Exception: pass
            ex[d["report_id"]] = d
    except Exception: pass
    for r in rows:
        st, age = S.broker_status(r["report_date"], today); e = ex.get(r["report_id"])
        calls.append(dict(broker=r["broker"], group=TL.broker_group(r["broker"]), rating=r["rating"], target=r["target"], report_date=r["report_date"], age_days=age, status=st, horizon_months=r["horizon_months"], source_file=r["source_file"], pages=r["pages"], report_id=r["report_id"],
                       upside_vs_live_pct=round((r["target"] / price - 1) * 100, 1) if r["target"] and price else None, summary=r["summary"], read_level=(e or {}).get("read_level") or "INDEX_ONLY", extract=e, pdf_url=(meta.get(r["report_id"]) or {}).get("pdf_url"), post_url=(meta.get(r["report_id"]) or {}).get("post_url"), retrieved_at=(meta.get(r["report_id"]) or {}).get("retrieved_at")))
    ratable = [c for c in calls if c["rating"] in TL.VALID]
    use = [c for c in TL.latest_per_group(ratable) if c["status"] in ("FRESH", "AGING")]          # ONE latest, current vote per broker group
    chg = TL.changes_by_group(rows, today if isinstance(today, dt.date) else None)
    tl = store.latest_metrics(sym).get(sym, {}); cons = tl.get("consensus_rating"); ctarget = _v(tl, "consensus_target"); cst = S.metric_status("consensus_rating", cons["data_date"], cons["period"], today)[0] if cons else None
    if not use and not (cons and cst == "CURRENT_SNAPSHOT"):
        return dict(score=None, calls=calls, n_used=0, label="NO CURRENT BROKER DATA" if not calls else "ONLY STALE BROKER CALLS", consensus=None, changes=chg, current=[], stats=None, disagreement=[], note="stale calls are listed but never scored or called current")
    pool = [(1.0 - c["age_days"] / (S.BROKER_AGING + 1), {"BUY": 1, "HOLD": 0, "SELL": -1}[c["rating"]]) for c in use if c["age_days"] is not None]
    if cons and cst == "CURRENT_SNAPSHOT": pool.append((1.0, {"buy": 1, "strong buy": 1, "hold": 0, "neutral": 0, "sell": -1, "strong sell": -1}.get((cons["value_text"] or "").lower(), 0)))
    w = sum(a for a, _ in pool) or 1; mean = sum(a * b for a, b in pool) / w; ups = [c["upside_vs_live_pct"] for c in use if c["upside_vs_live_pct"] is not None]
    if ctarget and price and cst == "CURRENT_SNAPSHOT": ups.append(round((ctarget / price - 1) * 100, 1))
    tg = [(TL.weight(c["age_days"]), c["target"]) for c in use if c["target"]]; wt = sum(x for x, _ in tg)
    stats = dict(n_groups=len(use), counts={k: sum(1 for c in use if c["rating"] == k) for k in TL.VALID}, target_weighted_mean=round(sum(x * t for x, t in tg) / wt, 1) if wt else None,
                 target_median=statistics.median([t for _, t in tg]) if tg else None, target_high=max((t for _, t in tg), default=None), target_low=min((t for _, t in tg), default=None), latest_report=rows[0]["report_date"] if rows else None)
    dis = []
    if stats["counts"]["BUY"] and stats["counts"]["SELL"]: dis.append(f"Current brokers disagree: {stats['counts']['BUY']} BUY vs {stats['counts']['SELL']} SELL")
    if stats["target_high"] and stats["target_low"] and stats["target_low"] > 0 and stats["target_high"] / stats["target_low"] - 1 > 0.25: dis.append(f"Wide target range: {stats['target_low']:.0f} to {stats['target_high']:.0f}")
    return dict(score=round(50 + 50 * mean, 1), calls=calls, current=use, stats=stats, changes=chg, disagreement=dis, n_used=len(pool), median_upside_pct=round(statistics.median(ups), 1) if ups else None, label="POSITIVE" if mean > 0.33 else "NEGATIVE" if mean < -0.33 else "MIXED", consensus=cons["value_text"] if cons else None,
                formula="score = 50 + 50 x age-weighted mean of BUY(+1) / HOLD(0) / SELL(-1); ONE vote per broker group (latest rated report; brokerages under one parent count once); weight = 1 - age/91 (reports over 90 days old are excluded and shown only as history); unrated notes never vote; upside is recomputed against the LIVE price, not the report's own reference price")

def ownership_view(sym, m, today):
    ch = {k: _v(m, k + "_change") for k in ("promoter", "fii", "dii")}
    for k in ("promoter", "fii", "dii"):                       # fall back to change between the last two snapshots
        if ch[k] is None:
            h = [x for x in store.history(sym, k + "_holding") if x["value_num"] is not None]
            if len(h) >= 2 and h[0]["data_date"] != h[1]["data_date"]: ch[k] = round(h[0]["value_num"] - h[1]["value_num"], 2)
    got = {k: v for k, v in ch.items() if v is not None}
    if not got: return dict(score=None, label="NO DATA", changes=ch, formula="needs a change column or two imports of the holding")
    net = sum(got.values()); pl = store.history(sym, "promoter_pledge"); pen = 10 if len(pl) >= 2 and (pl[0]["value_num"] or 0) > (pl[1]["value_num"] or 0) else 0
    sc = round(_clip(50 + 10 * net - pen), 1)
    return dict(score=sc, label="ACCUMULATING" if net > 0.3 else "DISTRIBUTING" if net < -0.3 else "STABLE", changes=ch, formula="score = 50 + 10 x (promoter + FII + DII change in percentage points), minus 10 if promoter pledging rose; clipped 0-100")

def news_view(sym, db_now=None):
    items = N.recent(14, sym); neg = [i for i in items if i["sentiment"] == "Negative"]; major = [i for i in neg if i["impact"].startswith("HIGH")]
    evs = [dict(r) for r in store.conn().execute("SELECT kind,event_date,detail FROM events WHERE symbol=? ORDER BY event_date DESC LIMIT 20", (sym,))]
    risk = 100 if len(major) >= 2 else 70 if major else 45 if len(neg) >= 2 else 20 if neg else 5 if items else None
    return dict(risk=risk, label="NO NEWS CHECKED" if risk is None else "HIGH" if risk >= 70 else "MEDIUM" if risk >= 40 else "LOW", n_items=len(items), n_negative=len(neg), items=items[:8], events=evs[:6],
                formula="risk 100 if >=2 major negatives (regulatory/litigation/negative results), 70 if one, 45 if >=2 other negatives, 20 if one, 5 if news exists but none negative; keyword labels are unverified")

def evidence(tech_ok, f, b, o, nw, today):
    parts = [("live technical data", 25 if tech_ok else 0), ("fundamental coverage", round(0.25 * f["coverage_pct"])), ("fundamental period fresh", 15 if f["period_status"] == "FRESH" else 0),
             ("current broker data", 15 if b["score"] is not None else 0), ("ownership data", 10 if o["score"] is not None else 0), ("news checked", 10 if nw["risk"] is not None else 0)]
    return dict(score=sum(p for _, p in parts), parts=parts, formula="sum of the six parts shown (max 100): data present AND current. It measures how much supporting evidence exists, not whether the stock is good")

def conflicts(row):
    out = []; a, f, b, o, n = row["A_technical"], row["B_fundamental"], row["C_broker"], row["D_ownership"], row["E_news"]
    if a is not None and a >= 65 and "DETERIORATING_EARNINGS" in f["labels"]: out.append("WARNING: technically strong but latest quarterly profit growth is sharply negative")
    if a is not None and a >= 65 and any(l.startswith("DETERIORATING_") and l != "DETERIORATING_EARNINGS" for l in f["labels"]): out.append("WARNING: technically strong but profitability is deteriorating versus the previous import")
    if n["label"] == "HIGH": out.append("WARNING: major negative company/regulatory news in the last 14 days")
    if b.get("label") == "POSITIVE" and row["status"] != "VALIDATED": out.append("NOTE: positive broker consensus does not validate this setup; it stays RESEARCH (unvalidated) unless the pre-registered tests pass")
    if b.get("median_upside_pct") is not None and b["median_upside_pct"] < 0: out.append("WARNING: broker targets are below the live price")
    if a is not None and a >= 65 and b.get("label") == "NEGATIVE": out.append("DIFFERENCE: our technical model is positive but the current broker view is NEGATIVE")
    if a is not None and a < 45 and b.get("label") == "POSITIVE": out.append("DIFFERENCE: brokers are positive but our technical model is not (a broker BUY does not override the model)")
    for c in (b.get("changes") or []):
        if c["change"] == "DOWNGRADE" and c["age_days"] <= 30: out.append(f"WARNING: recent broker downgrade: {c['broker']} {c['from_rating']} to {c['to_rating']} on {c['date']}")
    for d in (b.get("disagreement") or []): out.append("NOTE: " + d)
    if "EXCESSIVELY_VALUED" in f["labels"]: out.append("WARNING: valuation is high versus its industry / absolute threshold")
    if "HIGH_PLEDGE" in f["labels"]: out.append("WARNING: high promoter pledging")
    if o["label"] == "DISTRIBUTING": out.append("WARNING: institutional/promoter ownership is falling")
    if f["period_status"] in ("PERIOD_UNKNOWN", "STALE_PERIOD"): out.append(f"DATA: financial period is {f['period_status'].replace('_', ' ').lower()}")
    if b["calls"] and not b["n_used"]: out.append("DATA: only stale broker calls exist; they are not current recommendations")
    return out

def _load(name):
    p = public_data_dir() / name
    return json.loads(p.read_text()) if p.exists() else None

def build(today=None, mapper=None):
    today = today or dt.date.today(); mp = mapper or Mapper(); live = _load("live.json"); scr = _load("screener.json"); top = (_load("live_top3.json") or _load("top3.json") or {})
    tech, price, src = {}, {}, "none"
    if live and live.get("ranking"):
        for r in live["ranking"]: tech[r["symbol"]] = r["score"]; price[r["symbol"]] = r["live"]
        src = f"live scan {live.get('refreshed_at_ist')}"
    elif scr:
        for r in scr["rows"]:
            if r.get("status") == "OK": tech[r["symbol"]] = r["score"]; price[r["symbol"]] = r["close"]
        src = f"end-of-day {scr.get('asof')}"
    pool = {p["symbol"]: p for p in top.get("pool", [])}; M = store.latest_metrics(); db = store.conn(); rows = []
    for sym in mp.sym.values():
        m = M.get(sym, {}); sector = mp.sector.get(sym); a = tech.get(sym); p = pool.get(sym, {}); f = fundamental(sym, m, sector, today); b = broker_view(sym, price.get(sym), today, db); o = ownership_view(sym, m, today); nw = news_view(sym); e = evidence(a is not None, f, b, o, nw, today)
        row = dict(symbol=sym, name=mp.names[sym], sector=sector, price=price.get(sym), status=p.get("status", "NOT_IN_POOL"), A_technical=a, A_note="existing engine score, unchanged", statistical_confidence=p.get("statistical_confidence"), probability=p.get("probability"),
                   B_fundamental=f["score"], C_broker=b["score"], D_ownership=o["score"], E_news_risk=nw["risk"], F_evidence=e["score"], B_fundamental_detail=f, C_broker_detail=b, D_ownership_detail=o, E_news=nw, F_evidence_detail=e)
        row["B_fundamental"] = f["score"]; row["E_news"] = nw; row["conflicts"] = None; rows.append(row)
    for r in rows:
        r["A_technical"] = r["A_technical"]; fake = dict(r, B_fundamental=r["B_fundamental_detail"], C_broker=r["C_broker_detail"], D_ownership=r["D_ownership_detail"], E_news=r["E_news"])
        r["conflicts"] = conflicts(dict(A_technical=r["A_technical"], status=r["status"], B_fundamental=r["B_fundamental_detail"], C_broker=r["C_broker_detail"], D_ownership=r["D_ownership_detail"], E_news=r["E_news"]))
        comp = {}; wsum = 0; vals = dict(technical=r["A_technical"], fundamental=r["B_fundamental"], broker=r["C_broker"], ownership=r["D_ownership"], news_safety=None if r["E_news_risk"] is None else 100 - r["E_news_risk"], evidence=r["F_evidence"])
        for k, v in vals.items():
            if v is not None: wsum += WEIGHTS[k]
        for k, v in vals.items():
            comp[k] = None if v is None else dict(score=v, weight_used=round(WEIGHTS[k] / wsum, 3), contribution=round(v * WEIGHTS[k] / wsum, 1))
        r["informational_view"] = dict(value=round(sum(c["contribution"] for c in comp.values() if c), 1) if comp and wsum else None, contributions=comp, status="UNVALIDATED weights; informational only; does not change selection, entry, stop, targets or sizing")
    return dict(generated_at=store.now_ts(), technical_source=src, thresholds=T, weights=WEIGHTS, rows=rows)
