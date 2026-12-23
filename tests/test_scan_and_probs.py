import json, math, numpy as np, pytest
from qt import scan, probmodel as PM, candidates as K, config as C

ALLP = dict(P1_tier_validated=True, P2_disc_hold_positive=True, P3_family_p_lt_05=True, P4_beats_placebo=True, P5_consistent=True, P6_positive_at_2x=True)

def st(mean_r=0.1, **flags):
    p = {**ALLP, **flags}; return dict(mean_r=mean_r, promotion=p, promoted=all(p.values()))

def test_validated_requires_all_six():
    assert scan.classify(st()) == "VALIDATED"
    for k in ALLP:                                   # failing ANY single test blocks promotion
        assert scan.classify(st(**{k: False})) != "VALIDATED", k

def test_promoted_flag_alone_is_not_enough():
    x = st(P3_family_p_lt_05=False); x["promoted"] = True    # inconsistent input must not promote
    assert scan.classify(x) != "VALIDATED"

def test_research_and_monitor_rules():
    assert scan.classify(st(mean_r=0.05, P1_tier_validated=False, P2_disc_hold_positive=False, P3_family_p_lt_05=False, P4_beats_placebo=False)) == "RESEARCH"
    assert scan.classify(st(mean_r=-0.01, P1_tier_validated=False)) == "MONITOR"
    none = {k: False for k in ALLP}; assert scan.classify(dict(mean_r=0.2, promotion=none, promoted=False)) == "MONITOR"

def test_live_data_has_no_validated_strategy_and_nine_setups():
    R = json.loads((C.ROOT / "data" / "research2.json").read_text())
    assert set(R["setups"]) == set(K.ALL) and len(K.ALL) == 9 and R["trials"] == 9
    assert not any(scan.classify(v) == "VALIDATED" for v in R["setups"].values())      # the honest current answer

def test_thresholds_unchanged():
    assert (C.TIER_MIN_N, C.TIER_VALIDATED_LB, C.TIER_MIN_PF) == (60, 0.05, 1.10)
    txt = (C.ROOT / "PREREGISTRATION.md").read_text()
    import hashlib; assert hashlib.sha256(txt.encode()).hexdigest().startswith("67d82cbee66599d9")     # promotion bar fixed before results

def model(valid, n=len(PM.FEATS)):
    cols = PM.FEATS + K.ALL
    return dict(cols=cols, mean=[0.0] * len(cols), scale=[1.0] * len(cols), coef=[0.0] * len(cols), intercept=-1.0, valid=valid)

def test_predict_is_logistic_and_refuses_missing():
    m = model(True); row = {c: 0.0 for c in m["cols"]}
    assert PM.predict(m, row) == pytest.approx(1 / (1 + math.e))
    row["rs_rank"] = float("nan"); assert PM.predict(m, row) is None
    del row["rs_rank"]; assert PM.predict(m, row) is None

def test_prob_block_gating(monkeypatch):
    R = json.loads((C.ROOT / "data" / "research2.json").read_text())
    class Row(dict): __getattr__ = dict.__getitem__
    row = Row({k: 0.5 for k in PM.RAW}); plan = dict(stop_pct=5.0)
    models = {k: model(True) for k in ("T1", "T2", "T3", "PROFIT")}
    out = scan._prob_block(R, None, models, "MOM_CONT", row, plan, 0.5, True)
    assert out["t1"]["value"] is None and out["t1"]["kind"] == "UNCALIBRATED"          # T1 can never be conditional, even with a 'valid' model
    assert out["t2"]["kind"] == out["t3"]["kind"] == out["profit"]["kind"] == "CONDITIONAL_MODEL_VALIDATED_OOS"
    models = {k: model(False) for k in models}
    out = scan._prob_block(R, None, models, "MOM_CONT", row, plan, 0.5, True)
    assert all(out[k]["value"] is None for k in out) and out["t2"]["kind"] == "POOLED_ONLY"      # failed OOS test -> never shown as a stock-level number

def test_saved_models_match_pre_registered_outcome():
    pm = json.loads((C.ROOT / "data" / "prob_model.json").read_text())["models"]
    assert pm["T1"]["valid"] is False                       # T1 failed and must stay uncalibrated
    pr = json.loads((C.ROOT / "data" / "research2_prob.json").read_text())
    for k in pm: assert pm[k]["valid"] == pr[k]["passes"]

def test_pipeline_frames_carry_all_nine_setups_and_nothing_is_actionable(synthetic_market):
    from qt import pipeline
    d = pipeline.build(); ok = [s for s, v in d["coverage"].items() if v["status"] == "OK"]; assert len(ok) == 10
    for s in ok: assert set(K.ALL) <= set(d["sig"][s].columns)
    c = scan.candidates(d)
    assert {x["setup"] for x in c} <= set(K.ALL)
    assert all(x["pos_pct"] == 0 and x["actionable"] == 0 for x in c)                 # nothing validated -> no allocation anywhere
    assert all(x["side"] == "BUY" and x["stock_specific_expectancy"] is None and x["prob"]["t1"]["value"] is None for x in c)
    assert len(d["uni"]) == 13 and len(d["coverage"]) == 13                            # flagged names stay in the universe

def test_published_candidates_are_never_actionable_and_t1_is_never_conditional():
    import json
    s = json.loads((C.ROOT / "docs" / "data" / "signals.json").read_text())
    assert s["verdict"] in ("NO TRADE", "TRADE ALLOWED")
    for x in s["candidates"]:
        if x["status"] != "VALIDATED": assert x["pos_pct"] == 0 and x["actionable"] == 0
        assert x["prob"]["t1"]["value"] is None and x["prob"]["t1"]["kind"] == "UNCALIBRATED"

def test_static_export_is_complete():
    import json, pathlib
    base = C.ROOT / "docs" / "data"
    for n in ("overview", "screener", "signals", "backtest", "research", "ledger", "refresh"):
        assert (base / f"{n}.json").stat().st_size > 100, n
    assert json.loads((base / "backtest.json").read_text())["setups"]
    assert len(json.loads((base / "screener.json").read_text())["rows"]) == 500
    assert len(list((base / "stock").glob("*.json"))) >= 20

def test_benchmark_cagr_reconciles_with_price_series_over_each_portfolios_own_window():
    """Regression for the 11.0% vs 15.7% mix-up: every reported index CAGR must equal the CAGR recomputed from the price series over THAT portfolio's window.
    The series is data/research2_bench.csv, written by the same run that produced research2_portfolio.json."""
    import json, pandas as pd
    bench = pd.read_csv(C.ROOT / "data" / "research2_bench.csv", index_col=0, parse_dates=True).iloc[:, 0]
    P = json.loads((C.ROOT / "data" / "research2_portfolio.json").read_text())
    blocks = [P["gated_all9"]["portfolio"], P["gated_existing3"]["portfolio"], *P["single"].values()]
    for b in blocks:
        for w in (b, b["common"]):
            if w is None: continue
            s = bench.loc[w["start"]:w["end"]]; yrs = (s.index[-1] - s.index[0]).days / 365.25
            assert (s.iloc[-1] / s.iloc[0]) ** (1 / yrs) - 1 == pytest.approx(w["bench_cagr"], abs=2e-3), (w["start"], w["end"])
    assert P["gated_all9"]["portfolio"]["start"] > "2020-01-01"          # gated portfolios cannot start before enough closed trades exist
    md = (C.ROOT / "RESEARCH_ROUND2.md").read_text()
    assert f"{100 * P['gated_all9']['portfolio']['bench_cagr']:.1f}%" in md   # report is generated from the same json

def test_package_is_complete(tmp_path):
    from qt import package
    out, n = package.build(tmp_path / "x.zip"); import zipfile
    names = zipfile.ZipFile(out).namelist()
    assert "nifty500-qt/docs/data/backtest.json" in names and "nifty500-qt/docs/data/research.json" in names and n > 80
    assert not any(x.endswith((".sqlite", ".pkl")) for x in names)
