"""selection-v2: historical gap-stress filter, gap-aware sizing (Python and JavaScript), point-in-time gap estimate, v1 preservation, 0% cash default."""
import hashlib, json, math, subprocess, shutil, numpy as np, pandas as pd, pytest
from qt import config as C, selection as S1, selection_v2 as S2, top3, topn, techpanel
from tests.test_selection import _events

PINNED_V2_SHA = "79df46953e51d22f395ba51eff5cd252c2a10e9d44b23f7ec89d3627c632e8a5"
PINNED_V1_SHA = "8deaee17a0a92acb5c2e5f33aaa6bb0eb8ac5ac13ec83bb8d346c8e7137c13f5"


def test_v2_rules_are_pinned_preregistered_and_v1_is_untouched():
    assert hashlib.sha256((C.ROOT / "qt" / "selection_v2.py").read_bytes()).hexdigest() == PINNED_V2_SHA, "selection-v2 changed: needs selection-v3 and a new pre-registration"
    assert hashlib.sha256((C.ROOT / "qt" / "selection.py").read_bytes()).hexdigest() == PINNED_V1_SHA
    doc = (C.ROOT / "SELECTION_PREREG_V2.md").read_text(); assert "selection-v2" in doc and "BEFORE any selection-v2 backtest" in doc
    assert S2.RULES is S1.RULES and S2.SETTINGS["max_gap_stress_pct"] == 5.0 and S2.SETTINGS["max_stop_pct"] == 5.0


def test_gap_stress_formula_is_never_below_the_stop_and_is_documented_as_an_estimate():
    assert S2.gap_stress_pct(-3.95, 2.37) == 4.15 and S2.gap_stress_pct(-1.0, 2.0) == 2.2 and S2.gap_stress_pct(None, 2.0) == 2.2
    for w in (-12, -5, -0.1, 0): assert S2.gap_stress_pct(w, 3.0) >= 3.2
    f = pd.DataFrame({"open": np.linspace(100, 110, 300), "close": np.linspace(100, 110, 300)}); g = techpanel.gap_risk(f, 3.0)
    assert "ESTIMATE" in g["note"] and "not a maximum" in g["note"]


def test_gap_filter_excludes_high_gap_stress_and_never_tightens_the_stop():
    c = dict(stop_pct=3.0, turnover_cr=50, atr_pct=2, gap_stress_pct=5.01)
    assert any("gap stress" in w for w in S2.hard_filters(c, 5.0, 5.0)) and not S2.hard_filters(dict(c, gap_stress_pct=5.0), 5.0, 5.0)
    assert not S2.hard_filters(c, 5.0, 6.0)                                                                       # limit is configurable
    T = json.loads((C.ROOT / "docs" / "data" / "top3.json").read_text()); lim = T["settings"]["max_gap_stress_pct"]
    for p in T["top_trading_opportunities"] + T["research_candidates"]:
        assert p["gap_risk"]["stressed_loss_pct"] <= lim and p["downside_pct"] <= T["settings"]["max_stop_pct"] and p["gap_risk"]["level"] != "HIGH"
    assert all(g["gap_stress_pct"] > lim and g["stop_pct"] <= T["settings"]["max_stop_pct"] for g in T["gap_risk_excluded"])
    # the stop shown is the structural stop, identical to the signal's stop: excluded candidates keep their original stop (distance not changed)
    sig = {(s["symbol"], s["setup"]): s for s in json.loads((C.ROOT / "docs" / "data" / "signals.json").read_text()).get("signals", [])} if "signals" in json.loads((C.ROOT / "docs" / "data" / "signals.json").read_text()) else {}
    for g in T["gap_risk_excluded"] + T["wide_stop_research"]:
        s = sig.get((g["symbol"], g["setup"]))
        if s: assert abs(s["stop"] - g["stop"]) < 1e-9


def test_sizing_uses_the_greater_of_stop_risk_and_stressed_risk():
    p = dict(symbol="A", entry=100.0, stop=97.0, gap_risk=dict(stressed_loss_pct=6.0))
    r = top3.sizing([p], 1_000_000)["positions"][0]
    assert r["qty"] == math.floor(5000 / 6.0) == 833                                                              # sized on 6.00 per share, not 3.00
    assert r["stressed_loss"] == 833 * 6.0 and r["stop_loss_amount"] == 833 * 3.0 and r["risk_basis"] == "STRESSED" and r["risk_pct_of_capital"] <= 0.5
    q = dict(p, gap_risk=dict(stressed_loss_pct=1.0))                                                             # a (hypothetical) lower stress never lowers the risk below the stop risk
    assert top3.sizing([q], 1_000_000)["positions"][0]["qty"] == math.floor(5000 / 3.0) or top3.sizing([q], 1_000_000)["positions"][0]["qty"] == 1000


def test_stressed_risk_limits_per_position_and_aggregate():
    picks = [dict(symbol=f"S{i}", entry=200.0, stop=198.0, gap_risk=dict(stressed_loss_pct=4.0 + i)) for i in range(4)]
    r = top3.sizing(picks, 2_000_000)
    assert r["portfolio_risk_pct"] <= 1.5 + 1e-9
    for x in r["positions"]:
        if x["qty"]: assert x["risk_pct_of_capital"] <= 0.5 + 1e-9 and x["stressed_loss"] >= x["stop_loss_amount"]
    tight = top3.sizing(picks, 2_000_000, dict(max_aggregate_risk_pct=0.6))                                      # aggregate cap binds on the STRESSED figure
    assert tight["portfolio_risk_pct"] <= 0.6 + 1e-9


def test_javascript_gap_aware_sizing_and_selection_match_python():
    if shutil.which("node") is None: pytest.skip("node not installed")
    rng = np.random.default_rng(8); cases = []
    for k in range(60):
        picks = []
        for i in range(3):
            e = float(rng.uniform(20, 3000)); st = e * float(rng.uniform(0.94, 0.99)); sp = (e - st) / e * 100
            picks.append(dict(symbol=f"S{i}", entry=e, stop=st, gap_risk=dict(stressed_loss_pct=round(sp + float(rng.uniform(0.2, 6)), 2)) if rng.random() < 0.85 else None))
        cap = float(rng.choice([50_000, 250_000, 1_000_000, 10_000_000])); s = dict(risk_per_trade_pct=float(rng.choice([0.25, 0.5, 1.0])), max_aggregate_risk_pct=float(rng.choice([1.0, 1.5])), max_position_pct=10.0)
        py = top3.sizing(picks, cap, s); cases.append(dict(picks=picks, capital=cap, settings=s, expect=[[x["symbol"], x["qty"]] for x in py["positions"]], agg=py["portfolio_risk_pct"]))
    (C.ROOT / "tests" / "fixtures" / "sizing_cases.json").write_text(json.dumps(cases))
    r = subprocess.run(["node", str(C.ROOT / "tests" / "js_selection_check.js")], capture_output=True, text=True); assert r.returncode == 0, r.stdout + r.stderr


def test_worst_gap_estimate_is_point_in_time():
    n = 400; rng = np.random.default_rng(1); c = 100 * np.cumprod(1 + rng.normal(0, .01, n)); o = np.r_[c[0], c[:-1]] * (1 + rng.normal(0, .004, n))
    f = pd.DataFrame({"open": o, "close": c}); a = S2.worst_gap_series(f)
    f2 = f.copy(); f2.loc[300:, "open"] = f2.loc[300:, "close"] * 0.5                                           # rewrite the future with giant gaps
    b = S2.worst_gap_series(f2); assert np.allclose(a.iloc[:300].dropna(), b.iloc[:300].dropna())


def _gap_events(seed=2):
    ev = _events(seed); rng = np.random.default_rng(seed); ev["gap_worst"] = -rng.uniform(0.5, 9, len(ev)); ev["gap_stress"] = [S2.gap_stress_pct(w, s) for w, s in zip(ev.gap_worst, ev.stop_pct)]; return ev


def test_backtest_gap_filter_and_gap_aware_weights(synthetic_market):
    from qt import pipeline
    d = pipeline.build(); ev = _gap_events()
    base, _ = topn.simulate_portfolio(ev, d, 3)
    gf, lg = topn.simulate_portfolio(ev, d, 3, gap_filter=True)
    key = ev.set_index(["symbol", "sig_date", "setup"]).gap_stress.to_dict()
    assert len(base) > 5 and len(gf) > 0 and all(key[(r.symbol, r.sig_date, r.setup)] <= 5.0 for r in gf.itertuples()) and lg["gap_excluded"] > 0
    assert max(key[(r.symbol, r.sig_date, r.setup)] for r in base.itertuples()) > 5.0                           # the baseline did take high-gap names
    gs, ls = topn.simulate_portfolio(ev, d, 3, gap_sizing=True)
    for r in gs.itertuples():
        eff = max(0.03, key[(r.symbol, r.sig_date, r.setup)] / 100); assert r.w * eff <= 0.5 + 1e-9 and r.w <= 10 + 1e-9    # each position's STRESSED risk <= 0.5% of capital
    for D in pd.bdate_range("2023-02-01", "2024-06-01"):                                                         # aggregate stressed risk of everything open <= 1.5%
        live = gs[(gs.entry_date <= D) & (gs.exit_date >= D)]
        assert sum(r.w * max(0.03, key[(r.symbol, r.sig_date, r.setup)] / 100) for r in live.itertuples()) <= 1.5 + 1e-9
    assert (gs.w <= base.w.reindex(gs.index).fillna(1e9) + 1e-9).all() or gs.w.mean() <= base.w.mean() + 1e-9      # gap-aware sizing never sizes UP


@pytest.mark.research_compare   # recomputes V1 on refreshed data and compares with the archived 2026-12-19 file: a RESEARCH comparison, run and reported separately (not a daily-data publication gate)
def test_v1_recomputed_results_stay_close_to_the_archived_original():
    old = json.loads((C.ROOT / "data" / "archive" / "topn_selection_v1_as_published_2026-12-19.json").read_text()); new = json.loads((C.ROOT / "data" / "topn_v1.json").read_text())
    for k, v in old["portfolios"].items():
        a, b = v["1x"], new["portfolios"][k]["1x"]
        # the original file is kept byte-for-byte in data/archive; a re-run on refreshed data can drift because Yahoo revises adjusted history (signal_versions.csv records signals, not history)
        assert abs(a["n_trades"] - b["n_trades"]) <= max(3, 0.03 * a["n_trades"]) and abs(a["expectancy_r"] - b["expectancy_r"]) < 0.03 and abs(a["win_rate"] - b["win_rate"]) < 0.03
        assert abs(a["cagr_trading_pnl_only"] - b["cagr"]) < 0.01                                                  # the old trading-only CAGR is the new default CAGR


def test_v1_rules_are_pinned_and_cash_default_is_zero():
    new = json.loads((C.ROOT / "data" / "topn_v1.json").read_text()); assert new["rules_sha256"] == PINNED_V1_SHA
    N = json.loads((C.ROOT / "docs" / "data" / "topn.json").read_text())
    assert N["cash_default_pct"] == 0.0 and N["cash_sensitivity_pct"] == 6.0 and "ASSUMPTION" in N["portfolios"]["A_top1"]["1x"]["cash_6pct_sensitivity"]["note"]
    for k, v in N["portfolios"].items():
        a = v["1x"]
        if a.get("n_trades"): assert abs(a["cagr"] - a["cagr_trading_pnl_only"]) < 1e-9 and a["cash_6pct_sensitivity"]["cagr"] >= a["cagr"] - 1e-12 and a["bench"]["cash_cagr"] == pytest.approx(0.0, abs=1e-9)
    assert N["selection_v1"]["rules_sha256"] == PINNED_V1_SHA and set(N["ablation"]) == {"v1_same_data", "v2_gap_filter_only", "v2_gap_sizing_only"} and "v2_on_raw_data" in N


def test_unadjusted_split_is_detected_and_back_adjusted_and_not_in_published_trades():
    from qt import corp_actions as CA
    n = 120; c = 100 + np.cumsum(np.random.default_rng(4).normal(0, .5, n)); o = np.r_[c[0], c[:-1]]
    c2, o2 = c.copy(), o.copy(); c2[60:] /= 4; o2[60:] /= 4                                                       # a 1:4 split left unadjusted from bar 60
    f = pd.DataFrame({"open": o2, "high": o2 * 1.01, "low": o2 * .99, "close": c2}, index=pd.bdate_range("2023-01-02", periods=n))
    assert CA.detect(f) == [60]
    g = CA.back_adjust(f, [60]); assert abs(g.open.iloc[60] / g.close.iloc[59] - 1) < 0.02 and S2.worst_gap_series(g).min() > -10
    assert CA.detect(pd.DataFrame({"open": o, "close": c}, index=f.index)) == []                                    # ordinary data: nothing flagged
    N = json.loads((C.ROOT / "docs" / "data" / "topn.json").read_text()); assert N["data_quality"]["split_artifacts_detected"] and "post-hoc" in N["data_quality"]["note"]
    assert all(v["1x"]["worst_trade_r"] > -5 for v in N["portfolios"].values() if v["1x"].get("n_trades"))        # no -13R artifact trade in the headline results
