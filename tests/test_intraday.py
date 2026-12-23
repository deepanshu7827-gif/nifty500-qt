import datetime as dt, hashlib, pandas as pd, numpy as np
from qt import intraday as I, config as C

IST = I.IST

def test_session_gate_weekday_and_hours():
    assert I.session_open(dt.datetime(2026, 12, 21, 10, 20, tzinfo=IST))          # Monday in session
    assert not I.session_open(dt.datetime(2026, 12, 21, 8, 0, tzinfo=IST))        # before open
    assert not I.session_open(dt.datetime(2026, 12, 21, 16, 30, tzinfo=IST))      # after close
    assert not I.session_open(dt.datetime(2026, 12, 19, 11, 0, tzinfo=IST))       # Saturday

def test_hourly_stats_drops_zero_volume_live_tick():
    t0 = int(dt.datetime(2026, 12, 21, 3, 45, tzinfo=dt.timezone.utc).timestamp())
    df = pd.DataFrame({"ts": [t0, t0 + 3600, t0 + 5000], "open": [100, 101, 102.0], "high": [102, 103, 102.5], "low": [99, 100, 101.5], "close": [101, 102, 102.2], "volume": [1000, 500, 0]})
    s = I.hourly_stats(df, {"regularMarketPrice": 102.2, "regularMarketTime": t0 + 5000}, dt.date(2026, 12, 21))
    assert s["bars_today"] == 2 and s["vol_so_far"] == 1500 and s["day_high"] == 103     # pseudo-bar excluded from candle data

def test_log_is_append_only_and_deduplicates_within_the_hour(tmp_path, monkeypatch):
    monkeypatch.setattr(I, "LOG", tmp_path / "log.csv"); monkeypatch.setattr(I, "DEMO_LOG", tmp_path / "demo.csv")
    r = [dict(trade_date="2026-12-21", symbol="AAA", setup="MOM_CONT", state="READY TO ENTER", anchor_entry=10, anchor_lo=9.9, anchor_hi=10.2, anchor_stop=9.5)]
    assert I._append_log(r, "2026-12-21T05:10:00Z") == 1
    assert I._append_log(r, "2026-12-21T05:40:00Z") == 0                                  # same hour, same signal: no duplicate
    r2 = [dict(r[0], state="WAIT FOR ENTRY", anchor_entry=11, anchor_lo=10.9, anchor_hi=11.3, anchor_stop=10.4)]
    assert I._append_log(r2, "2026-12-21T06:10:00Z") == 1
    a = I._anchors("2026-12-21")[("AAA", "MOM_CONT")]
    assert a["anchor_entry"] == "10"                                                      # the first-seen trigger zone is never rewritten by later runs

def test_intraday_module_never_touches_the_ledger():
    src = open(I.__file__).read()
    assert "ledger.add" not in src and "update_outcomes" not in src and "versions.record" not in src and "insert into recs" not in src.lower()

def test_states_are_the_five_required():
    assert I.STATES == ("READY TO ENTER", "WAIT FOR ENTRY", "ACTIVE TRADE", "EXIT / INVALIDATED", "NO TRADE")

def test_demo_records_never_enter_the_live_log(tmp_path, monkeypatch):
    monkeypatch.setattr(I, "LOG", tmp_path / "live.csv"); monkeypatch.setattr(I, "DEMO_LOG", tmp_path / "demo.csv")
    r = [dict(trade_date="2026-12-21", symbol="AAA", setup="MOM_CONT", state="READY TO ENTER", anchor_entry=10, anchor_lo=9, anchor_hi=11, anchor_stop=8)]
    I._append_log(r, "2026-12-21T10:00:00Z", "DEMO_AFTER_CLOSE")
    assert not (tmp_path / "live.csv").exists() and (tmp_path / "demo.csv").exists()
    assert I._anchors("2026-12-21", "LIVE") == {} and ("AAA", "MOM_CONT") in I._anchors("2026-12-21", "DEMO_AFTER_CLOSE")

def test_ready_to_enter_states_next_open_execution():
    assert "NEXT SESSION" in open(I.__file__).read() and "swing strategy" in open(I.__file__).read()
