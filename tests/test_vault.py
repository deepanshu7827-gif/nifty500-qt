import datetime as dt, json, subprocess, sys, pathlib, zipfile, pytest
ROOT = pathlib.Path(__file__).resolve().parents[1]
TODAY = dt.date(2026, 12, 22)

def _rows():
    mk = lambda i, d, b, r, t, s="ZZZ": dict(tl_id=i, symbol=s, date=d, broker=b, rating=r, target=t, price_at_reco=100.0, pdf_url=f"https://trendlyne.com/get-document/report/pdf/{i}/")
    return [mk(1, "01 DEC 2026", "ICICI Securities Limited", "Buy", 120), mk(2, "10 DEC 2026", "ICICI Direct", "Buy", 130),
            mk(3, "05 DEC 2026", "Emkay", "Reduce", 80), mk(4, "01 JAN 2026", "Axis Direct", "Buy", 200), mk(5, "12 DEC 2026", "Deven Choksey", "Not Rated", None)]

def _rec(rid, level="FULL_TEXT", **kw):
    return dict(report_id=rid, read_level=level, pages=10, pages_read=4, rating="BUY", target=130, pub_date="2026-12-10", price_ref=100.0, thesis="t", valuation="v",
                estimates={"sales": {"FY27E": 1}}, eps={"eps": {"FY27E": 2}}, drivers=["d"], catalysts=["c"], risks=["r"], note="n", **kw)

@pytest.fixture
def vault(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_PRIVATE_DIR", str(tmp_path / "a"))
    from qt.research import trendlyne as T, vault as V, store
    T.ingest(_rows()); T.save_extract(_rec("TL2")); return T, V, store, tmp_path

def test_every_required_field_is_stored(vault):
    T, V, store, _ = vault
    e = T.get_extract("TL2"); b = store.conn().execute("SELECT * FROM broker_reports WHERE report_id='TL2'").fetchone()
    for k in ("read_level", "pages", "pages_read", "rating", "target", "pub_date", "price_ref", "thesis", "valuation", "estimates", "eps", "drivers", "catalysts", "risks"): assert e[k] is not None, k
    assert b["broker"] == "ICICI Direct" and b["report_date"] == "2026-12-10"
    with pytest.raises(AssertionError): T.save_extract(_rec("TL2", level="MOSTLY_READ"))      # only the four honest labels

def test_survives_restart(vault):
    T, V, store, tmp = vault
    code = "from qt.research import trendlyne as T, vault as V; e=T.get_extract('TL2'); print(e['read_level'], e['pages_read'], V.status()['reports'])"
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env={**__import__('os').environ, "QT_PRIVATE_DIR": str(tmp / "a")}, capture_output=True, text=True).stdout.split()
    assert out == ["FULL_TEXT", "4", "5"]

def test_bundle_round_trip_to_another_machine(vault, monkeypatch):
    T, V, store, tmp = vault
    f, counts = V.export_bundle(tmp / "bundle.json"); assert counts["broker_reports"] == 5 and counts["tl_extract"] == 1
    monkeypatch.setenv("QT_PRIVATE_DIR", str(tmp / "b"))
    n = V.import_bundle(f); assert n["reports_new"] == 5 and n["extract_new"] == 1 and n["meta_new"] == 5
    assert V.import_bundle(f)["reports_new"] == 0                                               # second import adds nothing
    assert T.get_extract("TL2")["thesis"] == "t"
    bad = json.loads(f.read_text()); bad["tables"]["tl_extract"][0]["target"] = 999; (tmp / "bad.json").write_text(json.dumps(bad))
    with pytest.raises(SystemExit): V.import_bundle(tmp / "bad.json")                           # altered file refused

def test_shallower_read_never_overwrites_deeper(vault, monkeypatch):
    T, V, store, tmp = vault
    f, _ = V.export_bundle(tmp / "full.json")
    T.save_extract(_rec("TL3", level="COVER_ONLY")); g, _ = V.export_bundle(tmp / "cover.json")
    monkeypatch.setenv("QT_PRIVATE_DIR", str(tmp / "c")); V.import_bundle(g); V.import_bundle(f)
    assert T.get_extract("TL2")["read_level"] == "FULL_TEXT" and T.get_extract("TL3")["read_level"] == "COVER_ONLY"

def test_extraction_import_refuses_unindexed_and_bad_labels(vault, tmp_path):
    T, V, store, tmp = vault
    d = tmp / "ex"; d.mkdir()
    (d / "TL1.json").write_text(json.dumps(_rec("TL1"))); (d / "TL999.json").write_text(json.dumps(_rec("TL999")))
    (d / "TL3.json").write_text(json.dumps(_rec("TL3", level="GUESSED")))
    r = V.import_extractions(d); assert r["saved"] == 1 and {x[0] for x in r["refused"]} == {"TL999.json", "TL3.json"}

def test_report_open_limits(vault):
    T, V, store, _ = vault
    for i in range(65): assert V.record_open(f"R{i}", "2026-12-22")
    assert not V.record_open("R65", "2026-12-22") and V.quota("2026-12-22")["daily_left"] == 0   # 70/day minus a 5 buffer
    assert V.record_open("R3", "2026-12-22")                                                       # already-opened report is free
    assert V.quota("2026-12-23")["daily_left"] == 65 and V.quota("2026-12-23")["monthly_left"] == 295 - 65

def test_broker_view_independence_stale_links_and_flags(vault):
    T, V, store, _ = vault
    from qt.research import scorecard as SC, toppicks as TP
    b = SC.broker_view("ZZZ", 100.0, TODAY, store.conn())
    assert b["stats"]["counts"] == {"BUY": 1, "HOLD": 0, "SELL": 1} and b["stats"]["n_groups"] == 2     # ICICI x2 = one vote; Axis stale; NOT_RATED never votes
    assert {c["status"] for c in b["calls"] if c["broker"] == "Axis Direct"} == {"STALE"}
    assert all(c["pdf_url"].startswith("https://trendlyne.com/get-document/report/pdf/") for c in b["calls"])
    assert b["disagreement"][0].startswith("Current brokers disagree")
    kinds = {h["kind"] for h in TP._highlights(b, dict(entry_hi=140, t2=200))}
    assert {"DIFFERENCE_VS_MODEL", "BROKER_DISAGREEMENT"} <= kinds
    assert TP._vs_targets(b, dict(entry_hi=140, t1=150, t2=200))["t1"]["broker_target_vs_ours_pct"] is not None

def test_negative_consensus_and_downgrade_flags(tmp_path, monkeypatch):
    monkeypatch.setenv("QT_PRIVATE_DIR", str(tmp_path / "n"))
    from qt.research import trendlyne as T, scorecard as SC, toppicks as TP, store
    mk = lambda i, d, b, r, t: dict(tl_id=i, symbol="NEG", date=d, broker=b, rating=r, target=t, price_at_reco=100.0)
    T.ingest([mk(1, "01 NOV 2026", "BrokerA", "Buy", 120), mk(2, "10 DEC 2026", "BrokerA", "Sell", 80), mk(3, "12 DEC 2026", "BrokerB", "Sell", 70)])
    b = SC.broker_view("NEG", 100.0, TODAY, store.conn()); k = {h["kind"] for h in TP._highlights(b, dict(entry_hi=100, t2=130))}
    assert b["label"] == "NEGATIVE" and {"NEGATIVE_CONSENSUS", "RECENT_DOWNGRADE"} <= k

def test_package_has_gitignore_and_never_the_private_vault(vault):
    T, V, store, tmp = vault
    from qt import package
    names = {p.relative_to(package.ROOT).as_posix() for p in package.files()}
    assert ".gitignore" in names and not any(n.startswith("private/") or n.endswith(".sqlite") for n in names)
    assert "private/" in (ROOT / ".gitignore").read_text()
    V.export_bundle(); assert not any("TrendlyneBrokerResearch" in n for n in {p.name for p in package.files()})
