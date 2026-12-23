"""Generates STRATEGY_REPORT.md from the JSON outputs (no hand-typed numbers).   python -m qt.report_md"""
import json
from . import config as C

P = lambda x, d=1: "n/a" if x is None else f"{100 * x:.{d}f}%"
F = lambda x, d=3: "n/a" if x is None else f"{x:.{d}f}"


def build():
    R = json.loads((C.ROOT / "data/research2.json").read_text()); N = json.loads((C.ROOT / "data/topn.json").read_text()); T = json.loads((C.ROOT / "data/top3.json").read_text()); L = []
    a = L.append
    a(f"# Strategy performance report (generated {R['asof']} data)\n")
    a("All numbers below are generated from `data/research2.json`, `data/topn.json` and `data/top3.json`. Costs: 0.11% fees + 0.10% slippage per side. Net R = multiple of initial risk after costs.\n")
    a("## 1. The nine strategies (one protocol, six pre-registered tests)\n\n| Strategy | Trades | Net R | Win | PF | Lower bound (10th pct) | Discovery | Holdout | Family-wise p | Net R at 2x | Tests passed | Status |\n|---|---|---|---|---|---|---|---|---|---|---|---|")
    for s, v in sorted(R["setups"].items(), key=lambda kv: -kv[1]["mean_r"]):
        prom = sum(v["promotion"].values()); st = "VALIDATED" if v["promoted"] else ("RESEARCH" if v["mean_r"] > 0 and prom >= 1 else "MONITOR")
        a(f"| {s} | {v['n']} | {F(v['mean_r'])} | {P(v['win'], 0)} | {F(v['pf'], 2)} | {F(v['mean_r_lb10'])} | {F(v['discovery'].get('mean_r'))} | {F(v['holdout'].get('mean_r'))} | {F(v['p_family_adj'], 2)} | {F(v['mean_r_2x'])} | {prom}/6 | {st} |")
    a(f"\nStrategies passing all six tests: **{sum(1 for v in R['setups'].values() if v['promoted'])}** of {len(R['setups'])}. The bar was not relaxed.\n")
    a("## 2. How the platform would have been used: Top 1 / Top 2 / Top 3 (point in time)\n")
    a(f"Current rules `{N['version']}` (sha256 `{N['rules_sha256'][:16]}...`, pre-registered in SELECTION_PREREG_V2.md before its first run) add two controls to selection-v1 (`{N['selection_v1']['rules_sha256'][:16]}...`): "
      f"a historical gap-stress limit of {N['settings']['max_gap_stress_pct']}% of entry and gap-aware position sizing. Everything else is identical: stop distance <= {N['settings']['max_stop_pct']}%, regime on, sector and correlation limits, costs 0.11% + 0.10% per side. "
      "**Idle cash earns 0% in all headline numbers** (trading-only). A 6% idle-cash return is shown only as a labelled sensitivity: it is an assumption, not an earned return.\n")
    HD = "| Portfolio | Trades | Win | Net R/trade (90% CI) | PF | CAGR (0% cash) | Max DD | Sharpe | Sortino | Calmar | Avg exposure | Exposure-matched benchmark | CAGR 2x / 3x costs | CAGR if cash earned 6% (assumption) |\n|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"
    def table(PP):
        a(HD)
        for k, v in PP.items():
            x = v["1x"]
            if not x.get("n_trades"): continue
            a(f"| {k} | {x['n_trades']} | {P(x['win_rate'], 0)} | {F(x['expectancy_r'], 2)} ({F(x['expectancy_ci90'][0], 2)} to {F(x['expectancy_ci90'][1], 2)}) | {F(x['profit_factor'], 2)} | {P(x['cagr'])} | {P(x['max_dd'])} | {F(x['sharpe'], 2)} | {F(x['sortino'], 2)} | {F(x['calmar'], 2)} | {P(x['avg_exposure'], 0)} | {P(x['bench']['exposure_matched_cagr'])} | {P(v['2x'].get('cagr'))} / {P(v['3x'].get('cagr'))} | {P(x['cash_6pct_sensitivity']['cagr'])} |")
    a("### 2a. selection-v2 (current rules, split-screened prices)\n"); table(N["portfolios"])
    a("\n### 2b. selection-v1 (as published, preserved; raw prices)\n"); table(N["selection_v1"]["portfolios"])
    a("\n### 2c. What each new control changed (1x costs, split-screened prices)\n\n| Portfolio | Version | Window start | Trades | Net R/trade | PF | CAGR (0% cash) | Max DD | Avg stop | Avg gap stress | Max gap stress taken | Worst trade (% of capital) | Avg position size |\n|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for k in ("A_top1", "B_top2", "C_top3"):
        for lab, x in (("v1 (same data)", N["ablation"]["v1_same_data"][k]), ("+ gap filter only", N["ablation"]["v2_gap_filter_only"][k]), ("+ gap-aware sizing only", N["ablation"]["v2_gap_sizing_only"][k]), ("v2 both", N["portfolios"][k]["1x"]), ("v2 on RAW prices (post-hoc screen off)", N["v2_on_raw_data"][k])):
            a(f"| {k} | {lab} | {x['window'][0]} | {x['n_trades']} | {F(x['expectancy_r'], 3)} | {F(x['profit_factor'], 2)} | {P(x['cagr'])} | {P(x['max_dd'])} | {F(x['avg_stop_pct'], 2)}% | {F(x['avg_gap_stress_pct'], 2)}% | {F(x['max_gap_stress_pct_taken'], 1)}% | {F(x['worst_trade_pct_of_capital'], 2)}% | {F(x['avg_weight_pct'], 1)}% |")
    dq = N["data_quality"]
    a(f"\n**Data-quality screen (disclosed post-hoc).** {dq['note']} Detected: {json.dumps(dq['split_artifacts_detected'])}; events excluded: {dq['events_excluded']}.\n")
    x = N["portfolios"]["C_top3"]["1x"]
    a(f"Window {x['window'][0]} to {x['window'][1]} (v2 starts later than v1 because the gap filter removes early signals and the point-in-time gate needs 60 closed trades; CAGRs of different windows are not strictly comparable). Nifty 500 price index CAGR over the same window {P(x['bench']['index_cagr'])} (max drawdown {P(x['bench']['index_max_dd'])}). Costs 0.11% + 0.10% per side; 2x/3x shown.\n")
    a("Regime / volatility breakdown (Top 3, net R per trade, n):\n")
    a("| Regime | n | Net R | | Volatility | n | Net R |\n|---|---|---|---|---|---|---|")
    br, bv = x["by_regime"], x["by_vol_env"]
    for i in range(max(len(br), len(bv))):
        r1 = list(br.items())[i] if i < len(br) else None; r2 = list(bv.items())[i] if i < len(bv) else None
        a(f"| {r1[0] if r1 else ''} | {r1[1]['n'] if r1 else ''} | {F(r1[1]['expectancy_r'], 2) if r1 else ''} | | {r2[0] if r2 else ''} | {r2[1]['n'] if r2 else ''} | {F(r2[1]['expectancy_r'], 2) if r2 else ''} |")
    d = x["discovery_lt_2023"]; a(f"\nBefore 2023: n={d.get('before_2023', {}).get('n', 0)}, net R {F(d.get('before_2023', {}).get('expectancy_r'), 2)}; from 2023: n={d.get('from_2023', {}).get('n', 0)}, net R {F(d.get('from_2023', {}).get('expectancy_r'), 2)}. There is no bear-market sample.\n")
    a("### Honest reading\n")
    c3, c3t = N["portfolios"]["C_top3"]["1x"], N["portfolios"]["C_top3_by_technical_score_only"]["1x"]
    f3, s3, b3 = N["ablation"]["v2_gap_filter_only"]["C_top3"], N["ablation"]["v2_gap_sizing_only"]["C_top3"], N["ablation"]["v1_same_data"]["C_top3"]
    a(f"- Gap-aware sizing keeps exactly the same trades but sizes them smaller (Top 3 average position {F(b3['avg_weight_pct'], 1)}% -> {F(s3['avg_weight_pct'], 1)}%) and trimmed the maximum drawdown from {P(b3['max_dd'])} to {P(s3['max_dd'])}, at a small cost in return. This is the control that demonstrably reduces risk.")
    a(f"- The gap-stress filter removes about {100 * (1 - f3['n_trades'] / b3['n_trades']):.0f}% of Top 3 trades and lowers modelled gap stress by construction (average {F(b3['avg_gap_stress_pct'], 1)}% -> {F(f3['avg_gap_stress_pct'], 1)}%). Realised net R per trade went {F(b3['expectancy_r'], 2)} -> {F(f3['expectancy_r'], 2)}: the sample does not show that the filter improves results, and the worst realised trade was no better. It is a risk-policy choice, not a proven edge.")
    a(f"- Ranking by the pre-registered score still beat ranking by technical score alone (Top 3 net R {F(c3['expectancy_r'], 2)} vs {F(c3t['expectancy_r'], 2)} per trade).")
    a(f"- The Top 3 net-R interval ({F(c3['expectancy_ci90'][0], 2)} to {F(c3['expectancy_ci90'][1], 2)}) reaches zero. The result does not establish an edge. Capital was only {P(c3['avg_exposure'], 0)} invested on average and trading-only CAGR is low ({P(c3['cagr'])}); with idle cash credited 6% it would look like {P(c3['cash_6pct_sensitivity']['cagr'])}, which is mostly the assumed cash return.")
    a("- Survivorship bias: today's constituents were used (no free point-in-time membership list). Returns are likely overstated. The benchmark is the price index, not total return.")
    a("- The 2023+ period was already examined in Research Round 2. The untouched test is forward performance recorded in the append-only ledger.")
    a("- Gap stress is an estimate from each stock's own last 250 sessions. It is not a maximum possible loss.\n")
    a("## 3. Today's selection\n")
    fu = T["funnel"]
    a(f"As of {T['asof']} (rules {T['version']}): **{T['top_state']}**. Funnel: {fu['signals_today']} signals -> {fu['non_monitor']} from VALIDATED/RESEARCH strategies -> {fu['failed_stop_limit']} fail the {T['settings']['max_stop_pct']}% stop limit, {fu['failed_gap_stress_limit']} fail the {T['settings']['max_gap_stress_pct']}% gap-stress limit ({fu['failed_both']} fail both).\n")
    a(f"Research / paper candidates ({T['research_state']}):\n")
    if T["research_candidates"]:
        a("| # | Stock | Setup | Evidence | Score | Entry | Stop | Stop distance | Gap stress | Gap level | T1 / T2 / T3 | Failed validation tests |\n|---|---|---|---|---|---|---|---|---|---|---|---|")
        for p in T["research_candidates"]:
            a(f"| {p['rank']} | {p['symbol']} | {p['setup']} | {p['evidence_class']} | {p['selection_score']} | {p['entry']} | {p['stop']} | {p['downside_pct']}% | {p['gap_risk']['stressed_loss_pct']}% | {p['gap_risk']['level']} | {p['t1']} / {p['t2']} / {p['t3']} | {'; '.join(p['failed_validation'])} |")
    else: a("None: no research candidate passes the stop, gap-stress, liquidity, volatility, sector and correlation filters.")
    for title, key in (("Excluded for a wide stop (stop is not tightened)", "wide_stop_research"), ("Excluded for HIGH gap stress (stop is not tightened)", "gap_risk_excluded")):
        a(f"\n{title}:\n")
        if T[key]:
            a("| Stock | Setup | Status | Stop distance | Worst gap 250d | Gap stress |\n|---|---|---|---|---|---|")
            for p in T[key]: a(f"| {p['symbol']} | {p['setup']} | {p['status']} | {p['stop_pct']}% | {p['worst_gap_pct_250d']}% | {p['gap_stress_pct']}% |")
        else: a("None.")
    a("\nProbabilities: T1 and profitable-trade models failed out-of-sample calibration (UNCALIBRATED, pooled setup frequency only). T2/T3 conditional models are shown only when their out-of-sample test passes in the refresh. Gap stress is an estimate, not a maximum possible loss. Nothing here is a recommendation: no strategy is validated, so allocation is zero.\n")
    a("## 4. Segments\n"); 
    from .server import SEGMENTS
    for k, v in SEGMENTS.items():
        if isinstance(v, dict): a(f"- **{k}**: {v['status']}. {v.get('reason', v.get('note', ''))}")
    (C.ROOT / "STRATEGY_REPORT.md").write_text("\n".join(L) + "\n")


if __name__ == "__main__": build(); print("STRATEGY_REPORT.md written")
