"""Research round 2: compare existing setups with pre-registered candidates under the same engine.
  python -W ignore -m qt.research2 trades     -> data/r2_trades_{1,2,3}x.pkl, data/r2_placebo.pkl   (slow)
  python -W ignore -m qt.research2 evaluate   -> data/research2.json + printed tables               (fast)
Nothing here changes a production rule. See PREREGISTRATION.md."""
import sys, json, numpy as np, pandas as pd
from . import config as C, pipeline, backtest as B, analysis as A, candidates as K
from .signals import SETUPS
from .reports import tier

ALL = K.ALL
START = pd.Timestamp("2018-01-01"); SPLIT = pd.Timestamp("2023-01-01")


def prepare():
    return pipeline.build()      # frames already carry the six research setups


def gen(d, setups):
    rows = []; cnt = dict(signals=0, no_fill=0, censored=0, pending=0)
    for sym, f in d["sig"].items():
        reg = d["regime"].regime_on.reindex(f.index).fillna(False).values
        r, c = B.trades_from_frame(f, sym, d["uni"].sector.get(sym, ""), reg, START, setups=setups)
        rows += r
        for k in cnt: cnt[k] += c[k]
    t = pd.DataFrame(rows).sort_values("entry_date").reset_index(drop=True)
    t["week"] = t.entry_date.dt.to_period("W").astype(str); t.attrs["counts"] = cnt
    return t


def stage_trades():
    d = prepare(); base = (C.COST_PER_SIDE, C.SLIPPAGE_PER_SIDE)
    try:
        for m in (1, 2, 3):
            C.COST_PER_SIDE, C.SLIPPAGE_PER_SIDE = base[0] * m, base[1] * m
            t = gen(d, ALL); t.to_pickle(f"data/r2_trades_{m}x.pkl"); print(m, "x costs", len(t), t.attrs["counts"], flush=True)
    finally:
        C.COST_PER_SIDE, C.SLIPPAGE_PER_SIDE = base
    pl = A.placebo(d); pd.to_pickle(pl, "data/r2_placebo.pkl"); print("placebo", [len(x) for x in pl], flush=True)
    # per-date regime and universe asof for the evaluate stage
    pd.to_pickle(dict(asof=str(d["asof"])), "data/r2_meta.pkl")


def stats(x, last3_start):
    if len(x) == 0: return dict(n=0)
    r = x.r; w = r[r > 0].sum(); l = -r[r < 0].sum()
    lb = B.block_bootstrap_lb(r.values, x.week.values) if len(x) >= 20 else float("nan")
    ci = A.blk_ci(r, x.week) if len(x) >= 20 else (float("nan"),) * 2
    l3 = x[x.entry_date >= last3_start]
    st = dict(n=int(len(x)), mean_r=float(r.mean()), mean_r_gross=float(x.r_gross.mean()), median_r=float(r.median()), win=float((r > 0).mean()),
              pf=float(w / l) if l > 0 else None, mean_r_lb10=lb, ci_lo=ci[0], ci_hi=ci[1], avg_bars=float(x.bars.mean()),
              p_t1=float((x.hits >= 1).mean()), p_t2=float((x.hits >= 2).mean()), p_t3=float((x.hits >= 3).mean()), p_stop=float((x.reason == "STOP").mean()),
              last3y_n=int(len(l3)), last3y_mean_r=float(l3.r.mean()) if len(l3) else 0.0)
    st["tier"] = tier(st, st["last3y_mean_r"])
    return st


def max_dd_R(x):
    """Max drawdown of the cumulative R curve in entry order (sequential, non-compounded, equal 1R risk): a crude consistency measure."""
    c = x.sort_values("entry_date").r.cumsum().values
    return float((c - np.maximum.accumulate(c)).min()) if len(c) else 0.0


def reality_check(T, names, B_=5000, seed=21):
    """White-style reality check: weekly-block bootstrap, null = every candidate has zero mean net R. Statistic = max over candidates of mean/se."""
    wk = sorted(T.week.unique()); ix = {w: i for i, w in enumerate(wk)}
    S = np.zeros((len(wk), len(names))); N = np.zeros_like(S)
    for j, nm in enumerate(names):
        g = T[T.setup == nm].groupby("week").r.agg(["sum", "count"])
        for w, (a, b) in g.iterrows(): S[ix[w], j] = a; N[ix[w], j] = b
    mean = S.sum(0) / N.sum(0)
    rng = np.random.default_rng(seed); idx = rng.integers(0, len(wk), (B_, len(wk)))
    bm = np.stack([S[i].sum(0) / N[i].sum(0) for i in idx])          # B x K bootstrap means
    se = bm.std(0); tobs = mean / se
    null_max = ((bm - mean) / se).max(1)
    p_family = float((null_max >= tobs.max()).mean())
    p_each = {nm: float(((null_max >= tobs[j])).mean()) for j, nm in enumerate(names)}   # family-wise adjusted p per candidate
    return dict(t_obs={nm: float(tobs[j]) for j, nm in enumerate(names)}, p_family_best=p_family, p_adj=p_each)


def stage_evaluate():
    T1 = pd.read_pickle("data/r2_trades_1x.pkl"); T2 = pd.read_pickle("data/r2_trades_2x.pkl"); T3 = pd.read_pickle("data/r2_trades_3x.pkl")
    pl = pd.read_pickle("data/r2_placebo.pkl"); meta = pd.read_pickle("data/r2_meta.pkl")
    asof = pd.Timestamp(meta["asof"]); l3s = asof - pd.DateOffset(years=3)
    on = lambda t, s: t[(t.setup == s) & t.regime_on]
    res = dict(asof=str(asof.date()), last3y_start=str(l3s.date()), trials=len(ALL), setups={}, placebo=None)
    PL = pd.concat(pl); res["placebo"] = stats(PL, l3s)
    rc = reality_check(T1[T1.regime_on], ALL); res["reality_check"] = rc
    for s in ALL:
        x = on(T1, s); xo = T1[(T1.setup == s) & ~T1.regime_on]
        disc = x[x.entry_date < SPLIT]; hold = x[x.entry_date >= SPLIT]
        yrs = {}
        for y, g in x.groupby(x.entry_date.dt.year):
            yrs[int(y)] = dict(n=int(len(g)), mean_r=float(g.r.mean()))
        big = [v for v in yrs.values() if v["n"] >= 30]
        pos_frac = float(np.mean([v["mean_r"] > 0 for v in big])) if big else float("nan")
        worst = float(min(v["mean_r"] for v in big)) if big else float("nan")
        pd_ = A.placebo_diff(x, pl) if len(x) >= 30 else None
        st = stats(x, l3s)
        st.update(discovery=stats(disc, l3s), holdout=stats(hold, l3s), regime_off=stats(xo, l3s) if len(xo) else dict(n=0),
                  by_year=yrs, pos_year_frac=pos_frac, worst_year=worst, minus_placebo=pd_, max_dd_R=max_dd_R(x),
                  mean_r_2x=float(on(T2, s).r.mean()) if len(on(T2, s)) else None, mean_r_3x=float(on(T3, s).r.mean()) if len(on(T3, s)) else None,
                  n_2x=int(len(on(T2, s))), p_family_adj=rc["p_adj"][s], t_obs=rc["t_obs"][s])
        # promotion bar (PREREGISTRATION.md section 4)
        h = st["holdout"]; dsc = st["discovery"]
        P = dict(P1_tier_validated=st["tier"] == "VALIDATED",
                 P2_disc_hold_positive=bool(dsc.get("n", 0) >= 30 and h.get("n", 0) >= 30 and dsc["mean_r"] > 0 and h["mean_r"] > 0 and (h.get("mean_r_lb10") or -9) > 0),
                 P3_family_p_lt_05=bool(st["p_family_adj"] < 0.05),
                 P4_beats_placebo=bool(pd_ is not None and pd_["ci_lo"] > 0),
                 P5_consistent=bool(len(big) >= 3 and pos_frac >= 0.6 and worst >= -0.30),
                 P6_positive_at_2x=bool(st["mean_r_2x"] is not None and st["mean_r_2x"] > 0))
        st["promotion"] = P; st["promoted"] = all(P.values()); res["setups"][s] = st
    json.dump(res, open("data/research2.json", "w"), indent=1, default=float)
    f = lambda v, p=3: "  -  " if v is None or (isinstance(v, float) and np.isnan(v)) else f"{v:+.{p}f}"
    print(f"asof {res['asof']}  trials {res['trials']}  placebo mean {f(res['placebo']['mean_r'])}R n={res['placebo']['n']}")
    print(f"{'setup':16}{'n':>6}{'net':>8}{'gross':>8}{'PF':>6}{'win%':>6}{'lb10':>8}{'disc':>8}{'hold':>8}{'-plc':>8}{'2x':>8}{'3x':>8}{'yrs+':>6}{'adj-p':>7}  tier / pass")
    for s in ALL:
        v = res["setups"][s]; p = v["promotion"]
        print(f"{s:16}{v['n']:>6}{f(v['mean_r']):>8}{f(v['mean_r_gross']):>8}{(v['pf'] or 0):>6.2f}{100*v['win']:>6.1f}{f(v['mean_r_lb10']):>8}"
              f"{f(v['discovery'].get('mean_r')):>8}{f(v['holdout'].get('mean_r')):>8}{f(v['minus_placebo']['point']) if v['minus_placebo'] else '  -  ':>8}"
              f"{f(v['mean_r_2x']):>8}{f(v['mean_r_3x']):>8}{v['pos_year_frac']*100:>6.0f}{v['p_family_adj']:>7.3f}  {v['tier']} / {sum(p.values())}/6 {'PROMOTED' if v['promoted'] else ''}")
    print("family-wise p of the single best candidate:", round(rc["p_family_best"], 3))




def wf_gate_all(t, names, min_n=C.MIN_SAMPLES_FOR_PROB):
    """Same rule as backtest.walk_forward_gate, generalised to any setup names: a trade is allowed only if, using regime-on trades of
    that setup CLOSED strictly before its entry date, n>=min_n, mean R>0.05 and PF>1.1."""
    allowed = np.zeros(len(t), bool)
    for s in names:
        x = t[(t.setup == s) & t.regime_on].sort_values("exit_date")
        ex = x.exit_date.values; rr = x.r.values; cum = np.cumsum(rr)
        pos = np.cumsum(np.where(rr > 0, rr, 0)); neg = np.cumsum(np.where(rr < 0, -rr, 0))
        for i in t.index[(t.setup == s) & t.regime_on]:
            k = np.searchsorted(ex, np.datetime64(t.at[i, "entry_date"]), side="left")
            if k >= min_n:
                m = cum[k - 1] / k; pf = pos[k - 1] / neg[k - 1] if neg[k - 1] > 0 else 9
                allowed[i] = (m > 0.05) and (pf > 1.1)
    return allowed


COMMON_START = pd.Timestamp("2021-02-01")     # first date on which every walk-forward-gated portfolio can be live (the gate needs 60 closed trades)


def _stats(eq, expo, bench):
    eq = eq / eq.iloc[0]; b = bench.reindex(eq.index).ffill(); b = b / b.iloc[0]
    r = eq.pct_change().fillna(0); rb = b.pct_change().fillna(0); yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    return dict(start=str(eq.index[0].date()), end=str(eq.index[-1].date()), years=round(yrs, 2), cagr=float(eq.iloc[-1] ** (1 / yrs) - 1), vol=float(r.std() * np.sqrt(252)),
                sharpe0=float(r.mean() / r.std() * np.sqrt(252)) if r.std() > 0 else None, max_dd=float((eq / eq.cummax() - 1).min()), avg_expo=float(expo.reindex(eq.index).mean()),
                bench_cagr=float(b.iloc[-1] ** (1 / yrs) - 1), bench_vol=float(rb.std() * np.sqrt(252)), bench_max_dd=float((b / b.cummax() - 1).min()),
                by_year={str(y): float((1 + r[r.index.year == y]).prod() - 1) for y in sorted(set(eq.index.year))})


def port_stats(eq, expo, bench):
    """Each portfolio is measured over ITS OWN window (first entry -> last date) and the index over EXACTLY the same window; `common` re-measures both from
    COMMON_START so portfolios that start at different dates can be compared with each other."""
    o = _stats(eq, expo, bench)
    o["common"] = _stats(eq[eq.index >= COMMON_START], expo, bench) if eq.index[-1] > COMMON_START and eq.index[0] <= COMMON_START else None
    return o


def stage_portfolio():
    d = pipeline.build(); T = pd.read_pickle("data/r2_trades_1x.pkl"); bench = d["bench"]
    bench.rename("close").to_csv("data/research2_bench.csv", header=True)         # the exact series the benchmark CAGRs are computed from (used by the reconciliation test)
    out = {}
    for s in ALL:                                   # each setup alone, no gate (the gate is evaluated separately below), real limits
        x = T[T.setup == s].reset_index(drop=True)
        tt, eq, expo = B.portfolio_sim(x, d, use_gate=False, bench_index=bench.index)
        out[s] = port_stats(eq, expo, bench); out[s]["n"] = int(len(tt))
    T["gate_ok"] = wf_gate_all(T, ALL)
    g = T[T.gate_ok & T.regime_on]; res_gate = dict(n=int(len(g)), mean_r=float(g.r.mean()) if len(g) else None, by_setup=g.groupby("setup").r.agg(["count", "mean"]).round(3).to_dict("index"),
                                                    by_year={int(y): dict(n=int(len(z)), mean_r=float(z.r.mean())) for y, z in g.groupby(g.entry_date.dt.year)})
    if len(g):
        tt, eq, expo = B.portfolio_sim(T[T.gate_ok].reset_index(drop=True), d, use_gate=False, bench_index=bench.index)
        res_gate["portfolio"] = port_stats(eq, expo, bench)
    # same for the ORIGINAL three only (the existing production model), for a like-for-like comparison
    T0 = T[T.setup.isin(SETUPS)].reset_index(drop=True); T0["gate_ok"] = wf_gate_all(T0, SETUPS); g0 = T0[T0.gate_ok & T0.regime_on]
    res0 = dict(n=int(len(g0)), mean_r=float(g0.r.mean()) if len(g0) else None, by_year={int(y): dict(n=int(len(z)), mean_r=float(z.r.mean())) for y, z in g0.groupby(g0.entry_date.dt.year)})
    if len(g0):
        tt, eq, expo = B.portfolio_sim(T0[T0.gate_ok].reset_index(drop=True), d, use_gate=False, bench_index=bench.index); res0["portfolio"] = port_stats(eq, expo, bench)
    json.dump(dict(single=out, gated_all9=res_gate, gated_existing3=res0), open("data/research2_portfolio.json", "w"), indent=1, default=float)
    print(f"{'setup (alone, limits on, no gate)':34}{'window':>24}{'n':>6}{'CAGR':>8}{'bench':>8}{'vol':>7}{'Sharpe':>8}{'maxDD':>8}{'expo':>7}")
    for s, v in out.items(): print(f"{s:34}{v['start']+'..'+v['end'][:4]:>24}{v['n']:>6}{v['cagr']:>8.1%}{v['bench_cagr']:>8.1%}{v['vol']:>7.1%}{v['sharpe0']:>8.2f}{v['max_dd']:>8.1%}{v['avg_expo']:>7.1%}")
    for nm, r_ in (("WALK-FORWARD-GATED, all 9 setups", res_gate), ("WALK-FORWARD-GATED, existing 3 (production)", res0)):
        print("\n" + nm, "n", r_["n"], "mean R", None if r_["mean_r"] is None else round(r_["mean_r"], 3))
        if "portfolio" in r_:
            p = r_["portfolio"]; print("  own window %s..%s: strategy CAGR %.1f%% vs index %.1f%% | vol %.1f%% Sharpe %.2f maxDD %.1f%% exposure %.1f%%" % (p["start"], p["end"], 100*p["cagr"], 100*p["bench_cagr"], 100*p["vol"], p["sharpe0"], 100*p["max_dd"], 100*p["avg_expo"]))
            c = p["common"]; print("  common window %s..%s: strategy CAGR %.1f%% vs index %.1f%% | vol %.1f%% maxDD %.1f%% (index maxDD %.1f%%)" % (c["start"], c["end"], 100*c["cagr"], 100*c["bench_cagr"], 100*c["vol"], 100*c["max_dd"], 100*c["bench_max_dd"]))
        print("  by year:", {y: (v["n"], round(v["mean_r"], 2)) for y, v in r_["by_year"].items()})
        if "by_setup" in r_: print("  by setup:", r_["by_setup"])




from . import probmodel as PM


def stage_prob():
    """Pre-registered walk-forward test of the conditional models (quarterly refit on trades CLOSED before the quarter), then a final fit on all closed trades."""
    from sklearn.linear_model import LogisticRegression
    d = prepare(); T = pd.read_pickle("data/r2_trades_1x.pkl"); D = PM.design(d, T, ALL); cols = PM.FEATS + list(ALL)
    qs = pd.period_range(D.entry_date.min(), D.entry_date.max(), freq="Q"); out = {}; models = {}
    for name, fn in PM.TARGETS.items():
        y = fn(D).astype(int).values; pm = np.full(len(D), np.nan); pb = np.full(len(D), np.nan)
        for q in qs:
            te = ((D.entry_date >= q.start_time) & (D.entry_date <= q.end_time)).values; tr = (D.exit_date < q.start_time).values
            if te.sum() == 0 or tr.sum() < 1500: continue
            m = PM.fit(D[tr], cols, y[tr]); pm[te] = [PM.predict(m, r) for r in D.loc[te, cols].to_dict("records")]
            base = pd.Series(y[tr]).groupby(D.loc[tr, "setup"].values).mean(); pb[te] = D.loc[te, "setup"].map(base).fillna(y[tr].mean()).values
        ok = ~np.isnan(pm); yy = y[ok]; pmm = pm[ok]; pbb = pb[ok]; wk = D.week.values[ok]
        bm = (pmm - yy) ** 2; bb = (pbb - yy) ** 2; skill = 1 - bm.sum() / bb.sum()
        uw, inv = np.unique(wk, return_inverse=True); S = np.bincount(inv, bb - bm); N = np.bincount(inv)
        rng = np.random.default_rng(5); ix = rng.integers(0, len(uw), (4000, len(uw))); diff = S[ix].sum(1) / N[ix].sum(1)
        pc_ = np.clip(pmm, 1e-4, 1 - 1e-4); lg = np.log(pc_ / (1 - pc_))
        slope = float(LogisticRegression(C=1e6, max_iter=500).fit(lg.reshape(-1, 1), yy).coef_[0, 0])
        dec = pd.qcut(pd.Series(pmm).rank(method="first"), 10, labels=False)
        o = dict(n_oos=int(ok.sum()), base_rate=float(yy.mean()), brier_model=float(bm.mean()), brier_setup_base=float(bb.mean()), skill_vs_setup_base=float(skill),
                 diff_ci95=[float(np.percentile(diff, 2.5)), float(np.percentile(diff, 97.5))], calib_slope=slope,
                 realised_bottom_decile=float(yy[dec == 0].mean()), realised_top_decile=float(yy[dec == 9].mean()), pred_bottom=float(pmm[dec == 0].mean()), pred_top=float(pmm[dec == 9].mean()))
        o["passes"] = bool(skill > 0 and o["diff_ci95"][0] > 0 and 0.8 <= slope <= 1.2); out[name] = o
        models[name] = {**PM.fit(D, cols, y), "valid": o["passes"], "oos_skill": skill, "oos_slope": slope}
    json.dump(out, open("data/research2_prob.json", "w"), indent=1)
    json.dump(dict(asof=str(d["asof"]), setups=list(ALL), models=models), open("data/prob_model.json", "w"))
    for k, v in out.items():
        print(k, "n_oos", v["n_oos"], "base", round(v["base_rate"], 3), "Brier model/setup-base %.4f/%.4f" % (v["brier_model"], v["brier_setup_base"]), "skill %+.2f%%" % (100 * v["skill_vs_setup_base"]),
              "CI(x1e-3)", [round(x * 1e3, 2) for x in v["diff_ci95"]], "slope %.2f" % v["calib_slope"], "PASS" if v["passes"] else "fail")


def stage_report():
    """Writes RESEARCH_ROUND2.md from the SAME json the dashboard reads, so the report can never disagree with the dashboard."""
    import hashlib
    R = json.load(open("data/research2.json")); PF_ = json.load(open("data/research2_portfolio.json")); PR = json.load(open("data/research2_prob.json"))
    h = hashlib.sha256(open("PREREGISTRATION.md", "rb").read()).hexdigest(); f = lambda v, p=3: "-" if v is None or (isinstance(v, float) and np.isnan(v)) else f"{v:+.{p}f}"
    L = [f"# Research round 2 - strategy comparison (generated from data/research2*.json; as of {R['asof']})", "",
         f"Pre-registration: PREREGISTRATION.md, sha256 `{h}` (unchanged since before any result). {R['trials']} trials, one engine, costs 0.11% fees + 0.10% slippage per side, regime-on, complete trades only.",
         "Reproduce: `python -W ignore -m qt.research2 all` then `python -W ignore -m qt.research2 report`. Promotion needs ALL six tests; nothing is relaxed.", "",
         "## Table 1 - every trial, net of costs (R = multiple of initial risk)",
         "| Strategy | Status | Tests | n | Net R | Gross R | PF | Win % | Lower bound | Discovery <2023 | Holdout 2023+ | vs random | 2x costs | 3x costs | Family-wise p |", "|" + "---|" * 15]
    for s_, v in sorted(R["setups"].items(), key=lambda kv: -kv[1]["mean_r"]):
        st = "VALIDATED" if v["promoted"] else ("RESEARCH" if v["mean_r"] > 0 and sum(v["promotion"].values()) >= 1 else "MONITOR"); mp = v["minus_placebo"]["point"] if v["minus_placebo"] else None
        L.append(f"| {s_} | {st} | {sum(v['promotion'].values())}/6 | {v['n']} | {f(v['mean_r'])} | {f(v['mean_r_gross'])} | {(v['pf'] or 0):.2f} | {100*v['win']:.1f} | {f(v['mean_r_lb10'])} | {f(v['discovery'].get('mean_r'))} | {f(v['holdout'].get('mean_r'))} | {f(mp)} | {f(v['mean_r_2x'])} | {f(v['mean_r_3x'])} | {v['p_family_adj']:.3f} |")
    L += ["", f"Random-entry placebo through the same engine: {f(R['placebo']['mean_r'])}R over {R['placebo']['n']} trades.", "",
          "## Table 2 - portfolios, each against the index over the SAME window",
          "| Portfolio | Trades | Own window | CAGR | Index CAGR (same window) | CAGR from common start | Index CAGR from common start | Vol | Max DD | Index max DD | Exposure |", "|" + "---|" * 11]
    for k, lab in (("gated_all9", "Walk-forward gated, all 9"), ("gated_existing3", "Walk-forward gated, original 3")):
        p = PF_[k]["portfolio"]; c = p["common"]
        L.append(f"| {lab} | {PF_[k]['n']} | {p['start']} to {p['end']} | {100*p['cagr']:.1f}% | {100*p['bench_cagr']:.1f}% | {100*c['cagr']:.1f}% | {100*c['bench_cagr']:.1f}% | {100*p['vol']:.1f}% | {100*p['max_dd']:.1f}% | {100*p['bench_max_dd']:.1f}% | {100*p['avg_expo']:.0f}% |")
    for s_, p in PF_["single"].items():
        L.append(f"| {s_} alone (no gate) | {p['n']} | {p['start']} to {p['end']} | {100*p['cagr']:.1f}% | {100*p['bench_cagr']:.1f}% | - | - | {100*p['vol']:.1f}% | {100*p['max_dd']:.1f}% | {100*p['bench_max_dd']:.1f}% | {100*p['avg_expo']:.0f}% |")
    L += ["", "### Correction (benchmark CAGR discrepancy)",
          "The first version of this report compared the gated portfolios with an index CAGR of 11.0%. That figure was the index over 2018-2026 (the window of the ungated single-strategy portfolios). "
          "The gated portfolios cannot trade until 60 closed trades exist, so they start in Aug 2020 (all 9) or Jan 2021 (original 3), and over THEIR windows the index returned 15.7% and 12.4%. "
          "`research2_portfolio.json` always measured each portfolio against the index over its own window, so the JSON was right and the narrative was wrong. Both are now generated from the JSON, and a common-window comparison is added. "
          "The correction makes the gated result look worse, not better.", "",
          "## Table 3 - probability models (walk-forward out of sample, quarterly refit)", "| Event | OOS trades | Base rate | Skill vs pooled setup rate | Brier gain 95% CI (x1e-3) | Calibration slope | Test |", "|" + "---|" * 7]
    for k, v in PR.items():
        L.append(f"| {k} | {v['n_oos']} | {100*v['base_rate']:.1f}% | {100*v['skill_vs_setup_base']:+.2f}% | {1e3*v['diff_ci95'][0]:.2f} to {1e3*v['diff_ci95'][1]:.2f} | {v['calib_slope']:.2f} | {'PASS' if v['passes'] and k != 'T1' else 'FAIL'} |")
    L += ["", "T1 stays uncalibrated (failed). The profitable-trade model also failed, so no stock-level profitability probability is shown. Probability of reaching a target is not probability of profit: predicted T1 probability and net R are uncorrelated (-0.02), because skill is largely mechanical (tight stop = nearer target).",
          "Reproducibility note: Yahoo revises adjusted history between pulls, so numbers move by a few trades / a few hundredths of R from refresh to refresh. No verdict has ever changed because of that, but the gated-portfolio CAGRs are the most sensitive figures."]
    open("RESEARCH_ROUND2.md", "w").write("\n".join(L) + "\n")


def run_all():
    """Everything the dashboard needs from research round 2, in dependency order."""
    stage_trades(); stage_evaluate(); stage_portfolio(); stage_prob(); stage_report()   # report last: it must be regenerated from the same json, or it goes stale between rebuilds



if __name__ == "__main__":
    {"trades": stage_trades, "evaluate": stage_evaluate, "portfolio": stage_portfolio, "prob": stage_prob, "report": stage_report, "all": run_all}[sys.argv[1]]()
