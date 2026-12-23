"""Research layer: importers on SYNTHETIC samples, staleness, scorecard rules, and the private/public separation (canary) tests."""
import json, pathlib, zipfile, datetime as dt, pytest
from qt.research import make_samples, ingest_any, store, staleness as S, news, scorecard, toppicks, tabular
from qt import config as C, package

ROOT = C.ROOT; AS_OF = "2026-12-21"; TODAY = dt.date(2026, 12, 22)

CAN = {}
@pytest.fixture()
def env(tmp_path, monkeypatch):
    import uuid; CAN["v"] = "CANARY-" + uuid.uuid4().hex          # fresh per test: it exists nowhere in the repo, only in the files this test creates
    monkeypatch.setenv("QT_PRIVATE_DIR", str(tmp_path / "priv")); smp = make_samples.make(tmp_path / "samples", CAN["v"]); return smp

def imp(smp, name, **kw): return ingest_any.import_any(smp / name, as_of=kw.pop("as_of", AS_OF), today=TODAY, **kw)

def test_screener_import_maps_columns_flags_and_errors(env):
    r = imp(env, "sample_screener_export.csv")
    assert r["status"] == "PARTIAL" and r["mapped"] == 4 and r["mapped_by"] == {"ISIN": 4}
    assert any("UNMAPPED" in e and "Unknown Co" in e for e in r["errors"]) and r["unmapped_columns"] == [] and r["missing_columns"] == []
    for f in ("roe", "roce", "debt_to_equity", "interest_coverage", "opm", "npm", "cfo", "fcf", "promoter_pledge", "pe", "pb", "ev_ebitda", "industry_pe", "profit_growth_qtr_yoy"): assert f in r["columns_mapped"], f

def test_missing_columns_reported_not_hidden(env, tmp_path):
    import pandas as pd
    pd.DataFrame({"Name": ["DLF Ltd."], "NSE Code": ["DLF"], "ROE": [10], "Price to Earning": [30]}).to_csv(tmp_path / "thin.csv", index=False)
    r = ingest_any.import_any(tmp_path / "thin.csv", as_of=AS_OF)
    assert "roce" in r["missing_columns"] and r["status"] == "OK"

def test_duplicate_file_and_reimport_is_append_only(env, tmp_path):
    assert imp(env, "sample_screener_export.csv")["inserted"] > 0
    assert imp(env, "sample_screener_export.csv")["status"] == "DUPLICATE_FILE"
    n0 = store.conn().execute("select count(*) from metrics").fetchone()[0]
    import pandas as pd
    d = pd.read_csv(env / "sample_screener_export.csv"); d.loc[0, "Return on equity"] = 12.5; d.to_csv(tmp_path / "updated.csv", index=False)
    r = ingest_any.import_any(tmp_path / "updated.csv", as_of="2026-12-22"); n1 = store.conn().execute("select count(*) from metrics").fetchone()[0]
    assert r["inserted"] > 0 and n1 > n0                                                  # new rows added, none removed
    rows = store.history("DLF", "roe"); assert [x["value_num"] for x in rows][:2] == [12.5, 9.8] or {12.5, 9.8} <= {x["value_num"] for x in rows}
    assert len(list((pathlib.Path(__import__("os").environ["QT_PRIVATE_DIR"]) / "raw").iterdir())) == 2   # both originals preserved

def test_no_asof_means_period_unknown_never_current(env):
    import pandas as pd
    d = pd.read_csv(env / "sample_screener_export.csv").drop(columns=["Last result date"]); p = env / "norez.csv"; d.to_csv(p, index=False)
    r = ingest_any.import_any(p); assert any("no as-of date" in w for w in r["warnings"])
    m = store.latest_metrics("DLF")["DLF"]; assert m["roe"]["period"] == "UNSPECIFIED"
    assert S.metric_status("roe", m["roe"]["data_date"], m["roe"]["period"], TODAY)[0] == "PERIOD_UNKNOWN"

def test_trendlyne_and_events(env):
    assert imp(env, "sample_trendlyne_export.xlsx")["status"] == "OK"; m = store.latest_metrics("LTTS")["LTTS"]
    assert m["durability_score"]["value_num"] == 71 and m["consensus_rating"]["value_text"] == "Buy" and m["consensus_rating"]["permitted_use"].startswith("PRIVATE")
    r = imp(env, "sample_bulk_deals.xlsx"); assert r["status"] == "OK" and r["kind"] == "BULK_DEAL"

def test_broker_reports_dates_ages_pages_and_stale(env):
    h = imp(env, "sample_broker_report.html"); p = imp(env, "sample_broker_report.pdf")
    assert (h["symbol"], h["rating"], h["target"], h["call_status"], h["age_days"]) == ("DLF", "BUY", 880.0, "FRESH", 4)
    assert (p["symbol"], p["rating"], p["call_status"]) == ("LTTS", "HOLD", "STALE") and p["age_days"] == 132
    row = dict(store.conn().execute("select * from broker_reports where symbol='LTTS'").fetchone()); secs = json.loads(row["sections"])
    assert row["pages"] == 3 and {x["page"] for v in secs.values() for x in v} >= {1, 2, 3}
    assert all(len(x["excerpt"].split()) <= 36 for v in secs.values() for x in v)

def test_unmappable_report_rejected_with_clear_error(env, tmp_path):
    p = tmp_path / "x.html"; p.write_text("<html><body><h1>Some Unknown Corp</h1><p>BUY target price Rs 100</p></body></html>")
    r = ingest_any.import_any(p); assert r["status"] == "REJECTED" and "map" in r["errors"][0]

def test_bad_file_rejected(env, tmp_path):
    p = tmp_path / "junk.csv"; p.write_text("a,b\n1,2\n"); assert ingest_any.import_any(p)["status"] == "REJECTED"
    p = tmp_path / "x.docx"; p.write_text("x"); assert ingest_any.import_any(p)["status"] == "REJECTED"

def test_staleness_rules():
    assert S.broker_status("2026-12-10", TODAY) == ("FRESH", 12) and S.broker_status("2026-10-01", TODAY)[0] == "AGING" and S.broker_status("2026-08-12", TODAY)[0] == "STALE" and S.broker_status(None)[0] == "DATE_UNKNOWN"
    assert S.metric_status("roe", "2025-03-31", "2025-03-31", TODAY)[0] == "STALE_PERIOD" and S.metric_status("roe", "2026-10-30", "2026-10-30", TODAY)[0] == "FRESH"
    assert S.metric_status("pe", "2026-12-21", "SNAPSHOT", TODAY)[0] == "CURRENT_SNAPSHOT" and S.metric_status("pe", "2026-11-01", "SNAPSHOT", TODAY)[0] == "STALE_SNAPSHOT"

def test_scorecard_rules(env, monkeypatch):
    for f in ("sample_screener_export.csv", "sample_trendlyne_export.xlsx", "sample_broker_report.html", "sample_broker_report.pdf"): imp(env, f)
    card = scorecard.build(today=TODAY); by = {r["symbol"]: r for r in card["rows"]}; assert len(card["rows"]) == 500
    d, l = by["DLF"], by["LTTS"]
    assert d["C_broker"] is not None and d["C_broker_detail"]["label"] == "POSITIVE" and any("does not validate" in c for c in d["conflicts"])       # broker cannot validate
    assert any("quarterly profit growth is sharply negative" in c for c in d["conflicts"]) and "DETERIORATING_EARNINGS" in d["B_fundamental_detail"]["labels"]
    stale = [c for c in l["C_broker_detail"]["calls"] if c["status"] == "STALE"]; assert stale and all(c["status"] == "STALE" for c in stale)
    assert by["ABB"]["B_fundamental_detail"]["labels"].count("EXCESSIVELY_VALUED") == 1                                            # PE 70 > 1.5 x industry 40
    assert by["ABB"]["C_broker"] is None and by["ABB"]["F_evidence"] < d["F_evidence"]                                               # no data = blank, lower evidence
    assert by["RELIANCE"]["B_fundamental"] is None and by["RELIANCE"]["C_broker"] is None                                            # unknown stays blank, not zero
    for r in card["rows"]: assert r["informational_view"]["status"].startswith("UNVALIDATED")

def test_top3_enrichment_never_changes_engine_selection(env):
    for f in ("sample_screener_export.csv", "sample_broker_report.html"): imp(env, f)
    engine = toppicks.picks()[0]; e = toppicks.enrich(scorecard.build(today=TODAY))
    assert [p["symbol"] for p in e["picks"]] == [x["symbol"] for x in engine][:len(e["picks"])]
    for p, x in zip(e["picks"], engine): assert p["technical"]["stop"] == x["stop"] and p["technical"]["t1"] == x["t1"] and p["engine_status"].startswith("RESEARCH") == (x["status"] != "VALIDATED")

# ---------- news ----------
RSS = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>DLF wins order worth Rs 500 crore, shares jump</title><link>http://ex.test/a</link><description>DLF Ltd. bags order</description><pubDate>Tue, 22 Dec 2026 10:00:00 +0530</pubDate></item>
<item><title>SEBI penalty on L&amp;T Technology Services Ltd. after probe</title><link>http://ex.test/b</link><description>fraud probe, shares fall</description><pubDate>Tue, 22 Dec 2026 09:00:00 +0530</pubDate></item></channel></rss>"""

def test_news_classification_public_export_is_link_only(env, tmp_path):
    feeds = [dict(id="T", publisher="Test Wire", url="x", public_text=False, licence="none")]
    rep = news.refresh(feeds, fetcher=lambda f: RSS, now=dt.datetime(2026, 12, 22, 6, 0, tzinfo=dt.timezone.utc)); assert rep[0]["status"] == "OK" and rep[0]["stored_new"] == 2
    rows = {r["url"]: r for r in news.recent(7, now=dt.datetime(2026, 12, 22, 6, 0, tzinfo=dt.timezone.utc))}
    assert rows["http://ex.test/a"]["symbol"] == "DLF" and rows["http://ex.test/a"]["category"] == "Large orders and contracts" and rows["http://ex.test/a"]["sentiment"] == "Positive"
    assert rows["http://ex.test/b"]["sentiment"] == "Negative" and rows["http://ex.test/b"]["impact"].startswith("HIGH")
    out = tmp_path / "news.json"; news.export_public(out); doc = json.loads(out.read_text())
    assert all("headline" not in i for i in doc["items"]) and all(i["url"] for i in doc["items"]) and "keyword" in doc["note"].lower() or "automated" in doc["note"].lower()
    assert "wins order" not in out.read_text()                                       # no publisher text in the public file

def test_stale_feed_is_ignored(env):
    old = RSS.replace(b"22 Dec 2026", b"23 Apr 2024").replace(b"Tue,", b"Tue,")
    rep = news.refresh([dict(id="OLD", publisher="Old", url="x", public_text=False, licence="")], fetcher=lambda f: old, now=dt.datetime(2026, 12, 22, 6, 0, tzinfo=dt.timezone.utc))
    assert rep[0]["status"] == "FEED_STALE" and store.conn().execute("select count(*) from news").fetchone()[0] == 0

def test_negative_news_raises_conflict(env):
    for f in ("sample_screener_export.csv",): imp(env, f)
    news.refresh([dict(id="T", publisher="Test Wire", url="x", public_text=False, licence="")], fetcher=lambda f: RSS)
    d = {r["symbol"]: r for r in scorecard.build(today=TODAY)["rows"]}
    assert d["LTTS"]["E_news"]["label"] == "HIGH" and any("major negative company/regulatory news" in c for c in d["LTTS"]["conflicts"])
    assert d["DLF"]["E_news"]["label"] == "LOW"

# ---------- public / private separation ----------
PUBLIC_TREES = ["docs", "web"]

def _scan_public():
    hits = []
    for t in PUBLIC_TREES:
        for p in (ROOT / t).rglob("*"):
            if p.is_file() and p.name != "private.html" and p.suffix.lower() in (".html", ".js", ".json", ".csv", ".txt", ".md", ".css"):
                if CAN["v"].encode() in p.read_bytes(): hits.append(str(p))
    return hits

def test_private_data_absent_from_every_public_surface(env, tmp_path):
    for f in ("sample_screener_export.csv", "sample_trendlyne_export.xlsx", "sample_bulk_deals.xlsx", "sample_broker_report.html", "sample_broker_report.pdf"): imp(env, f)
    assert CAN["v"].encode() in (pathlib.Path(__import__("os").environ["QT_PRIVATE_DIR"]) / "research.sqlite").read_bytes()      # the canary really is in the private store
    # 1 public static files (published to the Artifact / GitHub Pages) and the page's own JS
    assert _scan_public() == []
    # 2 the source ZIP: file list AND every byte of every member
    z = package.build(tmp_path / "t.zip", src_only=False)[0]; zf = zipfile.ZipFile(z)
    assert not [n for n in zf.namelist() if "/private/" in n or n.endswith("research.sqlite")]
    assert [n for n in zf.namelist() if CAN["v"].encode() in zf.read(n)] == []
    # 3 the public Flask API (every GET route)
    from qt.server import app
    cl = app.test_client(); bad = []
    for rule in app.url_map.iter_rules():
        if "GET" in rule.methods and not rule.arguments:
            r = cl.get(rule.rule)
            if CAN["v"].encode() in r.data: bad.append(rule.rule)
    assert bad == []
    assert not any("private" in r.rule or "research" in r.rule and "private" in r.rule for r in app.url_map.iter_rules())
    # 4 nothing the public exporters read comes from the private directory
    src = (ROOT / "qt" / "export_static.py").read_text() + (ROOT / "qt" / "server.py").read_text()
    assert "qt.research" not in src and "research.sqlite" not in src and "QT_PRIVATE_DIR" not in src

def test_package_skips_private_folder_even_if_it_exists():
    d = ROOT / "private"; made = not d.exists(); d.mkdir(exist_ok=True); f = d / "zz_test_secret.txt"; f.write_text("x")
    try: assert not [q for q in package.files() if "private" in q.parts]
    finally:
        f.unlink(); 
        if made and not any(d.iterdir()): d.rmdir()

def test_private_routes_are_local_only(env):
    from flask import Flask
    from qt.research import private_api
    app = private_api.register(Flask("t")); c = app.test_client()                          # a throwaway app: the public qt.server.app is never touched
    assert c.get("/private/api/ping", base_url="http://127.0.0.1:8765").status_code == 200
    assert c.get("/private/api/ping", base_url="http://localhost:8765").status_code == 200
    assert c.get("/private/api/imports", base_url="http://evil.example").status_code == 403                  # rebinding / remote host refused
    assert c.get("/private/api/imports", base_url="http://192.168.1.5:8765").status_code == 403
    assert c.post("/private/api/news/refresh", base_url="http://127.0.0.1:8765", headers={"Origin": "http://evil.example"}).status_code in (403, 404, 405)
    assert c.post("/private/api/upload", base_url="http://127.0.0.1:8765", headers={"Origin": "http://evil.example"}).status_code == 403

def test_old_separate_private_server_is_retired():
    import subprocess, sys
    r = subprocess.run([sys.executable, "-m", "qt.research.server"], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode != 0 and "qt.server --private" in r.stderr and not (ROOT / "web" / "private.html").exists()

def test_public_page_contains_no_subscription_provider_data_feeds():
    html = (ROOT / "web" / "index.html").read_text().lower()
    for bad in ("trendlyne.com/api", "screener.in/api", "research.sqlite", "private/", "get-document", "broker research"): assert bad not in html

def test_gitignore_and_launchers():
    assert "private/" in (ROOT / ".gitignore").read_text() and (ROOT / "START_PRIVATE_RESEARCH.bat").exists()
