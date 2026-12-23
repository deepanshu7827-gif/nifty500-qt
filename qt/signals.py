"""Setup detection (long-side cash swing). Rules are FIXED a priori - never tuned on backtest results."""
import numpy as np, pandas as pd
from . import config as C

SETUPS = ["BREAKOUT", "PULLBACK", "REVERSAL"]

def add_signals(f: pd.DataFrame, rs_rank: pd.Series | None = None) -> pd.DataFrame:
    f = f.copy()
    f["rs_rank"] = rs_rank.reindex(f.index) if rs_rank is not None else np.nan
    f["bars"] = np.arange(1, len(f) + 1)
    liquid = (f.raw_close >= C.MIN_PRICE) & (f.turnover_cr >= C.MIN_AVG_TURNOVER_CR) & (f.bars >= C.MIN_HISTORY_BARS)
    stage2 = (f.close > f.sma50) & (f.sma50 > f.sma200) & (f.sma200_slope > 0)
    rs_ok = f.rs_rank >= 0.6
    f["liquid"] = liquid
    f["BREAKOUT"] = (liquid & stage2 & rs_ok & (f.close > f.hh55) & (f.vol_ratio >= 1.5) & (f.close_loc >= 0.7)
                     & (f.atr_pct <= 6) & (f.rsi14 < 80) & (f.close < f.hh55 * 1.06) & f.w_up)
    f["PULLBACK"] = (liquid & stage2 & rs_ok & (f.rsi_min5 < 42) & (f.rsi14 > f.rsi14.shift(1)) & (f.close > f.close.shift(1))
                     & (f.close > f.ema21) & ((f.close - f.sma50).abs() <= 2.0 * f.atr14) & (f.close_loc >= 0.5) & f.w_up)
    f["REVERSAL"] = (liquid & (f.close > f.sma200) & (f.rsi_min5 < 32) & (f.bb_pos.rolling(5).min() < 0.05)
                     & (f.hammer | f.engulf) & (f.close > f.high.shift(1)) & (f.atr_pct <= 6))
    comp = (0.40 * f.rs_rank.fillna(0.5) + 0.20 * (f.vol_ratio / 3).clip(0, 1) + 0.20 * ((f.adx14 - 15) / 25).clip(0, 1)
            + 0.20 * f.w_up.astype(float))
    f["score"] = (100 * comp).round(1)
    return f

def rs_rank_panel(closes: pd.DataFrame, bench: pd.Series) -> pd.DataFrame:
    """Cross-sectional percentile of blended 63d/126d excess return vs benchmark."""
    ex = 0.5 * (closes.pct_change(63).sub(bench.pct_change(63), axis=0)) + 0.5 * (closes.pct_change(126).sub(bench.pct_change(126), axis=0))
    return ex.rank(axis=1, pct=True)

def breadth_regime(closes: pd.DataFrame, bench: pd.Series) -> pd.DataFrame:
    sma50 = closes.rolling(50).mean(); sma200 = closes.rolling(200).mean(); valid = closes.notna() & sma200.notna()
    b50 = ((closes > sma50) & valid).sum(axis=1) / valid.sum(axis=1).replace(0, np.nan)
    b200 = ((closes > sma200) & valid).sum(axis=1) / valid.sum(axis=1).replace(0, np.nan)
    adv = closes.pct_change().gt(0).sum(axis=1); dec = closes.pct_change().lt(0).sum(axis=1)
    out = pd.DataFrame({"bench": bench, "b50": b50, "b200": b200, "ad": (adv - dec)})
    out["bench_sma50"] = bench.rolling(50).mean(); out["bench_sma200"] = bench.rolling(200).mean()
    # Regime ON (long-friendly): index above its 200d AND 50d, and >40% of stocks above own 50d
    out["regime_on"] = (bench > out.bench_sma200) & (bench > out.bench_sma50) & (b50 > 0.40)
    return out
