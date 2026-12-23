"""Top-1 / Top-2 / Top-3 point-in-time portfolio backtest (rules: SELECTION_PREREG.md, qt/selection.py - fixed BEFORE this ran).
At each close D: candidates = signals of D that pass the hard filters and the point-in-time gate (only trades CLOSED on or before D); ranked by the
pre-registered score; picks fill the free slots; orders fill at the next open through the same execution engine. No future prices, no hindsight ranking.
    python -m qt.topn          -> data/topn.json"""
import json, hashlib, math, numpy as np, pandas as pd
from . import config as C, plan as P, pipeline, selection as S, selection_v2 as S2, candidates as K, corp_actions as CA

START = pd.Timestamp("2018-01-01"); SPLIT = pd.Timestamp("2023-01-01"); CASH_ANNUAL = 0.0    # DEFAULT idle-cash return = 0% (trading-only reporting)
CASH_SENS = 0.06     # optional sensitivity: ASSUMED 6% p.a. on idle cash - an assumption, not an earned return
MULT = (1, 2, 3)


def build_events(d, clean=False):
    """Every signal of every setup (incl. orders that would not fill), simulated at 1x/2x/3x costs. Same no-overlap rule as the research backtest."""
    sr = K.sector_rank_panel(d["sig"], d["uni"]); nsec = max(int(sr.max().max()), 2); rows = []; cnt = dict(signals=0, no_fill=0, censored=0, pending=0, split_artifact_excluded=0); artifacts = {}
    reg = d["regime"].regime_on
    for sym, f in d["sig"].items():
        if d["coverage"][sym]["status"] != "OK" and d["coverage"][sym]["status"] != "STALE": continue
        o, h, l, c = f.open.values, f.high.values, f.low.values, f.close.values; n = len(f); idx = f.index
        hits = CA.detect(f) if clean else []
        if hits: artifacts[sym] = [str(f.index[h].date()) for h in hits]
        gw = S2.worst_gap_series(CA.back_adjust(f, hits) if hits else f).values; rg = reg.reindex(idx).fillna(False).values; sec = d["uni"].sector.get(sym, ""); srk = sr[sec].reindex(idx).values if sec in sr.columns else np.full(n, np.nan)
        for s in K.ALL:
            last_block = -999
            for i in np.where(f[s].values & (idx >= START))[0]:
                if i - last_block < 10: continue
                if any(i - 60 <= h <= i + 30 for h in hits): cnt["split_artifact_excluded"] += 1; continue      # unadjusted split inside the indicator look-back or the trade window
                row = f.iloc[i]
                if not np.isfinite(row.atr14) or not np.isfinite(row.ll10): continue
                cnt["signals"] += 1; pl = P.make_plan(row)
                res = [P.simulate(pl, o, h, l, c, i, n, slippage=C.SLIPPAGE_PER_SIDE * m, cost=C.COST_PER_SIDE * m) for m in MULT]
                if res[0]["status"] == "PENDING": cnt["pending"] += 1; continue
                ev = dict(symbol=sym, setup=s, sector=sec, sig_date=idx[i], regime_on=bool(rg[i]), stop_pct=pl["stop_pct"], rs=float(row.rs_rank), atr_pct=float(row.atr_pct),
                          turnover_cr=float(row.turnover_cr), tech=float(row.score), sector_strength=(1 - (srk[i] - 1) / (nsec - 1)) if np.isfinite(srk[i]) else 0.5, filled=False,
                          gap_worst=float(gw[i]) if np.isfinite(gw[i]) else 0.0, gap_stress=S2.gap_stress_pct(gw[i], pl["stop_pct"]))
                if res[0]["status"] == "NO_FILL": cnt["no_fill"] += 1; rows.append(ev); continue
                last_block = i
                if not res[0]["complete"]: cnt["censored"] += 1; continue
                ev.update(filled=True, entry_date=idx[res[0]["entry_i"]], exit_date=idx[res[0]["exit_i"]], risk_frac=res[0]["risk_frac"], bars=res[0]["bars"], hits=res[0]["hits"], reason=res[0]["reason"])
                for m, r in zip(MULT, res):
                    ok = r["status"] == "FILLED" and r["complete"]; r = r if ok else res[0]
                    ev[f"r{m}"] = r["r_net"]; ev[f"ret{m}"] = r["ret"]; ev[f"daily{m}"] = r["daily"]
                rows.append(ev)
    ev = pd.DataFrame(rows).sort_values(["sig_date", "symbol"]).reset_index(drop=True); ev.attrs["counts"] = cnt; ev.attrs["artifacts"] = artifacts; return ev


class PIT:
    """Point-in-time setup statistics from trades closed on or before the decision date (regime-on trades only, 1x costs)."""
    def __init__(self, ev):
        self.a = {}
        for s in K.ALL:
            x = ev[(ev.setup == s) & ev.filled & ev.regime_on].sort_values("exit_date"); r = x.r1.values
            self.a[s] = dict(t=x.exit_date.values, n=np.arange(1, len(r) + 1), cs=np.cumsum(r), cq=np.cumsum(r * r), pos=np.cumsum(np.where(r > 0, r, 0)), neg=np.cumsum(np.where(r < 0, -r, 0)), win=np.cumsum(r > 0))

    def stats(self, s, D):
        a = self.a[s]; k = int(np.searchsorted(a["t"], np.datetime64(D), side="right"))
        if k < S.RULES["min_pit_n"]: return None
        m = a["cs"][k - 1] / k; var = max((a["cq"][k - 1] - k * m * m) / (k - 1), 0); se = math.sqrt(var / k)
        return dict(n=k, mean=m, cons=m - 1.28 * se, pf=(a["pos"][k - 1] / a["neg"][k - 1]) if a["neg"][k - 1] > 0 else 9.0, win=a["win"][k - 1] / k)


def gate(st):
    return st is not None and st["mean"] > S.RULES["min_pit_expectancy_r"] and st["pf"] > S.RULES["min_pit_pf"]


def simulate_portfolio(ev, d, n_max, rank_by="score", max_stop=S.SETTINGS["max_stop_pct"], cost_m=1, risk_pct=S.SETTINGS["risk_per_trade_pct"], max_pos=S.SETTINGS["max_position_pct"],
                       gap_filter=False, gap_sizing=False, max_gap=S2.SETTINGS["max_gap_stress_pct"], agg_risk=S.SETTINGS["max_aggregate_risk_pct"]):
    """gap_filter / gap_sizing both False = selection-v1 exactly. gap_filter: exclude gap stress > max_gap. gap_sizing: weight uses max(stop risk, gap-stress risk) and aggregate stressed risk <= agg_risk."""
    pit = PIT(ev); closes = pd.DataFrame({s: f.close for s, f in d["sig"].items()}); ret = closes.pct_change(); rdates = ret.index
    def corr(a, b, D):
        i = int(rdates.searchsorted(D, side="right")); x = ret[[a, b]].iloc[max(0, i - S.RULES["corr_window"]):i].dropna()
        return float(x.corr().iloc[0, 1]) if len(x) >= 30 else None
    held, taken, log = [], [], dict(days_with_candidates=0, days_selected=0, rejected=0, gap_excluded=0, size_cut_by_gap=0, skipped_agg_risk=0, corr_at_entry=[])
    cand = ev[ev.regime_on]
    for D, grp in cand.groupby("sig_date"):
        held = [h for h in held if h["exit_date"] > D]; free = n_max - len(held)
        if free <= 0: continue
        pool = []
        for e in grp.itertuples():
            st = pit.stats(e.setup, D)
            if not gate(st) or S.hard_filters(dict(stop_pct=e.stop_pct, turnover_cr=e.turnover_cr, atr_pct=e.atr_pct), max_stop): continue
            if gap_filter and e.gap_stress > max_gap: log["gap_excluded"] += 1; continue
            sc, comp = S.score(st, dict(rs=e.rs, stop_pct=e.stop_pct, sector_strength=e.sector_strength, turnover_cr=e.turnover_cr, atr_pct=e.atr_pct, tech=e.tech), max_stop)
            pool.append(dict(symbol=e.symbol, sector=e.sector, score=sc if rank_by == "score" else e.tech, qual=sc, ev=e))
        if not pool: continue
        log["days_with_candidates"] += 1
        pool.sort(key=lambda x: -x["score"])
        chosen, rej = S.pick(pool, free, {h["symbol"] for h in held}, [h["sector"] for h in held], lambda a, b: corr(a, b, D))
        log["rejected"] += len(rej)
        if chosen: log["days_selected"] += 1
        for c in chosen:
            e = c["ev"]
            if not e.filled: continue
            others = [h["symbol"] for h in held]; cs = [corr(e.symbol, o, D) for o in others]; cs = [x for x in cs if x is not None]
            if cs: log["corr_at_entry"].append(float(np.mean(cs)))
            eff = max(e.risk_frac, e.gap_stress / 100) if gap_sizing else e.risk_frac
            w = min(max_pos, risk_pct / eff)
            if gap_sizing:
                if w < min(max_pos, risk_pct / e.risk_frac) - 1e-12: log["size_cut_by_gap"] += 1
                room = agg_risk - sum(h["w"] * h["eff"] for h in held)
                if room <= 1e-12: log["skipped_agg_risk"] += 1; continue
                w = min(w, room / eff)
            held.append(dict(symbol=e.symbol, sector=e.sector, exit_date=e.exit_date, w=w, eff=eff))
            taken.append(dict(symbol=e.symbol, setup=e.setup, sector=e.sector, sig_date=D, entry_date=e.entry_date, exit_date=e.exit_date, w=w, score=c["qual"], stop_pct=e.stop_pct,
                              r=getattr(e, f"r{cost_m}"), ret=getattr(e, f"ret{cost_m}"), daily=getattr(e, f"daily{cost_m}"), bars=e.bars, hits=e.hits, reason=e.reason))
    tt = pd.DataFrame(taken); return tt, log


def equity(tt, bench_index):
    dates = bench_index[bench_index >= tt.entry_date.min()]; pos = {dt: i for i, dt in enumerate(dates)}
    day = pd.Series(0.0, index=dates); expo = pd.Series(0.0, index=dates)
    for r in tt.itertuples():
        p0 = pos.get(r.entry_date)
        if p0 is None: continue
        for k, dr in enumerate(r.daily):
            if p0 + k < len(dates): day.iloc[p0 + k] += r.w / 100 * dr; expo.iloc[p0 + k] += r.w / 100
    return (1 + day).cumprod(), expo, day


def stats_block(tt, eq, expo, day, bench, cash_annual=CASH_ANNUAL):
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25; cash_d = (1 + cash_annual) ** (1 / 252) - 1
    b = bench.reindex(eq.index).ffill(); b = b / b.iloc[0]; bret = b.pct_change().fillna(0)
    em = ((1 + expo.shift(1).fillna(0) * bret + (1 - expo.shift(1).fillna(0)) * cash_d)).cumprod()
    cash = pd.Series((1 + cash_d) ** np.arange(len(eq)), index=eq.index)
    cagr = lambda s: float(s.iloc[-1] ** (1 / yrs) - 1); mdd = lambda s: float((s / s.cummax() - 1).min())
    # Risk metrics use the cash-credited curve (idle capital earns cash_annual: 0% by default, 6% only in the labelled sensitivity) so the comparison with the exposure-matched benchmark is like-for-like.
    dayc = day + (1 - expo) * cash_d; eqc = (1 + dayc).cumprod(); ex = dayc - cash_d; vol = float(dayc.std() * np.sqrt(252)); dn = dayc[dayc < cash_d]
    dd_dev = float(np.sqrt(((cash_d - dn) ** 2).sum() / len(dayc)) * np.sqrt(252)) if len(dn) else 0.0
    w = tt.r[tt.r > 0]; l = tt.r[tt.r < 0]; sec_share = tt.sector.value_counts(normalize=True)
    return dict(n_trades=int(len(tt)), window=[str(eq.index[0].date()), str(eq.index[-1].date())], years=round(yrs, 2), cagr_trading_pnl_only=cagr(eq), max_dd_trading_pnl_only=mdd(eq), cagr=cagr(eqc), max_dd=mdd(eqc), ann_vol=vol,
                sharpe=float(ex.mean() * 252 / vol) if vol > 0 else None, sortino=float(ex.mean() * 252 / dd_dev) if dd_dev > 0 else None,
                calmar=float(cagr(eqc) / abs(mdd(eqc))) if mdd(eqc) < 0 else None, win_rate=float((tt.r > 0).mean()), avg_win_r=float(w.mean()) if len(w) else None, avg_loss_r=float(l.mean()) if len(l) else None,
                avg_win_pct=float(tt.ret[tt.ret > 0].mean()) if (tt.ret > 0).any() else None, avg_loss_pct=float(tt.ret[tt.ret < 0].mean()) if (tt.ret < 0).any() else None,
                expectancy_r=float(tt.r.mean()), profit_factor=float(w.sum() / -l.sum()) if len(l) and l.sum() < 0 else None, avg_hold_bars=float(tt.bars.mean()),
                avg_exposure=float(expo.mean()), pct_days_invested=float((expo > 0).mean()), turnover_per_year=float(2 * tt.w.sum() / 100 / yrs), top_sector_share=float(sec_share.iloc[0]), top_sector=str(sec_share.index[0]),
                bench=dict(index_cagr=cagr(b), index_max_dd=mdd(b), cash_cagr=cagr(cash), exposure_matched_cagr=cagr(em), exposure_matched_max_dd=mdd(em)),
                excess_vs_exposure_matched=cagr(eqc) - cagr(em), excess_vs_index=cagr(eqc) - cagr(b), expectancy_ci90=boot_ci(tt))


def boot_ci(tt, B=2000, seed=11):
    """90% interval of mean net R per trade, resampling calendar weeks (trades cluster in time)."""
    w = tt.entry_date.dt.to_period("W").astype(str).values; r = tt.r.values; u = np.unique(w); idx = {x: np.where(w == x)[0] for x in u}; rng = np.random.default_rng(seed); m = []
    for _ in range(B): m.append(r[np.concatenate([idx[x] for x in rng.choice(u, len(u))])].mean())
    return [float(np.percentile(m, 5)), float(np.percentile(m, 95))]


def label_regimes(bench):
    sma = bench.rolling(200).mean(); slope = sma / sma.shift(20) - 1
    state = pd.Series("SIDEWAYS", index=bench.index); state[(bench > sma) & (slope > 0)] = "BULL"; state[(bench < sma) & (slope < 0)] = "BEAR"
    rv = bench.pct_change().rolling(20).std() * np.sqrt(252); med = rv.expanding(250).median().shift(1)
    vol = pd.Series("NORMAL", index=bench.index); vol[rv > 1.25 * med] = "HIGH_VOL"; vol[rv < 0.8 * med] = "LOW_VOL"
    return state, vol


def breakdown(tt, key):
    out = {}
    for k, x in tt.groupby(key):
        w = x.r[x.r > 0].sum(); l = -x.r[x.r < 0].sum()
        out[str(k)] = dict(n=int(len(x)), win_rate=float((x.r > 0).mean()), expectancy_r=float(x.r.mean()), profit_factor=float(w / l) if l > 0 else None)
    return out


PORTS = (("A_top1", 1, "score"), ("B_top2", 2, "score"), ("C_top3", 3, "score"), ("C_top3_by_technical_score_only", 3, "tech"))
MODELS = {"v1": dict(gap_filter=False, gap_sizing=False), "v2": dict(gap_filter=True, gap_sizing=True),
          "v2_gap_filter_only": dict(gap_filter=True, gap_sizing=False), "v2_gap_sizing_only": dict(gap_filter=False, gap_sizing=True)}


def sens6(tt, eq, expo, day, bench):
    s = stats_block(tt, eq, expo, day, bench, cash_annual=CASH_SENS)
    return {k: s[k] for k in ("cagr", "max_dd", "sharpe", "sortino", "calmar", "excess_vs_exposure_matched")} | dict(cash_cagr=s["bench"]["cash_cagr"], exposure_matched_cagr=s["bench"]["exposure_matched_cagr"],
                                                                                                                 note="ASSUMPTION: idle capital earns 6% p.a. This is not a return actually earned.")


def run_model(ev, d, bench, state, volenv, model, ports=PORTS, mults=MULT, detail=True):
    out_p, curves, trades = {}, {}, {}; gs = ev.drop_duplicates(["symbol", "sig_date", "setup"]).set_index(["symbol", "sig_date", "setup"]).gap_stress.to_dict()
    for name, n, rb in ports:
        out = {}
        for m in mults:
            tt, log = simulate_portfolio(ev, d, n, rb, cost_m=m, **MODELS[model])
            if tt.empty: out[f"{m}x"] = dict(n_trades=0); continue
            eq, expo, day = equity(tt, bench.index); st = stats_block(tt, eq, expo, day, bench); st["cash_6pct_sensitivity"] = sens6(tt, eq, expo, day, bench)
            if m == 1: tt["stress_pct"] = [float(gs.get((r.symbol, r.sig_date, r.setup), np.nan)) for r in tt.itertuples()]
            if m == 1:
                tt["regime"] = tt.sig_date.map(state); tt["volenv"] = tt.sig_date.map(volenv); tt["year"] = tt.entry_date.dt.year
                sl = {k: (v if k != "corr_at_entry" else (float(np.mean(v)) if v else None)) for k, v in log.items()}
                st.update(selection_log=sl, mean_corr_with_held_at_entry=sl["corr_at_entry"], avg_stop_pct=float(tt.stop_pct.mean()), avg_gap_stress_pct=float(tt.stress_pct.mean()), max_gap_stress_pct_taken=float(tt.stress_pct.max()),
                          avg_weight_pct=float(tt.w.mean()), worst_trade_r=float(tt.r.min()), worst_trade_pct_of_capital=float((tt.w / 100 * tt.ret).min() * 100))
                if detail:
                    st.update(by_regime=breakdown(tt, "regime"), by_vol_env=breakdown(tt, "volenv"), by_setup=breakdown(tt, "setup"), by_year=breakdown(tt, "year"),
                              discovery_lt_2023=breakdown(tt.assign(p=np.where(tt.entry_date < SPLIT, "before_2023", "from_2023")), "p"), exit_reasons={k: int(v) for k, v in tt.reason.value_counts().items()})
                wk = eq.resample("W-FRI").last().dropna(); bb = bench.reindex(eq.index).ffill(); bw = (bb / bb.iloc[0]).resample("W-FRI").last().reindex(wk.index)
                curves[name] = dict(dates=[str(x.date()) for x in wk.index], equity=[round(float(x), 4) for x in wk.values], index=[round(float(x), 4) for x in bw.values]); trades[name] = tt
            out[f"{m}x"] = st
        out_p[name] = out
    return out_p, curves, trades


def run():
    d = pipeline.build(); bench = d["bench"]; state, volenv = label_regimes(bench)
    ev_raw = build_events(d); ev = build_events(d, clean=True)                     # raw = exactly as pre-registered; clean = unadjusted-split artifacts screened out
    print("events raw", len(ev_raw), ev_raw.attrs["counts"], "| split-adjusted", len(ev), ev.attrs["counts"], ev.attrs["artifacts"], flush=True)
    dq = dict(split_artifacts_detected=ev.attrs["artifacts"], events_excluded=ev.attrs["counts"]["split_artifact_excluded"],
              note="The free price feed left some stock splits unadjusted (e.g. MOTILALOFS 1:4 on 2024-01-01 appears as a -75% overnight gap). Events whose indicator look-back (60 bars) or trade window overlaps a detected step are excluded, and gap estimates use back-adjusted prices. Applied identically to every version. The raw-data results are also shown. This screen was added after the first raw v2 run exposed a -13R artifact trade, so it is disclosed as a post-hoc data-quality step, not a strategy rule.")
    meta = dict(asof=d["asof"], events=ev.attrs["counts"], data_quality=dq, cash_default_pct=0.0, cash_sensitivity_pct=6.0,
                cash_note="Default reporting credits 0% on idle cash (trading-only). 6% is an optional sensitivity, an ASSUMPTION and not an earned return.")
    v1_raw, v1_raw_c, _ = run_model(ev_raw, d, bench, state, volenv, "v1")                 # selection-v1 exactly as published (raw data)
    v1 = dict(version=S.VERSION, rules_sha256=hashlib.sha256(open(S.__file__, "rb").read()).hexdigest(), settings=S.SETTINGS, rules=S.RULES, portfolios=v1_raw, curves=v1_raw_c, data="raw (as published)", **meta)
    v2_p, v2_c, v2_t = run_model(ev, d, bench, state, volenv, "v2")
    abl = {}
    for mname, mk in (("v1_same_data", "v1"), ("v2_gap_filter_only", "v2_gap_filter_only"), ("v2_gap_sizing_only", "v2_gap_sizing_only")):
        p, _, _ = run_model(ev, d, bench, state, volenv, mk, ports=PORTS[:3], mults=(1,), detail=False); abl[mname] = {k: v["1x"] for k, v in p.items()}
    raw2, _, _ = run_model(ev_raw, d, bench, state, volenv, "v2", ports=PORTS[:3], mults=(1,), detail=False)
    tt = v2_t["C_top3"]
    res = dict(version=S2.VERSION, rules_sha256=hashlib.sha256(open(S2.__file__, "rb").read()).hexdigest(), settings=S2.SETTINGS, rules=S2.RULES, portfolios=v2_p, curves=v2_c, ablation=abl,
               v2_on_raw_data={k: v["1x"] for k, v in raw2.items()}, selection_v1=dict(version=S.VERSION, rules_sha256=v1["rules_sha256"], settings=S.SETTINGS, portfolios=v1_raw, data="raw (as published)"), **meta,
               trade_list_C_top3=[dict(symbol=r.symbol, setup=r.setup, entry=str(r.entry_date.date()), exit=str(r.exit_date.date()), r=round(r.r, 3), reason=r.reason, w_pct=round(r.w, 2), gap_stress_pct=round(r.stress_pct, 2)) for r in tt.itertuples()][-60:])
    (C.ROOT / "data" / "topn_v1.json").write_text(json.dumps(v1, indent=1, default=float)); (C.ROOT / "data" / "topn.json").write_text(json.dumps(res, indent=1, default=float)); return res


def _line(k, a):
    if not a.get("n_trades"): return f"{k:34s} no trades"
    s6 = a["cash_6pct_sensitivity"]
    return f"{k:34s} n={a['n_trades']:4d} CAGR(0% cash) {a['cagr']*100:5.1f}% [6%-cash sens {s6['cagr']*100:4.1f}%] mdd {a['max_dd']*100:5.1f}% win {a['win_rate']*100:4.1f}% E {a['expectancy_r']:+.3f}R CI90 {a['expectancy_ci90'][0]:+.2f}..{a['expectancy_ci90'][1]:+.2f} PF {a['profit_factor'] or 0:.2f} expo {a['avg_exposure']*100:4.1f}% idx {a['bench']['index_cagr']*100:.1f}% expo-matched {a['bench']['exposure_matched_cagr']*100:.1f}%"


if __name__ == "__main__":
    r = run()
    for title, P_ in (("selection-v1 (preserved)", r["selection_v1"]["portfolios"]), ("selection-v2", r["portfolios"])):
        print("==", title)
        for k, v in P_.items(): print(_line(k, v["1x"]), "| 2x", f"{v['2x'].get('cagr',0)*100:.1f}% 3x {v['3x'].get('cagr',0)*100:.1f}%")
    print("== v2 on RAW data (unadjusted splits left in)")
    for k, v in r["v2_on_raw_data"].items(): print(_line(k, v))
    for m, P_ in r["ablation"].items():
        print("== ablation", m)
        for k, v in P_.items(): print(_line(k, v))
