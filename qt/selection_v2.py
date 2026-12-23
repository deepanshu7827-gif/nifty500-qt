"""TOP-3 SELECTION RULES (version 2) = selection-v1 + a historical gap-stress hard filter + gap-aware position sizing.
Pre-registered in SELECTION_PREREG_V2.md BEFORE any selection-v2 backtest was run. selection-v1 (qt/selection.py) is untouched and still pinned; its
published results are preserved. Weights, thresholds, score normalisation, sector and correlation limits are IDENTICAL to v1, so any difference in
results is attributable to the two new controls only.

Gap stress is an ESTIMATE from the stock's own last 250 sessions of overnight gaps. It is not a maximum possible loss: a worse gap can happen."""
import numpy as np
from . import selection as V1

VERSION = "selection-v2"
SETTINGS = dict(V1.SETTINGS, max_gap_stress_pct=5.0)          # configurable; default 5% of entry
RULES = V1.RULES                                               # weights/thresholds unchanged
GAP_WINDOW = 250                                               # sessions of history used for the worst overnight gap
GAP_COST_BUFFER_PCT = 0.2                                      # exit costs + slippage added to the stressed loss
components, score, pick = V1.components, V1.score, V1.pick


def worst_gap_series(f):
    """Worst (most negative) overnight gap, %, over the trailing GAP_WINDOW sessions ending at each bar (adjusted open vs previous close). Uses only data up to that bar."""
    g = (f.open / f.close.shift(1) - 1) * 100
    return g.rolling(GAP_WINDOW, min_periods=60).min()


def gap_stress_pct(worst_gap_pct, stop_pct):
    """Stressed loss, % of entry: the larger of the structural stop distance and the worst historical gap, plus exit costs. Never lower than the stop distance."""
    w = 0.0 if worst_gap_pct is None or not np.isfinite(worst_gap_pct) else float(worst_gap_pct)
    return round(max(stop_pct, -w) + GAP_COST_BUFFER_PCT, 2)


def risk_per_share(entry, stop, stress_pct):
    """Per-share risk used for sizing = the greater of the structural stop risk and the stressed risk."""
    normal = entry - stop
    return max(normal, entry * stress_pct / 100) if stress_pct is not None else normal


def hard_filters(c, max_stop_pct, max_gap_pct):
    """v1 filters plus the gap-stress filter. The structural stop is never tightened to pass either one."""
    why = V1.hard_filters(c, max_stop_pct)
    if c["gap_stress_pct"] > max_gap_pct: why.append(f"gap stress {c['gap_stress_pct']:.1f}% > limit {max_gap_pct:g}%")
    return why
