import json, numpy as np, pandas as pd
from flask import Flask, jsonify, send_from_directory, request
from . import config as C, pipeline, scan, store, ledger, plan as P
from .errors import NoDataError
from .candidates import ALL as SETUPS

app = Flask(__name__, static_folder=str(C.ROOT / "web"), static_url_path="")
_cache = {}
def D():
    d = pipeline.build()
    if _cache.get("b") is not d["built_from"]: _cache.clear(); _cache["b"] = d["built_from"]
    return d
def BT(): return json.loads((C.ROOT / "data" / "backtest.json").read_text())
def num(x): return None if x is None or (isinstance(x, float) and not np.isfinite(x)) else round(float(x), 4)

@app.errorhandler(NoDataError)
def _nodata(e): return jsonify(state="NO_DATA", error=str(e)), 503

@app.errorhandler(FileNotFoundError)
def _notready(e): return jsonify(state="NOT_READY", error=f"a required output file is missing: {e}. Run `python -W ignore -m qt.daily`."), 503

@app.route("/")
def idx(): return send_from_directory(app.static_folder, "index.html")

@app.route("/api/overview")
def overview():
    d = D(); bt = BT(); reg = d["regime"].dropna(); r = reg.iloc[-1]; v, reasons, tiers = scan.verdict(d, bt)
    tail = reg.iloc[-260:]
    sec = {}
    rsw = pd.DataFrame({s: f.rs_rank.iloc[-25:] for s, f in d["sig"].items()}); r21 = pd.DataFrame({s: f.ret21.iloc[-1:] for s, f in d["sig"].items()}).iloc[-1]
    a50 = pd.Series({s: float(f.close.iloc[-1] > f.sma50.iloc[-1]) for s, f in d["sig"].items()})
    for name, syms in d["uni"].groupby("sector").groups.items():
        syms = [s for s in syms if s in rsw.columns]
        if len(syms) < 3: continue
        rs_now = rsw[syms].iloc[-1].mean(); rs_prev = rsw[syms].iloc[-21].mean()
        quad = "Leading" if rs_now >= .5 and rs_now >= rs_prev else "Weakening" if rs_now >= .5 else "Improving" if rs_now >= rs_prev else "Lagging"
        sec[name] = dict(n=len(syms), rs=num(rs_now), rs_chg=num(rs_now - rs_prev), ret21=num(r21[syms].mean() * 100), above50=num(a50[syms].mean() * 100), quadrant=quad)
    n50 = d["nifty50"]
    return jsonify(asof=d["asof"], verdict=v, reasons=reasons, tiers=tiers, data_quality="HISTORICAL_EOD (unofficial Yahoo feed; not live, not exchange-licensed)",
                   regime_on=bool(r.regime_on), bench=num(r.bench), bench_sma50=num(r.bench_sma50), bench_sma200=num(r.bench_sma200), b50=num(r.b50 * 100), b200=num(r.b200 * 100), ad=int(r.ad),
                   nifty50=num(n50.iloc[-1]), nifty50_chg=num((n50.iloc[-1] / n50.iloc[-2] - 1) * 100),
                   series=dict(t=[str(i.date()) for i in tail.index], bench=[num(x) for x in tail.bench], sma50=[num(x) for x in tail.bench_sma50], sma200=[num(x) for x in tail.bench_sma200], b50=[num(x * 100) for x in tail.b50], b200=[num(x * 100) for x in tail.b200]),
                   sectors=sec, benchmark_note="Nifty 500 price index (not TRI)")

@app.route("/api/screener")
def screener():
    """ALL universe constituents. Symbols that cannot be fully analysed are flagged (status/note), never dropped."""
    d = D(); rows = []; counts = {}
    for s, u in d["uni"].iterrows():
        cv = d["coverage"][s]; counts[cv["status"]] = counts.get(cv["status"], 0) + 1
        base = dict(symbol=s, name=u["name"], sector=u["sector"], status=cv["status"], bars=cv["bars"], note=cv["note"], setups=[], liquid=False)
        f = d["sig"].get(s)
        if f is None: rows.append(base); continue            # NO_DATA / fewer than 30 bars: listed with flag only
        x = f.iloc[-1]; p = f.close.iloc[-2] if len(f) > 1 else np.nan
        rows.append({**base, "close": num(x.raw_close), "chg": num((x.close / p - 1) * 100), "ret21": num(x.ret21 * 100), "ret63": num(x.ret63 * 100), "rsi": num(x.rsi14), "adx": num(x.adx14),
                     "rs": num(x.rs_rank), "volx": num(x.vol_ratio), "from_high": num(x.dist_hh252 * 100), "atr": num(x.atr_pct), "tcr": num(x.turnover_cr),
                     "trend": ("Up" if (x.close > x.sma50 > x.sma200) else "Down" if x.close < x.sma200 else "Mixed") if np.isfinite(x.sma200) else "n/a",
                     "weekly": "Up" if x.w_up else "Not up", "liquid": bool(x.liquid), "setups": [k for k in SETUPS if bool(x[k])] if cv["status"] == "OK" else [], "score": num(x.score) if cv["status"] == "OK" else None})
    return jsonify(asof=d["asof"], total=len(rows), status_counts=counts, rows=rows)

@app.route("/api/signals")
def signals():
    d = D(); bt = BT(); v, reasons, tiers = scan.verdict(d, bt)
    return jsonify(verdict=v, reasons=reasons, tiers=tiers, candidates=scan.candidates(d, bt), asof=d["asof"])

@app.route("/api/stock/<sym>")
def stock(sym):
    d = D()
    if sym not in d["uni"].index: return jsonify(error="unknown symbol"), 404
    u = d["uni"].loc[sym]; cv = d["coverage"][sym]; f = d["sig"].get(sym)
    head = dict(symbol=sym, name=u["name"], sector=u["sector"], asof=d["asof"], coverage=cv, data_quality="HISTORICAL_EOD, adjusted, unofficial feed")
    if f is None: return jsonify(**head, candles=[], sma={}, ind=None, signals=[], candidates=[])
    g = f.iloc[-500:]; bt = BT(); x = f.iloc[-1]
    cands = [c for c in scan.candidates(d, bt) if c["symbol"] == sym]
    ts = lambda i: str(i.date())
    return jsonify(**head,
                   candles=[dict(time=ts(i), open=num(r.open), high=num(r.high), low=num(r.low), close=num(r.close)) for i, r in g.iterrows()],
                   volume=[dict(time=ts(i), value=num(r.volume), color="#33A06F55" if r.close >= r.open else "#E5484D55") for i, r in g.iterrows()],
                   sma=dict(sma20=[dict(time=ts(i), value=num(v)) for i, v in g.sma20.items() if np.isfinite(v)], sma50=[dict(time=ts(i), value=num(v)) for i, v in g.sma50.items() if np.isfinite(v)], sma200=[dict(time=ts(i), value=num(v)) for i, v in g.sma200.items() if np.isfinite(v)]),
                   ind=dict(rsi=num(x.rsi14), adx=num(x.adx14), atr_pct=num(x.atr_pct), rs=num(x.rs_rank), volx=num(x.vol_ratio), weekly="Up" if x.w_up else "Not up", ret21=num(x.ret21 * 100), ret63=num(x.ret63 * 100), from_high=num(x.dist_hh252 * 100), turnover_cr=num(x.turnover_cr)),
                   signals=[k for k in SETUPS if bool(x[k])] if cv["status"] == "OK" else [], candidates=cands)

@app.route("/api/research")
def research():
    """Strategy Research Leaderboard: all nine strategies, evaluated under one protocol (PREREGISTRATION.md)."""
    b = scan.research_bundle(); R = b["research"]
    rows = []
    for s, v in R["setups"].items():
        rows.append(dict(setup=s, status=scan.classify(v), tests_passed=sum(v["promotion"].values()), promotion=v["promotion"], n=v["n"], net_r=num(v["mean_r"]), gross_r=num(v["mean_r_gross"]), pf=num(v["pf"]),
                         win=num(v["win"]), lb10=num(v["mean_r_lb10"]), ci=[num(v["ci_lo"]), num(v["ci_hi"])], disc_r=num(v["discovery"].get("mean_r")), disc_n=v["discovery"].get("n"),
                         hold_r=num(v["holdout"].get("mean_r")), hold_n=v["holdout"].get("n"), hold_lb10=num(v["holdout"].get("mean_r_lb10")), last3y=num(v["last3y_mean_r"]),
                         minus_placebo=num(v["minus_placebo"]["point"]) if v["minus_placebo"] else None, minus_placebo_ci=[num(v["minus_placebo"]["ci_lo"]), num(v["minus_placebo"]["ci_hi"])] if v["minus_placebo"] else None,
                         p_family=num(v["p_family_adj"]), r_2x=num(v["mean_r_2x"]), r_3x=num(v["mean_r_3x"]), pos_year_frac=num(v["pos_year_frac"]), worst_year=num(v["worst_year"]),
                         by_year=v["by_year"], avg_bars=num(v["avg_bars"]), max_dd_r=num(v["max_dd_R"]), p_t1=num(v["p_t1"]), p_t2=num(v["p_t2"]), p_t3=num(v["p_t3"]), regime_off_r=num(v["regime_off"].get("mean_r"))))
    rows.sort(key=lambda r: -(r["net_r"] or -9))
    return jsonify(asof=R["asof"], trials=R["trials"], placebo_mean_r=num(R["placebo"]["mean_r"]), placebo_n=R["placebo"]["n"], reality_check=R["reality_check"], rows=rows,
                   portfolio=b["portfolio"], prob=b["prob"], test_labels=scan.TEST_LABELS,
                   bar=["P1 existing evidence tier VALIDATED (n>=60, 10th-pct lower bound > +0.05R, PF > 1.10, last-3y > 0)", "P2 discovery (<2023) and holdout (>=2023) both positive, holdout lower bound > 0",
                        "P3 family-wise reality-check p < 0.05 across all 9 trials", "P4 beats random entries, 95% interval excludes 0", "P5 positive in >=60% of years with n>=30, no such year worse than -0.30R", "P6 net R still > 0 at 2x costs"],
                   protocol="Rules, parameters and the promotion bar were written and hashed before any candidate was tested (PREREGISTRATION.md). Same execution engine, costs and regime filter for every strategy.")

def _json(name):
    p = C.ROOT / "data" / name
    if not p.exists(): raise FileNotFoundError(p)
    return json.loads(p.read_text())

@app.route("/api/top3")
def top3_api(): return jsonify(_json("top3.json"))

@app.route("/api/topn")
def topn_api(): return jsonify(_json("topn.json"))

SEGMENTS = dict(
    cash_swing=dict(status="ACTIVE", note="Primary engine. 9 strategies, pre-registered validation, 500 stocks."),
    intraday=dict(status="PROVISIONAL_EQUITY_ONLY", reason="Hourly refresh of the cash-equity scan (qt/intraday.py) uses the free Yahoo feed (60-minute bars plus a provisional daily bar). It is unofficial and may be delayed, partial-day volume under-detects volume setups, and intraday signals are paper-only and never enter the ledger. VWAP/opening-range strategies are still not validated (too little intraday history). Not an exchange feed."),
    futures=dict(status="UNAVAILABLE", reason="Needs exchange-listed contract prices, open interest, lot sizes, margins and expiries. The free sources reachable here do not provide them (NSE blocks scripted access; Yahoo has no NSE futures). No theoretical futures prices are shown."),
    options=dict(status="UNAVAILABLE", reason="Needs a real option chain (bid/ask, open interest, implied volatility). Yahoo's options endpoint requires a session crumb and carries no NSE chains; NSE's own chain is blocked for scripts. The 'Options (illustration)' tab is a Black-Scholes teaching aid on made-up inputs and is never a market recommendation."),
    separation="Each segment would keep its own signal ledger, probabilities and accuracy record; none are mixed with the cash-swing record.")

@app.route("/api/segments")
def segments_api(): return jsonify(SEGMENTS)

@app.route("/api/backtest")
def backtest(): return jsonify(BT())

@app.route("/api/ledger")
def ledger_api():
    c = store.conn(); df = pd.read_sql_query("select * from recs order by id desc", c); ok, bad = ledger.verify_chain(c)
    closed = df[df.status == "CLOSED"]
    summ = dict(total=len(df), pending=int((df.status == "PENDING").sum()), active=int((df.status == "ACTIVE").sum()), closed=len(closed), no_fill=int((df.status == "NO_FILL").sum()),
                win_rate=num((closed.r_multiple > 0).mean()) if len(closed) else None, mean_r=num(closed.r_multiple.mean()) if len(closed) else None,
                t1_rate=num((closed.max_t_hit >= 1).mean()) if len(closed) else None, chain_ok=ok, chain_bad_id=bad)
    return jsonify(summary=summ, rows=json.loads(df.where(df.notna(), None).to_json(orient="records")))

def main(argv=None):
    """python -m qt.server             existing behaviour (public dashboard API, unchanged)
       python -m qt.server --private   YOUR private session: serves the same dashboard files (docs/) plus the private Trendlyne research routes, 127.0.0.1 only."""
    import sys; a = sys.argv[1:] if argv is None else argv
    if "--private" in a:
        from .research import private_api
        private_api.register(app); app.static_folder = str(C.ROOT / "docs")            # the exact files that are published; nothing private is added to them
        import os; port = int(os.environ.get("QT_PORT", "8765"))
        print(f"Integrated private dashboard: http://127.0.0.1:{port}/   (this computer only; Ctrl+C to stop)")
        app.run("127.0.0.1", port, debug=False)
    else:
        import os; app.run("0.0.0.0", int(os.environ.get("QT_PORT", "8765")))

if __name__ == "__main__": main()
