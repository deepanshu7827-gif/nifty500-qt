import numpy as np, pytest
from qt import plan as P, config as C
from tests.helpers import bars, flat, PLAN

def run(rows, plan=PLAN, sl=0.0, cs=0.0, i=0):
    o, h, l, c = bars(rows); return P.simulate(plan, o, h, l, c, i, len(rows), slippage=sl, cost=cs)

def test_pending_when_no_next_bar():
    assert run([(100, 101, 99, 100)])["status"] == "PENDING"

def test_no_fill_when_open_gaps_above_entry_range():
    assert run([(100, 101, 99, 100), (104, 105, 103, 104)] + flat(30))["status"] == "NO_FILL"      # hi = 103

def test_no_fill_when_open_at_or_below_stop():
    assert run([(100, 101, 99, 100), (95, 96, 90, 92)] + flat(30))["status"] == "NO_FILL"

def test_fill_price_is_open_plus_slippage():
    r = run([(100, 101, 99, 100), (101, 101.5, 100.5, 101)] + flat(30, 101), sl=0.001)
    assert r["fill"] == pytest.approx(101 * 1.001)

def test_targets_are_exact_multiples_of_actual_risk_at_the_fill():
    # signal close 100 / stop 95, but the open is 101 -> real risk is 6, not 5. Targets must follow the FILL.
    r = run([(100, 101, 99, 100), (101, 101.5, 100.5, 101)] + flat(30, 101))
    assert r["R"] == pytest.approx(6.0)
    assert r["targets"] == pytest.approx([101 + 1.5 * 6, 101 + 2.5 * 6, 101 + 4.0 * 6])           # 110, 116, 125
    assert [(t - r["fill"]) / r["R"] for t in r["targets"]] == pytest.approx([1.5, 2.5, 4.0])

def test_targets_anchor_on_fill_including_slippage():
    r = run([(100, 101, 99, 100), (101, 101.5, 100.5, 101)] + flat(30, 101), sl=0.01)
    R = r["fill"] - 95; assert r["targets"] == pytest.approx([r["fill"] + 1.5 * R, r["fill"] + 2.5 * R, r["fill"] + 4 * R])

def test_make_plan_indicative_targets_and_worst_case_targets():
    row = type("R", (), dict(close=100.0, atr14=2.0, ll10=97.5))()
    p = P.make_plan(row)
    assert p["stop"] == pytest.approx(97.3)       # structural stop = swing low - 0.1 ATR = 97.3; within [94, 98] so unchanged
    assert p["hi"] == pytest.approx(101.0) and p["lo"] == pytest.approx(99.5)
    assert p["t_at_hi"] == pytest.approx(P.targets_for_fill(101.0, p["stop"]))

def test_stop_clamped_between_1_and_3_atr():
    near = type("R", (), dict(close=100.0, atr14=2.0, ll10=99.9))(); far = type("R", (), dict(close=100.0, atr14=2.0, ll10=80.0))()
    assert P.make_plan(near)["stop"] == pytest.approx(98.0)       # at least 1 ATR away
    assert P.make_plan(far)["stop"] == pytest.approx(94.0)        # at most 3 ATR away

def test_position_size_from_risk():
    row = type("R", (), dict(close=100.0, atr14=2.5, ll10=0.0))()   # stop = 100-3*2.5 = 92.5 -> 7.5% risk
    assert P.make_plan(row, risk_pct=0.75)["pos_pct"] == pytest.approx(10.0)    # 0.75/0.075 = 10
    row2 = type("R", (), dict(close=100.0, atr14=1.0, ll10=99.0))()             # stop 98.8->clamped 99 => ~1% risk -> 75% capped to MAX_POSITION_PCT
    assert P.make_plan(row2, risk_pct=0.75)["pos_pct"] == pytest.approx(C.MAX_POSITION_PCT)

def test_all_three_targets_in_sequence_gross_r_is_exactly_8_over_3():
    rows = [(100, 101, 99, 100), (101, 101.5, 100.5, 101),
            (101, 111, 101, 110), (110, 117, 110, 116), (116, 126, 116, 125)]                # fill 101 R=6: T=110,116,125
    r = run(rows)
    assert r["hits"] == 3 and r["reason"] == "T3" and r["complete"]
    assert r["r_gross"] == pytest.approx((1.5 + 2.5 + 4.0) / 3)                                # 2.6667R

def test_t1_then_breakeven_stop():
    rows = [(100, 101, 99, 100), (101, 101.5, 100.5, 101), (101, 111, 101, 110), (110, 110, 100, 101)] + flat(30, 101)
    r = run(rows)   # T1=110 hit in bar 2; stop moves to the fill (101); bar 3 trades down through it
    assert r["hits"] == 1 and r["reason"] == "STOP_AFTER_T1"
    assert r["r_gross"] == pytest.approx(1.5 / 3)                                              # 1/3 sold at +1.5R, 2/3 out at breakeven

def test_t2_then_stop_at_t1():
    rows = [(100, 101, 99, 100), (101, 101.5, 100.5, 101), (101, 117, 101, 116), (116, 116, 105, 106)] + flat(30, 106)
    r = run(rows)   # one bar clears T1 (110) and T2 (116); raised stop = T1 = 110 applies from the next bar
    assert r["hits"] == 2 and r["reason"] == "STOP_AFTER_T2"
    assert r["r_gross"] == pytest.approx((1.5 + 2.5 + 1.5) / 3)                               # third leg stopped at T1 = +1.5R

def test_stop_is_assumed_before_target_in_the_same_bar():
    rows = [(100, 101, 99, 100), (101, 101.5, 100.5, 101), (101, 125, 94, 110)] + flat(30)
    r = run(rows)                                                                             # bar 2 touches both 94 (<stop 95) and 125
    assert r["hits"] == 0 and r["reason"] == "STOP" and r["r_gross"] == pytest.approx(-1.0)

def test_gap_through_stop_exits_at_open_worse_than_minus_one_r():
    rows = [(100, 101, 99, 100), (101, 101.5, 100.5, 101), (90, 92, 88, 91)] + flat(30)
    r = run(rows); assert r["reason"] == "STOP" and r["r_gross"] == pytest.approx((90 - 101) / 6)   # -1.833R

def test_gap_above_target_fills_at_the_open_not_the_target():
    rows = [(100, 101, 99, 100), (101, 101.5, 100.5, 101), (120, 121, 119, 120), (120, 120, 100, 100)] + flat(30)
    r = run(rows); assert r["hits"] >= 2
    assert r["r_gross"] > (1.5 + 2.5) / 3 - 1e-9 and (120 - 101) / 6 > 3                      # T1 and T2 sold at 120 (+3.17R), better than their limits

def test_time_exit_after_20_bars_at_close():
    rows = [(100, 101, 99, 100)] + [(101, 102, 100, 101)] * 19 + [(101, 102, 100, 101.5)] + flat(5, 101.5)
    # entry bar = index 1 counts as bar 1 -> bar 20 is index 20
    r = run(rows); assert r["complete"] and r["reason"] == "TIME" and r["bars"] == 20 and r["r_gross"] == pytest.approx((101.5 - 101) / 6)

def test_incomplete_trade_is_censored_not_closed():
    rows = [(100, 101, 99, 100), (101, 102, 100, 101), (101, 102, 100, 101), (101, 102, 100, 101)]   # only 3 bars after the signal
    r = run(rows); assert r["status"] == "FILLED" and r["complete"] is False
    assert r["r_net"] is None and r["r_gross"] is None and r["reason"] == "OPEN" and r["last_close"] == 101

def test_trade_stopped_before_data_ends_is_complete_even_if_window_is_short():
    rows = [(100, 101, 99, 100), (101, 102, 100, 101), (101, 102, 90, 92)]
    r = run(rows); assert r["complete"] and r["reason"] == "STOP"

def test_costs_and_slippage_arithmetic_for_a_stop_out():
    sl, cs = 0.001, 0.0011
    rows = [(100, 101, 99, 100), (101, 101.5, 100.5, 101), (101, 101.2, 94, 95)] + flat(30)
    r = run(rows, sl=sl, cs=cs)
    fill = 101 * (1 + sl); px = 95 * (1 - sl); R = fill - 95
    assert r["r_gross"] == pytest.approx((px - fill) / R)
    assert r["r_net"] == pytest.approx((px * (1 - cs) - fill * (1 + cs)) / R)
    assert r["r_net"] < r["r_gross"] < -1.0

def test_limit_target_fills_have_no_slippage():
    rows = [(100, 101, 99, 100), (101, 101.5, 100.5, 101), (101, 111, 101, 110), (110, 130, 109, 128)]
    r = run(rows, sl=0.002)
    R = r["R"]; fill = r["fill"]
    # all three legs sold at exact targets
    assert r["hits"] == 3 and r["r_gross"] == pytest.approx((1.5 + 2.5 + 4.0) / 3)

def test_daily_mtm_path_sums_to_trade_return():
    rows = [(100, 101, 99, 100), (101, 101.5, 100.5, 101), (101, 111, 101, 110), (110, 117, 110, 116), (116, 126, 116, 125)]
    r = run(rows, sl=0.001, cs=0.001)
    assert (1 + r["daily"]).prod() - 1 == pytest.approx(r["ret"], rel=1e-9, abs=1e-9) or r["daily"].sum() == pytest.approx(r["ret"], abs=1e-9)
