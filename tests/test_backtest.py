import numpy as np, pandas as pd, pytest
from qt import backtest as B, config as C
from qt.signals import SETUPS

def frame(n=60, signals=(), px=100.0, opens=None):
    idx = pd.bdate_range("2024-01-02", periods=n)
    o = np.full(n, px); 
    for k, v in (opens or {}).items(): o[k] = v
    f = pd.DataFrame({"open": o, "high": np.maximum(o, px) + 1, "low": np.minimum(o, px) - 1, "close": np.full(n, px)}, index=idx)
    for s in SETUPS: f[s] = False
    for i in signals: f.iloc[i, f.columns.get_loc("BREAKOUT")] = True
    f["atr14"] = 2.0; f["ll10"] = 97.0; f["score"] = 70.0; f["rs_rank"] = 0.9
    return f

def run(f):
    reg = np.ones(len(f), bool); return B.trades_from_frame(f, "T", "Sec", reg, pd.Timestamp("2000-01-01"))

def test_complete_trade_is_recorded_and_open_trade_is_censored_not_counted():
    rows, cnt = run(frame(signals=(10, 55)))       # signal 55: entry bar 56, 20-bar window needs bar 75 but data ends at 59
    assert len(rows) == 1 and rows[0]["reason"] == "TIME"
    assert cnt["signals"] == 2 and cnt["censored"] == 1 and cnt["no_fill"] == 0
    assert all(np.isfinite(r["r"]) for r in rows)

def test_signal_on_last_bar_is_pending_and_not_a_trade():
    rows, cnt = run(frame(n=40, signals=(39,))); assert rows == [] and cnt["pending"] == 1

def test_gap_outside_entry_range_is_a_no_fill_not_a_trade():
    rows, cnt = run(frame(signals=(10,), opens={11: 110.0})); assert rows == [] and cnt["no_fill"] == 1

def test_no_overlapping_signals_on_the_same_stock():
    rows, cnt = run(frame(signals=(10, 15, 25)))    # 15 is within 10 bars of the filled signal at 10 -> skipped; 25 is allowed
    assert [r["sig_date"] for r in rows] == [frame().index[10], frame().index[25]]

def test_trade_dates_are_ordered_and_stats_are_net_of_costs():
    rows, _ = run(frame(signals=(10,))); r = rows[0]
    assert r["sig_date"] < r["entry_date"] <= r["exit_date"] and r["r"] < r["r_gross"]            # costs reduce R

def mk_trades(n, rfun, gap=5, setup="BREAKOUT", hits=None):
    d0 = pd.Timestamp("2020-01-01"); rows = []
    for i in range(n):
        e = d0 + pd.Timedelta(days=gap * i); rows.append(dict(setup=setup, regime_on=True, entry_date=e, exit_date=e + pd.Timedelta(days=gap - 1), r=rfun(i),
                                                              hits=0 if hits is None else hits(i), week=str(e.to_period("W")), score=50.0, sector="S", risk_frac=0.05, bars=5, r_gross=rfun(i), reason="STOP" if (hits is None or hits(i) == 0) else "T1"))
    return pd.DataFrame(rows)

def test_walk_forward_gate_uses_only_trades_closed_before_entry():
    t = mk_trades(200, lambda i: -0.5 if i < 100 else 1.0)
    g = B.walk_forward_gate(t)
    assert not g[70] and not g[150] and g[190] and not g[:60].any()                # before 60 closed trades -> never allowed

def test_walk_forward_gate_is_not_affected_by_future_outcomes():
    t = mk_trades(200, lambda i: -0.5 if i < 100 else 1.0); g1 = B.walk_forward_gate(t)
    t2 = t.copy(); t2.loc[160:, "r"] = -9.0; g2 = B.walk_forward_gate(t2)
    assert (g1[:161] == g2[:161]).all()                                              # trades 0..160 cannot see trades >=160's results

def test_gate_excludes_a_trade_that_exits_on_the_same_day_another_enters():
    t = mk_trades(3, lambda i: 1.0, gap=5); t.loc[1, "entry_date"] = t.loc[0, "exit_date"]; t.loc[1, "exit_date"] = t.loc[1, "entry_date"] + pd.Timedelta(days=4)
    t.loc[2, "entry_date"] = t.loc[1, "exit_date"] + pd.Timedelta(days=1); t.loc[2, "exit_date"] = t.loc[2, "entry_date"] + pd.Timedelta(days=4)
    g = B.walk_forward_gate(t, min_n=1)
    assert (not g[0]) and (not g[1]) and g[2]        # trade 1 enters the day trade 0 exits: trade 0 is NOT yet closed strictly before entry

def test_bootstrap_is_deterministic_and_conservative():
    r = np.random.default_rng(3).normal(0.1, 1, 400); w = np.repeat(np.arange(80), 5)
    a = B.block_bootstrap_lb(r, w); b = B.block_bootstrap_lb(r, w)
    assert a == b and a < r.mean()
    assert B.block_bootstrap_lb(np.full(100, 0.3), np.repeat(np.arange(20), 5)) == pytest.approx(0.3)
    assert np.isnan(B.block_bootstrap_lb(np.ones(10), np.arange(10)))                  # too few observations -> no claim

def test_setup_stats_are_internally_consistent():
    t = mk_trades(120, lambda i: 1.5 if i % 4 == 0 else -1.0, hits=lambda i: [0, 0, 1, 2][i % 4]); s = B.setup_stats(t)["BREAKOUT"]
    assert s["n"] == 120 and s["p_t1"] >= s["p_t2"] >= s["p_t3"] and s["win_rate"] == pytest.approx(0.25)
    assert s["mean_r"] == pytest.approx((1.5 - 3.0) / 4) and s["pf"] == pytest.approx(1.5 / 3.0)
    assert s["p_t1_lb"] < s["p_t1"]

def test_metrics_compare_over_the_common_date_range_only():
    idx = pd.bdate_range("2020-01-01", "2023-12-29"); eq = pd.Series(1.0, index=idx)                # strategy never moves
    b_idx = pd.bdate_range("2022-01-03", "2023-12-29"); bench = pd.Series(np.linspace(100, 200, len(b_idx)), index=b_idx)   # TRI-like file covering only 2022-23
    tt = mk_trades(5, lambda i: 0.0); tt["r"] = 0.0
    m, e2, b2 = B.metrics(eq, bench, tt, pd.Series(0.0, index=idx))
    assert m["window"][0] == str(b_idx[0].date()) and m["window"][1] == str(b_idx[-1].date())
    yrs = (b_idx[-1] - b_idx[0]).days / 365.25
    assert m["bench_cagr"] == pytest.approx(2 ** (1 / yrs) - 1, rel=1e-6) and m["cagr"] == pytest.approx(0.0, abs=1e-12)

def sim_trades(n, sectors, entry="2021-03-01", exit_="2021-03-10", rf=0.05):
    rows = []
    for i in range(n):
        rows.append(dict(setup="BREAKOUT", regime_on=True, entry_date=pd.Timestamp(entry), exit_date=pd.Timestamp(exit_), score=100 - i, sector=sectors[i], risk_frac=rf,
                         daily=np.full(5, 0.01), r=1.0, bars=5))
    return pd.DataFrame(rows)

DATES = pd.bdate_range("2021-01-01", "2021-12-31")

def test_portfolio_sim_enforces_sector_cap():
    t = sim_trades(6, ["Banks"] * 6)                               # w_risk = 0.75/0.05 = 15% -> capped to 10% each; sector cap 30% -> 3 trades
    tt, eq, expo = B.portfolio_sim(t, None, use_gate=False, bench_index=DATES)
    assert len(tt) == 3 and expo.max() == pytest.approx(0.30)

def test_portfolio_sim_enforces_max_positions_and_gross():
    t = sim_trades(12, [f"S{i}" for i in range(12)])
    tt, _, expo = B.portfolio_sim(t, None, use_gate=False, bench_index=DATES); assert len(tt) == C.MAX_OPEN_POSITIONS and expo.max() <= 0.80 + 1e-9
    tt2, _, expo2 = B.portfolio_sim(t, None, use_gate=False, bench_index=DATES, lim=dict(max_gross_pct=50)); assert len(tt2) == 5 and expo2.max() <= 0.50 + 1e-9

def test_portfolio_sim_frees_capacity_after_exits():
    a = sim_trades(3, ["Banks"] * 3, "2021-03-01", "2021-03-05"); b = sim_trades(3, ["Banks"] * 3, "2021-03-08", "2021-03-12")
    tt, _, _ = B.portfolio_sim(pd.concat([a, b], ignore_index=True), None, use_gate=False, bench_index=DATES); assert len(tt) == 6

def test_portfolio_equity_uses_weighted_daily_paths():
    t = sim_trades(1, ["Banks"]); tt, eq, expo = B.portfolio_sim(t, None, use_gate=False, bench_index=DATES)
    assert eq.iloc[-1] == pytest.approx((1 + 0.10 * 0.01) ** 5)     # one 10% position earning +1%/day for 5 days
