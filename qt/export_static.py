"""Export the dashboard as a static site (docs/) - hostable free on GitHub Pages, no server needed."""
import json, shutil, csv, datetime as dt
import numpy as np
from . import config as C, store
from .server import app

OUT = C.ROOT / "docs"
safe = lambda s: s.replace("&", "_and_")

def r(x): return None if x is None else round(x, 2)

def export():
    (OUT / "data" / "stock").mkdir(parents=True, exist_ok=True)
    for f in ("index.html", "lw.js", "portfolio.js"): shutil.copy(C.ROOT / "web" / f, OUT / f)
    cl = app.test_client(); stamp = dt.datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    for name in ("overview", "screener", "signals", "backtest", "research", "ledger", "top3", "topn", "segments"):
        j = cl.get(f"/api/{name}").get_json(); j["generated_at"] = stamp
        (OUT / "data" / f"{name}.json").write_text(json.dumps(j, separators=(",", ":")))
    REQUIRED = ("overview", "screener", "signals", "backtest", "research", "ledger", "top3", "topn", "segments")
    for name in REQUIRED:                                  # a missing/empty export must fail loudly, never silently ship a broken tab
        fp = OUT / "data" / f"{name}.json"; assert fp.exists() and fp.stat().st_size > 200, f"export of {name}.json missing or empty"
    assert json.loads((OUT / "data" / "backtest.json").read_text()).get("setups"), "backtest.json has no setups (Accuracy tab would break)"
    scr = cl.get("/api/screener").get_json(); syms = [x["symbol"] for x in scr["rows"]]
    assert len(syms) == 500, f"screener must list all constituents, got {len(syms)}"
    chunks = {}
    for s in syms:
        j = cl.get(f"/api/stock/{s}").get_json()
        if not j["candles"]:
            chunks.setdefault(s[0].upper() if s[0].isalpha() else "_", {})[s] = j; continue
        c = j["candles"][-400:]
        pick = lambda lst: {x["time"]: x["value"] for x in lst}
        sm = {k: pick(v) for k, v in j["sma"].items()}; vol = {x["time"]: x["value"] for x in j["volume"]}
        j["candles"] = [[x["time"], r(x["open"]), r(x["high"]), r(x["low"]), r(x["close"]), vol.get(x["time"], 0)] for x in c]
        j["sma"] = {k: [r(sm[k].get(x["time"])) for x in c] for k in sm}; del j["volume"]
        chunks.setdefault(s[0].upper() if s[0].isalpha() else "_", {})[s] = j
    import shutil as _sh; _sh.rmtree(OUT / "data" / "stock", ignore_errors=True); (OUT / "data" / "stock").mkdir(parents=True)
    for k, v in chunks.items(): (OUT / "data" / "stock" / f"{k}.json").write_text(json.dumps(v, separators=(",", ":")))
    (OUT / ".nojekyll").write_text("")
    print("exported", len(syms), "stocks to", OUT)

def dump_ledger():
    c = store.conn(); cur = c.execute("select * from recs order by id")
    names = [d[0] for d in cur.description]
    with open(C.ROOT / "data" / "ledger.csv", "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(names); w.writerows(cur.fetchall())

def load_ledger():
    p = C.ROOT / "data" / "ledger.csv"; c = store.conn()
    if not p.exists() or c.execute("select count(*) from recs").fetchone()[0]: return
    with open(p) as fh:
        rd = csv.DictReader(fh)
        for row in rd:
            row = {k: (None if v == "" else v) for k, v in row.items()}
            c.execute(f"insert into recs({','.join(row)}) values({','.join('?'*len(row))})", list(row.values()))
    c.commit()

if __name__ == "__main__": export()
