"""Detect probable UNADJUSTED corporate actions (splits/bonus) in the cached 'adjusted' price history.
The free Yahoo feed sometimes leaves a split unadjusted: the price suddenly falls to 1/2, 1/3, 1/4, 1/5 or 1/10 overnight and stays there. The engine would read that as a crash
(e.g. MOTILALOFS on 2024-01-01: 1211.6 -> 302.9, a 1:4 split, shown as a -75% 'gap'). This module only DETECTS; it never edits the stored data or the strategy rules."""
import numpy as np

SPLIT_FRACTIONS = (2, 3, 4, 5, 10)
TOL = 0.04


def detect(f):
    """Positions in f of overnight price steps that look like an unadjusted split: open / previous close within 4% of 1/k (k = 2,3,4,5,10) and the new level persists for the next 5 bars."""
    o, c = f.open.values, f.close.values; hits = []
    for t in range(1, len(f) - 1):
        if not (np.isfinite(o[t]) and np.isfinite(c[t - 1]) and c[t - 1] > 0): continue
        r = o[t] / c[t - 1]
        if any(abs(r * k - 1) <= TOL for k in SPLIT_FRACTIONS):
            nxt = c[t:t + 5]
            if len(nxt) and abs(np.nanmean(nxt) / o[t] - 1) < 0.25: hits.append(t)
    return hits


def back_adjust(f, hits):
    """Copy of f with prices BEFORE each detected step rescaled so the series is continuous (used only for gap estimation / event screening)."""
    g = f.copy()
    for t in sorted(hits):
        ratio = f.open.iloc[t] / f.close.iloc[t - 1]
        for col in ("open", "high", "low", "close"): g.iloc[:t, g.columns.get_loc(col)] = g[col].iloc[:t] * ratio
    return g
