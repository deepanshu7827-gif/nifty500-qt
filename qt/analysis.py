"""Diagnostic analysis of the v2 backtest. Read-only: it never changes a rule, threshold or parameter.
Run:  python -W ignore -m qt.analysis      -> prints tables, writes data/analysis_v2.json
"""
import json, numpy as np, pandas as pd
from . import config as C, pipeline, backtest as B, plan as P
from .portfolio import DEFAULT_LIMITS

ANN = 252


def pf(x):
    w = x[x > 0].sum(); l = -x[x < 0].sum(); return float(w / l) if l > 0 else float("nan")


def blk_ci(x, weeks, B_=2000, seed=3):
    """95% CI of the mean, resampling whole calendar weeks (signals cluster in time)."""
    rng = np.random.default_rng(seed); g = pd.Series(x.values).groupby(weeks.values).agg(["sum", "count"]); s, n = g["sum"].values, g["count"].values
    idx = rng.integers(0, len(g), (B_, len(g))); m = s[idx].sum(1) / n[idx].sum(1)
    return float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def summarize(x):
    if len(x) == 0: return dict(n=0)
    lo, hi = blk_ci(x.r, x.week) if len(x) >= 20 else (float("nan"),) * 2
    return dict(n=int(len(x)), mean_r=float(x.r.mean()), ci_lo=lo, ci_hi=hi, win=float((x.r > 0).mean()), pf=pf(x.r), p_t1=float((x.hits >= 1).mean()),
                p_stop=float((x.reason == "STOP").mean()), mean_r_time=float(x[x.reason == "TIME"].r.mean()) if (x.reason == "TIME").any() else None)


def placebo(d, seeds=8, regime_only=True):
    """Same execution engine, same stop construction, but entries on RANDOM liquid bars (no setup rule). Tells us how much of the
    result is just 'long a liquid Nifty 500 stock with this exit structure while the regime filter is on'."""
    out = []
    t0 = B.generate_trades(d); target = int(((t0.setup == "BREAKOUT") & t0.regime_on).sum())
    # number of eligible bars, to calibrate the sampling probability so counts match BREAKOUT
    elig = 0
    for sym, f in d["sig"].items():
        reg = d["regime"].regime_on.reindex(f.index).fillna(False).values
        elig += int((f.liquid.values & reg & (f.index >= pd.Timestamp("2018-01-01"))).sum())
    p = min(1.0, target * 1.6 / max(elig, 1))
    for sd in range(seeds):
        rng = np.random.default_rng(100 + sd); rows = []
        for sym, f in d["sig"].items():
            reg = d["regime"].regime_on.reindex(f.index).fillna(False).values
            g = f.copy(); ok = g.liquid.values & (reg if regime_only else True) & (rng.random(len(g)) < p)
            g["PLACEBO"] = ok
            r, _ = B.trades_from_frame(g, sym, d["uni"].sector.get(sym, ""), reg, pd.Timestamp("2018-01-01"), setups=["PLACEBO"])
            rows += r
        t = pd.DataFrame(rows); t["week"] = t.entry_date.dt.to_period("W").astype(str); out.append(t)
    return out


def placebo_diff(x, pl, B_=3000, seed=5):
    """Weekly-block bootstrap of mean(BREAKOUT R) - mean(placebo R). Weeks are resampled jointly so shared market drift cancels in the difference."""
    P = pd.concat(pl); wk = sorted(set(x.week) | set(P.week)); ix = {w: i for i, w in enumerate(wk)}
    def agg(df, div=1.0):
        s = np.zeros(len(wk)); n = np.zeros(len(wk))
        g = df.groupby("week").r.agg(["sum", "count"])
        for w, (a, b) in g.iterrows(): s[ix[w]] = a; n[ix[w]] = b
        return s / div, n / div
    sx, nx = agg(x); sp, npl = agg(P, div=len(pl))
    rng = np.random.default_rng(seed); idx = rng.integers(0, len(wk), (B_, len(wk)))
    d = sx[idx].sum(1) / nx[idx].sum(1) - sp[idx].sum(1) / npl[idx].sum(1)
    pe = x.r.mean() - P.r.mean()
    return dict(point=float(pe), ci_lo=float(np.percentile(d, 2.5)), ci_hi=float(np.percentile(d, 97.5)), frac_boot_positive=float((d > 0).mean()))


def portfolio_risk(t, d, bench, use_gate):
    tt, eq, expo = B.portfolio_sim(t, d, use_gate=use_gate, bench_index=d["bench"].index)
    b = bench.reindex(eq.index.union(bench.index)).ffill().reindex(eq.index); ok = b.notna(); eq, b, expo = eq[ok], b[ok], expo[ok]
    eq = eq / eq.iloc[0]; b = b / b.iloc[0]
    r = eq.pct_change().fillna(0); rb = b.pct_change().fillna(0); yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    rf = 0.065 / ANN
    def stats(rr, curve):
        vol = rr.std() * np.sqrt(ANN); cagr = curve.iloc[-1] ** (1 / yrs) - 1; dd = (curve / curve.cummax() - 1).min()
        dn = rr[rr < 0].std() * np.sqrt(ANN)
        return dict(cagr=float(cagr), vol=float(vol), sharpe_rf0=float(rr.mean() / rr.std() * np.sqrt(ANN)), sharpe_rf65=float((rr.mean() - rf) / rr.std() * np.sqrt(ANN)),
                    sortino_rf0=float(rr.mean() * ANN / dn) if dn > 0 else None, max_dd=float(dd), calmar=float(cagr / -dd) if dd < 0 else None)
    s = stats(r, eq); bs = stats(rb, b)
    cov = np.cov(r, rb); beta = cov[0, 1] / cov[1, 1]; alpha = (r.mean() - beta * rb.mean()) * ANN
    # exposure-matched benchmark: hold the index only on days the strategy is invested, in the same proportion; idle cash 0%
    em = (1 + rb * expo.clip(upper=1)).cumprod(); ems = stats(em.pct_change().fillna(0), em)
    # same average exposure, always on
    ec = (1 + rb * float(expo.mean())).cumprod(); ecs = stats(ec.pct_change().fillna(0), ec)
    # idle cash earning 6.5% (flat assumption) instead of 0%
    cash = (1 + r + (1 - expo.clip(upper=1)) * rf).cumprod(); cs = stats(cash.pct_change().fillna(0), cash)
    inm = expo > 0
    return dict(trades=int(len(tt)), years=round(yrs, 2), avg_exposure=float(expo.mean()), pct_days_invested=float(inm.mean()), avg_exposure_when_invested=float(expo[inm].mean()),
                max_exposure=float(expo.max()), strategy=s, benchmark=bs, exposure_matched_benchmark=ems, constant_exposure_benchmark=ecs, strategy_with_cash_at_6p5=cs,
                beta=float(beta), alpha_ann=float(alpha), corr=float(np.corrcoef(r, rb)[0, 1]), cagr_per_unit_exposure=float(s["cagr"] / expo.mean()),
                by_year={str(y): dict(strategy=float((1 + r[r.index.year == y]).prod() - 1), benchmark=float((1 + rb[rb.index.year == y]).prod() - 1), exposure=float(expo[expo.index.year == y].mean())) for y in sorted(set(eq.index.year))})


def main():
    d = pipeline.build(); t = B.generate_trades(d); res = {}
    cnt = t.attrs["counts"]
    # 1. reconciliation
    rec = t.groupby(["setup", "regime_on"]).size().unstack(fill_value=0); rec.columns = ["regime_off", "regime_on"]
    res["reconcile"] = dict(signals=cnt["signals"], no_fill=cnt["no_fill"], censored=cnt["censored"], pending=cnt["pending"], complete=len(t),
                            by_setup=rec.to_dict("index"), regime_on_total=int(rec.regime_on.sum()), regime_off_total=int(rec.regime_off.sum()))
    print("RECONCILE", json.dumps(res["reconcile"]))
    x = t[(t.setup == "BREAKOUT") & t.regime_on].copy(); n = len(x)
    # 2. exit distribution
    g = x.groupby("reason").agg(n=("r", "size"), mean_r=("r", "mean"), sum_r=("r", "sum"), avg_bars=("bars", "mean")); g["share"] = g.n / n; g["contribution_r"] = g.sum_r / n
    res["exits"] = g.round(4).to_dict("index")
    hx = x.groupby("hits").agg(n=("r", "size"), mean_r=("r", "mean"), sum_r=("r", "sum")); hx["share"] = hx.n / n; hx["contribution_r"] = hx.sum_r / n
    res["by_targets_hit"] = hx.round(4).to_dict("index")
    res["time_exit_by_hits"] = x[x.reason == "TIME"].groupby("hits").r.agg(["size", "mean"]).round(4).to_dict("index")
    res["expectancy"] = dict(net=float(x.r.mean()), gross=float(x.r_gross.mean()), cost_drag=float(x.r_gross.mean() - x.r.mean()), median=float(x.r.median()),
                             top5pct_contrib=float(x.r.sort_values(ascending=False).iloc[:int(n * .05)].sum() / n))
    print(g.round(4)); print(hx.round(4)); print(res["time_exit_by_hits"], res["expectancy"])
    # 3. calendar year and regime
    t["year"] = t.entry_date.dt.year; x["year"] = x.entry_date.dt.year
    yr = {str(y): summarize(x[x.year == y]) for y in sorted(x.year.unique())}; res["breakout_by_year"] = yr
    yr_off = {str(y): summarize(t[(t.setup == "BREAKOUT") & ~t.regime_on & (t.year == y)]) for y in sorted(t.year.unique())}; res["breakout_regime_off_by_year"] = yr_off
    res["breakout_by_regime"] = dict(on=summarize(x), off=summarize(t[(t.setup == "BREAKOUT") & ~t.regime_on]))
    for s in ("PULLBACK", "REVERSAL"):
        res[f"{s.lower()}_by_year"] = {str(y): summarize(t[(t.setup == s) & t.regime_on & (t.year == y)]) for y in sorted(t.year.unique())}
    bench = d["bench"]; res["index_year_return"] = {str(y): float(bench[bench.index.year == y].iloc[-1] / bench[bench.index.year < y].iloc[-1] - 1) for y in sorted(set(bench.index.year)) if y >= 2018}
    # sub-regimes: breadth and index trend at signal date
    reg = d["regime"]; cols = list(reg.columns); res["regime_columns"] = cols
    bcol = next((c for c in cols if "b50" in c.lower() or "breadth" in c.lower()), None)
    if bcol is not None:
        bb = reg[bcol].reindex(x.sig_date).values; x["breadth"] = bb
        x["breadth_bucket"] = pd.cut(x.breadth, [-1, 50, 60, 70, 101] if np.nanmax(bb) > 1.5 else [-1, .5, .6, .7, 1.01])
        res["breakout_by_breadth"] = {str(k): summarize(v) for k, v in x.groupby("breadth_bucket", observed=True)}
        print(res["breakout_by_breadth"])
    ib = bench.rolling(200).mean().reindex(x.sig_date).values; x["idx_vs_200"] = bench.reindex(x.sig_date).values / ib - 1
    x["idx_bucket"] = pd.cut(x.idx_vs_200, [-1, 0.03, 0.08, 0.13, 1]); res["breakout_by_index_vs_200d"] = {str(k): summarize(v) for k, v in x.groupby("idx_bucket", observed=True)}
    pre = x[x.entry_date < "2023-01-01"]; p23 = x[(x.entry_date >= "2023-01-01") & (x.entry_date < "2024-01-01")]; l3 = x[x.entry_date >= pd.Timestamp(d["asof"]) - pd.DateOffset(years=3)]
    res["windows"] = dict(pre2023=summarize(pre), y2023=summarize(p23), last3y=summarize(l3), last3y_start=str((pd.Timestamp(d["asof"]) - pd.DateOffset(years=3)).date()),
                          ex_2020_2021=summarize(x[~x.year.isin([2020, 2021])]), all=summarize(x))
    print(json.dumps(yr, indent=0)[:1800]); print(res["windows"])
    # placebo
    pl = placebo(d); pm = [p.r.mean() for p in pl]
    plx = pd.concat(pl); plx["year"] = plx.entry_date.dt.year
    res["placebo"] = dict(seeds=len(pl), mean_n=float(np.mean([len(p) for p in pl])), mean_r_by_seed=[float(v) for v in pm], mean_r=float(np.mean(pm)), sd_across_seeds=float(np.std(pm)),
                          time_exit_share=float((plx.reason == "TIME").mean()), p_stop=float((plx.reason == "STOP").mean()), p_t1=float((plx.hits >= 1).mean()),
                          by_year={str(y): float(v) for y, v in plx.groupby("year").r.mean().items()},
                          breakout_minus_placebo=float(x.r.mean() - np.mean(pm)))
    res["placebo"]["difference_vs_breakout"] = placebo_diff(x, pl)
    xy = x.groupby("year").r.mean(); res["placebo"]["diff_by_year"] = {str(y): float(xy[y] - plx[plx.year == y].r.mean()) for y in xy.index if (plx.year == y).any()}
    print("PLACEBO", res["placebo"])
    # 4. survivorship diagnostics
    first = {s: f.index[0] for s, f in d["sig"].items()}; start = pd.Timestamp("2018-01-01")
    late = {s for s, dt in first.items() if dt > start + pd.Timedelta(days=30)}
    x["age_bars"] = [int(d["sig"][s].index.get_indexer([dt])[0]) for s, dt in zip(x.symbol, x.sig_date)]
    young = x[(x.symbol.isin(late)) & (x.age_bars < 500)]; old = x.drop(young.index)
    res["survivorship"] = dict(n_late_listed=len(late), universe_with_data=len(first), signals_in_first_2y_of_listing=summarize(young), all_other_signals=summarize(old), all=summarize(x),
                               late_listed_share_of_signals=float(x.symbol.isin(late).mean()))
    print(res["survivorship"])
    # 5. portfolio risk
    bench_s, _ = __import__("qt.benchmark", fromlist=["x"]).load_benchmark(d["bench"])
    res["portfolio"] = {k: portfolio_risk(t, d, bench_s, g) for k, g in (("walk_forward_gated", True), ("ungated_regime_on_paper", False))}
    for k, v in res["portfolio"].items(): print(k, json.dumps({a: v[a] for a in v if a != "by_year"}, indent=0)[:1800])
    (C.ROOT / "data" / "analysis_v2.json").write_text(json.dumps(res, indent=1, default=lambda o: None if o != o else str(o)))
    return res


if __name__ == "__main__":
    main()
