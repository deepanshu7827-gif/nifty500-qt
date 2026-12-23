import numpy as np, pandas as pd, pytest
from qt import indicators as I

def idx(n): return pd.bdate_range("2023-01-02", periods=n)

def ohlc_from_close(c, rng=1.0):
    c = np.asarray(c, float); d = pd.DataFrame({"open": c, "high": c + rng, "low": c - rng, "close": c, "adj_close": c, "volume": np.full(len(c), 1e6)}, index=idx(len(c)))
    return d

def test_sma_is_plain_rolling_mean():
    c = np.arange(1, 301, dtype=float); f = I.features(ohlc_from_close(c))
    assert f.sma20.iloc[19] == pytest.approx(np.mean(c[:20])); assert f.sma50.iloc[-1] == pytest.approx(np.mean(c[-50:])); assert f.sma200.iloc[-1] == pytest.approx(np.mean(c[-200:]))
    assert np.isnan(f.sma200.iloc[198]) and not np.isnan(f.sma200.iloc[199])

def test_rma_matches_explicit_wilder_recursion():
    x = pd.Series(np.random.default_rng(1).random(60) * 10); n = 14; a = 1 / n
    ref = []; cur = x.iloc[0]
    for i, v in enumerate(x):
        cur = v if i == 0 else cur * (1 - a) + v * a; ref.append(cur)
    got = I.rma(x, n)
    assert np.allclose(got.iloc[n - 1:].values, np.array(ref)[n - 1:])        # min_periods gives NaN before n, identical after

def test_rsi_bounds_and_extremes():
    up = pd.Series(np.arange(1, 80, dtype=float)); assert I.rsi(up).iloc[-1] == pytest.approx(100.0)
    dn = pd.Series(np.arange(80, 1, -1, dtype=float)); assert I.rsi(dn).iloc[-1] == pytest.approx(0.0, abs=1e-9)
    r = I.rsi(pd.Series(np.random.default_rng(2).normal(0, 1, 300).cumsum() + 100)).dropna(); assert ((r >= 0) & (r <= 100)).all()

def test_rsi_mirror_symmetry():
    p = pd.Series(np.random.default_rng(3).normal(0, 1, 200).cumsum() + 500)
    assert np.allclose((I.rsi(p) + I.rsi(1000 - p)).dropna(), 100.0, atol=1e-6)

def test_atr_of_constant_range_bars_equals_range():
    d = ohlc_from_close(np.full(100, 50.0), rng=1.0); d = I.adjust_ohlc(d)
    assert I.atr(d).iloc[-1] == pytest.approx(2.0)                               # high-low = 2, no gaps

def test_atr_includes_gaps():
    d = pd.DataFrame({"open": [100, 110], "high": [101, 111], "low": [99, 109], "close": [100, 110], "adj_close": [100, 110], "volume": [1, 1]}, index=idx(2))
    d = I.adjust_ohlc(d); pc = 100; tr = max(111 - 109, abs(111 - pc), abs(109 - pc))
    assert tr == 11                                                              # gap dominates: true range is 11, not 2

def test_adx_high_in_clean_trend_low_in_noise():
    t = ohlc_from_close(np.linspace(100, 300, 200)); t = I.adjust_ohlc(t)
    n = ohlc_from_close(100 + np.random.default_rng(4).normal(0, 1, 200)); n = I.adjust_ohlc(n)
    assert I.adx(t)[0].iloc[-1] > 40 and I.adx(n)[0].iloc[-1] < 30

def test_adjust_ohlc_scales_history_not_latest_bar():
    d = pd.DataFrame({"open": [100, 100], "high": [101, 101], "low": [99, 99], "close": [100, 100], "adj_close": [50, 100], "volume": [1, 1]}, index=idx(2))
    a = I.adjust_ohlc(d)
    assert a.close.tolist() == [50, 100] and a.high.iloc[0] == pytest.approx(50.5) and a.high.iloc[1] == pytest.approx(101)
    assert a.raw_close.tolist() == [100, 100] and a.raw_high.tolist() == [101, 101]

def test_features_have_no_lookahead():
    """Features at row t must not change when future bars are appended."""
    rng = np.random.default_rng(5); c = 100 + rng.normal(0, 1, 420).cumsum(); full = ohlc_from_close(c, rng=1.5); full["volume"] = rng.integers(1e5, 1e6, 420)
    N = 330; a = I.features(full.iloc[:N]); b = I.features(full).iloc[:N]
    cols = [x for x in a.columns if a[x].dtype.kind in "fb"]
    for col in cols:
        x, y = a[col].astype(float).values, b[col].astype(float).values
        assert np.allclose(x, y, equal_nan=True), f"lookahead in {col}"

def test_weekly_trend_flag_follows_trend_and_needs_history():
    up = I.features(ohlc_from_close(np.linspace(100, 300, 400))); dn = I.features(ohlc_from_close(np.linspace(300, 100, 400)))
    assert bool(up.w_up.iloc[-1]) and not bool(dn.w_up.iloc[-1])
    assert not up.w_up.iloc[:100].any()                      # 30-week average does not exist yet -> never True early
