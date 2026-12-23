"""Live TOP-3 selection (rules: qt/selection.py, SELECTION_PREREG.md). Never forces three names; NO VALIDATED TRADES / NO TRADE are first-class outputs."""
import math, numpy as np, pandas as pd
from . import selection_v2 as S, selection_v2 as S2, techpanel as T, candidates as K
from .scan import TEST_LABELS


def sizing(picks, capital, s=None):
    """Gap-aware sizing (selection-v2). per-share risk = max(entry - stop, entry x gap_stress% / 100); quantity = floor(permitted risk / per-share risk), position <= max_position_pct,
    and the aggregate STRESSED risk <= max_aggregate_risk_pct. A pick without a gap estimate falls back to the structural stop risk. Mirrors web/portfolio.js sizeTop()."""
    s = {**S2.SETTINGS, **(s or {})}; out = []; agg = 0.0; agg_stop = 0.0; used = 0.0
    for p in picks:
        risk_amt = capital * s["risk_per_trade_pct"] / 100; normal = p["entry"] - p["stop"]
        if normal <= 0: continue
        stress = p["gap_risk"]["stressed_loss_pct"] if p.get("gap_risk") else None; per = S2.risk_per_share(p["entry"], p["stop"], stress)
        q = math.floor(risk_amt / per); q = min(q, math.floor(capital * s["max_position_pct"] / 100 / p["entry"]))
        room = capital * s["max_aggregate_risk_pct"] / 100 - agg
        if q * per > room: q = math.floor(max(room, 0) / per)
        if q < 1: out.append(dict(symbol=p["symbol"], qty=0, note="size below one share or risk budget exhausted")); continue
        val = q * p["entry"]; loss = q * per; stop_loss = q * normal; agg += loss; agg_stop += stop_loss; used += val
        out.append(dict(symbol=p["symbol"], qty=q, entry_value=round(val, 2), stop_loss_amount=round(stop_loss, 2), stressed_loss=round(loss, 2), max_planned_loss=round(loss, 2),
                        risk_basis="STRESSED" if per > normal else "STOP", risk_pct_of_capital=round(loss / capital * 100, 3), stop_risk_pct_of_capital=round(stop_loss / capital * 100, 3)))
    return dict(positions=out, portfolio_risk_pct=round(agg / capital * 100, 3), portfolio_stop_risk_pct=round(agg_stop / capital * 100, 3), capital_allocated=round(used, 2), remaining_capital=round(capital - used, 2),
                settings={k: s[k] for k in ("risk_per_trade_pct", "max_aggregate_risk_pct", "max_position_pct", "max_selected")})


def evidence_class(status, tests_passed, st):
    if status == "VALIDATED": return "A", "all six pre-registered tests passed"
    if status == "RESEARCH" and tests_passed >= 3 and (st.get("mean_r_lb10") or -1) > 0: return "B", f"{tests_passed}/6 tests passed and the 10th-percentile net expectancy is positive"
    return "C", f"{tests_passed}/6 tests passed; evidence is incomplete or the lower bound is not positive"


def build(d, cands, R, verdict_reasons, settings=None):
    s = {**S.SETTINGS, **(settings or {})}; ms = s["max_stop_pct"]; mg = s["max_gap_stress_pct"]
    closes = pd.DataFrame({k: f.close for k, f in d["sig"].items()}); ret = closes.pct_change().iloc[-S.RULES["corr_window"]:]
    corr_fn = lambda a, b: (float(ret[[a, b]].dropna().corr().iloc[0, 1]) if len(ret[[a, b]].dropna()) >= 30 else None)
    sr = K.sector_rank_panel(d["sig"], d["uni"]); nsec = max(int(sr.iloc[-1].max()), 2); srl = sr.iloc[-1]
    sec_ret = {sec: np.nanmedian([d["sig"][m].ret63.iloc[-1] for m in grp if m in d["sig"]]) for sec, grp in d["uni"].groupby("sector").groups.items()}
    reg_on = bool(d["regime"].regime_on.dropna().iloc[-1]); rows = []
    for c in cands:
        if c["status"] == "MONITOR": continue
        f = d["sig"][c["symbol"]]; x = f.iloc[-1]; st = R["setups"][c["setup"]]
        ctx = dict(stop_pct=c["stop_pct"], turnover_cr=c["turnover_cr"], atr_pct=float(x.atr_pct), rs=float(x.rs_rank), tech=c["score"],
                   sector_strength=(1 - (srl.get(c["sector"], nsec) - 1) / (nsec - 1)) if c["sector"] in srl.index and np.isfinite(srl.get(c["sector"], np.nan)) else 0.5)
        stats = dict(cons=st["mean_r_lb10"] if st["mean_r_lb10"] is not None and np.isfinite(st["mean_r_lb10"]) else (st["mean_r"] - 0.2), pf=st["pf"], win=st["win"])
        gp = T.gap_risk(f, c["stop_pct"], mg); ctx["gap_stress_pct"] = gp["stressed_loss_pct"]
        sc, comp = S.score(stats, ctx, ms); fails = S.hard_filters(ctx, ms, mg)
        is_rl = lambda w: w.startswith("stop distance") or w.startswith("gap stress")
        rows.append(dict(c=c, ctx=ctx, score=sc, comp=comp, fails=fails, gp=gp, only_risk=bool(fails) and all(is_rl(w) for w in fails),
                         stop_fail=any(w.startswith("stop distance") for w in fails), gap_fail=any(w.startswith("gap stress") for w in fails)))
    def finish(r, rank):
        c = r["c"]; f = d["sig"][c["symbol"]]; tp = T.panel(f, d["nifty50"], sec_ret.get(c["sector"])); gp = r["gp"]; ec, why = evidence_class(c["status"], c["tests_passed"], R["setups"][c["setup"]])
        st = R["setups"][c["setup"]]; pr = c["prob"]
        return dict(rank=rank, symbol=c["symbol"], name=c["name"], sector=c["sector"], setup=c["setup"], segment="CASH_EQUITY_SWING", side=c["side"], asof_date=c["asof_date"], data_timestamp=c["data_quality"],
                    latest_close=c["entry"], signal_validity="Order for the NEXT session's open only; void if the open is above the entry-range high or at/below the stop",
                    status=c["status"], actionable=c["actionable"], selection_score=round(r["score"], 1), score_components={k: round(v * S.RULES["weights"][k], 1) for k, v in r["comp"].items()},
                    technical_rating=c["score"], technical_rating_note="0-100 measure of chart structure and signal quality. It is NOT a probability.",
                    entry=c["entry"], entry_lo=c["entry_lo"], entry_hi=c["entry_hi"], entry_trigger=f"Buy at the next open if it is between {c['stop']:.2f} (exclusive) and {c['entry_hi']:.2f}; do not chase above the range",
                    stop=c["stop"], downside_pct=c["stop_pct"], stop_basis="structural: lowest low of the last 10 sessions minus 0.1 ATR, bounded to 1-3 ATR below the entry; not tightened to fit the limit",
                    t1=c["t1"], t2=c["t2"], t3=c["t3"], rr_targets=c["rr_targets"], hold_days=c["hold_days"], gap_risk=gp,
                    probability=dict(t1=pr["t1"], t2=pr["t2"], t3=pr["t3"], profit=pr["profit"],
                                     stop_first=dict(value=None, kind="POOLED_ONLY", pooled_setup_rate=st["p_stop"], note="share of historical trades of this setup that ended at the original stop; not stock-specific"),
                                     sample_size=st["n"], period=f"2018-01 to {R['asof']} (regime-on trades, all 500 stocks pooled)", calibration="T1 and profit: FAILED out-of-sample -> UNCALIBRATED; T2/T3: conditional model valid only if its OOS test passes in this refresh",
                                     uncertainty_interval=dict(net_r_ci90=[st["ci_lo"], st["ci_hi"]], note="interval is for the setup's mean net R per trade")),
                    statistical_confidence=("A calibrated conditional probability exists only for T2/T3 when marked CONDITIONAL_MODEL_VALIDATED_OOS; otherwise none. A pooled historical frequency is NOT stock-specific confidence."),
                    evidence_class=ec, evidence_class_reason=why, expectancy=c["expectancy"], tests_passed=c["tests_passed"], failed_validation=c["tests_failed"],
                    why_selected=c["reasons"], technical_detail=tp, pos_pct=c["pos_pct"], capital_allocation="NONE - not validated (paper only)" if not c["actionable"] else "per sizing calculator")
    def pick_list(pool):
        pool = sorted(pool, key=lambda r: -r["score"]); ch, rej = S.pick([dict(symbol=r["c"]["symbol"], sector=r["c"]["sector"], score=r["score"], r=r) for r in pool], s["max_selected"], set(), [], corr_fn)
        return [finish(x["r"], i + 1) for i, x in enumerate(ch)], rej
    elig = lambda r, st: r["c"]["status"] == st and not r["fails"]
    A, rejA = pick_list([r for r in rows if elig(r, "VALIDATED") and reg_on])
    B, rejB = pick_list([r for r in rows if elig(r, "RESEARCH")])
    risk_rows = [r for r in rows if r["only_risk"] and r["c"]["status"] in ("VALIDATED", "RESEARCH")]
    mk = lambda r, note: dict(symbol=r["c"]["symbol"], name=r["c"]["name"], sector=r["c"]["sector"], setup=r["c"]["setup"], status=r["c"]["status"], stop_pct=r["c"]["stop_pct"], entry=r["c"]["entry"], stop=r["c"]["stop"],
                              gap_stress_pct=r["gp"]["stressed_loss_pct"], worst_gap_pct_250d=r["gp"]["worst_gap_pct_250d"], gap_level=r["gp"]["level"], selection_score=round(r["score"], 1), note=note)
    W = sorted([r for r in risk_rows if r["stop_fail"]], key=lambda r: -r["score"])[:10]
    wide = [mk(r, f"structural stop is {r['c']['stop_pct']:.1f}% away (limit {ms:g}%). Excluded from the preferred shortlist; the stop is not tightened.") for r in W]
    G = sorted([r for r in risk_rows if r["gap_fail"] and not r["stop_fail"]], key=lambda r: -r["score"])[:10]
    gapx = [mk(r, f"estimated gap stress {r['gp']['stressed_loss_pct']:.1f}% of entry exceeds the {mg:g}% limit (worst overnight gap of the last 250 sessions {r['gp']['worst_gap_pct_250d']:.1f}%). Excluded from the preferred shortlist; the stop is not tightened. An estimate, not a maximum possible loss.") for r in G]
    cnt = dict(signals_today=len(cands), non_monitor=len(rows), failed_stop_limit=sum(1 for r in rows if r["stop_fail"]), failed_gap_stress_limit=sum(1 for r in rows if r["gap_fail"]), failed_both=sum(1 for r in rows if r["gap_fail"] and r["stop_fail"]),
               failed_liquidity=sum(1 for r in rows if any(f.startswith("liquidity") for f in r["fails"])), failed_atr=sum(1 for r in rows if any(f.startswith("ATR") for f in r["fails"])))
    pool = []
    for r in rows:
        if r["c"]["status"] not in ("VALIDATED", "RESEARCH"): continue
        x = finish(r, None); other = [f for f in r["fails"] if not (f.startswith("stop distance") or f.startswith("gap stress"))]
        sq = S.RULES["weights"]["stop_quality"] * r["comp"]["stop_quality"]
        x.update(other_fails=other, score_wo_stop=round(r["score"] - sq, 3), corr={q["c"]["symbol"]: (round(corr_fn(r["c"]["symbol"], q["c"]["symbol"]), 2) if corr_fn(r["c"]["symbol"], q["c"]["symbol"]) is not None else None)
                                                                             for q in rows if q["c"]["status"] in ("VALIDATED", "RESEARCH") and q["c"]["symbol"] != r["c"]["symbol"]})
        pool.append(x)
    top_state = "NO VALIDATED TRADES" if not A else f"{len(A)} VALIDATED TRADE{'S' if len(A) > 1 else ''}"
    return dict(version=S.VERSION, settings=s, asof=d["asof"], regime_on=reg_on, top_trading_opportunities=A, top_state=top_state,
                top_state_reasons=([] if A else (verdict_reasons or ["no eligible validated candidate passed every filter today"])), research_candidates=B,
                research_state=("NO RESEARCH CANDIDATES PASS THE FILTERS" if not B else "PAPER ONLY - zero allocation, not validated recommendations"), wide_stop_research=wide, gap_risk_excluded=gapx, funnel=cnt,
                pool=pool, rules=dict(min_score=S.RULES["min_score"], max_pair_corr=S.RULES["max_pair_corr"], max_per_sector=S.RULES["max_per_sector"], weights=S.RULES["weights"]), rejected_research=[dict(symbol=a, reason=b) for a, b in rejB][:15], avoid_weak=[dict(symbol=c["symbol"], name=c["name"], sector=c["sector"], setup=c["setup"], entry=c["entry"], stop_pct=c["stop_pct"], tests_passed=c["tests_passed"], reason="strategy has non-positive net expectancy or passed no validation test; shown for transparency, not a candidate") for c in cands if c["status"] == "MONITOR"], methodology_ref="SELECTION_PREREG.md")
