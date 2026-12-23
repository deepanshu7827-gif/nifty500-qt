"""Ledger integrity check between two versions of data/ledger.csv (the previously published one and the freshly rebuilt one).

A paper trade is ALLOWED to progress: status, outcome, exit price/date, r_multiple, bars_held and max_t_hit are updated by the outcome tracker.
Everything that defines the recommendation is NOT allowed to change, and rows are never removed or duplicated.
Every legitimate change is returned as a transition and can be appended to an append-only log, so it is traceable.
No trading rule is involved: this only compares two files."""
import csv, sys, json, datetime as dt

IMMUTABLE = ("created_at", "asof_date", "symbol", "setup", "side", "entry", "entry_lo", "entry_hi", "stop", "t1", "t2", "t3", "rr", "hold_days", "pos_pct", "tier",
             "actionable", "prob", "prob_kind", "prob_lb", "prob_n", "method", "score", "reasons", "data_quality", "row_hash")
MUTABLE = ("status", "outcome", "exit_price", "exit_date", "r_multiple", "bars_held", "max_t_hit")
# legal status moves. A closed or no-fill row is final: nothing about it may change afterwards.
ALLOWED = {"PENDING": {"PENDING", "ACTIVE", "CLOSED", "NO_FILL"}, "ACTIVE": {"ACTIVE", "CLOSED"}, "CLOSED": {"CLOSED"}, "NO_FILL": {"NO_FILL"}}


def _load(p):
    with open(p, newline="") as f: return list(csv.DictReader(f))


def compare(old_path, new_path, today=None):
    old, new = _load(old_path), _load(new_path); v = []; tr = []; today = today or dt.date.today().isoformat()
    ids_new = [r["id"] for r in new]
    if len(ids_new) != len(set(ids_new)): v.append("duplicate recommendation ids in the new ledger")
    keys = [(r["asof_date"], r["symbol"], r["setup"]) for r in new]
    if len(keys) != len(set(keys)): v.append("duplicate (asof_date, symbol, setup) rows in the new ledger")
    nm = {r["id"]: r for r in new}
    for o in old:
        n = nm.get(o["id"])
        if n is None: v.append(f"row {o['id']} ({o['symbol']} {o['setup']} {o['asof_date']}) was deleted"); continue
        for k in IMMUTABLE:
            if o.get(k) != n.get(k): v.append(f"row {o['id']} {o['symbol']}: immutable field {k} changed {o.get(k)!r} -> {n.get(k)!r}")
        if n["status"] not in ALLOWED.get(o["status"], set()): v.append(f"row {o['id']} {o['symbol']}: illegal status move {o['status']} -> {n['status']}")
        if o["status"] in ("CLOSED", "NO_FILL"):
            for k in MUTABLE:
                if o.get(k) != n.get(k): v.append(f"row {o['id']} {o['symbol']}: final row changed {k} {o.get(k)!r} -> {n.get(k)!r}")
        elif any(o.get(k) != n.get(k) for k in MUTABLE):
            tr.append(dict(logged_on=today, id=o["id"], symbol=o["symbol"], setup=o["setup"], asof_date=o["asof_date"], from_status=o["status"], to_status=n["status"],
                           outcome=n.get("outcome", ""), exit_date=n.get("exit_date", ""), r_multiple=n.get("r_multiple", ""), bars_held=n.get("bars_held", ""), row_hash=o["row_hash"]))
    if old and new:  # new rows must be appended after the old ones, in id order, so the hash chain is extended and not rewritten
        if [r["id"] for r in new[:len(old)]] != [r["id"] for r in old]: v.append("old rows are not the leading rows of the new ledger (order changed)")
    added = [r for r in new if r["id"] not in {o["id"] for o in old}]
    return dict(ok=not v, violations=v, transitions=tr, old_rows=len(old), new_rows=len(new), added_rows=len(added))


def append_log(transitions, log_path):
    if not transitions: return 0
    import os; new = not os.path.exists(log_path)
    with open(log_path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(transitions[0])); new and w.writeheader(); w.writerows(transitions)
    return len(transitions)


if __name__ == "__main__":
    old, new = sys.argv[1], sys.argv[2]; log = sys.argv[3] if len(sys.argv) > 3 else None
    r = compare(old, new)
    if r["ok"] and log: r["logged_transitions"] = append_log(r["transitions"], log)
    print(json.dumps({k: (v if k != "transitions" else len(v)) for k, v in r.items()}, indent=1)); sys.exit(0 if r["ok"] else 1)
