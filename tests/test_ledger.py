import sqlite3, numpy as np, pandas as pd, pytest
from qt import ledger as L, store, scan

def db():
    c = sqlite3.connect(":memory:"); c.executescript(store.SCHEMA); return c

def rec(sym="AAA", d="2026-01-05", **kw):
    r = dict(asof_date=d, symbol=sym, setup="BREAKOUT", side="BUY", entry=100.0, entry_lo=99.5, entry_hi=101.0, stop=95.0, t1=107.5, t2=112.5, t3=120.0, rr=2.5, hold_days="~16",
             pos_pct=0.0, tier="NO EDGE", actionable=0, prob=0.2, prob_kind="historical_setup_base_rate", prob_lb=0.18, prob_n=100, score=80.0, reasons="x", data_quality="EOD")
    r.update(kw); return r

def test_chain_verifies_and_detects_tampering():
    c = db(); [L.add(c, rec(f"S{i}")) for i in range(4)]
    assert L.verify_chain(c) == (True, None)
    c.execute("update recs set stop=94 where id=2"); assert L.verify_chain(c) == (False, 2)

def test_tampering_with_probability_or_tier_is_also_detected():
    c = db(); L.add(c, rec("A")); L.add(c, rec("B")); c.execute("update recs set tier='VALIDATED' where id=1"); assert L.verify_chain(c)[0] is False

def test_duplicate_recommendation_is_not_added_twice():
    c = db(); assert L.add(c, rec()) and L.add(c, rec()) is None and c.execute("select count(*) from recs").fetchone()[0] == 1

def test_outcome_fields_can_change_without_breaking_the_chain():
    c = db(); L.add(c, rec()); c.execute("update recs set status='CLOSED', r_multiple=1.2 where id=1"); assert L.verify_chain(c)[0] is True

def sigframe(rows, start="2026-01-02"):
    a = np.array(rows, float); idx = pd.bdate_range(start, periods=len(rows))
    return pd.DataFrame({"raw_open": a[:, 0], "raw_high": a[:, 1], "raw_low": a[:, 2], "raw_close": a[:, 3]}, index=idx)

def replay(rows, signal_pos=0):
    c = db(); f = sigframe(rows); L.add(c, rec(d=str(f.index[signal_pos].date()), entry_hi=101.0, stop=95.0))
    L.update_outcomes(c, {"sig": {"AAA": f}}); return c.execute("select status, outcome, r_multiple, max_t_hit, exit_date from recs").fetchone()

def test_replay_stays_pending_until_next_bar_exists():
    assert replay([(100, 101, 99, 100)])[0] == "PENDING"

def test_replay_no_fill_on_gap():
    assert replay([(100, 101, 99, 100), (105, 106, 104, 105)])[0] == "NO_FILL"

def test_replay_active_while_window_is_open():
    s, outcome, r, hits, _ = replay([(100, 101, 99, 100), (100.5, 101, 100, 100.5), (100.5, 101, 100, 100.5)]); assert s == "ACTIVE" and r is None

def test_replay_closes_on_stop_with_negative_r_and_uses_fill_anchored_risk():
    s, outcome, r, hits, _ = replay([(100, 101, 99, 100), (100, 100.5, 99.5, 100), (100, 100.2, 90, 91)])
    fill = 100 * (1 + 0.001); R = fill - 95; px = 95 * (1 - 0.001)
    assert s == "CLOSED" and outcome == "STOP" and hits == 0
    assert r == pytest.approx((px * (1 - 0.0011) - fill * (1 + 0.0011)) / R)

def test_replay_uses_unadjusted_prices_so_stored_levels_remain_valid():
    # 'raw_*' columns are what the replay reads; adjusted 'open/high/low/close' columns (here deliberately wrong) must be ignored
    f = sigframe([(100, 101, 99, 100), (100, 100.5, 99.5, 100), (100, 100.2, 90, 91)]); f["open"] = 1.0; f["high"] = 1.0; f["low"] = 1.0; f["close"] = 1.0
    c = db(); L.add(c, rec(d=str(f.index[0].date()))); L.update_outcomes(c, {"sig": {"AAA": f}}); assert c.execute("select status from recs").fetchone()[0] == "CLOSED"
