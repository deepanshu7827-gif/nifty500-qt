"""PRIVATE enrichment of the existing Top-3 picks. Entry, stop, targets, holding period, probability and RANK come unchanged from the engine's own file;
this layer only adds the research context next to them and flags conflicts. It cannot promote, demote or validate a stock."""
from . import scorecard, store
from .scorecard import _load
from .mapping import Mapper

def picks():
    top = _load("live_top3.json") or _load("top3.json") or {}
    val = top.get("top_trading_opportunities") or []; res = top.get("research_candidates") or []
    return (val if val else res)[:3], bool(val)

def _highlights(b, p):
    """Plain-language broker flags next to the engine's own levels. Informational only: never changes rank, entry, stop or targets."""
    h = []; st = b.get("stats") or {}; lab = b.get("label")
    if lab == "POSITIVE": h.append(dict(kind="POSITIVE_CONSENSUS", text=f"Current broker view is positive ({st.get('counts', {}).get('BUY', 0)} BUY, {st.get('counts', {}).get('HOLD', 0)} HOLD, {st.get('counts', {}).get('SELL', 0)} SELL across {st.get('n_groups', 0)} independent brokers)"))
    if lab == "NEGATIVE": h.append(dict(kind="NEGATIVE_CONSENSUS", text=f"Current broker view is negative ({st.get('counts', {}).get('BUY', 0)} BUY, {st.get('counts', {}).get('HOLD', 0)} HOLD, {st.get('counts', {}).get('SELL', 0)} SELL)"))
    for c in b.get("changes") or []:
        if c["age_days"] > 60: continue
        k = {"TARGET_UP": "RECENT_TARGET_UPGRADE", "UPGRADE": "RECENT_RATING_UPGRADE", "TARGET_DOWN": "RECENT_TARGET_CUT", "DOWNGRADE": "RECENT_DOWNGRADE"}[c["change"]]
        h.append(dict(kind=k, text=f"{c['broker']}: {c['from_rating']} {c['from_target'] or ''} to {c['to_rating']} {c['to_target'] or ''} on {c['date']}"))
    tm = st.get("target_weighted_mean"); eh = p.get("entry_hi"); t2 = p.get("t2")
    if tm and eh and eh > tm: h.append(dict(kind="DIFFERENCE_VS_MODEL", text=f"Our entry zone (up to {eh}) is above the broker weighted-average target ({tm}): little upside to broker targets"))
    if st.get("target_high") and t2 and t2 > st["target_high"]: h.append(dict(kind="DIFFERENCE_VS_MODEL", text=f"Our second target ({t2}) is above the highest current broker target ({st['target_high']})"))
    for d in b.get("disagreement") or []: h.append(dict(kind="BROKER_DISAGREEMENT", text=d))
    return h

def _vs_targets(b, p):
    """Plain numbers: broker weighted target against OUR entry and targets (informational; our levels are the engine's and never move)."""
    st = b.get("stats") or {}; tm = st.get("target_weighted_mean"); out = dict(broker_weighted_target=tm, broker_high=st.get("target_high"), broker_low=st.get("target_low"))
    for k in ("entry_hi", "t1", "t2", "t3"):
        v = p.get(k); out[k] = dict(ours=v, broker_target_vs_ours_pct=round((tm / v - 1) * 100, 1) if tm and v else None)
    return out

def _coverage(sym):
    """Honest coverage: how many Trendlyne reports are stored for this stock and how deeply they were read (nothing is implied for stocks with none)."""
    try:
        c = store.conn(); r = c.execute("SELECT COUNT(*) n, SUM(CASE WHEN e.read_level='FULL_TEXT' THEN 1 ELSE 0 END) f FROM broker_reports b LEFT JOIN tl_extract e ON e.report_id=b.report_id WHERE b.symbol=? AND b.permitted_use='PRIVATE_SUBSCRIBER_TRENDLYNE'", (sym,)).fetchone()
        return dict(reports_stored=r["n"], full_text=r["f"] or 0, status="COVERED" if r["n"] else "NOT YET RETRIEVED")
    except Exception: return dict(reports_stored=0, full_text=0, status="NOT YET RETRIEVED")

def enrich(card=None):
    card = card or scorecard.build(); by = {r["symbol"]: r for r in card["rows"]}; ps, validated = picks(); out = []
    for rank, p in enumerate(ps, 1):
        r = by.get(p["symbol"]); 
        if not r: continue
        b, f, o, n = r["C_broker_detail"], r["B_fundamental_detail"], r["D_ownership_detail"], r["E_news"]; m = store.latest_metrics(p["symbol"]).get(p["symbol"], {})
        cur = [c for c in b["calls"] if c["status"] in ("FRESH", "AGING")]; latest = b["calls"][0] if b["calls"] else None
        pos = [f"news: {i['category']} ({i['publisher']}, {i['published']})" for i in n["items"] if i["sentiment"] == "Positive"][:3] + [l.replace("_", " ").title() for l in f["labels"] if l in ("HIGH_GROWTH", "CONSISTENT_COMPOUNDER", "CASH_GENERATIVE", "STRONG_BALANCE_SHEET") or l.startswith("IMPROVING")]
        neg = [f"news: {i['category']} ({i['publisher']}, {i['published']})" for i in n["items"] if i["sentiment"] == "Negative"][:3] + [l.replace("_", " ").title() for l in f["labels"] if l in ("EXCESSIVELY_VALUED", "HIGH_PLEDGE") or l.startswith("DETERIORATING")]
        risks_txt = [dict(report=c["broker"], **x) for c in cur for x in []]
        out.append(dict(rank=rank, symbol=p["symbol"], name=p["name"], sector=p.get("sector"), engine_status="VALIDATED" if validated else "RESEARCH - UNVALIDATED", rank_source="engine, unchanged by research data",
            technical_rating=p.get("technical_rating"), statistical_confidence=p.get("statistical_confidence"), probability=p.get("probability"), evidence_class=p.get("evidence_class"),
            technical=dict(entry_lo=p.get("entry_lo"), entry_hi=p.get("entry_hi"), stop=p.get("stop"), t1=p.get("t1"), t2=p.get("t2"), t3=p.get("t3"), hold=p.get("hold_days"), rr=p.get("rr_targets")),
            fundamental=dict(score=f["score"], labels=f["labels"], period_status=f["period_status"], coverage_pct=f["coverage_pct"]),
            broker=dict(label=b["label"], n_current_calls=b["n_used"], median_upside_vs_live_pct=b.get("median_upside_pct"), latest=latest, consensus=b.get("consensus"), stats=b.get("stats"), changes=b.get("changes") or [], disagreement=b.get("disagreement") or [], current=[dict(broker=c["broker"], group=c["group"], rating=c["rating"], target=c["target"], date=c["report_date"], age_days=c["age_days"], read_level=c.get("read_level")) for c in (b.get("current") or [])],
                        highlights=_highlights(b, p), vs_our_targets=_vs_targets(b, p), coverage=_coverage(p["symbol"])),
            recent_earnings=dict(profit_growth_qtr_yoy=(m.get("profit_growth_qtr_yoy") or {}).get("value_num"), sales_growth_qtr_yoy=(m.get("sales_growth_qtr_yoy") or {}).get("value_num"), period=(m.get("profit_growth_qtr_yoy") or {}).get("period")),
            ownership=dict(label=o["label"], changes_pp=o["changes"]), news=dict(risk=n["label"], items=n["items"][:5], events=n["events"][:4]), positives=pos, negatives=neg, conflicts=r["conflicts"],
            reason=p.get("why_selected") or "ranked by the pre-registered selection score; research layers are context only"))
    return dict(picks=out, selection_note="Top-3 membership, order, entry, stop, targets and sizing are exactly as produced by the existing engine. Broker consensus cannot make a stock a validated BUY.", technical_source=card["technical_source"])
