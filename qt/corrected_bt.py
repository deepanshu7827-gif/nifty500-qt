"""PHASE 2b - the existing baseline re-run under corrected backtest assumptions, step by step, so each correction's effect is visible.
  python -W ignore -m qt.corrected_bt        -> data/corrected_backtest.json + CORRECTED_BACKTEST.md

Nothing here changes a trading rule, indicator, threshold, gate or risk limit. Only the MEASUREMENT is corrected:
  S0  as published                      price-index benchmark, no eligibility screen, flat 0.10% slippage
  S1  + Nifty 500 TOTAL RETURN index    same trades, honest benchmark (niftyindices.com TRI, data/nifty500_tri.csv)
  S2  + point-in-time eligibility       a trade is allowed only if, using data up to the day BEFORE the signal, the stock had >=250 sessions of
                                        history and a 60-session median traded value >= Rs 2 crore. (A PROXY: see LIMITS.)
  S3  + liquidity-tiered slippage       extra slippage per side by that same point-in-time traded value; the walk-forward gate is re-run on the adjusted R
  S4  S3 under 2x costs                 stress test
LIMITS (stated in the output, never hidden): true historical Nifty 500 membership and prices of stocks that were delisted or dropped out are NOT
available from free sources, so survivorship bias is reduced (seasoning/liquidity screen) but NOT removed. Prices are an unofficial Yahoo feed."""
import json, sqlite3, hashlib, numpy as np, pandas as pd
from . import config as C, backtest as B, benchmark as BM
from .research2 import wf_gate_all, port_stats, reality_check
from .signals import SETUPS
from . import candidates as K

CR = 1e7                                         # one crore rupees
MIN_SESSIONS, MIN_TV = 250, 2 * CR               # eligibility proxy
TIERS = [(25 * CR, 0.0), (5 * CR, 0.0010), (2 * CR, 0.0025)]   # (traded value >=, EXTRA slippage per side as a fraction); below MIN_TV is excluded
HOLDOUT = pd.Timestamp("2023-01-01")


def liquidity_table():
    """Per symbol: date -> (sessions of history so far, median traded value over the previous 60 sessions), both using ONLY data before that date."""
    c = sqlite3.connect(str(C.DB_PATH) if hasattr(C, "DB_PATH") else "data/qt.sqlite")
    b = pd.read_sql("select symbol, ts, close, volume from bars where tf='1d'", c)
    b["date"] = pd.to_datetime(b.ts, unit="s").dt.normalize(); out = {}
    for sym, g in b.groupby("symbol"):
        g = g.sort_values("date").drop_duplicates("date").set_index("date"); tv = (g.close * g.volume)
        out[sym] = pd.DataFrame(dict(n=np.arange(len(g)), tv=tv.rolling(60, min_periods=30).median()), index=g.index).shift(1)   # shift: strictly prior data
    return out


def price_index():
    c = sqlite3.connect("data/qt.sqlite")
    b = pd.read_sql("select ts, adj_close from bars where tf='1d' and symbol=?", c, params=(C.BENCHMARK_SYMBOL,))
    return pd.Series(b.adj_close.values, index=pd.to_datetime(b.ts, unit="s").dt.normalize()).sort_index()


def annotate(T, L):
    n = np.full(len(T), np.nan); tv = np.full(len(T), np.nan)
    for i, (s, d) in enumerate(zip(T.symbol.values, T.sig_date.values)):
        g = L.get(s)
        if g is None: continue
        k = g.index.searchsorted(pd.Timestamp(d), side="right") - 1
        if k >= 0: n[i], tv[i] = g.n.values[k], g.tv.values[k]
    T = T.copy(); T["sessions"] = n; T["tv"] = tv; return T


def extra_slip(tv):
    e = np.full(len(tv), np.nan)
    for i, v in enumerate(tv):
        if not np.isfinite(v) or v < MIN_TV: continue
        e[i] = next(x for lim, x in TIERS if v >= lim)
    return e


def apply_slippage(T, mult=1.0):
    """Charge the extra slippage on entry and exit: R falls by 2*extra/risk_frac; the first and last daily path points fall by `extra`."""
    T = T.copy(); ex = T.extra.values * mult; T["r"] = T.r.values - 2 * ex / T.risk_frac.values; T["ret"] = T.ret.values - 2 * ex
    dl = []
    for p, e in zip(T.daily.values, ex):
        p = np.array(p, float).copy(); p[0] -= e; p[-1] -= e; dl.append(p)
    T["daily"] = dl; return T


def run_portfolio(T, names, price, tri, label):
    T = T.reset_index(drop=True); T["gate_ok"] = wf_gate_all(T, names); g = T[T.gate_ok & T.regime_on]
    o = dict(label=label, n_gated=int(len(g)), mean_r=float(g.r.mean()) if len(g) else None,
             pf=float(g.r[g.r > 0].sum() / -g.r[g.r < 0].sum()) if len(g) and (g.r < 0).any() else None)
    if len(g) == 0: return o, None
    tt, eq, expo = B.portfolio_sim(T[T.gate_ok].reset_index(drop=True), dict(bench=price), use_gate=False, bench_index=price.index)
    o["taken"] = int(len(tt)); o["vs_price_index"] = port_stats(eq, expo, price); o["vs_TRI"] = port_stats(eq, expo, tri)
    ho = eq[eq.index >= HOLDOUT]
    if len(ho) > 60:
        e2 = ho / ho.iloc[0]; b2 = tri.reindex(e2.index).ffill(); b2 = b2 / b2.iloc[0]; y = (e2.index[-1] - e2.index[0]).days / 365.25
        o["holdout_2023plus"] = dict(start=str(e2.index[0].date()), end=str(e2.index[-1].date()), cagr=float(e2.iloc[-1] ** (1 / y) - 1), tri_cagr=float(b2.iloc[-1] ** (1 / y) - 1),
                                     max_dd=float((e2 / e2.cummax() - 1).min()), tri_max_dd=float((b2 / b2.cummax() - 1).min()), n=int((tt.entry_date >= HOLDOUT).sum()),
                                     mean_r=float(tt[tt.entry_date >= HOLDOUT].r.mean()) if (tt.entry_date >= HOLDOUT).any() else None)
    # does the strategy beat the TRI by more than chance? block bootstrap of daily excess return over the same window
    r = eq.pct_change().fillna(0); b = tri.reindex(eq.index).ffill().pct_change().fillna(0); ex = (r - b).values[1:]
    rng = np.random.default_rng(11); bl = 20; nb = len(ex) // bl; idx = rng.integers(0, max(1, len(ex) - bl), (2000, nb))
    bm = np.array([np.concatenate([ex[i:i + bl] for i in row]).mean() for row in idx]) * 252
    o["excess_vs_TRI_annualised"] = dict(point=float(ex.mean() * 252), ci95=[float(np.percentile(bm, 2.5)), float(np.percentile(bm, 97.5))])
    by = {}
    for y, g2 in tt.groupby(tt.entry_date.dt.year): by[int(y)] = dict(n=int(len(g2)), mean_r=float(g2.r.mean()))
    o["by_year"] = by; return o, (tt, eq)


def main():
    T1 = pd.read_pickle("data/r2_trades_1x.pkl"); T2 = pd.read_pickle("data/r2_trades_2x.pkl")
    price = price_index(); tri = BM.parse_tri_csv(C.TRI_CSV); L = liquidity_table()
    res = dict(version="corrected-backtest-1", tri=dict(rows=int(len(tri)), start=str(tri.index[0].date()), end=str(tri.index[-1].date()),
               sha256=hashlib.sha256(open(C.TRI_CSV, "rb").read()).hexdigest(), cagr=float((tri.iloc[-1] / tri.iloc[0]) ** (365.25 / (tri.index[-1] - tri.index[0]).days) - 1)),
               assumptions=dict(min_sessions=MIN_SESSIONS, min_median_traded_value_cr=MIN_TV / CR, tiers_cr_extra_slippage_per_side=[[a / CR, b] for a, b in TIERS], holdout_from=str(HOLDOUT.date()),
                                base_cost=dict(fees_taxes=C.COST_PER_SIDE, slippage=C.SLIPPAGE_PER_SIDE)), scenarios={})
    sets = dict(all9=list(K.ALL), existing3=list(SETUPS))
    A1 = annotate(T1, L); A2 = annotate(T2, L)
    for key, names in sets.items():
        S = {}
        x = A1[A1.setup.isin(names)]
        S["S0_as_published"] = run_portfolio(x, names, price, price, "As published (price-index benchmark)")[0]
        S["S1_TRI_benchmark"] = run_portfolio(x, names, price, tri, "+ Nifty 500 Total Return benchmark")[0]
        e = x[(x.sessions >= MIN_SESSIONS) & (x.tv >= MIN_TV)].copy(); dropped = len(x) - len(e)
        o2 = run_portfolio(e, names, price, tri, "+ point-in-time eligibility proxy")[0]; o2["trades_removed_by_screen"] = int(dropped); o2["of_total"] = int(len(x)); S["S2_PIT_eligibility"] = o2
        e["extra"] = extra_slip(e.tv.values); e3 = apply_slippage(e)
        S["S3_tiered_slippage"] = run_portfolio(e3, names, price, tri, "+ liquidity-tiered slippage (corrected baseline)")[0]
        y = A2[A2.setup.isin(names)]; y = y[(y.sessions >= MIN_SESSIONS) & (y.tv >= MIN_TV)].copy(); y["extra"] = extra_slip(y.tv.values)
        S["S4_2x_cost_stress"] = run_portfolio(apply_slippage(y, 2.0), names, price, tri, "S3 under 2x costs")[0]
        res["scenarios"][key] = S
    # multiple-testing control on the corrected trade set: family-wise reality check over all 9 candidates
    e = A1[(A1.sessions >= MIN_SESSIONS) & (A1.tv >= MIN_TV)].copy(); e["extra"] = extra_slip(e.tv.values); e3 = apply_slippage(e)
    rc = reality_check(e3[e3.regime_on], list(K.ALL)); res["reality_check_corrected"] = rc
    res["per_setup_corrected"] = {s: dict(n=int(((e3.setup == s) & e3.regime_on).sum()), mean_r=float(e3[(e3.setup == s) & e3.regime_on].r.mean()),
                                          holdout_mean_r=float(e3[(e3.setup == s) & e3.regime_on & (e3.entry_date >= HOLDOUT)].r.mean()) if ((e3.setup == s) & e3.regime_on & (e3.entry_date >= HOLDOUT)).any() else None,
                                          p_adj=rc["p_adj"][s]) for s in K.ALL}
    res["limits"] = ["Historical Nifty 500 membership is not available from free sources; the screen above is a point-in-time PROXY (seasoning + liquidity), not membership.",
                     "Delisted / dropped-out stocks have no prices here, so survivorship bias is reduced, not removed. Results are therefore still optimistic.",
                     "Prices are an unofficial Yahoo feed (adjusted). Traded value uses raw close x volume.",
                     "Strategy cash earns 0%; the TRI is fully invested. A cash-adjusted comparison would improve the strategy by at most the idle-cash yield.",
                     "Slippage tiers are assumptions chosen before looking at results; the 2x stress shows sensitivity to them."]
    json.dump(res, open("data/corrected_backtest.json", "w"), indent=1, default=float); report(res); return res


def report(R):
    f = lambda v, p=1: "-" if v is None else f"{100 * v:.{p}f}%"
    L = ["# Corrected backtest (Phase 2b)", "", f"Generated from data/corrected_backtest.json. Benchmark: Nifty 500 Total Return Index, {R['tri']['rows']} daily values {R['tri']['start']} to {R['tri']['end']} "
         f"(niftyindices.com, sha256 `{R['tri']['sha256'][:16]}`), CAGR {f(R['tri']['cagr'])}.", "",
         "Nothing about the strategy changed. Only the measurement was corrected, one step at a time.", ""]
    for key, ttl in (("all9", "Walk-forward gated, all 9 strategies"), ("existing3", "Walk-forward gated, original 3 (production)")):
        L += [f"## {ttl}", "", "| Step | Gated trades | Mean R | Strategy CAGR | Benchmark CAGR (same window) | Max DD | Benchmark max DD | Excess vs TRI per year (95% CI) | 2023+ holdout CAGR vs TRI |", "|" + "---|" * 9]
        for k, o in R["scenarios"][key].items():
            if "vs_TRI" not in o: L.append(f"| {o['label']} | {o['n_gated']} | - | no trades pass the gate | | | | | |"); continue
            v = o["vs_price_index"] if k == "S0_as_published" else o["vs_TRI"]; ex = o["excess_vs_TRI_annualised"]; h = o.get("holdout_2023plus")
            L.append(f"| {o['label']} | {o['n_gated']} | {o['mean_r']:+.3f} | {f(v['cagr'])} | {f(v['bench_cagr'])} | {f(v['max_dd'])} | {f(v['bench_max_dd'])} | {f(ex['point'])} ({f(ex['ci95'][0])} to {f(ex['ci95'][1])}) | "
                     + (f"{f(h['cagr'])} vs {f(h['tri_cagr'])}" if h else "-") + " |")
        L.append("")
    L += ["## Multiple-testing control (corrected trades, 9 candidates, weekly block bootstrap)", "", "| Strategy | n | Mean R | 2023+ mean R | Family-wise adjusted p |", "|---|---|---|---|---|"]
    for s, v in R["per_setup_corrected"].items():
        L.append(f"| {s} | {v['n']} | {v['mean_r']:+.3f} | {'-' if v['holdout_mean_r'] is None else format(v['holdout_mean_r'], '+.3f')} | {v['p_adj']:.3f} |")
    L += ["", "## Limits", ""] + [f"- {x}" for x in R["limits"]]
    open("CORRECTED_BACKTEST.md", "w").write("\n".join(L) + "\n")


if __name__ == "__main__":
    main()
