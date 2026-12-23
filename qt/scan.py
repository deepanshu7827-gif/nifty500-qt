"""Current-day scan over ALL nine setups. NO TRADE is a first-class output.

Status of a setup (decided ONLY by data/research2.json, produced by the pre-registered protocol in PREREGISTRATION.md):
  VALIDATED  passed ALL six pre-registered tests. Only these can be actionable (position size > 0).
  RESEARCH   positive full-sample net expectancy and >=1 passed test, but failed >=1 test. Shown as unvalidated research/paper candidates, 0% allocation.
  MONITOR    non-positive net expectancy, or no test passed. Shown only in the Screener / Stock page, never on the Opportunities lists, never logged.
Probabilities: "reaches target" and "trade is profitable" are different events and are reported separately.
  T1: ALWAYS uncalibrated (its conditional model failed the out-of-sample test) -> only the pooled setup frequency is shown, labelled as such.
  T2/T3: a stock-level conditional probability is shown only if that model's walk-forward test passed in the CURRENT refresh.
  Profitable-trade probability: same rule (currently fails -> pooled setup win rate only)."""
import json, numpy as np, pandas as pd
from . import config as C, plan as P, ledger, store, pipeline, probmodel as PM
from .errors import NoDataError
from .candidates import ALL

TEST_LABELS = {"P1_tier_validated": "evidence tier VALIDATED", "P2_disc_hold_positive": "discovery and holdout both positive (holdout lower bound > 0)",
               "P3_family_p_lt_05": "family-wise p < 0.05 across all 9 trials", "P4_beats_placebo": "beats random entries (95% interval excludes 0)",
               "P5_consistent": "consistent across calendar years", "P6_positive_at_2x": "still positive at 2x costs"}


def _load(name):
    p = C.ROOT / "data" / name
    if not p.exists(): raise FileNotFoundError(f"{p} missing - run `python -W ignore -m qt.research2 all` (the daily refresh does this)")
    return json.loads(p.read_text())


def research_bundle():
    return dict(research=_load("research2.json"), portfolio=_load("research2_portfolio.json"), prob=_load("research2_prob.json"))


def classify(st):
    """VALIDATED only if all six pre-registered tests passed. Never relaxed here."""
    if st.get("promotion") and len(st["promotion"]) == 6 and all(st["promotion"].values()) and st.get("promoted"): return "VALIDATED"
    # Display category only (never a validation threshold): a research candidate needs positive net expectancy AND at least one passed test.
    return "RESEARCH" if (st.get("mean_r") or 0) > 0 and sum((st.get("promotion") or {}).values()) >= 1 else "MONITOR"


def setup_status(R):
    return {s: classify(R["setups"][s]) for s in ALL}


def verdict(d, bt=None):
    R = _load("research2.json"); status = setup_status(R); r = d["regime"].dropna().iloc[-1]; reasons = []
    if not r.regime_on: reasons.append("Market regime OFF (Nifty 500 below its 50/200-day average or breadth <40%)")
    if not any(v == "VALIDATED" for v in status.values()):
        reasons.append("No strategy has passed all six pre-registered validation tests: " + ", ".join(f"{s} {sum(R['setups'][s]['promotion'].values())}/6" for s in ALL))
    return ("NO TRADE" if reasons else "TRADE ALLOWED"), reasons, status


def _prob_block(R, PR, models, s, row, plan, b50, regime_on):
    st = R["setups"][s]; pooled = dict(t1=st["p_t1"], t2=st["p_t2"], t3=st["p_t3"], profit=st["win"])
    feats = PM.current_row(row, plan["stop_pct"], b50, s, ALL)
    out = {}
    for key, name in (("t1", "T1"), ("t2", "T2"), ("t3", "T3"), ("profit", "PROFIT")):
        m = models.get(name, {}); ok = bool(m.get("valid")) and name != "T1"          # T1 is never allowed, by rule, even if a later refresh happened to pass
        cond = PM.predict(m, feats) if ok else None
        if name == "T1": out[key] = dict(value=None, kind="UNCALIBRATED", pooled_setup_rate=pooled[key], note="conditional model failed the out-of-sample test; pooled setup frequency only")
        elif cond is not None: out[key] = dict(value=cond, kind="CONDITIONAL_MODEL_VALIDATED_OOS", pooled_setup_rate=pooled[key], oos_skill=m.get("oos_skill"), oos_slope=m.get("oos_slope"))
        else: out[key] = dict(value=None, kind="POOLED_ONLY", pooled_setup_rate=pooled[key], note="conditional model did not pass the out-of-sample test" if name != "T1" else None)
    return out


def candidates(d, bt=None):
    R = _load("research2.json"); PR = _load("research2_prob.json"); models = _load("prob_model.json")["models"]
    status = setup_status(R); reg_on = bool(d["regime"].regime_on.dropna().iloc[-1]); asof = d["asof"]; b50 = float(d["regime"].b50.dropna().iloc[-1]); out = []
    for sym, f in d["sig"].items():
        if d["coverage"][sym]["status"] != "OK": continue
        row = f.iloc[-1]
        if str(f.index[-1].date()) != asof: continue
        for s in ALL:
            if not bool(row[s]) or not np.isfinite(row.atr14) or not np.isfinite(row.ll10): continue
            pl = P.make_plan(row); st = R["setups"][s]; stat = status[s]; act = stat == "VALIDATED" and reg_on
            passed = [k for k, v in st["promotion"].items() if v]; failed = [TEST_LABELS[k] for k, v in st["promotion"].items() if not v]
            prob = _prob_block(R, PR, models, s, row, pl, b50, reg_on)
            exp_r = st["mean_r"]
            reasons = [f"{s} rule met", f"RS rank {row.rs_rank:.2f} vs Nifty 500", f"Vol {row.vol_ratio:.1f}x 20d avg", f"RSI {row.rsi14:.0f}, ADX {row.adx14:.0f}", "Weekly trend up" if row.w_up else "Weekly trend not up", f"ATR {row.atr_pct:.1f}% of price"]
            out.append(dict(
                symbol=sym, name=d["uni"].name.get(sym, ""), sector=d["uni"].sector.get(sym, ""), setup=s, side="BUY", asof_date=asof, status=stat, tier=stat,
                actionable=int(act), tests_passed=len(passed), tests_failed=failed,
                entry=round(pl["ref"], 2), entry_lo=round(pl["lo"], 2), entry_hi=round(pl["hi"], 2), stop=round(pl["stop"], 2), t1=round(pl["t1"], 2), t2=round(pl["t2"], 2), t3=round(pl["t3"], 2),
                t_at_hi=[round(x, 2) for x in pl["t_at_hi"]], rr=P.TARGET_R[1], rr_targets=list(P.TARGET_R), stop_pct=round(pl["stop_pct"], 2),
                target_rule="Orders are placed at next open. Targets are fill + k x (fill - stop) for k = 1.5, 2.5, 4.0 (re-anchored on the actual fill); stop is the fixed price shown. Targets are sold in thirds; stop moves to breakeven after T1.",
                hold_days=f"~{st['avg_bars']:.0f} sessions (max 20)", pos_pct=pl["pos_pct"] if act else 0.0, pos_pct_if_validated=pl["pos_pct"],
                prob=prob, expectancy=dict(kind="SETUP_LEVEL_HISTORICAL", net_r=exp_r, net_r_lb10=st["mean_r_lb10"], net_pct_of_entry=exp_r * pl["stop_pct"], n=st["n"], pf=st["pf"], win_rate=st["win"],
                                            note="average over all historical trades of this setup (all stocks pooled), after costs; it is NOT an estimate for this stock"),
                stock_specific_expectancy=None, turnover_cr=float(row.turnover_cr), score=float(row.score), reasons=" | ".join(reasons),
                # legacy ledger fields: pooled T1 frequency, explicitly uncalibrated
                prob_legacy=st["p_t1"], prob_kind="pooled_setup_hit_rate_T1_UNCALIBRATED", prob_lb=None, prob_n=st["n"],
                data_quality="HISTORICAL_EOD, unofficial Yahoo feed, as of close " + asof))
    order = {"VALIDATED": 0, "RESEARCH": 1, "MONITOR": 2}
    return sorted(out, key=lambda x: (order[x["status"]], -(R["setups"][x["setup"]]["mean_r_lb10"] or -9), -x["score"]))


LEDGER_COLS = ["asof_date", "symbol", "setup", "side", "entry", "entry_lo", "entry_hi", "stop", "t1", "t2", "t3", "rr", "hold_days", "pos_pct", "tier", "actionable",
               "prob", "prob_kind", "prob_lb", "prob_n", "score", "reasons", "data_quality"]


def run():
    try: d = pipeline.build()
    except NoDataError as e: return "NO_DATA", [str(e)], [], 0                       # clear state, nothing logged, nothing invented
    v, reasons, tiers = verdict(d); cands = candidates(d)
    c = store.conn(); added = 0
    ledger.update_outcomes(c, d)
    for x in cands:
        if x["status"] == "MONITOR": continue                       # negative-expectancy setups are not logged as paper signals
        rec = {k: x[k] for k in LEDGER_COLS if k != "prob"}; rec["prob"] = x["prob_legacy"]
        if ledger.add(c, rec): added += 1
    c.commit()
    try:
        from . import top3, versions
        R = _load("research2.json"); T = top3.build(d, cands, R, reasons); (C.ROOT / "data" / "top3.json").write_text(json.dumps(T, default=float))
        versions.record(d, cands)
    except FileNotFoundError: pass
    return v, reasons, cands, added


if __name__ == "__main__":
    v, r, c, a = run(); print(v, r); print(len(c), "candidates;", a, "new ledger rows")
    if v == "NO_DATA": raise SystemExit(2)
    for x in c[:8]: print(x["symbol"], x["setup"], x["status"], x["entry"], x["stop"], x["t1"], x["tests_passed"], "/6", x["pos_pct"], {k: (round(p["value"], 3) if p["value"] is not None else p["kind"]) for k, p in x["prob"].items()})
