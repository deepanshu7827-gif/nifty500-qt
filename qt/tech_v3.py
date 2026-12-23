"""Technical research engine v3 - SHADOW MODE. Rules fixed in PREREG_TECH_V3.md (sha256 pinned in tests). It never touches the live Top 3, the ledger,
thresholds, validation or risk limits. Every sub-score is returned so the number can be explained in plain words.
  python -W ignore -m qt.tech_v3 eval   -> data/tech_v3_eval.json + TECH_V3_RESULTS.md   (the single pre-registered test)
  python -W ignore -m qt.tech_v3 latest -> data/tech_v3_latest.json                       (today's ranking, shadow only)"""
import sys, json, sqlite3, hashlib, numpy as np, pandas as pd
from . import config as C, store, indicators as I, benchmark as BM
from .corrected_bt import liquidity_table, extra_slip, MIN_SESSIONS, MIN_TV, CR, HOLDOUT

VERSION = "tech-v3"
PREREG_SHA256 = "ec63d73cdc26f01e833f170df521df3e0e69533183897f68fff1cb8d2ca430b8"
WEIGHTS = dict(weekly=20, trend=15, rs63=15, rs126=10, near_high=10, contraction=10, volume=10, adx=10)
PEN_EXT, PEN_OB = 10, 5
HOLD = 10; START = pd.Timestamp("2018-01-02")
EXPLAIN = dict(weekly="Weekly chart: price above its rising 30-week average", trend="Daily chart: price above the 50-day, 50-day above the 200-day, 200-day rising",
               rs63="Beating the Nifty 500 over 3 months, ranked against all stocks", rs126="Beating the Nifty 500 over 6 months, ranked against all stocks",
               near_high="Close to its 52-week high", contraction="Volatility has been shrinking (a coiled spring, not a guarantee)",
               volume="More volume on up days than on down days", adx="The trend has real strength (ADX)")


def _lin(x, lo, hi): return ((x - lo) / (hi - lo)).clip(0, 1)


def stock_frame(raw):
    f = I.features(raw); c = f.close
    up = f.volume.where(c > c.shift(1), 0).rolling(20).sum(); dn = f.volume.where(c < c.shift(1), 0).rolling(20).sum()
    f["udv"] = up / dn.replace(0, np.nan)
    f["atr_rank120"] = f.atr_pct.rolling(120).rank(pct=True)
    f["ext21"] = c / f.ema21 - 1
    return f


def build(db=None):
    c = sqlite3.connect(str(db or C.DB_PATH)); syms = pd.read_sql("select distinct symbol from bars where tf='1d'", c).symbol.tolist()
    bench = store.load_bars(c, C.BENCHMARK_SYMBOL).adj_close; F = {}
    for s in syms:
        if s == C.BENCHMARK_SYMBOL or s == getattr(C, "NIFTY50_SYMBOL", None): continue
        r = store.load_bars(c, s)
        if len(r) >= 300: F[s] = stock_frame(r)
    return F, bench


def score_panel(F, bench):
    """Returns dict of DataFrames (dates x symbols): score, each sub-score, regime Series."""
    closes = pd.DataFrame({s: f.close for s, f in F.items()}).sort_index(); b = bench.reindex(closes.index).ffill()
    g = lambda col: pd.DataFrame({s: f[col] for s, f in F.items()}).reindex(closes.index)
    rs63 = (closes.pct_change(63).sub(b.pct_change(63), axis=0)).rank(axis=1, pct=True); rs126 = (closes.pct_change(126).sub(b.pct_change(126), axis=0)).rank(axis=1, pct=True)
    sub = dict(weekly=g("w_up").astype(float).where(g("sma200").notna()), trend=0.5 * (closes > g("sma50")) + 0.25 * (g("sma50") > g("sma200")) + 0.25 * (g("sma200_slope") > 0),
               rs63=rs63, rs126=rs126, near_high=_lin(1 + g("dist_hh252") * 1.0, 0.8, 1.0), contraction=1 - g("atr_rank120"), volume=_lin(g("udv"), 0.8, 1.5), adx=_lin(g("adx14"), 15, 30))
    sub["trend"] = sub["trend"].where(g("sma200").notna())
    sc = sum(sub[k] * w for k, w in WEIGHTS.items()) - PEN_EXT * (g("ext21") > 0.12) - PEN_OB * (g("rsi14") > 80)
    sc = sc.clip(0, 100).where(g("sma200").notna() & g("udv").notna() & g("atr_rank120").notna())
    sma200b = b.rolling(200).mean(); br50 = (closes > g("sma50")).where(g("sma50").notna()).mean(axis=1)
    reg = pd.Series("NEUTRAL", index=closes.index); reg[(b > sma200b) & (br50 >= 0.5)] = "UPTREND"; reg[(b < sma200b) & (br50 < 0.4)] = "DOWNTREND"
    reg[sma200b.isna()] = "UNKNOWN"
    return dict(score=sc, sub=sub, regime=reg, breadth50=br50, closes=closes, open=pd.DataFrame({s: f.open for s, f in F.items()}).reindex(closes.index))


def evaluate(P, L, tri, n_perm=2000, seed=17):
    dates = P["closes"].index; sig = [d for d in dates[dates >= START]][::HOLD]; rows = []
    cl, op = P["closes"], P["open"]
    for d in sig:
        k = dates.get_loc(d)
        if k + 1 + HOLD >= len(dates): break
        ent, ex = dates[k + 1], dates[k + 1 + HOLD]; sc = P["score"].loc[d].dropna()
        elig = []
        for s in sc.index:
            g = L.get(s)
            if g is None: continue
            j = g.index.searchsorted(d, side="right") - 1
            if j < 0 or g.n.values[j] < MIN_SESSIONS or not np.isfinite(g.tv.values[j]) or g.tv.values[j] < MIN_TV: continue
            o, c_ = op.at[ent, s], cl.at[ex, s]
            if not (np.isfinite(o) and np.isfinite(c_) and o > 0): continue
            elig.append((s, sc[s], c_ / o - 1, float(extra_slip(np.array([g.tv.values[j]]))[0])))
        if len(elig) < 30: continue
        E = pd.DataFrame(elig, columns=["s", "score", "gross", "extra"]); base = 2 * (C.COST_PER_SIDE + C.SLIPPAGE_PER_SIDE)
        E["net"] = E.gross - base - 2 * E.extra; E["net2x"] = E.gross - 2 * base - 4 * E.extra
        top3 = E.nlargest(3, "score"); top10 = E.nlargest(10, "score")
        rows.append(dict(date=d, year=d.year, regime=P["regime"].loc[d], n_elig=len(E), univ=E.net.mean(), univ2x=E.net2x.mean(), t3=top3.net.mean(), t3_2x=top3.net2x.mean(), t10=top10.net.mean(),
                         names=",".join(top3.s), pool=E.net.values))
    R = pd.DataFrame(rows); R["ex3"] = R.t3 - R.univ; R["ex3_2x"] = R.t3_2x - R.univ2x; R["ex10"] = R.t10 - R.univ
    rng = np.random.default_rng(seed); pools = list(R.pool.values)
    perm = np.array([np.mean([rng.choice(p, 3, replace=False).mean() for p in pools]) for _ in range(n_perm)])
    def boot(x, B=4000):
        r2 = np.random.default_rng(5); ix = r2.integers(0, len(x), (B, len(x))); m = x.values[ix].mean(1); return [float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))]
    dsc, hol = R[R.date < HOLDOUT], R[R.date >= HOLDOUT]; yrs = R.groupby("year").ex3.agg(["count", "mean"]); big = yrs[yrs["count"] >= 10]
    chain = lambda x: float((1 + x).prod() ** (252 / (HOLD * len(x))) - 1)
    ddc = lambda x: float(((1 + x).cumprod() / (1 + x).cumprod().cummax() - 1).min())
    t0, t1 = R.date.iloc[0], R.date.iloc[-1] + pd.Timedelta(days=15); tr = tri[(tri.index >= t0) & (tri.index <= t1)]
    out = dict(version=VERSION, prereg_sha256=PREREG_SHA256, cohorts=int(len(R)), first=str(R.date.iloc[0].date()), last=str(R.date.iloc[-1].date()),
               top3=dict(mean_net=float(R.t3.mean()), universe_mean_net=float(R.univ.mean()), excess=float(R.ex3.mean()), excess_ci95=boot(R.ex3), win_vs_universe=float((R.ex3 > 0).mean()),
                         discovery_excess=float(dsc.ex3.mean()), holdout_excess=float(hol.ex3.mean()), holdout_ci95=boot(hol.ex3) if len(hol) > 10 else None, excess_2x=float(R.ex3_2x.mean()),
                         random_p95=float(np.percentile(perm, 95)), random_mean=float(perm.mean()), strategy_mean_net=float(R.t3.mean()), percentile_vs_random=float((perm < R.t3.mean()).mean()),
                         years_positive=float((big["mean"] > 0).mean()) if len(big) else None, by_year={int(y): dict(n=int(v["count"]), excess=float(v["mean"])) for y, v in yrs.iterrows()},
                         chained_cagr=chain(R.t3), chained_max_dd=ddc(R.t3)),
               universe=dict(chained_cagr=chain(R.univ), chained_max_dd=ddc(R.univ)), top10=dict(excess=float(R.ex10.mean()), mean_net=float(R.t10.mean()), chained_cagr=chain(R.t10)),
               tri=dict(cagr=float((tr.iloc[-1] / tr.iloc[0]) ** (365.25 / (tr.index[-1] - tr.index[0]).days) - 1)),
               by_regime={k: dict(n=int(len(g)), top3_net=float(g.t3.mean()), universe_net=float(g.univ.mean()), excess=float(g.ex3.mean())) for k, g in R.groupby("regime")})
    p = out["top3"]
    out["promotion"] = dict(P1_excess_ci_above_zero=bool(p["excess_ci95"][0] > 0), P2_discovery_and_holdout_positive=bool(p["discovery_excess"] > 0 and p["holdout_excess"] > 0),
                            P3_positive_at_2x=bool(p["excess_2x"] > 0), P4_beats_random_p95=bool(p["strategy_mean_net"] > p["random_p95"]), P5_years_positive_60pct=bool((p["years_positive"] or 0) >= 0.6))
    out["promoted"] = all(out["promotion"].values()); out["verdict"] = "PROMOTED" if out["promoted"] else "NOT PROMOTED - stays in shadow mode"
    return out, R


def report(o):
    f = lambda v, p=2: "-" if v is None else f"{100 * v:+.{p}f}%"; p = o["top3"]; pr = o["promotion"]
    L = ["# Technical engine v3 - the single pre-registered test", "", f"Pre-registration sha256 `{o['prereg_sha256'][:16]}`. {o['cohorts']} non-overlapping 10-session cohorts, {o['first']} to {o['last']}. Verdict: **{o['verdict']}**.", "",
         "| Measure | Result |", "|---|---|",
         f"| Top-3 mean net return per 10-session trade | {f(p['mean_net'])} |", f"| Eligible-universe average, same dates | {f(p['universe_mean_net'])} |",
         f"| Excess per trade (95% interval) | {f(p['excess'])} ({f(p['excess_ci95'][0])} to {f(p['excess_ci95'][1])}) |",
         f"| Excess before 2023 / 2023 onward | {f(p['discovery_excess'])} / {f(p['holdout_excess'])} |", f"| Excess at 2x costs | {f(p['excess_2x'])} |",
         f"| Random 3-stock picks: mean / 95th percentile | {f(p['random_mean'])} / {f(p['random_p95'])} (strategy sits at the {100 * p['percentile_vs_random']:.0f}th percentile) |",
         f"| Years with positive excess | {'-' if p['years_positive'] is None else format(100 * p['years_positive'], '.0f') + '%'} |",
         f"| Chained annual return: top 3 / universe / Nifty 500 TRI | {f(p['chained_cagr'], 1)} / {f(o['universe']['chained_cagr'], 1)} / {f(o['tri']['cagr'], 1)} |",
         f"| Max drawdown of the chained top-3 / universe | {f(p['chained_max_dd'], 1)} / {f(o['universe']['chained_max_dd'], 1)} |", "",
         "## Promotion bar", ""] + [f"- {'PASS' if v else 'FAIL'}: {k}" for k, v in pr.items()] + ["", "## By market regime (descriptive only)", "", "| Regime | Cohorts | Top-3 net | Universe net | Excess |", "|---|---|---|---|---|"]
    L += [f"| {k} | {v['n']} | {f(v['top3_net'])} | {f(v['universe_net'])} | {f(v['excess'])} |" for k, v in o["by_regime"].items()]
    L += ["", "## By year (excess per trade)", "", "| Year | Cohorts | Excess |", "|---|---|---|"] + [f"| {y} | {v['n']} | {f(v['excess'])} |" for y, v in p["by_year"].items()]
    L += ["", f"Top 10 (descriptive): mean net {f(o['top10']['mean_net'])}, excess {f(o['top10']['excess'])}.", "", "Limits: survivorship (delisted names absent), unofficial Yahoo prices, eligibility is a proxy for point-in-time membership. Results are optimistic, never pessimistic."]
    open("TECH_V3_RESULTS.md", "w").write("\n".join(L) + "\n")


def latest(P, L):
    d = P["score"].dropna(how="all").index[-1]; sc = P["score"].loc[d].dropna(); out = []
    def ok(s_):                                  # same point-in-time eligibility screen as the test (history and liquidity from data before the day)
        g = L.get(s_)
        return g is not None and g.n.values[-1] >= MIN_SESSIONS and np.isfinite(g.tv.values[-1]) and g.tv.values[-1] >= MIN_TV
    sc = sc[[s_ for s_ in sc.index if ok(s_)]]
    for s in sc.nlargest(10).index:
        parts = {k: round(float(P["sub"][k].at[d, s]) * w, 1) for k, w in WEIGHTS.items() if np.isfinite(P["sub"][k].at[d, s])}
        out.append(dict(symbol=s, score=round(float(sc[s]), 1), parts=parts, why=[EXPLAIN[k] for k, v in parts.items() if v >= 0.7 * WEIGHTS[k]]))
    return dict(version=VERSION, asof=str(d.date()), regime=str(P["regime"].loc[d]), breadth_above_50dma=float(P["breadth50"].loc[d]), shadow_only=True,
                note="Shadow ranking. Not a recommendation, not used by the live Top 3, and not validated unless data/tech_v3_eval.json says PROMOTED.", ranking=out)


if __name__ == "__main__":
    F, bench = build(); P = score_panel(F, bench); L = liquidity_table()
    if sys.argv[1] == "eval":
        tri = BM.parse_tri_csv(C.TRI_CSV); o, R = evaluate(P, L, tri); json.dump(o, open("data/tech_v3_eval.json", "w"), indent=1, default=float); R.drop(columns=["pool"]).to_csv("data/tech_v3_cohorts.csv", index=False); report(o)
        print(o["verdict"]); print(json.dumps(o["top3"], indent=1, default=float)[:1800]); print(o["promotion"])
    else:
        json.dump(latest(P, L), open("data/tech_v3_latest.json", "w"), indent=1, default=float); print(open("data/tech_v3_latest.json").read()[:1500])
