"""Browser tests of the static public dashboard (skipped if playwright/chromium are unavailable). A SYNTHETIC validated trade is injected by
intercepting data/signals.json inside the test only; production data never contains one unless a strategy truly passes all six tests."""
import copy, functools, http.server, json, threading, pytest
from qt import config as C
pw = pytest.importorskip("playwright.sync_api")
DOCS = C.ROOT / "docs"

@pytest.fixture(scope="module")
def site():
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(DOCS))
    h.log_message = lambda *a, **k: None
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h); threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}"; srv.shutdown()

@pytest.fixture(scope="module")
def browser():
    with pw.sync_playwright() as p:
        try: b = p.chromium.launch()
        except Exception as e: pytest.skip(f"chromium unavailable: {e}")
        yield b; b.close()

def open_page(browser, site, inject=False):
    page = browser.new_page(viewport={"width": 1500, "height": 1000}); errs = []
    page.on("pageerror", lambda e: errs.append(str(e))); page.on("console", lambda m: m.type == "error" and "/status/" not in (m.location.get("url") or "") and errs.append(m.text))
    if inject:
        def fake(route):
            j = json.loads((DOCS / "data" / "signals.json").read_text()); c = copy.deepcopy(next(x for x in j["candidates"] if x["status"] == "RESEARCH"))
            c.update(status="VALIDATED", tier="VALIDATED", actionable=1, pos_pct=8.0, tests_passed=6, tests_failed=[], symbol="TESTCO")
            c["prob"]["t2"] = dict(value=0.11, kind="CONDITIONAL_MODEL_VALIDATED_OOS", pooled_setup_rate=0.1)
            j["candidates"].insert(0, c); j["verdict"] = "TRADE ALLOWED"; j["reasons"] = []
            route.fulfill(content_type="application/json", body=json.dumps(j))
        page.route("**/data/signals.json", fake)
    page.goto(site + "/index.html"); page.wait_for_selector("text=Market condition")
    page.evaluate("go('Opportunities')"); page.wait_for_selector("#legacy .verdict"); return page, errs

def test_todays_best_page_has_three_buckets(browser, site):
    page = browser.new_page(viewport={"width": 1500, "height": 1000}); errs = []
    page.on("pageerror", lambda e: errs.append(str(e))); page.goto(site + "/index.html"); page.wait_for_selector("text=Market condition"); page.click("nav button[data-t=\"Today's Best Opportunities\"]"); page.wait_for_selector("text=HIGH-CONVICTION RESEARCH")
    assert page.inner_text("nav button.on") == "Today's Best Opportunities"; b = page.inner_text("#main")
    for s in ("1 · Validated trades", "2 · High-conviction research candidates", "UNVALIDATED", "ZERO ALLOCATION", "Next best ranked stocks", "3 · Avoid and weak setups", "Portfolio scenarios", "Stop-loss", "View full research"): assert s.lower() in b.lower(), s
    assert b.index("1 · Validated") < b.index("2 · High-conviction") < b.index("3 · Avoid"); assert not errs, errs

def test_opportunities_tab_still_shows_no_trade(browser, site):
    page, errs = open_page(browser, site)
    assert page.is_visible("#legacy .verdict")
    page.wait_for_selector("#legacy .verdict"); body = page.inner_text("#main")
    assert "Top trading opportunities" in body and "NO VALIDATED TRADES" in body and "TOP RESEARCH / PAPER CANDIDATES" in body and "ZERO ALLOCATION" in body and "WIDE STOP-LOSS" in body and "PORTFOLIO RISK" in body
    assert body.index("Top trading opportunities") < body.index("TOP RESEARCH") < body.index("Backtest of how you invest") < body.index("All of today's signals")      # most important first
    assert "None. NO TRADE." in body and "Research and paper-trading candidates" in body and "UNVALIDATED" in body
    assert page.eval_on_selector_all("#legacy #t tbody tr", "e => e.length") > 0 and errs == []

def test_top_cards_show_downside_targets_gap_risk_and_respect_the_stop_limit(browser, site):
    page, errs = open_page(browser, site); page.wait_for_selector("#secB .card[style*='border-left']")
    cards = page.query_selector_all("#secB .card[style*='border-left']"); assert 1 <= len(cards) <= 3
    for c in cards:
        t = c.inner_text()
        for needle in ("PAPER", "Entry", "Stop-loss", "from entry", "Technical rating (not a probability)", "T1", "T2", "T3", "Reward : risk", "GAP RISK", "Gap risk", "ZERO allocation", "Statistical confidence"): assert needle in t or needle.lower() in t.lower(), needle
        import re; d = float(re.search(r"−([0-9.]+)%\s*from entry", t).group(1)); assert d <= 5.0
    page.fill("#ms", "20"); page.wait_for_timeout(200)
    page.fill("#ms", "1"); page.wait_for_timeout(200); assert "No research candidate passes the filters" in page.inner_text("#secB")
    assert errs == []

def test_validated_card_shows_every_required_field(browser, site):
    page, errs = open_page(browser, site, inject=True); page.wait_for_selector("text=TESTCO")
    card = page.inner_text("#legacy .card[style*='border-left']")
    for needle in ("BUY", "TESTCO", "Entry", "Stop-loss", "Suggested allocation", "8.0%", "T1", "T2", "T3", "Chance of touching it", "uncalibrated",   # T1 stays uncalibrated
                   "11.0%", "Holding period", "sessions", "1 : 1.5 / 2.5 / 4", "6/6 tests", "net expectancy", "different from target probability"):
        assert needle.lower() in card.lower(), needle
    page.wait_for_selector("#legacy .verdict .big"); assert "ACTIONABLE TRADE" in page.inner_text("#legacy .verdict .big") and "None. NO TRADE." not in page.inner_text("#legacy")
    assert errs == []

def test_leaderboard_lists_all_nine_with_required_columns(browser, site):
    page, errs = open_page(browser, site); page.click("nav button[data-t='Strategy Performance']"); page.wait_for_selector("#lb tbody tr")
    assert page.eval_on_selector_all("#lb tbody tr", "e => e.length") == 9
    head = page.inner_text("#lb thead")
    for h in ("Net exp. R", "PF", "Win %", "Discovery R", "Holdout R", "Family-wise p", "@2× costs", "@3× costs", "Tests"): assert h in head, h
    assert errs == []

def test_accuracy_tab_loads_backtest_json_statically(browser, site):
    page, errs = open_page(browser, site); page.click("nav button[data-t='Signal Accuracy']"); page.wait_for_selector("text=Setup statistics"); assert errs == []

def test_screener_keeps_all_500(browser, site):
    page, errs = open_page(browser, site); page.click("nav button[data-t='Nifty 500 Screener']"); page.wait_for_selector("#t tbody tr"); page.wait_for_timeout(300)
    assert "500 of 500" in page.inner_text("#cnt") and errs == []

def test_gap_risk_section_stressed_sizing_and_estimate_wording(browser, site):
    page, errs = open_page(browser, site); page.wait_for_selector("#secG h2")
    g = page.inner_text("#secG"); assert "HIGH GAP-RISK / EXCLUDED" in g and "estimate" in g.lower() and "not a maximum possible loss" in g
    for c in page.query_selector_all("#secB .card[style*='border-left']"):
        t = c.inner_text(); assert "sized on stressed risk" in t and "Gap-stress estimate" in t
    page.fill("#mg", "1"); page.wait_for_timeout(200); assert "No research candidate passes the filters" in page.inner_text("#secB") and "gap stress" in page.inner_text("#secB")   # a 1% gap limit removes every candidate
    page.fill("#mg", "50"); page.wait_for_timeout(200); assert len(page.query_selector_all("#secB .card[style*='border-left']")) >= 1
    assert "selection-v2" in page.inner_text("#secT") and "0% on idle cash" in page.inner_text("#secT") and "assumption" in page.inner_text("#secT") and errs == []

def test_ten_sections_footer_and_copyright(browser, site):
    page = browser.new_page(viewport={"width": 1500, "height": 1000}); errs = []
    page.on("pageerror", lambda e: errs.append(str(e))); page.goto(site + "/index.html"); page.wait_for_selector("text=Market condition")
    names = [b.get_attribute("data-t") for b in page.query_selector_all("nav button")]; groups = [g.inner_text().lower() for g in page.query_selector_all("nav .ng")]; assert groups == ["market", "stock research", "trading", "performance"], groups
    assert names == ["Market Overview", "Sector Heatmap", "Live Market Monitor", "Market News", "Nifty 500 Screener", "Top 10 Stock Rankings", "Individual Stock Research", "Today's Best Opportunities", "Portfolio and Risk", "Research Track Record", "Signal Accuracy", "Strategy Performance"]
    assert "© 2026 Deepanshu. All rights reserved." in page.inner_text("footer") and "Created and owned by Deepanshu" in page.inner_text("footer")
    for n in names:
        page.click(f"nav button[data-t=\"{n}\"]"); page.wait_for_timeout(1200); assert "could not load its data" not in page.inner_text("#main"), n
    page.click("nav button[data-t='Live Market Monitor']"); page.wait_for_selector("text=Second-by-second is not available")
    assert not errs

def test_track_record_page_is_honest_and_opens_a_detail_chart(browser, site):
    page, errs = browser.new_page(viewport={"width": 1366, "height": 800}), []
    page.on("pageerror", lambda e: errs.append(str(e))); page.goto(site + "/index.html"); page.wait_for_selector("text=Market condition")
    page.click('nav button[data-t="Research Track Record"]'); page.wait_for_selector("#trbody .card")
    t = page.inner_text("#main")
    page.click("#trtab button[data-t=\"Statistics\"]"); page.wait_for_timeout(500); t = page.inner_text("#main"); tl = t.lower()
    for s in ("hypothetical paper research", "not account performance", "not a validated strategy result", "hash chain intact", "no observations yet (n=0)", "small samples are not evidence"): assert s in tl, s
    assert "Win rate" in t and "Not shown" in t            # no win rate on a tiny closed sample
    page.click('#trtab button[data-t="Recommendations"]'); page.wait_for_selector("#trtbl tr.cl"); n = page.locator("#trtbl tr.cl").count(); assert n >= 100
    page.fill("#fq", "ACE"); assert 0 < page.locator("#trtbl tr.cl").count() < n
    page.locator("#trtbl tr.cl").first.click(); page.wait_for_selector("#trch canvas")
    d = page.inner_text("#trbody")
    for s in ("Original recommendation (never edited)", "Hypothetical paper trade", "Stock performance since recommendation", "NOT_CAPTURED"): assert s.lower() in d.lower(), s
    assert errs == []

def test_paper_entry_condition_is_never_shown_as_a_recommendation(browser, site):
    page = browser.new_page(viewport={"width": 1500, "height": 1000}); page.goto(site + "/index.html"); page.wait_for_selector("text=Market condition")
    page.evaluate("go('Live Market Monitor')"); page.wait_for_timeout(1500); t = page.inner_text("#main")
    assert "READY TO ENTER" not in t
    if "PAPER ENTRY CONDITION MET" in t: assert "RESEARCH ONLY" in t and "ALLOCATION 0" in t
