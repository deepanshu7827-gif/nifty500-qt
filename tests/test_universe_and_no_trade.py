import hashlib, re, pathlib, pytest, pandas as pd
from qt import config as C, scan, reports
from qt.universe import load_universe
from qt.signals import SETUPS

def test_universe_is_the_full_nifty_500_with_unique_symbols():
    u = load_universe(); assert len(u) == 500 and u.symbol.is_unique and u["isin"].notna().all()
    assert u.loc[u.series != "EQ", "yahoo_alt"].notna().all()                     # non-EQ series get a fallback ticker (e.g. BAGMANE-RR.NS)

def test_every_constituent_appears_in_the_screener_and_flags_are_explicit(synthetic_market):
    from qt.server import app
    j = app.test_client().get("/api/screener").get_json(); rows = j["rows"]
    assert j["total"] == len(synthetic_market["symbols"]) and {r["symbol"] for r in rows} == set(synthetic_market["symbols"])   # nothing dropped, ever
    assert {r["status"] for r in rows} <= {"OK", "SHORT_HISTORY", "STALE", "NO_DATA"}
    by = {r["symbol"]: r for r in rows}
    for sym, st in synthetic_market["flagged"].items(): assert by[sym]["status"] == st and by[sym]["note"]                    # each flagged name says why
    assert all(not r["setups"] for r in rows if r["status"] != "OK")                                                           # flagged names never produce signals
    assert all(r["bars"] >= C.MIN_HISTORY_BARS for r in rows if r["status"] == "OK")
    assert by["SHORT1"]["bars"] < C.MIN_HISTORY_BARS

def test_real_universe_is_listed_in_full_in_the_published_export():
    import json
    rows = json.loads((C.ROOT / "docs" / "data" / "screener.json").read_text())["rows"]
    assert len(rows) == 500 and {r["symbol"] for r in rows} == set(load_universe().symbol)
    assert all(r["note"] for r in rows if r["status"] != "OK") and all(not r["setups"] for r in rows if r["status"] != "OK")

def test_stock_page_exists_for_flagged_symbols(synthetic_market):
    from qt.server import app
    for sym, st in (("SHORT1", "SHORT_HISTORY"), ("NODATA1", "NO_DATA")):
        j = app.test_client().get(f"/api/stock/{sym}").get_json(); assert j["coverage"]["status"] == st and j["signals"] == []

ALLP = ("P1_tier_validated", "P2_disc_hold_positive", "P3_family_p_lt_05", "P4_beats_placebo", "P5_consistent", "P6_positive_at_2x")

def bt(passed_counts):
    """Synthetic research2.json: strategy i passes the first passed_counts[i] of the six pre-registered tests."""
    from qt.candidates import ALL
    out = {}
    for s, k in zip(ALL, list(passed_counts) + [0] * (len(ALL) - len(passed_counts))):
        pr = {t: i < k for i, t in enumerate(ALLP)}; out[s] = dict(mean_r=0.05, promotion=pr, promoted=all(pr.values()))
    return {"setups": out}

@pytest.fixture
def fake_research(monkeypatch):
    holder = {}
    monkeypatch.setattr(scan, "_load", lambda name: holder["R"] if name == "research2.json" else {})
    return holder

class D:                       # minimal stand-in for the pipeline output
    def __init__(self, on): self.on = on
    def __getitem__(self, k): return pd.DataFrame({"regime_on": [self.on]})

def test_no_trade_when_no_setup_is_validated(fake_research):
    fake_research["R"] = bt([5, 3, 0, 5]); v, reasons, _ = scan.verdict(D(True)); assert v == "NO TRADE" and reasons          # 5 of 6 is NOT enough

def test_no_trade_when_regime_is_off_even_if_a_setup_is_validated(fake_research):
    fake_research["R"] = bt([6, 0, 0]); assert scan.verdict(D(False))[0] == "NO TRADE"

def test_trade_allowed_only_with_validated_setup_and_regime_on(fake_research):
    fake_research["R"] = bt([6, 0, 0]); v, _, tiers = scan.verdict(D(True)); assert v == "TRADE ALLOWED" and tiers["BREAKOUT"] == "VALIDATED"

def test_tier_thresholds():
    base = dict(n=100, mean_r_lb10=0.06, pf=1.2)
    assert reports.tier(base, 0.1) == "VALIDATED"
    assert reports.tier({**base, "mean_r_lb10": 0.05}, 0.1) == "MARGINAL"            # bound must EXCEED the safety margin
    assert reports.tier({**base, "pf": 1.05}, 0.1) == "MARGINAL"
    assert reports.tier(base, -0.01) == "NO EDGE"                                   # recent 3 years must be positive too
    assert reports.tier({**base, "n": 59}, 0.1) == "INSUFFICIENT DATA" and reports.tier({**base, "mean_r_lb10": -0.01}, 0.1) == "NO EDGE"

def test_unvalidated_candidates_never_get_a_position_size(synthetic_market):
    from qt import pipeline
    d = pipeline.build()
    for c in scan.candidates(d):
        if c["status"] != "VALIDATED": assert c["pos_pct"] == 0.0 and c["actionable"] == 0
        assert c["stock_specific_expectancy"] is None and c["prob"]["t1"]["value"] is None  # T1 never gets a stock-level probability

def test_decision_thresholds_are_pinned_not_tuned():
    """Guard: these values define NO TRADE. Changing them must be a deliberate, reviewed decision (update this test with the reason),
    never a way to generate more recommendations or a better-looking win rate."""
    assert (C.TIER_MIN_N, C.TIER_VALIDATED_LB, C.TIER_MIN_PF) == (60, 0.05, 1.10)
    assert (C.COST_PER_SIDE, C.SLIPPAGE_PER_SIDE, C.MIN_HISTORY_BARS) == (0.0011, 0.0010, 260)
    from qt import plan; assert plan.TARGET_R == (1.5, 2.5, 4.0) and plan.MAX_HOLD == 20

def test_signal_rule_definitions_are_pinned():
    src = (C.ROOT / "qt" / "signals.py").read_text(); m = re.search(r'    stage2 = .*?    f\["score"\]', src, re.S)
    assert m, "rule block not found"
    h = hashlib.sha256(re.sub(r"\s+", " ", m.group(0)).encode()).hexdigest()
    assert h == RULES_SHA, f"signal rules changed (sha {h}). If intentional, document why and update RULES_SHA; do not tune rules on backtest results."

RULES_SHA = "3457261ef904270c0a0ebbeb5219aae05f1d4a2c148e24e36a0aa312f7c684c0"

def test_pipeline_frames_carry_unadjusted_prices_needed_by_the_ledger_replay(synthetic_market):
    from qt import pipeline
    d = pipeline.build()
    for s, f in list(d["sig"].items()):
        assert {"raw_open", "raw_high", "raw_low", "raw_close"} <= set(f.columns), s
