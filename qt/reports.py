"""Builds data/backtest.json: setup stats, evidence tiers, calibration (out-of-sample), walk-forward portfolio, coverage."""
import json, collections, numpy as np, pandas as pd
from . import backtest as B, pipeline, config as C, calibration as CAL, benchmark as BM
from .signals import SETUPS

SPLIT = pd.Timestamp("2023-01-01")
VARIANT_LOG = {"variants_tried": 16, "note": "Earlier exploration: exit mode(fixed,trail) x RS(0.6,0.8) x score(0,70) x setup(2) evaluated on 2018-2022 only. The best train cell (PULLBACK, RS>=0.8) was +0.19R in training and negative on 2023+ (FAILED). Nothing was adopted; signal rules are unchanged. (That exploration pre-dates the execution corrections below, so its numbers are not reproduced here.)"}


def tier(st, last3y_mean):
    if st.get("n", 0) < C.TIER_MIN_N: return "INSUFFICIENT DATA"
    lb = st.get("mean_r_lb10"); pf = st.get("pf") or 0
    if lb is not None and lb > C.TIER_VALIDATED_LB and pf > C.TIER_MIN_PF and last3y_mean > 0: return "VALIDATED"
    if lb is not None and lb > 0 and last3y_mean > 0: return "MARGINAL"
    return "NO EDGE"


def curve(eq, step=5):
    e = eq.iloc[::step]; return [[str(i.date()), round(float(v), 4)] for i, v in e.items()]


def build():
    d = pipeline.build(); t = B.generate_trades(d); cnt = t.attrs["counts"]
    st = B.setup_stats(t)
    out = {"asof": d["asof"], "n_trades": len(t), "setups": {}, "variants": VARIANT_LOG,
           "counts": dict(**cnt, complete=len(t), note="Only complete trades are in every statistic. 'censored' = filled but the 20-bar window had not finished at the last data bar (excluded, not guessed); 'no_fill' = open gapped outside the entry range or through the stop."),
           "coverage": dict(collections.Counter(v["status"] for v in d["coverage"].values()), total=len(d["coverage"]))}
    recent = t[t.entry_date >= pd.Timestamp(d["asof"]) - pd.DateOffset(years=3)]
    for s in SETUPS:
        x = t[(t.setup == s) & t.regime_on]; tr = x[x.entry_date < SPLIT]; te = x[x.entry_date >= SPLIT]
        r3 = recent[(recent.setup == s) & recent.regime_on].r; m3 = float(r3.mean()) if len(r3) else 0.0
        cal = {f"t{k}": CAL.calibration_report(x, k) for k in (1, 2, 3)} if len(x) else {}
        out["setups"][s] = dict(all=st[s], train=dict(n=len(tr), mean_r=float(tr.r.mean()) if len(tr) else None, p_t1=float((tr.hits >= 1).mean()) if len(tr) else None),
                                test=dict(n=len(te), mean_r=float(te.r.mean()) if len(te) else None, p_t1=float((te.hits >= 1).mean()) if len(te) else None),
                                last3y_mean_r=m3, tier=tier(st[s], m3), calibration=cal, score_bins=CAL.score_informativeness(x) if len(x) else None)
    bench, binfo = BM.load_benchmark(d["bench"])
    out["benchmark"] = binfo; res = {}
    for nm, kw in (("walk_forward_gated", dict(use_gate=True)), ("ungated_regime_on_paper", dict(use_gate=False))):
        tt, eq, expo = B.portfolio_sim(t, d, bench_index=d["bench"].index, **kw)
        if len(tt) < 5: res[nm] = {"metrics": {"trades": int(len(tt))}, "curve": []}; continue
        m, eq2, b2 = B.metrics(eq, bench, tt, expo)
        res[nm] = dict(metrics=m, curve=curve(eq2), bench_curve=curve(b2))
    out["portfolio"] = res
    out["disclosures"] = ["Survivorship bias: universe = TODAY's Nifty 500 constituents; delisted/demoted stocks are absent, so historical results are flattered.",
                          "Benchmark: " + binfo["name"] + ". " + binfo["note"],
                          "Prices come from an unofficial Yahoo feed (adjusted). Costs: 0.11%/side fees+taxes and 0.10%/side slippage on market orders (entry, stops, time exits); target limit orders fill at the target price.",
                          "Execution: market buy at next open; targets are anchored on the actual fill (T = fill + k x (fill - stop)); stop is assumed to hit before a target when both lie in one bar.",
                          "Signals cluster in time, so confidence bounds use weekly block bootstrap, not naive binomial intervals.",
                          "Portfolio sizing is fixed at entry (non-compounding); liquidity caps are not applied in the backtest portfolio."]
    (C.ROOT / "data" / "backtest.json").write_text(json.dumps(out, default=float, indent=1)); return out, t, d


if __name__ == "__main__":
    o, t, d = build()
    print("counts", o["counts"]); print("coverage", o["coverage"]); print("benchmark:", o["benchmark"]["name"])
    for s, v in o["setups"].items():
        a = v["all"]; print(s, v["tier"], "n", a["n"], "netR", round(a["mean_r"], 3), "grossR", round(a["mean_r_gross"], 3), "lb10", round(a["mean_r_lb10"], 3), "win", round(a["win_rate"], 3), "pf", round(a["pf"], 2),
              "T1/2/3", round(a["p_t1"], 3), round(a["p_t2"], 3), round(a["p_t3"], 3), "| train", round(v["train"]["mean_r"], 3), "test", round(v["test"]["mean_r"], 3), "3y", round(v["last3y_mean_r"], 3))
        for k, c in v["calibration"].items(): print("   ", k, c["status"], "n_oos", c["n_oos"], "base", round(c["base_rate"], 3), "pred", round(c.get("mean_pred", float("nan")), 3), "real", round(c.get("realized", float("nan")), 3), "CI", [round(z, 3) for z in c.get("real_ci", (float("nan"),) * 2)])
        print("    score bins:", v["score_bins"])
    for k, v in o["portfolio"].items(): print(k, {a: (round(b, 3) if isinstance(b, float) else b) for a, b in v["metrics"].items()})
