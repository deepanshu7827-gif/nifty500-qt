import datetime as dt, importlib

def _rows():
    mk = lambda i, d, b, r, t: dict(tl_id=i, symbol="ZZZ", date=d, broker=b, rating=r, target=t, price_at_reco=100.0)
    return [mk(1, "01 DEC 2026", "BrokerA", "Buy", 120), mk(2, "10 DEC 2026", "BrokerA", "Buy", 130),
            mk(3, "05 DEC 2026", "BrokerB", "Sell", 80), mk(4, "01 JAN 2026", "BrokerC", "Buy", 200)]

def test_dedupe_one_vote_per_broker_and_stale(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_PRIVATE_DIR", str(tmp_path))
    from qt.research import trendlyne as T
    assert T.ingest(_rows())["new"] == 4
    assert T.ingest(_rows()) == {"new": 0, "duplicates_skipped": 4}
    c = T.consensus("ZZZ", dt.date(2026, 12, 22))
    assert c["brokers_total"] == 3 and c["brokers_current"] == 2      # BrokerC is >90 days old: excluded
    assert c["counts"] == {"BUY": 1, "HOLD": 0, "SELL": 1}            # BrokerA counted once, latest view
    assert c["target_high"] == 130 and c["target_low"] == 80
    assert any(x["broker"] == "BrokerA" and x["change"] == "TARGET_UP" for x in T.changes("ZZZ"))


def _db(tmp_path):
    from qt.research import store
    import sqlite3
    return store


def test_group_dedupe_and_not_rated_and_stale(tmp_path):
    import datetime as dt
    from qt.research import trendlyne as TL
    rows = [
        dict(broker="ICICI Securities Limited", rating="BUY", target=100.0, report_date="2026-12-01", report_id="a"),
        dict(broker="ICICI Direct", rating="BUY", target=110.0, report_date="2026-11-20", report_id="b"),
        dict(broker="Deven Choksey", rating="NOT_RATED", target=None, report_date="2026-12-10", report_id="c"),
        dict(broker="Emkay", rating="SELL", target=80.0, report_date="2026-06-01", report_id="d"),
    ]
    for r in rows: r["age_days"] = (dt.date(2026, 12, 22) - dt.date.fromisoformat(r["report_date"])).days
    ratable = [r for r in rows if r["rating"] in TL.VALID]
    got = TL.latest_per_group(ratable)
    assert TL.broker_group("ICICI Direct") == TL.broker_group("ICICI Securities Limited")
    assert len([g for g in got if TL.broker_group(g["broker"]) == TL.broker_group("ICICI Direct")]) == 1
    assert all(g["rating"] != "NOT_RATED" for g in got)
    assert TL.weight(120) == 0 and 0 < TL.weight(10) < 1
