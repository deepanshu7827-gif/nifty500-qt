"""Append-only recommendation ledger with hash chain + outcome tracker. Rows are never deleted; only outcome fields are filled.
Method v2: stop is a fixed price; targets are re-anchored on the actual fill (see plan.py). Outcomes are replayed with the SAME
simulator as the backtest, on UNADJUSTED prices (so stored price levels stay comparable after later dividend adjustments)."""
import hashlib, json, time, numpy as np, pandas as pd
from . import plan as P, corpact as CA

METHOD = "v2-fill-anchored-targets"
HASHED = ("asof_date", "symbol", "setup", "side", "entry", "entry_lo", "entry_hi", "stop", "t1", "t2", "t3", "rr", "hold_days", "pos_pct", "tier", "actionable",
          "prob", "prob_kind", "prob_lb", "prob_n", "method", "score", "reasons", "data_quality")


def _body(rec): return json.dumps({k: rec[k] for k in sorted(HASHED)}, default=str)


def add(c, rec: dict):
    rec = {**rec, "method": METHOD}
    ex = c.execute("select id from recs where asof_date=? and symbol=? and setup=?", (rec["asof_date"], rec["symbol"], rec["setup"])).fetchone()
    if ex: return None
    prev = c.execute("select row_hash from recs order by id desc limit 1").fetchone()
    h = hashlib.sha256(((prev[0] if prev else "GENESIS") + _body(rec)).encode()).hexdigest()
    cols = list(rec) + ["created_at", "row_hash"]; vals = list(rec.values()) + [int(time.time()), h]
    c.execute(f"insert into recs({','.join(cols)}) values({','.join('?'*len(cols))})", vals); return h


def verify_chain(c):
    prev = "GENESIS"; cur = c.execute("select * from recs order by id"); names = [d[0] for d in cur.description]
    for r in cur.fetchall():
        d = dict(zip(names, r))
        if hashlib.sha256((prev + _body(d)).encode()).hexdigest() != d["row_hash"]: return False, d["id"]
        prev = d["row_hash"]
    return True, None


def update_outcomes(c, d):
    cur = c.execute("select * from recs where status in ('PENDING','ACTIVE')"); names = [x[0] for x in cur.description]
    for r in cur.fetchall():
        rec = dict(zip(names, r)); f = d["sig"].get(rec["symbol"])
        if f is None: continue
        idx = f.index; pos = idx.get_indexer([pd.Timestamp(rec["asof_date"])])[0]
        if pos < 0: continue
        fx = CA.factor_after(rec["symbol"], rec["asof_date"], idx[-1])        # verified split/bonus after the signal: replay in today's units, stored originals untouched
        plan = dict(hi=rec["entry_hi"] / fx, stop=rec["stop"] / fx)
        res = P.simulate(plan, f.raw_open.values, f.raw_high.values, f.raw_low.values, f.raw_close.values, pos, len(f))
        if res["status"] == "PENDING": continue
        if res["status"] == "NO_FILL":
            c.execute("update recs set status='NO_FILL', outcome='open gapped above entry range or through stop' where id=?", (rec["id"],)); continue
        if not res["complete"]:
            c.execute("update recs set status='ACTIVE', max_t_hit=?, bars_held=?, r_multiple=NULL where id=?", (res["hits"], res["bars"], rec["id"])); continue
        c.execute("update recs set status='CLOSED', outcome=?, exit_date=?, r_multiple=?, bars_held=?, max_t_hit=? where id=?",
                  (res["reason"], str(idx[res["exit_i"]].date()), res["r_net"], res["bars"], res["hits"], rec["id"]))
    c.commit()
