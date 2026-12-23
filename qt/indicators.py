"""Vectorised indicators. All features at row t use data up to and including close of t (no lookahead)."""
import numpy as np, pandas as pd

def rma(s, n): return s.ewm(alpha=1 / n, adjust=False, min_periods=n).mean()

def adjust_ohlc(df):
    """Scale O/H/L by adj_close/close so levels are continuous across splits/dividends. Latest bar ratio ~1."""
    f = (df.adj_close / df.close).replace([np.inf, -np.inf], np.nan).fillna(1.0)
    o = pd.DataFrame({"open": df.open * f, "high": df.high * f, "low": df.low * f, "close": df.adj_close, "volume": df.volume, "raw_close": df.close,
                      "raw_open": df.open, "raw_high": df.high, "raw_low": df.low}, index=df.index)
    return o

def rsi(c, n=14):
    d = c.diff(); up = rma(d.clip(lower=0), n); dn = rma((-d).clip(lower=0), n)
    out = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    return out.mask((dn == 0) & (up > 0), 100.0)          # no losses at all -> RSI is 100 (was NaN)

def atr(df, n=14):
    pc = df.close.shift(1)
    tr = pd.concat([df.high - df.low, (df.high - pc).abs(), (df.low - pc).abs()], axis=1).max(axis=1)
    return rma(tr, n)

def adx(df, n=14):
    up = df.high.diff(); dn = -df.low.diff()
    pdm = np.where((up > dn) & (up > 0), up, 0.0); mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    a = atr(df, n)
    pdi = 100 * rma(pd.Series(pdm, index=df.index), n) / a; mdi = 100 * rma(pd.Series(mdm, index=df.index), n) / a
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return rma(dx, n), pdi, mdi

def features(raw: pd.DataFrame) -> pd.DataFrame:
    d = adjust_ohlc(raw); c = d.close
    f = d.copy()
    for n in (10, 20, 50, 100, 200): f[f"sma{n}"] = c.rolling(n).mean()
    f["ema21"] = c.ewm(span=21, adjust=False).mean()
    f["sma200_slope"] = f.sma200 / f.sma200.shift(20) - 1
    f["sma50_slope"] = f.sma50 / f.sma50.shift(10) - 1
    f["rsi14"] = rsi(c); f["atr14"] = atr(d); f["atr_pct"] = f.atr14 / c * 100
    f["adx14"], f["pdi"], f["mdi"] = adx(d)
    m = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    f["macd_hist"] = m - m.ewm(span=9, adjust=False).mean()
    sd = c.rolling(20).std(); f["bb_pos"] = (c - (f.sma20 - 2 * sd)) / (4 * sd)
    f["bb_width"] = 4 * sd / f.sma20
    f["hh55"] = d.high.rolling(55).max().shift(1)       # prior 55d high (excludes today)
    f["hh252"] = d.high.rolling(252).max()
    f["ll10"] = d.low.rolling(10).min()
    f["vol20"] = d.volume.rolling(20).mean(); f["vol_ratio"] = d.volume / f.vol20.shift(1)
    f["turnover_cr"] = (d.raw_close * d.volume).rolling(20).median() / 1e7
    rng = (d.high - d.low).replace(0, np.nan); f["close_loc"] = (c - d.low) / rng
    f["ret5"] = c.pct_change(5); f["ret21"] = c.pct_change(21); f["ret63"] = c.pct_change(63); f["ret126"] = c.pct_change(126)
    f["dist_hh252"] = c / f.hh252 - 1
    f["rsi_min5"] = f.rsi14.rolling(5).min()
    f["bb_squeeze"] = f.bb_width <= f.bb_width.rolling(120).quantile(0.2)
    # candle patterns (reversal)
    body = (d.close - d.open).abs(); lw = d[["open", "close"]].min(axis=1) - d.low
    f["hammer"] = (lw > 2 * body) & (f.close_loc > 0.6)
    f["engulf"] = (d.close > d.open) & (d.close.shift(1) < d.open.shift(1)) & (d.close > d.open.shift(1)) & (d.open <= d.close.shift(1))
    # weekly confirmation (uses only COMPLETED weeks, shifted one week -> no lookahead)
    w = c.resample("W-FRI").last().dropna(); wsma = w.rolling(30).mean(); wr = rsi(w)
    wk = pd.DataFrame({"w_up": (w > wsma) & (wsma > wsma.shift(4)), "w_rsi": wr}).shift(1)
    wk = wk.reindex(f.index, method="ffill")
    f["w_up"] = wk.w_up.fillna(False).astype(bool); f["w_rsi"] = wk.w_rsi
    return f
