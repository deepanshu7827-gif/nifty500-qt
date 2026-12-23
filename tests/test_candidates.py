import numpy as np, pandas as pd
from qt import candidates as K

def frame(n=400):
    idx = pd.bdate_range("2020-01-01", periods=n); r = np.random.default_rng(0)
    c = pd.Series(100 + np.cumsum(r.normal(0.1, 1, n)), idx)
    f = pd.DataFrame(dict(open=c, high=c * 1.01, low=c * 0.99, close=c, volume=1e6), index=idx)
    f["sma20"] = c.rolling(20).mean(); f["sma50"] = c.rolling(50).mean(); f["sma200"] = c.rolling(200).mean(); f["ema21"] = c.ewm(span=21).mean()
    f["sma200_slope"] = f.sma200.diff(20); f["atr14"] = 1.5; f["atr_pct"] = 1.5; f["adx14"] = 30.0; f["vol_ratio"] = 2.0; f["close_loc"] = 0.9
    f["ret5"] = c.pct_change(5); f["dist_hh252"] = c / c.rolling(252, min_periods=1).max() - 1; f["bb_squeeze"] = True
    f["rs_rank"] = 0.95; f["liquid"] = True
    return f

def test_all_names_present_and_boolean():
    out = K.add_candidates(frame(), pd.Series(1, frame().index))
    for s in K.NEW: assert s in out and out[s].dtype == bool

def test_nothing_fires_when_illiquid_or_too_volatile():
    f = frame(); f["liquid"] = False
    out = K.add_candidates(f, pd.Series(1, f.index)); assert not out[K.NEW].any().any()
    f = frame(); f["atr_pct"] = 7.0
    out = K.add_candidates(f, pd.Series(1, f.index)); assert not out[K.NEW].any().any()

def test_sector_rotation_needs_top3_sector():
    f = frame(); a = K.add_candidates(f, pd.Series(1, f.index)); b = K.add_candidates(f, pd.Series(9, f.index))
    assert a.SECTOR_ROTATION.sum() > 0 and b.SECTOR_ROTATION.sum() == 0

def test_rsi2_is_bounded_and_causal():
    c = frame().close; r = K.rsi_wilder(c, 2).dropna(); assert ((r >= 0) & (r <= 100)).all()
    c2 = c.copy(); c2.iloc[-1] *= 1.5
    assert np.allclose(K.rsi_wilder(c, 2).iloc[:-1].dropna(), K.rsi_wilder(c2, 2).iloc[:-1].dropna())
