import numpy as np, pandas as pd, pytest
from qt import calibration as CAL

def trades(p, n=600, seed=0, gap=3):
    rng = np.random.default_rng(seed); d0 = pd.Timestamp("2019-01-01"); ps = np.broadcast_to(p, n) if np.ndim(p) == 0 else np.asarray(p)
    rows = []
    for i in range(n):
        e = d0 + pd.Timedelta(days=gap * i); rows.append(dict(entry_date=e, exit_date=e + pd.Timedelta(days=gap - 1), hits=int(rng.random() < ps[i]), week=str(e.to_period("W")), score=rng.random() * 100, r=0.0))
    return pd.DataFrame(rows)

def test_wilson_interval_known_values():
    lo, hi = CAL.wilson(50, 100); assert (lo, hi) == pytest.approx((0.4038, 0.5962), abs=1e-3)
    assert CAL.wilson(0, 0) == (0.0, 1.0) and CAL.wilson(0, 50)[0] == 0.0 and CAL.wilson(50, 50)[1] == 1.0

def test_predictions_use_only_trades_closed_before_entry():
    x = trades(0.3, n=200); wf = CAL.walk_forward_predictions(x, 1, min_n=60)
    assert len(wf) == 140 and wf.entry_date.iloc[0] == x.entry_date.iloc[60]         # first 60 trades have no history to predict from
    i = 100; m = i; expect = (x.hits.iloc[:m] >= 1).mean()                             # trades 0..99 all exited strictly before trade 100 enters
    assert wf.pred.iloc[i - 60] == pytest.approx(expect)

def test_predictions_do_not_change_when_the_future_changes():
    x = trades(0.3, n=300); a = CAL.walk_forward_predictions(x, 1)
    y = x.copy(); y.loc[200:, "hits"] = 1 - y.loc[200:, "hits"]; b = CAL.walk_forward_predictions(y, 1)
    assert np.allclose(a.pred.values[: 200 - 60 + 1], b.pred.values[: 200 - 60 + 1])

def test_stable_process_is_reported_calibrated():
    r = CAL.calibration_report(trades(0.3, n=800, seed=1), 1); assert r["status"].startswith("CALIBRATED") and r["calibrated"] and abs(r["mean_pred"] - r["realized"]) < 0.05

def test_regime_shift_is_reported_not_calibrated():
    p = np.r_[np.full(300, 0.6), np.full(300, 0.1)]; r = CAL.calibration_report(trades(p, n=600, seed=2), 1)
    assert not r["calibrated"] and r["status"].startswith("NOT CALIBRATED")

def test_too_little_out_of_sample_data_makes_no_claim():
    r = CAL.calibration_report(trades(0.3, n=100), 1); assert r["status"] == "INSUFFICIENT OOS DATA" and r["calibrated"] is False and "mean_pred" not in r

def test_score_informativeness_detects_signal_and_noise():
    x = trades(0.25, n=600, seed=5)
    rng = np.random.default_rng(9); x["score"] = rng.random(600) * 100; x["hits"] = (rng.random(600) < (0.1 + 0.4 * x.score / 100)).astype(int)
    b = CAL.score_informativeness(x); assert b[0]["hit_rate"] < b[1]["hit_rate"] < b[2]["hit_rate"]
    assert CAL.score_informativeness(trades(0.25, n=50)) is None

def test_block_bootstrap_interval_contains_the_mean():
    y = (np.random.default_rng(4).random(500) < 0.3).astype(float); lo, hi = CAL.block_bootstrap_ci(y, np.repeat(np.arange(100), 5)); assert lo < y.mean() < hi

def test_trade_exiting_on_the_entry_day_is_not_used_for_that_prediction():
    """Boundary: a trade whose exit_date == another trade's entry_date is not yet known at that entry, so must be excluded."""
    n = 100; d0 = pd.Timestamp("2020-01-01"); rows = []
    for i in range(n):
        e = d0 + pd.Timedelta(days=i); rows.append(dict(entry_date=e, exit_date=e + pd.Timedelta(days=1), hits=0, week=str(e.to_period("W")), score=1.0, r=0.0))
    x = pd.DataFrame(rows)
    x.loc[59, "hits"] = 1                       # trade 59 exits on day 60 == entry of trade 60; it is the ONLY winner
    wf = CAL.walk_forward_predictions(x, 1, min_n=59)
    row = wf[wf.entry_date == x.entry_date.iloc[60]].iloc[0]
    assert row.pred == pytest.approx(0.0)       # 59 trades closed strictly before; trade 59 (closing same day) must NOT count
    nxt = wf[wf.entry_date == x.entry_date.iloc[61]].iloc[0]
    assert nxt.pred == pytest.approx(1 / 60)    # one day later it is known
