import json, random, shutil, subprocess, pathlib, pytest
from qt import portfolio as PF

CAP = 1_000_000
def c(sym, sector, entry=100.0, stop=95.0, score=50, tcr=None):
    d = dict(symbol=sym, sector=sector, entry=entry, stop=stop, score=score)
    if tcr is not None: d["turnover_cr"] = tcr
    return d

def test_hand_computed_sizing():
    # risk 0.75% of 10L = 7,500 ; stop 5% -> 15% weight -> capped at 10% -> 1,000 shares ; risk = 1000*5 = 5,000 (0.5%)
    r = PF.allocate([c("A", "X")], CAP, 0.75)["allocations"][0]
    assert r["qty"] == 1000 and r["value"] == 100000 and r["risk_amt"] == 5000 and r["weight_pct"] == pytest.approx(10.0) and r["binding"] == "position"

def test_risk_based_weight_when_below_position_cap():
    r = PF.allocate([c("A", "X", entry=100, stop=90)], CAP, 0.75)["allocations"][0]       # 10% stop -> 7.5% weight, not capped
    assert r["weight_pct"] == pytest.approx(7.5) and r["qty"] == 750 and r["risk_pct_of_capital"] == pytest.approx(0.75) and r["binding"] is None

def test_sector_concentration_is_enforced():
    res = PF.allocate([c(f"S{i}", "Banks", score=90 - i) for i in range(5)], CAP, 0.75)      # 10% each, cap 30%
    assert [a["symbol"] for a in res["allocations"]] == ["S0", "S1", "S2"]
    assert res["totals"]["sector_pct"]["Banks"] == pytest.approx(30.0)
    assert {s["symbol"] for s in res["skipped"]} == {"S3", "S4"} and all("sector" in s["reason"] for s in res["skipped"])

def test_max_positions_is_enforced():
    res = PF.allocate([c(f"S{i}", f"Sec{i}", score=90 - i) for i in range(10)], CAP, 0.75, dict(max_gross_pct=1000))
    assert res["totals"]["n"] == 8 and len(res["skipped"]) == 2 and all("max positions" in s["reason"] for s in res["skipped"])

def test_max_gross_exposure_is_enforced():
    res = PF.allocate([c(f"S{i}", f"Sec{i}", score=90 - i) for i in range(8)], CAP, 0.75, dict(max_gross_pct=50))
    assert res["totals"]["gross_pct"] <= 50 + 1e-9 and res["totals"]["n"] == 5

def test_clipped_position_when_room_is_at_least_half_the_intended_size():
    # 3 positions of 10% in a sector with 30% cap, then room 0 -> skip; but cap 36% leaves 6% (>= 5% = half of 10%) -> clipped to 6%
    res = PF.allocate([c(f"S{i}", "Banks", score=90 - i) for i in range(4)], CAP, 0.75, dict(sector_cap_pct=36))
    assert [round(a["weight_pct"], 2) for a in res["allocations"]] == [10.0, 10.0, 10.0, 6.0] and res["allocations"][3]["binding"] == "sector"

def test_skipped_when_clipping_would_leave_less_than_half_the_intended_size():
    res = PF.allocate([c(f"S{i}", "Banks", score=90 - i) for i in range(4)], CAP, 0.75, dict(sector_cap_pct=34))   # 4% room < 5%
    assert res["totals"]["n"] == 3 and "sector" in res["skipped"][0]["reason"]

def test_liquidity_cap_limits_position_to_1pct_of_median_traded_value():
    # turnover 2 crore = 2e7 ; 1% = 2e5 = 20% of 10L? -> not binding. Use 0.5 crore = 5e6 -> 1% = 5e4 = 5% of capital -> binds below 10%
    a = PF.allocate([c("A", "X", tcr=0.5)], CAP, 0.75)["allocations"][0]
    assert a["weight_pct"] == pytest.approx(5.0) and a["binding"] == "liquidity" and a["qty"] == 500

def test_one_share_minimum():
    res = PF.allocate([c("A", "X", entry=5000, stop=4750)], 20_000, 0.75)             # 10% of 20k = 2k < one 5000 share
    assert res["totals"]["n"] == 0 and "one share" in res["skipped"][0]["reason"]

def test_invalid_stop_is_skipped():
    assert PF.allocate([c("A", "X", entry=100, stop=100)], CAP, 0.75)["skipped"][0]["reason"] == "stop is not below entry"

def test_highest_score_gets_capacity_first():
    res = PF.allocate([c("LOW", "B", score=10), c("HI", "B", score=99), c("MID", "B", score=50), c("X", "B", score=40)], CAP, 0.75)
    assert [a["symbol"] for a in res["allocations"]] == ["HI", "MID", "X"] and res["skipped"][0]["symbol"] == "LOW"

@pytest.mark.parametrize("seed", range(25))
def test_invariants_hold_on_random_books(seed):
    rnd = random.Random(seed); n = rnd.randint(1, 30)
    cands = [c(f"S{i}", f"Sec{rnd.randint(0, 4)}", entry=rnd.uniform(20, 3000), stop=0, score=rnd.random() * 100, tcr=rnd.choice([None, 0.3, 3, 50])) for i in range(n)]
    for x in cands: x["stop"] = x["entry"] * rnd.uniform(0.85, 0.99)
    lim = dict(max_positions=rnd.randint(1, 10), max_pos_pct=rnd.choice([5, 10, 15]), sector_cap_pct=rnd.choice([20, 30, 50]), max_gross_pct=rnd.choice([40, 80, 100]))
    capital = rnd.choice([200_000, 1_000_000, 10_000_000]); res = PF.allocate(cands, capital, rnd.choice([0.5, 0.75, 1.0]), lim); L = res["limits"]
    assert res["totals"]["n"] <= L["max_positions"] and res["totals"]["gross_pct"] <= L["max_gross_pct"] + 1e-9
    assert all(v <= L["sector_cap_pct"] + 1e-9 for v in res["totals"]["sector_pct"].values())
    assert all(a["weight_pct"] <= L["max_pos_pct"] + 1e-9 and a["qty"] >= 1 for a in res["allocations"])
    assert sum(a["value"] for a in res["allocations"]) <= capital * L["max_gross_pct"] / 100 + 1e-6

FIX = pathlib.Path(__file__).parent / "fixtures" / "portfolio_cases.json"

def test_fixture_cases_match_python():
    for case in json.loads(FIX.read_text()):
        got = PF.allocate(case["cands"], case["capital"], case["risk_pct"], case["lim"])
        assert [(a["symbol"], a["qty"]) for a in got["allocations"]] == [tuple(x) for x in case["expect"]], case["name"]

@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_javascript_calculator_matches_python():
    r = subprocess.run(["node", str(pathlib.Path(__file__).parent / "portfolio_js_check.js")], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
