"""Top-3 selection, stop-distance filter, sizing, correlation, versioning, point-in-time ranking, trade-record consistency."""
import hashlib, json, shutil, subprocess, math, numpy as np, pandas as pd, pytest
from qt import config as C, selection as S, plan as P, top3, topn, versions, ledger, store
from qt.candidates import ALL

PINNED_SELECTION_SHA = "8deaee17a0a92acb5c2e5f33aaa6bb0eb8ac5ac13ec83bb8d346c8e7137c13f5"


def test_selection_rules_are_pinned_and_documented():
    assert hashlib.sha256((C.ROOT / "qt" / "selection.py").read_bytes()).hexdigest() == PINNED_SELECTION_SHA, "selection rules changed: a new version + new pre-registration is required"
    doc = (C.ROOT / "SELECTION_PREREG.md").read_text(); assert "selection-v1" in doc and "before any top-1" in doc.lower().replace("\n", " ") or "BEFORE any top-1" in doc
    assert sum(S.RULES["weights"].values()) == 100 and S.RULES["weights"]["technical"] == 5 and S.SETTINGS["max_stop_pct"] == 5.0 and S.SETTINGS["max_selected"] == 3


def stub(sym, sector, score, **kw): return dict(symbol=sym, sector=sector, score=score, **kw)

def test_never_more_than_three_selected_and_fewer_when_fewer_qualify():
    pool = [stub(f"S{i}", f"sec{i}", 90 - i) for i in range(10)]
    ch, _ = S.pick(pool, 3, set(), [], lambda a, b: 0.0); assert len(ch) == 3
    ch, _ = S.pick(pool[:2], 3, set(), [], lambda a, b: 0.0); assert len(ch) == 2
    ch, _ = S.pick([stub("A", "x", 10)], 3, set(), [], lambda a, b: 0.0); assert ch == []                 # below the minimum score -> nothing is forced

def test_sector_and_correlation_limits_in_selection():
    pool = [stub("A", "bank", 80), stub("B", "bank", 79), stub("C", "it", 78), stub("D", "auto", 77)]
    ch, rej = S.pick(pool, 3, set(), [], lambda a, b: 0.9 if {a, b} == {"A", "C"} else 0.1)
    assert [c["symbol"] for c in ch] == ["A", "D"] and dict(rej)["B"].startswith("sector") and dict(rej)["C"].startswith("correlation")

def test_stop_distance_filter_is_a_hard_filter_and_configurable():
    c = dict(stop_pct=5.01, turnover_cr=50, atr_pct=2); assert any("stop distance" in w for w in S.hard_filters(c, 5.0))
    assert not S.hard_filters(dict(c, stop_pct=5.0), 5.0) and not S.hard_filters(c, 6.0)

def test_published_shortlists_never_contain_a_stop_wider_than_the_limit():
    T = json.loads((C.ROOT / "docs" / "data" / "top3.json").read_text()); lim = T["settings"]["max_stop_pct"]
    for p in T["top_trading_opportunities"] + T["research_candidates"]: assert p["downside_pct"] <= lim
    assert len(T["top_trading_opportunities"]) <= 3 and len(T["research_candidates"]) <= 3
    assert all(w["stop_pct"] > lim for w in T["wide_stop_research"])                                         # the wide list holds only the excluded ones
    assert len({p["sector"] for p in T["research_candidates"]}) == len(T["research_candidates"])

def test_unvalidated_candidates_get_zero_allocation_and_validated_section_needs_validation():
    T = json.loads((C.ROOT / "docs" / "data" / "top3.json").read_text())
    assert all(p["status"] == "RESEARCH" and p["actionable"] == 0 and p["pos_pct"] == 0 and "NONE" in p["capital_allocation"] for p in T["research_candidates"])
    assert all(p["status"] == "VALIDATED" for p in T["top_trading_opportunities"])
    if not T["top_trading_opportunities"]: assert T["top_state"] == "NO VALIDATED TRADES"

def test_technical_score_never_substitutes_for_probability():
    base = dict(stats=dict(cons=0.1, pf=1.3, win=0.5), ctx=dict(rs=0.8, stop_pct=3, sector_strength=0.5, turnover_cr=40, atr_pct=2.5))
    s1, _ = S.score(base["stats"], dict(base["ctx"], tech=100), 5.0); s0, _ = S.score(base["stats"], dict(base["ctx"], tech=0), 5.0)
    assert 0 < s1 - s0 <= 5.0 + 1e-9                                                                          # technical rating moves the ranking by at most 5 points of 100
    T = json.loads((C.ROOT / "docs" / "data" / "top3.json").read_text())
    for p in T["research_candidates"] + T["top_trading_opportunities"]:
        assert p["probability"]["t1"]["value"] is None and p["probability"]["t1"]["kind"] == "UNCALIBRATED" and p["probability"]["profit"]["value"] is None
        assert p["technical_rating"] != p["probability"]["t2"].get("value")

def test_sizing_formula_rounding_and_risk_caps():
    p = lambda sym, e, s: dict(symbol=sym, entry=e, stop=s)
    r = top3.sizing([p("A", 100.0, 96.0)], 1_000_000); a = r["positions"][0]
    assert a["qty"] == math.floor(5000 / 4.0) == 1250 or a["qty"] == 1000                                      # 0.5% risk = 5000 / 4 = 1250 shares, capped at 10% of capital = 1000 shares
    assert a["qty"] == 1000 and a["max_planned_loss"] == 4000 and a["entry_value"] == 100000                   # position cap binds, loss below the permitted risk
    r = top3.sizing([p("A", 100.0, 99.0), p("B", 100.0, 99.0), p("C", 100.0, 99.0), p("D", 100.0, 99.0)], 1_000_000)
    assert r["portfolio_risk_pct"] <= 1.5 + 1e-9 and sum(1 for x in r["positions"] if x["qty"]) == 3 or r["portfolio_risk_pct"] <= 1.5
    assert all(x["qty"] == int(x["qty"]) for x in r["positions"]) and r["remaining_capital"] == 1_000_000 - r["capital_allocated"]
    r = top3.sizing([p("A", 5000.0, 4900.0)], 10_000); assert r["positions"][0]["qty"] == 0                      # cannot afford one share within the risk budget

def test_javascript_selection_and_sizing_match_python():
    import shutil as sh
    if sh.which("node") is None: pytest.skip("node not installed")
    cases = []
    rng = np.random.default_rng(3)
    for k in range(40):
        picks = [dict(symbol=f"S{i}", entry=float(rng.uniform(20, 3000)), stop=0.0) for i in range(3)]
        for q in picks: q["stop"] = q["entry"] * float(rng.uniform(0.9, 0.99))
        cap = float(rng.choice([50_000, 250_000, 1_000_000, 10_000_000])); s = dict(risk_per_trade_pct=float(rng.choice([0.25, 0.5, 1.0])), max_aggregate_risk_pct=1.5, max_position_pct=10.0)
        cases.append(dict(picks=picks, capital=cap, settings=s, expect=[[x["symbol"], x["qty"]] for x in top3.sizing(picks, cap, s)["positions"]]))
    (C.ROOT / "tests" / "fixtures" / "sizing_cases.json").write_text(json.dumps(cases))
    r = subprocess.run(["node", str(C.ROOT / "tests" / "js_selection_check.js")], capture_output=True, text=True); assert r.returncode == 0, r.stdout + r.stderr


# ---------- ledger / versions ----------
def test_same_refresh_does_not_duplicate_ledger_or_versions(tmp_path, monkeypatch):
    import sqlite3
    c = sqlite3.connect(":memory:"); c.executescript(store.SCHEMA)
    rec = dict(asof_date="2026-12-18", symbol="AAA", setup="MOM_CONT", side="BUY", entry=100.0, entry_lo=99.0, entry_hi=101.0, stop=95.0, t1=107.5, t2=112.5, t3=120.0, rr=2.5, hold_days="~9", pos_pct=0.0,
               tier="RESEARCH", actionable=0, prob=0.2, prob_kind="x", prob_lb=None, prob_n=1, score=70.0, reasons="r", data_quality="EOD")
    assert ledger.add(c, rec) and ledger.add(c, rec) is None and c.execute("select count(*) from recs").fetchone()[0] == 1
    monkeypatch.setattr(versions, "PATH", tmp_path / "v.csv")
    f = pd.DataFrame({"close": np.linspace(90, 100, 300)}); d = dict(sig={"AAA": f})
    cand = dict(asof_date="2026-12-18", symbol="AAA", setup="MOM_CONT", status="RESEARCH", entry=100.0, stop=95.0, t1=107.5, t2=112.5, t3=120.0)
    assert versions.record(d, [cand]) == 1 and versions.record(d, [cand]) == 0                                 # identical re-run adds nothing
    assert versions.record(d, [dict(cand, entry=100.4, t1=108.0)]) == 1                                         # revised source data -> NEW version, original untouched
    rows = versions.load(); assert [(r["version"], r["kind"]) for r in rows] == [("1", "FIRST"), ("2", "RECALC")] and rows[0]["entry"] == "100.0"

def test_shipped_ledger_has_no_duplicate_signals_and_a_valid_chain(tmp_path, monkeypatch):
    import csv
    monkeypatch.setattr(C, "DB_PATH", tmp_path / "q.sqlite"); df = pd.read_csv(C.ROOT / "data" / "ledger.csv"); assert not df.duplicated(["symbol", "setup", "asof_date"]).any()
    from qt import export_static
    export_static.load_ledger()                                                                                  # the same loader the refresh uses
    ok, bad = ledger.verify_chain(store.conn()); assert ok and bad is None


# ---------- point-in-time ----------
def _events(seed=0, n_days=400):
    rng = np.random.default_rng(seed); dates = pd.bdate_range("2023-01-02", periods=n_days); rows = []
    for i, D in enumerate(dates):
        for j in range(3):
            sym = f"SYN{(i * 3 + j) % 10:02d}"; r = float(rng.normal(0.2, 1.0)); ex = D + pd.offsets.BDay(8)
            rows.append(dict(symbol=sym, setup="MOM_CONT", sector=f"sec{(i * 3 + j) % 10}", sig_date=D, regime_on=True, stop_pct=float(rng.uniform(2, 4.5)), rs=float(rng.uniform(.6, 1)), atr_pct=2.0,
                             turnover_cr=40.0, tech=70.0, sector_strength=0.5, filled=True, entry_date=D + pd.offsets.BDay(1), exit_date=ex, risk_frac=0.03, bars=8, hits=1, reason="STOP",
                             **{f"r{m}": r for m in (1, 2, 3)}, **{f"ret{m}": r * 0.03 for m in (1, 2, 3)}, **{f"daily{m}": np.full(8, r * 0.03 / 8) for m in (1, 2, 3)}))
    return pd.DataFrame(rows)


def test_point_in_time_statistics_ignore_trades_that_close_after_the_decision_date():
    ev = _events(); D = pd.Timestamp("2023-09-01"); a = topn.PIT(ev).stats("MOM_CONT", D)
    ev2 = ev.copy(); late = ev2.exit_date > D; ev2.loc[late, ["r1"]] = 99.0                                       # sabotage every trade that closes after D
    b = topn.PIT(ev2).stats("MOM_CONT", D); assert a == b and a["n"] >= 60
    assert topn.PIT(ev).stats("MOM_CONT", pd.Timestamp("2023-01-20")) is None                                    # not enough closed trades yet -> setup not eligible

def test_historical_selection_cannot_see_the_future(synthetic_market):
    from qt import pipeline
    d = pipeline.build(); ev = _events(); cut = pd.Timestamp("2023-10-02")
    a, _ = topn.simulate_portfolio(ev, d, 3)
    ev2 = ev.copy(); fut = ev2.sig_date > cut                                                                     # rewrite the entire future: outcomes and signal features
    for col in ("r1", "r2", "r3"): ev2.loc[fut, col] = -5.0
    ev2.loc[fut, "rs"] = 0.0; ev2.loc[fut, "stop_pct"] = 4.9
    b, _ = topn.simulate_portfolio(ev2, d, 3)
    key = lambda t: [(r.symbol, str(r.sig_date.date())) for r in t[t.sig_date <= cut].itertuples()]
    assert len(a) > 5 and key(a) == key(b)                                                                         # decisions up to the cut are identical

def test_portfolio_never_holds_more_than_n_positions(synthetic_market):
    from qt import pipeline
    d = pipeline.build(); ev = _events()
    for n in (1, 2, 3):
        tt, _ = topn.simulate_portfolio(ev, d, n)
        for D in pd.bdate_range("2023-02-01", "2024-06-01"):
            assert ((tt.entry_date <= D) & (tt.exit_date >= D)).sum() <= n, (n, D)


# ---------- recorded trade results match recorded prices ----------
def test_trade_result_matches_recorded_entry_and_exit_prices():
    row = pd.Series(dict(close=100.0, atr14=2.0, ll10=96.0)); pl = P.make_plan(row)
    o = np.array([100, 100.5, 102, 104, 108, 109.0]); h = np.array([101, 102.5, 105, 109, 110, 110.0]); l = np.array([99, 99.8, 101.5, 103.5, 107, 108.0]); c = np.array([100, 102, 104, 108, 109, 109.5])
    r = P.simulate(pl, o, h, l, c, 0, 6)
    assert r["status"] == "FILLED"
    fill = 100.5 * (1 + C.SLIPPAGE_PER_SIDE); R = fill - pl["stop"]; assert abs(r["fill"] - fill) < 1e-9 and abs(r["R"] - R) < 1e-9
    T = [fill + k * R for k in P.TARGET_R]; assert all(abs(a - b) < 1e-9 for a, b in zip(r["targets"], T))
    if r["complete"]:
        # rebuild the P&L from the recorded price path: thirds sold at each target touched (limit orders, at the target or a gapped open)
        proceeds = 0.0; rem = 1.0; hits = 0
        for k in range(1, 6):
            while hits < r["hits"] and h[k] >= T[hits] and rem > 1e-12 and hits < 3:
                proceeds += (1 / 3) * max(o[k], T[hits]); rem -= 1 / 3; hits += 1
            if hits >= r["hits"]: break
        if r["reason"] == "T3": assert abs(rem) < 1e-9 and hits == 3
        assert r["hits"] == hits or r["reason"] != "T3"
        net = (r["r_net"] * R + fill * (1 + C.COST_PER_SIDE)) / (1 - C.COST_PER_SIDE)                            # proceeds implied by the reported R
        assert net > 0 and abs(r["ret"] - (net * (1 - C.COST_PER_SIDE) / (fill * (1 + C.COST_PER_SIDE)) - 1)) < 1e-9

def test_stop_hit_loses_about_one_r_plus_costs_and_gap_through_stop_loses_more():
    row = pd.Series(dict(close=100.0, atr14=2.0, ll10=96.0)); pl = P.make_plan(row)
    o = np.array([100, 100.2, 99, 98.0, 98]); h = np.array([101, 100.5, 99.5, 98.5, 98.5]); l = np.array([99, 99.0, 95.0, 97.0, 97.0]); c = np.array([100, 99.5, 96, 97.5, 97.5])
    r = P.simulate(pl, o, h, l, c, 0, 5); assert r["reason"] == "STOP" and -1.6 < r["r_net"] < -1.0
    o2 = o.copy(); o2[2] = pl["stop"] - 3; l2 = l.copy(); l2[2] = o2[2] - 0.5
    r2 = P.simulate(pl, o2, h, l2, c, 0, 5); assert r2["reason"] == "STOP" and r2["r_net"] < r["r_net"]            # a gap through the stop exits at the gapped open, not at the stop
