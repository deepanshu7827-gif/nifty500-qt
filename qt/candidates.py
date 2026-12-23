"""Candidate setups for research round 2. Rules are exactly those in PREREGISTRATION.md and are NOT tuned.
They are kept separate from qt/signals.py so the production signal rules (and their pinned hash test) are untouched.
Every candidate is long-only, requires `liquid` and ATR% <= 6, and runs through the SAME plan/simulate engine."""
import numpy as np, pandas as pd

from .signals import SETUPS
NEW = ["RS_ROTATION", "MOM_CONT", "VCP", "DIP_RSI2", "LEADER_PULLBACK", "SECTOR_ROTATION"]
ALL = SETUPS + NEW


def rsi_wilder(c: pd.Series, n: int) -> pd.Series:
    d = c.diff(); up = d.clip(lower=0); dn = (-d).clip(lower=0)
    au = up.ewm(alpha=1 / n, adjust=False, min_periods=n).mean(); ad = dn.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()
    return 100 - 100 / (1 + au / ad.replace(0, np.nan))


def sector_rank_panel(sig: dict, uni: pd.DataFrame, smooth=21) -> pd.DataFrame:
    """Date x sector rank (1 = strongest) of the 21d-smoothed mean cross-sectional rs_rank of the sector's members."""
    rs = pd.DataFrame({s: f.rs_rank for s, f in sig.items()})
    sec = uni.sector.reindex(rs.columns)
    by = rs.T.groupby(sec.values).mean().T.rolling(smooth, min_periods=smooth).mean()
    return by.rank(axis=1, ascending=False)


def add_candidates(f: pd.DataFrame, sector_rank: pd.Series | None) -> pd.DataFrame:
    """sector_rank: this stock's sector rank by date (aligned or reindexable to f.index)."""
    f = f.copy()
    base = f.liquid & (f.atr_pct <= 6)
    stage2 = (f.close > f.sma50) & (f.sma50 > f.sma200) & (f.sma200_slope > 0)
    rs = f.rs_rank
    f["RS_ROTATION"] = base & stage2 & (rs >= 0.90) & (rs.shift(10) <= 0.75)
    ret3 = f.close / f.close.shift(3) - 1
    f["MOM_CONT"] = (base & stage2 & (rs >= 0.80) & (f.dist_hh252 >= -0.10) & (f.ret5 > 0) & (f.ret5 < 0.08)
                     & (f.close > f.sma20) & (f.adx14 >= 20))
    squeezed = f.bb_squeeze.astype(float).shift(1).rolling(5).max() > 0
    calm = f.atr14 <= 0.8 * f.atr14.rolling(60).mean()
    hh20 = f.high.rolling(20).max().shift(1)
    f["VCP"] = (base & stage2 & (rs >= 0.60) & squeezed & calm & (f.close > hh20) & (f.vol_ratio >= 1.2) & (f.close_loc >= 0.6))
    rsi2 = rsi_wilder(f.close, 2)
    f["DIP_RSI2"] = base & (f.close > f.sma200) & (f.sma50 > f.sma200) & (rs >= 0.50) & (rsi2 < 10)
    f["LEADER_PULLBACK"] = base & stage2 & (rs >= 0.80) & (ret3 <= -0.03) & (f.close > f.sma50) & (f.close >= f.ema21 - f.atr14)
    sr = sector_rank.reindex(f.index) if sector_rank is not None else pd.Series(np.nan, f.index)
    hi20 = f.high.rolling(20).max()
    f["SECTOR_ROTATION"] = (base & stage2 & (sr <= 3) & (rs >= 0.70) & (f.close >= 0.97 * hi20) & (f.vol_ratio >= 1.0))
    for s in NEW: f[s] = f[s].fillna(False).astype(bool)
    return f


def augment(sig: dict, uni: pd.DataFrame) -> dict:
    """Adds the six research setups to every stock frame (production signal rules in signals.py are untouched)."""
    sr = sector_rank_panel(sig, uni); sec = uni.sector
    return {sym: add_candidates(f, sr[sec.get(sym)] if sec.get(sym) in sr.columns else None) for sym, f in sig.items()}
