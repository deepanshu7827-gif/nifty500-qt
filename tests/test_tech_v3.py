import hashlib, pytest, numpy as np, pandas as pd
from qt import config as C, tech_v3 as T, corrected_bt as CB, benchmark as BM


def _raw(n=700, seed=3):
    rng = np.random.default_rng(seed); r = rng.normal(0.0005, 0.015, n); c = 100 * np.exp(np.cumsum(r)); idx = pd.bdate_range("2019-01-01", periods=n)
    df = pd.DataFrame(dict(open=c * (1 + rng.normal(0, .003, n)), high=c * 1.01, low=c * 0.99, close=c, adj_close=c, volume=rng.integers(1e5, 1e6, n).astype(float)), index=idx)
    df["high"] = df[["open", "close", "high"]].max(axis=1); df["low"] = df[["open", "close", "low"]].min(axis=1); return df


def test_preregistration_is_pinned():
    assert hashlib.sha256((C.ROOT / "PREREG_TECH_V3.md").read_bytes()).hexdigest() == T.PREREG_SHA256, "the pre-registration changed after the test was run: that needs tech-v4"


def test_weights_sum_to_100_and_match_the_preregistration():
    assert sum(T.WEIGHTS.values()) == 100
    txt = (C.ROOT / "PREREG_TECH_V3.md").read_text()
    for w in T.WEIGHTS.values(): assert f"| {w} |" in txt


def test_no_lookahead_features_do_not_change_when_the_future_is_removed():
    raw = _raw(); full = T.stock_frame(raw); cut = T.stock_frame(raw.iloc[:500])
    cols = ["sma50", "sma200", "adx14", "rsi14", "udv", "atr_rank120", "ext21", "dist_hh252", "w_up"]
    a = full.loc[cut.index, cols].iloc[300:].astype(float); b = cut[cols].iloc[300:].astype(float)
    assert np.allclose(a.values, b.values, equal_nan=True)


def test_score_bounds_and_regime_labels():
    F = {f"S{i}": T.stock_frame(_raw(seed=i)) for i in range(8)}; bench = _raw(seed=99).adj_close
    P = T.score_panel(F, bench); s = P["score"].stack()
    assert len(s) > 0 and s.min() >= 0 and s.max() <= 100
    assert set(P["regime"].unique()) <= {"UPTREND", "NEUTRAL", "DOWNTREND", "UNKNOWN"}


def test_slippage_tiers_and_exclusion():
    e = CB.extra_slip(np.array([30e7, 10e7, 3e7, 1e7, np.nan]))
    assert e[0] == 0 and e[1] == 0.0010 and e[2] == 0.0025 and np.isnan(e[3]) and np.isnan(e[4])


@pytest.mark.skipif(not (C.ROOT / 'data' / 'nifty500_tri.csv').exists() or not (C.ROOT / 'data' / 'research2_bench.csv').exists(), reason='needs the downloaded TRI and benchmark files')
def test_tri_file_loads_and_is_a_total_return_series():
    s = BM.parse_tri_csv(C.TRI_CSV); assert len(s) > 2500 and s.index.is_monotonic_increasing and (s > 0).all()
    price = pd.read_csv(C.ROOT / "data" / "research2_bench.csv", index_col=0, parse_dates=True).iloc[:, 0]
    yrs = (price.index[-1] - price.index[0]).days / 365.25; assert (s.iloc[-1] / s.iloc[0]) ** (1 / (yrs)) > 1.0


def test_shadow_engine_is_isolated_from_the_live_engine():
    src = (C.ROOT / "qt" / "top3.py").read_text() + (C.ROOT / "qt" / "selection_v2.py").read_text() + (C.ROOT / "qt" / "ledger.py").read_text()
    assert "tech_v3" not in src and "corrected_bt" not in src
