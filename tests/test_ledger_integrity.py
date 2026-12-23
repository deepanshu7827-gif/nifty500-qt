"""The ledger may progress, but never be rewritten. Uses synthetic ledgers; the shipped ledger is checked in the end-of-day run against the previously published copy."""
import csv, copy
from qt import ledger_integrity as LI

COLS = ["id", "created_at", "asof_date", "symbol", "setup", "side", "entry", "entry_lo", "entry_hi", "stop", "t1", "t2", "t3", "rr", "hold_days", "pos_pct", "tier", "actionable", "prob", "prob_kind", "prob_lb", "prob_n",
        "method", "score", "reasons", "data_quality", "status", "outcome", "exit_price", "exit_date", "r_multiple", "bars_held", "max_t_hit", "row_hash"]


def row(i, status="PENDING", **kw):
    r = {c: "x" for c in COLS}; r.update(id=str(i), asof_date="2026-12-18", symbol=f"S{i}", setup="BREAKOUT", status=status, outcome="", exit_price="", exit_date="", r_multiple="", bars_held="", max_t_hit="", row_hash=f"h{i}"); r.update(kw); return r


def write(p, rows):
    with open(p, "w", newline="") as f: w = csv.DictWriter(f, fieldnames=COLS); w.writeheader(); w.writerows(rows)


def check(tmp_path, old, new):
    write(tmp_path / "o.csv", old); write(tmp_path / "n.csv", new); return LI.compare(tmp_path / "o.csv", tmp_path / "n.csv", today="2026-12-23")


def test_valid_progression_is_not_corruption_and_is_traceable(tmp_path):
    old = [row(1, "PENDING"), row(2, "ACTIVE", bars_held="1"), row(3, "CLOSED", outcome="STOP", exit_date="2026-12-20", r_multiple="-1.0", bars_held="2")]
    new = [row(1, "ACTIVE", bars_held="1"), row(2, "CLOSED", outcome="T1", exit_date="2026-12-22", r_multiple="1.5", bars_held="3"), copy.deepcopy(old[2]), row(4)]
    r = check(tmp_path, old, new)
    assert r["ok"], r["violations"]; assert r["added_rows"] == 1 and len(r["transitions"]) == 2
    assert {(t["id"], t["from_status"], t["to_status"]) for t in r["transitions"]} == {("1", "PENDING", "ACTIVE"), ("2", "ACTIVE", "CLOSED")}
    assert LI.append_log(r["transitions"], tmp_path / "log.csv") == 2 and (tmp_path / "log.csv").read_text().count("\n") == 3


def test_deleted_row_is_caught(tmp_path):
    assert not check(tmp_path, [row(1), row(2)], [row(1)])["ok"]


def test_duplicate_id_and_duplicate_signal_are_caught(tmp_path):
    assert not check(tmp_path, [row(1)], [row(1), row(1)])["ok"]
    assert not check(tmp_path, [row(1)], [row(1), row(9, symbol="S1")])["ok"]


def test_every_immutable_field_is_protected(tmp_path):
    for k in LI.IMMUTABLE:
        new = row(1); new[k] = "CHANGED"
        assert not check(tmp_path, [row(1)], [new])["ok"], k


def test_final_rows_cannot_be_reopened_or_edited(tmp_path):
    closed = row(1, "CLOSED", outcome="STOP", r_multiple="-1.0")
    assert not check(tmp_path, [closed], [row(1, "ACTIVE")])["ok"]
    assert not check(tmp_path, [closed], [row(1, "CLOSED", outcome="T3", r_multiple="3.0")])["ok"]
    assert not check(tmp_path, [row(2, "NO_FILL")], [row(2, "ACTIVE")])["ok"]


def test_order_rewrite_is_caught(tmp_path):
    assert not check(tmp_path, [row(1), row(2)], [row(2), row(1)])["ok"]
