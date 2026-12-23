"""Empty database / unavailable market data must give a clear NO_DATA state, never a crash."""
import pytest
from qt import pipeline, scan, store, config as C
from qt.errors import NoDataError


def test_pipeline_raises_a_clear_nodata_error_on_an_empty_database(empty_market):
    with pytest.raises(NoDataError, match="database is empty"): pipeline.build()

def test_scan_reports_NO_DATA_instead_of_crashing(empty_market):
    v, reasons, cands, added = scan.run()
    assert v == "NO_DATA" and cands == [] and added == 0 and "empty" in reasons[0]
    assert store.conn().execute("select count(*) from recs").fetchone()[0] == 0           # nothing is logged when there is no data

def test_server_returns_503_NO_DATA_json_on_every_data_endpoint(empty_market):
    from qt.server import app
    cl = app.test_client()
    for url in ("/api/overview", "/api/screener", "/api/signals", "/api/stock/RELIANCE"):
        r = cl.get(url); j = r.get_json(); assert r.status_code == 503 and j["state"] == "NO_DATA" and "empty" in j["error"], url

def test_missing_benchmark_is_nodata(empty_market):
    import pandas as pd
    c = store.conn(); df = pd.DataFrame({"ts": [1_700_000_000 + 86400 * i for i in range(40)], "open": 10.0, "high": 11.0, "low": 9.0, "close": 10.0, "adj_close": 10.0, "volume": 1e6})
    store.save_bars(c, "RELIANCE", "1d", df, "t"); c.commit(); c.close()
    with pytest.raises(NoDataError, match="benchmark"): pipeline.build()

def test_no_constituent_with_usable_history_is_nodata(empty_market):
    import pandas as pd
    c = store.conn(); df = pd.DataFrame({"ts": [1_700_000_000 + 86400 * i for i in range(10)], "open": 10.0, "high": 11.0, "low": 9.0, "close": 10.0, "adj_close": 10.0, "volume": 1e6})
    store.save_bars(c, C.BENCHMARK_SYMBOL, "1d", df, "t"); store.save_bars(c, "RELIANCE", "1d", df, "t"); c.commit(); c.close()
    with pytest.raises(NoDataError, match="30 daily bars"): pipeline.build()

def test_missing_universe_file_is_nodata(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "DB_PATH", tmp_path / "q.sqlite"); monkeypatch.setattr(C, "UNIVERSE_CSV", tmp_path / "nope.csv"); monkeypatch.setattr(pipeline, "CACHE", tmp_path / "p.pkl")
    c = store.conn(); import pandas as pd
    store.save_bars(c, "X", "1d", pd.DataFrame({"ts": [1_700_000_000], "open": 1.0, "high": 1.0, "low": 1.0, "close": 1.0, "adj_close": 1.0, "volume": 1.0}), "t"); c.commit(); c.close()
    with pytest.raises(NoDataError, match="universe"): pipeline.build()

def test_daily_aborts_with_NO_DATA_when_provider_returns_nothing(empty_market, monkeypatch):
    from qt import daily, ingest
    monkeypatch.setattr(daily, "LOG", empty_market / "log.txt"); monkeypatch.setattr(daily.export_static, "load_ledger", lambda: None)
    monkeypatch.setattr(daily, "refresh_universe", lambda: __import__("qt.universe", fromlist=["x"]).load_universe())
    monkeypatch.setattr(ingest, "run", lambda *a, **k: (0, 0))
    with pytest.raises(SystemExit, match="NO_DATA"): daily.main()
