"""Out-of-sample check, run BEFORE any ranking weight is changed. Daily private snapshots of the six scores are stored; once snapshots are old enough,
each score's rank correlation (Spearman IC) with the FOLLOWING 21-session return is measured. Weights stay as documented unless a score shows a positive
lower bound over enough snapshots. With little history the honest result is INSUFFICIENT_HISTORY."""
import json, datetime as dt, numpy as np, pandas as pd
from scipy import stats
from .paths import private_dir
from . import scorecard
from .. import store as qstore

H = 21; MIN_SNAPSHOTS = 6; MIN_OBS = 200
FIELDS = ["A_technical", "B_fundamental", "C_broker", "D_ownership", "F_evidence"]

def snapshot(card=None, today=None):
    card = card or scorecard.build(); d = (today or dt.date.today()).isoformat(); p = private_dir() / "history"; p.mkdir(exist_ok=True)
    (p / f"{d}.json").write_text(json.dumps({r["symbol"]: {k: r[k] for k in FIELDS} | dict(E_news_risk=r["E_news_risk"]) for r in card["rows"]})); return d

def evaluate(today=None):
    p = private_dir() / "history"; files = sorted(p.glob("*.json")) if p.exists() else []; today = today or dt.date.today()
    old = [f for f in files if (today - dt.date.fromisoformat(f.stem)).days >= 31]
    if len(old) < MIN_SNAPSHOTS: return dict(verdict="INSUFFICIENT_HISTORY", snapshots=len(files), mature_snapshots=len(old), need=MIN_SNAPSHOTS, ranking_weights="UNCHANGED (documented weights stay informational)")
    c = qstore.conn(); res = {k: [] for k in FIELDS}
    for f in old:
        snap = json.loads(f.read_text()); d0 = pd.Timestamp(f.stem)
        for k in FIELDS:
            xs, ys = [], []
            for sym, row in snap.items():
                if row.get(k) is None: continue
                b = qstore.load_bars(c, sym)
                if b.empty: continue
                i = b.index.searchsorted(d0)
                if i + H >= len(b) or i >= len(b): continue
                xs.append(row[k]); ys.append(b.close.iloc[i + H] / b.close.iloc[i] - 1)
            if len(xs) >= 30: res[k].append((stats.spearmanr(xs, ys)[0], len(xs)))
    out = {}
    for k, v in res.items():
        if not v: out[k] = dict(verdict="INSUFFICIENT_DATA"); continue
        ic = np.array([a for a, _ in v]); n = sum(b for _, b in v); lb = float(ic.mean() - 1.645 * ic.std(ddof=1) / np.sqrt(len(ic))) if len(ic) > 1 else None
        out[k] = dict(mean_ic=round(float(ic.mean()), 3), snapshots=len(ic), observations=n, lower_bound_90=None if lb is None else round(lb, 3), verdict="USEFUL (weight change may be considered)" if lb and lb > 0 and n >= MIN_OBS else "NOT PROVEN")
    return dict(verdict="EVALUATED", horizon_sessions=H, scores=out, ranking_weights="UNCHANGED unless a score shows a positive lower bound")
