"""Walk-forward backtest. Only COMPLETE trades enter performance statistics; trades whose 20-bar window has not
finished are right-censored and reported separately as a count."""
import numpy as np, pandas as pd
from . import config as C, plan as P, pipeline, portfolio as PF
from .calibration import wilson
from .signals import SETUPS


def block_bootstrap_lb(r, weeks, q=10, B=1500, seed=7):
    """Weekly-block bootstrap lower percentile of mean R (signals cluster in time, so plain CIs are too tight)."""
    r = np.asarray(r, float); w = np.asarray(weeks)
    if len(r) < 20: return np.nan
    uw = np.unique(w); idx = {x: np.where(w == x)[0] for x in uw}; rng = np.random.default_rng(seed); means = []
    for _ in range(B):
        pick = rng.choice(uw, len(uw)); sel = np.concatenate([idx[x] for x in pick]); means.append(r[sel].mean())
    return float(np.percentile(means, q))


def trades_from_frame(f, sym, sector, reg, start, setups=SETUPS):
    """Generate trades for one stock's signal frame. Returns (rows, counts)."""
    o, h, l, c = f.open.values, f.high.values, f.low.values, f.close.values; n = len(f); idx = f.index
    rows = []; cnt = dict(signals=0, no_fill=0, censored=0, pending=0)
    for s in setups:
        sigs = np.where(f[s].values & (idx >= start))[0]; last_block = -999
        for i in sigs:
            if i - last_block < 10: continue                      # no overlapping signals on the same stock
            row = f.iloc[i]
            if not np.isfinite(row.atr14) or not np.isfinite(row.ll10): continue
            cnt["signals"] += 1
            res = P.simulate(P.make_plan(row), o, h, l, c, i, n)
            if res["status"] == "PENDING": cnt["pending"] += 1; continue
            if res["status"] == "NO_FILL": cnt["no_fill"] += 1; continue
            last_block = i
            if not res["complete"]: cnt["censored"] += 1; continue   # right-censored: never counted as a finished trade
            rows.append(dict(symbol=sym, setup=s, sig_date=idx[i], entry_date=idx[res["entry_i"]], exit_date=idx[res["exit_i"]],
                             regime_on=bool(reg[i]), score=row.score, rs=row.rs_rank, sector=sector, hits=res["hits"], reason=res["reason"],
                             r=res["r_net"], r_gross=res["r_gross"], ret=res["ret"], bars=res["bars"], risk_frac=res["risk_frac"],
                             daily=res["daily"], stop_pct=res["risk_frac"] * 100))
    return rows, cnt


def generate_trades(d, start="2018-01-01"):
    rows = []; cnt = dict(signals=0, no_fill=0, censored=0, pending=0)
    for sym, f in d["sig"].items():
        reg = d["regime"].regime_on.reindex(f.index).fillna(False).values
        r, c = trades_from_frame(f, sym, d["uni"].sector.get(sym, ""), reg, pd.Timestamp(start))
        rows += r
        for k in cnt: cnt[k] += c[k]
    t = pd.DataFrame(rows).sort_values("entry_date").reset_index(drop=True)
    t["week"] = t.entry_date.dt.to_period("W").astype(str)
    t.attrs["counts"] = cnt
    return t


def setup_stats(t, regime_only=True):
    out = {}
    for s in SETUPS:
        x = t[(t.setup == s) & (t.regime_on if regime_only else True)]
        n = len(x)
        if n == 0: out[s] = dict(n=0); continue
        wins = x.r[x.r > 0].sum(); loss = -x.r[x.r < 0].sum()
        out[s] = dict(n=n, n_weeks=int(x.week.nunique()), mean_r=float(x.r.mean()), mean_r_gross=float(x.r_gross.mean()), median_r=float(x.r.median()),
                      win_rate=float((x.r > 0).mean()), pf=float(wins / loss) if loss > 0 else None,
                      p_t1=float((x.hits >= 1).mean()), p_t2=float((x.hits >= 2).mean()), p_t3=float((x.hits >= 3).mean()), p_stop=float((x.reason == "STOP").mean()),
                      p_t1_lb=wilson(int((x.hits >= 1).sum()), n)[0], p_t2_lb=wilson(int((x.hits >= 2).sum()), n)[0], p_t3_lb=wilson(int((x.hits >= 3).sum()), n)[0],
                      mean_r_lb10=block_bootstrap_lb(x.r.values, x.week.values), avg_bars=float(x.bars.mean()))
    return out


def walk_forward_gate(t, min_n=C.MIN_SAMPLES_FOR_PROB):
    """A trade is allowed only if, using trades CLOSED strictly before its entry date (regime-on), its setup shows
    n>=min_n, mean R>0.05 and profit factor>1.1. No future information is used."""
    allowed = np.zeros(len(t), bool)
    for s in SETUPS:
        x = t[(t.setup == s) & t.regime_on].sort_values("exit_date")
        ex = x.exit_date.values; rr = x.r.values; cum = np.cumsum(rr)
        pos = np.cumsum(np.where(rr > 0, rr, 0)); neg = np.cumsum(np.where(rr < 0, -rr, 0))
        for i in t.index[(t.setup == s) & t.regime_on]:
            k = np.searchsorted(ex, np.datetime64(t.at[i, "entry_date"]), side="left")
            if k >= min_n:
                m = cum[k - 1] / k; pf = pos[k - 1] / neg[k - 1] if neg[k - 1] > 0 else 9
                allowed[i] = (m > 0.05) and (pf > 1.1)
    return allowed


def portfolio_sim(t, d, risk_pct=C.DEFAULT_RISK_PER_TRADE_PCT, use_gate=True, regime_filter=True, lim=None, bench_index=None):
    """Chronological portfolio simulation using the SAME limit logic as the dashboard calculator (portfolio.clip_weight).
    Weights are fixed at entry (non-compounding sizing); daily P&L is the weighted sum of each open trade's MTM path."""
    lim = {**PF.DEFAULT_LIMITS, "max_positions": C.MAX_OPEN_POSITIONS, "max_pos_pct": C.MAX_POSITION_PCT, "sector_cap_pct": C.MAX_SECTOR_PCT, **(lim or {})}
    dates = (bench_index if bench_index is not None else d["bench"].index); dates = dates[dates >= t.entry_date.min()]
    t = t.copy()
    t["ok"] = (walk_forward_gate(t) if use_gate else np.ones(len(t), bool)) & (t.regime_on if regime_filter else True)
    cand = t[t.ok].sort_values(["entry_date", "score"], ascending=[True, False])
    open_ = []; taken = []
    day_ret = pd.Series(0.0, index=dates); expo = pd.Series(0.0, index=dates); pos = {dt: i for i, dt in enumerate(dates)}
    for ed, grp in cand.groupby("entry_date"):
        open_ = [o for o in open_ if o["exit_date"] >= ed]
        for _, r in grp.iterrows():
            sec = sum(o["w"] for o in open_ if o["sector"] == r.sector); gross = sum(o["w"] for o in open_)
            w, _, why = PF.clip_weight(risk_pct / r.risk_frac, sec, gross, len(open_), lim)
            if why: continue
            open_.append(dict(exit_date=r.exit_date, w=w, sector=r.sector)); taken.append(r.name)
            p0 = pos.get(r.entry_date)
            if p0 is None: continue
            for k, dr in enumerate(r.daily):
                if p0 + k < len(dates): day_ret.iloc[p0 + k] += w / 100 * dr; expo.iloc[p0 + k] += w / 100
    tt = t.loc[taken]
    return tt, (1 + day_ret).cumprod(), expo


def metrics(eq, bench, tt, expo):
    """Strategy vs benchmark over the COMMON date range (the benchmark may be shorter, e.g. a TRI file)."""
    b = bench.reindex(eq.index.union(bench.index)).ffill().reindex(eq.index)
    ok = b.notna() & (eq.index >= bench.index[0]) & (eq.index <= bench.index[-1])
    eq = eq[ok]; b = b[ok]; expo = expo.reindex(eq.index)
    eq = eq / eq.iloc[0]; b = b / b.iloc[0]
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    cagr = eq.iloc[-1] ** (1 / yrs) - 1; dd = eq / eq.cummax() - 1
    bcagr = b.iloc[-1] ** (1 / yrs) - 1; bdd = (b / b.cummax() - 1).min()
    dr = eq.pct_change().dropna(); sharpe = dr.mean() / dr.std() * np.sqrt(252) if dr.std() > 0 else 0
    wins = tt.r[tt.r > 0].sum(); loss = -tt.r[tt.r < 0].sum()
    return dict(trades=int(len(tt)), years=round(yrs, 2), win_rate=float((tt.r > 0).mean()) if len(tt) else None,
                expectancy_r=float(tt.r.mean()) if len(tt) else None, profit_factor=float(wins / loss) if loss > 0 else None,
                cagr=float(cagr), max_dd=float(dd.min()), sharpe=float(sharpe), avg_exposure=float(expo.mean()),
                bench_cagr=float(bcagr), bench_max_dd=float(bdd), avg_bars=float(tt.bars.mean()) if len(tt) else None,
                window=[str(eq.index[0].date()), str(eq.index[-1].date())]), eq, b
