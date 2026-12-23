"""TOP-3 SELECTION RULES (version 1). Pre-registered in SELECTION_PREREG.md BEFORE any top-N portfolio backtest was run.
This file is the single source of the rules for both the live dashboard and the backtest. Its sha256 is pinned by a test:
changing any weight/threshold requires a new version number and a new pre-registration - never a retrospective edit.

Technical score is ONE input (5 of 100 points). Probabilities are shown beside each pick but are NOT scored: the T1 and profit models fail out-of-sample
calibration, and a calibrated T2/T3 value is not available point-in-time for every historical signal, so scoring them would not be testable."""
import math, numpy as np

VERSION = "selection-v1"
SETTINGS = dict(max_stop_pct=5.0,        # configurable: maximum entry-to-stop distance, % of entry (default 5)
                max_selected=3,
                risk_per_trade_pct=0.5, max_aggregate_risk_pct=1.5, max_position_pct=10.0)
RULES = dict(
    min_turnover_cr=10.0,                # 20-day median traded value, INR crore
    max_atr_pct=5.0,
    min_pit_expectancy_r=0.05, min_pit_pf=1.10, min_pit_n=60,     # point-in-time gate (backtest); live uses VALIDATED status
    max_pair_corr=0.70, corr_window=60,  # 60-session daily-return correlation with any held / already-selected stock
    max_per_sector=1,
    min_score=40.0,                      # nothing below this is ever displayed as a pick
    weights=dict(conservative_expectancy=25, profit_factor=15, win_rate=10, relative_strength=15, stop_quality=10,
                 sector_strength=10, liquidity=5, volatility=5, technical=5),      # sums to 100
)
assert abs(sum(RULES["weights"].values()) - 100) < 1e-9
clip = lambda x, a=0.0, b=1.0: float(min(max(x, a), b))


def conservative_expectancy_pit(r):
    """Analytic ~10th-percentile lower bound of mean net R from the trades closed so far (mean - 1.28 * standard error)."""
    r = np.asarray(r, float)
    return float(r.mean() - 1.28 * r.std(ddof=1) / math.sqrt(len(r))) if len(r) > 2 else float("nan")


def components(stats, c, max_stop_pct):
    """stats: dict(cons, pf, win) of the setup (point-in-time or full-sample). c: dict(rs, stop_pct, sector_strength, turnover_cr, atr_pct, tech)."""
    pf = stats["pf"] if stats.get("pf") is not None else 1.0
    return dict(conservative_expectancy=clip(stats["cons"] / 0.25), profit_factor=clip((pf - 1.0) / 1.0), win_rate=clip((stats["win"] - 0.35) / 0.25),
                relative_strength=clip(c["rs"]), stop_quality=clip(1 - c["stop_pct"] / max_stop_pct), sector_strength=clip(c["sector_strength"]),
                liquidity=clip(math.log10(max(c["turnover_cr"], 1e-9) / RULES["min_turnover_cr"])), volatility=clip(1 - c["atr_pct"] / RULES["max_atr_pct"]),
                technical=clip(c["tech"] / 100))


def score(stats, c, max_stop_pct):
    comp = components(stats, c, max_stop_pct); w = RULES["weights"]
    return sum(w[k] * v for k, v in comp.items()), comp


def hard_filters(c, max_stop_pct):
    """Returns a list of failed hard filters (empty = eligible). stop_pct is the structural stop distance - it is never tightened to pass."""
    why = []
    if c["stop_pct"] > max_stop_pct: why.append(f"stop distance {c['stop_pct']:.1f}% > limit {max_stop_pct:g}%")
    if c["turnover_cr"] < RULES["min_turnover_cr"]: why.append(f"liquidity {c['turnover_cr']:.1f} cr < {RULES['min_turnover_cr']:g} cr")
    if c["atr_pct"] > RULES["max_atr_pct"]: why.append(f"ATR {c['atr_pct']:.1f}% > {RULES['max_atr_pct']:g}%")
    return why


def pick(ranked, free_slots, held_syms, held_sectors, corr_fn):
    """Greedy, in score order. ranked: list of dicts (symbol, sector, score) already filtered + sorted. corr_fn(a, b) -> correlation or None.
    Returns (chosen, rejected[(symbol, reason)])."""
    chosen, rej = [], []
    for c in ranked:
        if len(chosen) >= free_slots: break
        if c["score"] < RULES["min_score"]: rej.append((c["symbol"], f"score {c['score']:.0f} < {RULES['min_score']:g}")); continue
        if c["symbol"] in held_syms or any(c["symbol"] == x["symbol"] for x in chosen): rej.append((c["symbol"], "already held / selected")); continue
        sec_n = sum(1 for s in held_sectors if s == c["sector"]) + sum(1 for x in chosen if x["sector"] == c["sector"])
        if sec_n >= RULES["max_per_sector"]: rej.append((c["symbol"], f"sector {c['sector']} already represented")); continue
        bad = None
        for o in list(held_syms) + [x["symbol"] for x in chosen]:
            r = corr_fn(c["symbol"], o)
            if r is not None and r > RULES["max_pair_corr"]: bad = (o, r); break
        if bad: rej.append((c["symbol"], f"correlation {bad[1]:.2f} with {bad[0]} > {RULES['max_pair_corr']:g}")); continue
        chosen.append(c)
    return chosen, rej
