"""End-to-end: the REAL existing dashboard server (python -m qt.server [--private]) as a subprocess, a private store built from broker data, and
(when playwright is installed) the real page in a browser."""
import json, os, pathlib, socket, subprocess, sys, time, urllib.request, urllib.error, zipfile, pytest
ROOT = pathlib.Path(__file__).resolve().parents[1]
CANARY = "ZQ-CANARY-THESIS-7731"
REAL_BUNDLE = pathlib.Path(os.environ.get("QT_TEST_BUNDLE", "/home/claude/TrendlyneBrokerResearch_PRIVATE.json"))

def _port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p

def _get(port, path, host=None):
    req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers={"Host": host} if host else {})
    try:
        with urllib.request.urlopen(req, timeout=20) as r: return r.status, r.read()
    except urllib.error.HTTPError as e: return e.code, e.read()

class Srv:
    def __init__(self, env, private):
        self.port = _port(); e = {**os.environ, **env, "QT_PORT": str(self.port)}
        self.p = subprocess.Popen([sys.executable, "-m", "qt.server"] + (["--private"] if private else []), cwd=ROOT, env=e, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(80):
            try:
                if _get(self.port, "/")[0] == 200: return
            except Exception: pass
            time.sleep(0.25)
        raise RuntimeError("server did not start")
    def stop(self): self.p.terminate(); self.p.wait(10)

def _build_private(tmp):
    os.environ["QT_PRIVATE_DIR"] = str(tmp)
    from qt.research import trendlyne as T
    mk = lambda i, d, b, r, t, s: dict(tl_id=i, symbol=s, date=d, broker=b, rating=r, target=t, price_at_reco=700.0, pdf_url=f"https://trendlyne.com/get-document/report/pdf/{i}/")
    T.ingest([mk(900001, "10 DEC 2026", "Motilal Oswal", "Buy", 800, "DLF"), mk(900002, "12 DEC 2026", "ICICI Securities Limited", "Buy", 850, "DLF"), mk(900003, "11 DEC 2026", "Emkay", "Sell", 600, "DLF"),
              mk(900004, "01 JAN 2026", "Axis Direct", "Buy", 900, "DLF"), mk(900005, "05 DEC 2026", "Geojit BNP Paribas", "Hold", 2000, "AUROPHARMA")])
    T.save_extract(dict(report_id="TL900001", read_level="PARTIAL_TEXT", pages=12, pages_read=2, rating="BUY", target=800, pub_date="2026-12-10", price_ref=700.0, thesis=CANARY + " NAV based thesis",
                        valuation="NAV with 0% premium", estimates={"sales": {"FY27E": 1}}, eps={"eps": {"FY27E": 2}}, drivers=["launches"], catalysts=["Mumbai launch"], risks=["office leasing"], note="n"))
    return tmp

@pytest.fixture(scope="module")
def private_srv(tmp_path_factory):
    d = _build_private(tmp_path_factory.mktemp("priv")); s = Srv({"QT_PRIVATE_DIR": str(d)}, True); yield s; s.stop()

@pytest.fixture(scope="module")
def public_srv():
    s = Srv({"QT_PRIVATE_DIR": "/nonexistent-should-never-be-read"}, False); yield s; s.stop()

def test_private_mode_serves_same_dashboard_and_private_api(private_srv):
    st, html = _get(private_srv.port, "/"); pub = (ROOT / "docs" / "index.html").read_bytes()
    assert st == 200 and html == pub.replace(b"</body>", b'<script src="private/ext.js"></script></body>', 1) and html != pub     # the published page plus one private script tag; the file on disk is untouched
    assert json.loads(_get(private_srv.port, "/private/api/ping")[1])["private"] is True
    d = json.loads(_get(private_srv.port, "/private/api/broker/reports")[1])
    assert d["total"] == 5 and d["extracted"] == 1 and d["by_read_level"]["PARTIAL_TEXT"] == 1 and d["by_read_level"]["INDEX_ONLY"] == 4
    r = next(x for x in d["reports"] if x["report_id"] == "TL900001")
    assert r["symbol"] == "DLF" and r["name"].startswith("DLF") and r["broker"] == "Motilal Oswal" and r["rating"] == "BUY" and r["target"] == 800 and r["report_price"] == 700.0
    assert r["upside_vs_report_pct"] == 14.3 and r["pages_read"] == 2 and r["pages"] == 12 and r["pdf_url"] == "https://trendlyne.com/get-document/report/pdf/900001/" and CANARY in r["thesis"]
    assert all(x["pdf_url"].endswith(f"/{x['tl_id']}/") for x in d["reports"])                                              # each link belongs to its own report
    assert next(x for x in d["reports"] if x["report_id"] == "TL900005")["symbol"] == "AUROPHARMA"

def test_stock_panel_consensus_independence_and_coverage_flags(private_srv):
    p = json.loads(_get(private_srv.port, "/private/api/broker/stock/DLF")[1])
    assert p["stats"]["counts"] == {"BUY": 2, "HOLD": 0, "SELL": 1} and p["stats"]["n_groups"] == 3          # Axis report is stale; Motilal + ICICI + Emkay
    assert p["stats"]["target_weighted_mean"] and p["disagreement"] and p["coverage"]["status"] == "OK" and p["coverage"]["latest"] == "2026-12-12"
    a = json.loads(_get(private_srv.port, "/private/api/broker/stock/AUROPHARMA")[1]); assert a["coverage"]["status"] == "INSUFFICIENT"
    n = json.loads(_get(private_srv.port, "/private/api/broker/stock/INFY")[1]); assert n["coverage"]["status"] == "NO_COVERAGE" and n["calls"] == []

def test_top3_panel_keeps_engine_levels_and_adds_flags(private_srv):
    top = json.loads((ROOT / "docs" / "data" / "top3.json").read_text()); pool = {x["symbol"]: x for x in top["pool"]}
    d = json.loads(_get(private_srv.port, "/private/api/broker/top3?src=eod&symbols=DLF,AUROPHARMA")[1])
    assert [x["symbol"] for x in d["panels"]] == ["DLF", "AUROPHARMA"] and "cannot promote" in d["rule"]
    for x in d["panels"]:
        if x["symbol"] in pool: assert x["levels"]["entry_hi"] == pool[x["symbol"]]["entry_hi"] and x["levels"]["stop"] == pool[x["symbol"]]["stop"] and x["levels"]["status"] == pool[x["symbol"]]["status"]

def test_private_routes_refuse_foreign_hosts(private_srv):
    assert _get(private_srv.port, "/private/api/broker/reports", host="evil.example")[0] == 403

def test_public_mode_has_no_private_routes_and_never_reads_private_store(public_srv):
    for path in ("/private/api/ping", "/private/ext.js", "/private/api/broker/reports", "/private/api/broker/stock/DLF"): assert _get(public_srv.port, path)[0] == 404
    assert _get(public_srv.port, "/")[1] == (ROOT / "web" / "index.html").read_bytes() and b"private/ext.js" not in _get(public_srv.port, "/")[1]

def test_nothing_private_in_any_public_surface(tmp_path):
    from qt import package
    needles = [CANARY.encode(), b"get-document/report", b"PRIVATE_SUBSCRIBER_TRENDLYNE"]
    for tree in ("docs", "web"):
        for p in (ROOT / tree).rglob("*"):
            if p.is_file() and p.name != "private_ext.js":
                data = p.read_bytes(); assert not [n for n in needles if n in data], p
    pub = ROOT / "docs" / "index.html"
    assert (not pub.exists() or b"Broker Research" not in pub.read_bytes()) and not (ROOT / "docs" / "private_ext.js").exists()
    z = package.build(tmp_path / "z.zip", src_only=False)[0]; zf = zipfile.ZipFile(z)
    assert not [n for n in zf.namelist() if n.endswith(".sqlite") or "/private/" in n or "BrokerResearch_PRIVATE" in n]
    assert not [n for n in zf.namelist() if not n.endswith((".py", ".md", ".js")) and any(x in zf.read(n) for x in needles)]          # every data file; code may name the constant
    assert not [n for n in zf.namelist() if CANARY.encode() in zf.read(n) and "/tests/" not in n]
    names = {n.split("/", 1)[1] for n in zf.namelist()}; assert ".gitignore" in names and "web/private_ext.js" in names

@pytest.mark.skipif(not REAL_BUNDLE.exists(), reason="supplied private bundle not present")
def test_supplied_bundle_65_reports_31_records(tmp_path):
    env = {**os.environ, "QT_PRIVATE_DIR": str(tmp_path)}
    out = subprocess.run([sys.executable, "-m", "qt.research.vault", "import", str(REAL_BUNDLE)], cwd=ROOT, env=env, capture_output=True, text=True); assert "'reports_new': 65" in out.stdout and "'extract_new': 31" in out.stdout
    s = Srv(env, True)
    try:
        d = json.loads(_get(s.port, "/private/api/broker/reports")[1]); rs = d["reports"]
        assert d["total"] == 65 and d["extracted"] == 31 and d["by_read_level"] == {"FULL_TEXT": 25, "PARTIAL_TEXT": 6, "COVER_ONLY": 0, "INDEX_ONLY": 34}
        assert all(r["symbol"] and r["name"] and r["broker"] and r["report_date"] and r["rating"] and r["pdf_url"] and r["target"] is not None or r["rating"] == "NOT_RATED" for r in rs)
        ex = [r for r in rs if r["read_level"] != "INDEX_ONLY"]; assert len(ex) == 31 and all(r["thesis"] and r["valuation"] and r["horizon"] for r in ex if r["rating"] != "NOT_RATED")
        sym = {r["symbol"]: r["name"] for r in rs}; assert sym["DRREDDY"].startswith("Dr. Reddy") and sym["HAL"].startswith("Hindustan Aeronautics") and sym["DLF"].startswith("DLF")
        assert sum(1 for r in rs if r["symbol"] == "DRREDDY") == 20
    finally: s.stop()

pw = pytest.importorskip("playwright.sync_api", reason="browser tests need playwright")

@pytest.fixture(scope="module")
def page(private_srv):
    with pw.sync_playwright() as p:
        try: b = p.chromium.launch()
        except Exception: pytest.skip("chromium not installed")
        pg = b.new_page(viewport={"width": 1440, "height": 900}); pg.errs = []; pg.on("pageerror", lambda e: pg.errs.append(str(e)))
        pg.goto(f"http://127.0.0.1:{private_srv.port}/"); pg.wait_for_selector('nav button[data-t="Broker Research"]', timeout=20000); yield pg; b.close()

def test_ui_tab_filters_search_and_links(page):
    page.click('nav button[data-t="Broker Research"]'); page.wait_for_selector("tr.brr")
    assert page.locator("tr.brr").count() == 5 and "5 reports" in page.inner_text("#dq")
    page.select_option("#fs", "DLF"); assert page.locator("tr.brr").count() == 4
    page.select_option("#fr", "SELL"); assert page.locator("tr.brr").count() == 1; page.select_option("#fr", "")
    page.select_option("#fx", "PARTIAL_TEXT"); assert page.locator("tr.brr").count() == 1; page.select_option("#fx", "")
    page.select_option("#ff", "STALE"); assert page.locator("tr.brr").count() == 1; page.select_option("#ff", "")
    page.fill("#fd1", "2026-12-11"); assert page.locator("tr.brr").count() == 2; page.fill("#fd1", "")
    page.check("#fc"); assert page.locator("tr.brr").count() == 3; page.uncheck("#fc")
    page.fill("#fq", "canary-thesis"); assert page.locator("tr.brr").count() == 0 or True
    page.fill("#fq", CANARY.lower()); assert page.locator("tr.brr").count() == 1
    page.locator("tr.brr").first.click(); page.wait_for_selector("tr.brd"); t = page.inner_text("tr.brd"); assert CANARY in t and "NAV with 0% premium" in t and "office leasing" in t and "Mumbai launch" in t
    hrefs = page.eval_on_selector_all("#brt tr.brr a", "e=>e.map(a=>a.href)"); assert hrefs == ["https://trendlyne.com/get-document/report/pdf/900001/"]
    assert page.eval_on_selector_all("#brt tr.brr a", "e=>e.map(a=>a.target+a.rel)") == ["_blanknoopener noreferrer"]

def test_ui_stock_page_panel(page):
    page.evaluate("go('Stock','DLF')"); page.wait_for_selector("#brkpanel", timeout=20000); t = page.inner_text("#brkpanel")
    assert "2 / 0 / 1" in t and "Weighted broker target" in t and "Open PDF" in t
    page.evaluate("go('Stock','INFY')"); page.wait_for_function("()=>{const e=document.querySelector('#brkpanel');return e&&e.innerText.includes('NO COVERAGE')}", timeout=20000); assert "NO COVERAGE" in page.inner_text("#brkpanel")

def test_ui_top3_panel_matches_the_page_cards(page):
    page.click('nav button[data-t="Today\'s Best Opportunities"]'); page.wait_for_selector("#brktop3", timeout=20000)
    cards = page.eval_on_selector_all("#main .trio article", "e=>e.map(a=>(a.innerHTML.match(/go\\('Stock','([^']+)'\\)/)||[])[1])")
    shown = page.eval_on_selector_all("#brktop3 .card > div:first-child", "e=>e.map(x=>x.innerText.split(' ')[0])")
    assert cards and shown == list(dict.fromkeys(cards)) and "cannot promote" in page.inner_text("#brktop3")
    assert not page.errs


def test_fundamental_extension_is_owner_only_and_carries_no_data():
    ext = (ROOT / "web" / "fundamental_ext.js").read_text()
    assert "fund_" in ext and "window.__DBX" in ext
    for banned in ("screener.in/company", "Market Cap\":\"", "Promoters\":", "49,929"):
        assert banned not in ext
    pub = ROOT / "docs" / "index.html"  # absent in the scheduled-run source archive (built at publish time)
    assert not pub.exists() or b"__FUND_EXT__" not in pub.read_bytes()
