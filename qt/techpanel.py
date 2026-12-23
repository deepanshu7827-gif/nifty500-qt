"""Extended technical read-out for one stock (last bar only; every value uses data up to the close, no lookahead). Display + conflict explanation only:
these indicators are NOT part of the validated signal rules and are not scored beyond the 5-point technical score."""
import numpy as np, pandas as pd
from . import indicators as I


def _n(x, k=2): return None if x is None or not np.isfinite(x) else round(float(x), k)


def panel(f, nifty50=None, sector_ret63=None):
    c, h, l, v = f.close, f.high, f.low, f.volume; x = f.iloc[-1]; out = {}
    sma = {n: c.rolling(n).mean() for n in (5, 10, 20, 50, 100, 200)}
    out["close_vs_dma"] = {f"{n}": _n((c.iloc[-1] / sma[n].iloc[-1] - 1) * 100) for n in sma}
    out["dma_slope_pct_10d"] = {f"{n}": _n((sma[n].iloc[-1] / sma[n].iloc[-11] - 1) * 100) for n in (20, 50, 200)}
    e9, e21 = c.ewm(span=9, adjust=False).mean(), c.ewm(span=21, adjust=False).mean(); out["ema9_gt_ema21"] = bool(e9.iloc[-1] > e21.iloc[-1])
    hh = h.rolling(10).max(); hl = l.rolling(10).min(); out["higher_high_higher_low"] = bool(hh.iloc[-1] >= hh.iloc[-11] and hl.iloc[-1] >= hl.iloc[-11])
    out["support"] = _n(l.rolling(20).min().iloc[-1]); out["resistance"] = _n(h.rolling(20).max().iloc[-1]); out["swing_low_10"] = _n(x.ll10)
    r = I.rsi(c); lo, hi = r.rolling(14).min(), r.rolling(14).max(); k = (r - lo) / (hi - lo).replace(0, np.nan); out["rsi14"] = _n(r.iloc[-1], 1); out["stoch_rsi_k"] = _n(k.rolling(3).mean().iloc[-1] * 100, 1)
    out["macd_hist"] = _n(x.macd_hist, 3); out["adx14"] = _n(x.adx14, 1)
    tp = (h + l + c) / 3; ma = tp.rolling(20).mean(); md = (tp - ma).abs().rolling(20).mean(); out["cci20"] = _n(((tp - ma) / (0.015 * md)).iloc[-1], 0)
    out["roc12_pct"] = _n((c.iloc[-1] / c.iloc[-13] - 1) * 100)
    mf = tp * v; up = mf.where(tp > tp.shift(1), 0).rolling(14).sum(); dn = mf.where(tp < tp.shift(1), 0).rolling(14).sum(); out["mfi14"] = _n((100 - 100 / (1 + up / dn.replace(0, np.nan))).iloc[-1], 0)
    obv = (np.sign(c.diff()).fillna(0) * v).cumsum(); out["obv_above_20d_avg"] = bool(obv.iloc[-1] > obv.rolling(20).mean().iloc[-1])
    clv = ((c - l) - (h - c)) / (h - l).replace(0, np.nan); ad = (clv.fillna(0) * v).cumsum(); out["accumulation_20d"] = bool(ad.iloc[-1] > ad.iloc[-21])
    out["relative_volume"] = _n(x.vol_ratio); out["breakout_volume_confirmed"] = bool(x.close > x.hh55 and x.vol_ratio >= 1.5) if np.isfinite(x.hh55) else False
    out["delivery_volume"] = "UNAVAILABLE (not in the free price feed)"
    out["atr_pct"] = _n(x.atr_pct); out["bollinger_pos"] = _n(x.bb_pos); out["bollinger_squeeze"] = bool(x.bb_squeeze)
    hv = c.pct_change().rolling(20).std() * np.sqrt(252) * 100; out["hist_vol_20d_pct"] = _n(hv.iloc[-1], 1); out["atr14_vs_60d_avg"] = _n(x.atr14 / f.atr14.rolling(60).mean().iloc[-1])
    w = c.resample("W-FRI").last().dropna(); m = c.resample("ME").last().dropna()
    out["weekly_trend_up"] = bool(x.w_up); out["monthly_trend_up"] = bool(len(m) > 10 and m.iloc[-1] > m.rolling(10).mean().iloc[-1] and m.iloc[-1] > m.iloc[-4])
    out["weekly_rsi"] = _n(w.pipe(I.rsi).iloc[-1], 1)
    out["rs_vs_nifty500_rank"] = _n(x.rs_rank)
    if nifty50 is not None and len(nifty50) > 70:
        n50 = nifty50.reindex(c.index).ffill(); out["excess_63d_vs_nifty50_pct"] = _n((c.iloc[-1] / c.iloc[-64] - n50.iloc[-1] / n50.iloc[-64]) * 100)
    out["excess_63d_vs_sector_pct"] = _n((x.ret63 - sector_ret63) * 100) if sector_ret63 is not None else None
    out["intraday_60m_15m"] = "UNAVAILABLE (free feed only keeps ~60 days of 15m bars; no validated intraday engine)"
    bull, bear = [], []
    (bull if x.close > sma[50].iloc[-1] > sma[200].iloc[-1] else bear).append("price/50d/200d trend structure")
    (bull if out["ema9_gt_ema21"] else bear).append("EMA9 vs EMA21")
    (bull if x.macd_hist > 0 else bear).append("MACD histogram")
    (bull if 50 <= r.iloc[-1] <= 75 else bear).append(f"RSI {r.iloc[-1]:.0f} {'in the constructive 50-75 zone' if 50 <= r.iloc[-1] <= 75 else 'outside the 50-75 zone'}")
    (bull if x.adx14 >= 20 else bear).append(f"ADX {x.adx14:.0f} {'trending' if x.adx14 >= 20 else 'weak trend'}")
    (bull if out["obv_above_20d_avg"] else bear).append("OBV vs 20d average")
    (bull if out["accumulation_20d"] else bear).append("accumulation/distribution 20d")
    (bull if out["weekly_trend_up"] else bear).append("weekly trend")
    (bull if out["monthly_trend_up"] else bear).append("monthly trend")
    (bull if out["mfi14"] is not None and out["mfi14"] < 80 else bear).append(f"MFI {out['mfi14']} {'not overbought' if out['mfi14'] is not None and out['mfi14'] < 80 else 'overbought'}")
    out["bullish_evidence"] = bull; out["bearish_or_cautionary_evidence"] = bear
    out["conflict"] = "NONE" if not bear or not bull else ("MILD" if len(bear) <= 2 else "SIGNIFICANT")
    return out


def gap_risk(f, stop_pct, limit_pct=None):
    """Overnight gap history (adjusted open vs previous close), last 250 sessions, and the selection-v2 gap-stress ESTIMATE (never a maximum possible loss)."""
    from . import selection_v2 as S2
    limit_pct = S2.SETTINGS["max_gap_stress_pct"] if limit_pct is None else limit_pct
    g = (f.open / f.close.shift(1) - 1).iloc[-S2.GAP_WINDOW:].dropna() * 100; worst = float(g.min()); n3 = int((g <= -3).sum())
    stress = S2.gap_stress_pct(worst, stop_pct)
    lvl = "HIGH" if stress > limit_pct else "ELEVATED" if worst <= -stop_pct else "MEDIUM" if worst <= -0.5 * stop_pct else "LOW"
    return dict(level=lvl, worst_gap_pct_250d=round(worst, 2), gaps_below_minus3pct_250d=n3, stressed_loss_pct=stress, limit_pct=limit_pct, exceeds_limit=bool(stress > limit_pct),
                note="Gap stress is an ESTIMATE from this stock's own last 250 overnight gaps: max(stop distance, worst gap) + 0.2% costs. It is not a maximum possible loss; a stop-loss does not guarantee the exit price and a worse gap can happen.")
