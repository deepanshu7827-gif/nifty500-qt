"""Conditional probability models (regularised logistic regression), as pre-registered in PREREGISTRATION.md section 5.
Targets: T1/T2/T3 = trade reaches 1.5R/2.5R/4.0R; PROFIT = net R > 0 after costs. These are DIFFERENT events: reaching a target is not the same as
a profitable trade. A model is allowed to drive any displayed number only if its walk-forward out-of-sample test passes (flag `valid`), re-checked
on every refresh. T1 failed that test and stays uncalibrated."""
import numpy as np, pandas as pd

FEATS = ["rs_rank", "atr_pct", "vol_ratio", "close_loc", "adx14", "ret21", "dist_hh252", "rsi14", "stop_pct", "breadth50"]
RAW = ["rs_rank", "atr_pct", "vol_ratio", "close_loc", "adx14", "ret21", "dist_hh252", "rsi14"]
TARGETS = {"T1": lambda D: (D.hits >= 1), "T2": lambda D: (D.hits >= 2), "T3": lambda D: (D.hits >= 3), "PROFIT": lambda D: (D.r > 0)}
C_REG = 0.1


def design(d, T, names):
    """Signal-day feature matrix for regime-on complete trades T (columns: symbol, sig_date, setup, stop_pct, ...). Returns D sorted by entry_date."""
    T = T[T.regime_on].reset_index(drop=True); b50 = d["regime"].b50; rows = []
    for sym, g in T.groupby("symbol"):
        X = d["sig"][sym].reindex(g.sig_date)[RAW].copy(); X.index = g.index
        X["stop_pct"] = g.stop_pct; X["breadth50"] = b50.reindex(g.sig_date).values; rows.append(X)
    D = pd.concat([T[["setup", "entry_date", "exit_date", "week", "hits", "r"]], pd.concat(rows).reindex(T.index)], axis=1)
    D = pd.concat([D, pd.get_dummies(D.setup, dtype=float).reindex(columns=list(names), fill_value=0.0)], axis=1)
    return D.dropna(subset=FEATS).sort_values("entry_date").reset_index(drop=True)


def fit(D, cols, y):
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    sc = StandardScaler().fit(D[cols]); m = LogisticRegression(C=C_REG, max_iter=500).fit(sc.transform(D[cols]), y)
    return dict(cols=list(cols), mean=sc.mean_.tolist(), scale=sc.scale_.tolist(), coef=m.coef_[0].tolist(), intercept=float(m.intercept_[0]), n_train=int(len(D)), base_rate=float(np.mean(y)))


def predict(model, row: dict):
    """row maps every column name -> float. Returns None if anything is missing/non-finite (we never impute)."""
    try: x = np.array([float(row[c]) for c in model["cols"]])
    except (KeyError, TypeError, ValueError): return None
    if not np.all(np.isfinite(x)): return None
    z = float(((x - np.array(model["mean"])) / np.array(model["scale"])) @ np.array(model["coef"]) + model["intercept"])
    return float(1 / (1 + np.exp(-z)))


def current_row(f_row, stop_pct, b50, setup, names):
    r = {k: float(f_row[k]) for k in RAW}; r["stop_pct"] = float(stop_pct); r["breadth50"] = float(b50)
    for s in names: r[s] = 1.0 if s == setup else 0.0
    return r
