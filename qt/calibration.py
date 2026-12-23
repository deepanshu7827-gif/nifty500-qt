"""Honest probability estimates.
  * base rate (in-sample): hit frequency of a setup over ALL history. This is a descriptive statistic, NOT a forecast.
  * walk-forward (out-of-sample) predictions: every trade is predicted using ONLY trades that had already closed before
    its entry. Comparing those predictions with what then happened tests whether the number can be trusted.
A probability is labelled CALIBRATED only if that test passes. Nothing here is stock-specific: with a single
constant predictor per setup there is no evidence for a stock-level probability, so none is produced."""
import math
import numpy as np, pandas as pd


def wilson(k, n, z=1.96):
    if n == 0: return (0.0, 1.0)
    p = k / n; d = 1 + z * z / n; ctr = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, ctr - h), min(1.0, ctr + h))


def block_bootstrap_ci(y, blocks, lo=2.5, hi=97.5, B=1500, seed=11):
    """Percentile CI of a mean, resampling whole time blocks (weeks) because outcomes cluster in time."""
    y = np.asarray(y, float); b = np.asarray(blocks)
    ub = np.unique(b); idx = {u: np.where(b == u)[0] for u in ub}; rng = np.random.default_rng(seed); m = []
    for _ in range(B):
        sel = np.concatenate([idx[u] for u in rng.choice(ub, len(ub))]); m.append(y[sel].mean())
    return float(np.percentile(m, lo)), float(np.percentile(m, hi))


def walk_forward_predictions(x, k, min_n=60):
    """x: complete trades of ONE setup with entry_date, exit_date, hits. Returns df of (entry_date, pred, outcome, week)
    for trades that had >= min_n trades closed strictly before their entry."""
    x = x.sort_values("entry_date")
    ex = x.sort_values("exit_date"); ex_dates = ex.exit_date.values; hit = (ex.hits.values >= k).astype(float); cum = np.cumsum(hit)
    rows = []
    for r in x.itertuples():
        m = np.searchsorted(ex_dates, np.datetime64(r.entry_date), side="left")      # closed strictly before entry
        if m >= min_n: rows.append((r.entry_date, cum[m - 1] / m, float(r.hits >= k), r.week))
    return pd.DataFrame(rows, columns=["entry_date", "pred", "y", "week"])


def calibration_report(x, k, min_n=60, max_gap=0.05):
    wf = walk_forward_predictions(x, k, min_n)
    base_k = int((x.hits >= k).sum()); n_all = len(x)
    out = dict(k=k, base_rate=base_k / n_all if n_all else None, base_n=n_all,
               base_ci=wilson(base_k, n_all) if n_all else None, n_oos=len(wf))
    if len(wf) < min_n:
        out.update(status="INSUFFICIENT OOS DATA", calibrated=False); return out
    lo, hi = block_bootstrap_ci(wf.y.values, wf.week.values)
    mp, real = float(wf.pred.mean()), float(wf.y.mean())
    ok = (lo <= mp <= hi) and abs(mp - real) <= max_gap
    out.update(mean_pred=mp, realized=real, real_ci=(lo, hi), brier=float(((wf.pred - wf.y) ** 2).mean()),
               calibrated=bool(ok), status="CALIBRATED (out-of-sample check passed)" if ok else "NOT CALIBRATED (out-of-sample check failed)")
    if len(wf) >= 200:
        q = pd.qcut(wf.pred.rank(method="first"), 4, labels=False)
        out["reliability"] = [dict(n=int((q == i).sum()), pred=float(wf.pred[q == i].mean()), realized=float(wf.y[q == i].mean())) for i in range(4)]
    return out


def score_informativeness(x, k=1, bins=3):
    """Does the ranking score separate outcomes? Returns hit rate by score tercile (so the UI can say if it does not)."""
    if len(x) < 30 * bins: return None
    q = pd.qcut(x.score.rank(method="first"), bins, labels=False)
    return [dict(bin=i + 1, n=int((q == i).sum()), hit_rate=float((x.hits[q == i] >= k).mean()), mean_r=float(x.r[q == i].mean())) for i in range(bins)]
