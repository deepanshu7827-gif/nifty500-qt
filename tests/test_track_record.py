import json, numpy as np, pandas as pd, pytest
from qt import track_record as T, plan as P, config as C


def _bars(o, h, l, c, start="2026-01-05"):
    idx = pd.bdate_range(start, periods=len(o)); return idx, *(np.array(x, float) for x in (o, h, l, c))


def _plan(): return dict(hi=102.0, stop=95.0)


def test_snapshot_is_write_once_and_chained(tmp_path):
    p = tmp_path / "s.jsonl"
    top3 = dict(asof="2026-01-05", research_candidates=[dict(rank=1, symbol="AAA", setup="MOM_CONT", latest_close=100, entry=100, entry_lo=99, entry_hi=102, stop=95, t1=110, t2=115, t3=120)], pool=[], top_state="NO VALIDATED TRADES")
    ov = dict(asof="2026-01-05", sectors={}, regime_on=True)
    assert T.append_snapshot(T.build_snapshot(top3, ov, "TEST"), p) is True
    changed = json.loads(json.dumps(top3)); changed["research_candidates"][0]["stop"] = 1   # later 'edit' of the same day must be refused
    assert T.append_snapshot(T.build_snapshot(changed, ov, "TEST"), p) is False
    assert T.read_snapshots(p)[0]["recommendations"][0]["stop"] == 95
    top3["asof"] = "2026-01-06"; assert T.append_snapshot(T.build_snapshot(top3, ov, "TEST"), p) is True
    assert T.verify_snapshots(p)[0]
    lines = p.read_text().splitlines(); rows = [json.loads(x) for x in lines]; rows[0]["recommendations"][0]["stop"] = 90
    p.write_text("\n".join(json.dumps(r) for r in rows) + "\n"); assert not T.verify_snapshots(p)[0]   # tampering is detected


def test_private_views_are_never_copied_into_public_snapshots():
    s = T.build_snapshot(dict(asof="2026-01-05", research_candidates=[dict(rank=1, symbol="A", setup="X", fundamental="SECRET", broker="SECRET")]), dict(asof="2026-01-05"), "TEST")
    assert "SECRET" not in json.dumps(s) and "NOT_CAPTURED" in json.dumps(s)


@pytest.mark.parametrize("o,h,l,c", [
    ([100, 101, 102, 108, 113, 118, 120], [101, 103, 111, 114, 118, 121, 122], [99, 100, 101, 107, 112, 117, 119], [100, 102, 110, 113, 117, 120, 121]),   # runs to targets
    ([100, 101, 99, 96, 94, 93], [101, 102, 100, 97, 95, 94], [99, 99, 95, 94, 92, 91], [100, 100, 96, 95, 93, 92]),                                 # stopped
    ([103, 104, 105], [104, 105, 106], [102, 103, 104], [103, 104, 105]),                                                                                # gaps above range: no fill
    ([100, 100.5, 100.2], [101, 101.2, 101], [99, 99.5, 99.4], [100.2, 100.3, 100.1]),                                                                   # still open
])
def test_replay_agrees_with_the_single_source_of_truth_simulator(o, h, l, c):
    idx, o, h, l, c = _bars(o, h, l, c); a = T.replay(_plan(), idx, o, h, l, c, 0); b = P.simulate(_plan(), o, h, l, c, 0, len(o))
    assert a["status"] == b["status"]
    if a["status"] == "FILLED":
        assert a["hits"] == b["hits"] and a["complete"] == b["complete"]
        if a["complete"]: assert abs(a["r_net"] - b["r_net"]) < 1e-9 and a["exit_i"] == b["exit_i"]


def test_no_fill_is_never_a_loss_and_pending_is_not_a_result():
    idx, o, h, l, c = _bars([103, 104, 105], [104, 105, 106], [102, 103, 104], [103, 104, 105])
    r = T.replay(_plan(), idx, o, h, l, c, 0); assert r["status"] == "NO_FILL" and T.lifecycle_of(r, False) == "NO FILL"
    assert T.replay(_plan(), idx, o[:1], h[:1], l[:1], c[:1], 0)["status"] == "PENDING"
    s = T.stats([dict(symbol="A", stock=None, paper=dict(status="NO_FILL")), dict(symbol="B", stock=None, paper=dict(status="PENDING"))])
    assert s["paper"]["n_filled"] == 0 and s["paper"]["avg_realised_r"] is None and s["paper"]["no_fill_rate_pct"] == 100.0


def test_small_closed_samples_are_never_presented_as_evidence():
    closed = [dict(symbol="S%d" % i, stock=None, paper=dict(status="FILLED", complete=True, targets_hit=0, exit_reason="STOP", realised_r=-1.0, mfe_r=0.1, mae_r=1.0)) for i in range(3)]
    s = T.stats(closed)["paper"]; assert s["n_closed"] == 3 and s["win_rate_pct"] is None and not s["sufficient_closed_sample"] and "below" in s["evidence_note"]


def test_lifecycle_statuses_cover_the_requested_list():
    for k in ("NEW RESEARCH", "WATCHLIST", "ENTRY PENDING", "PAPER ENTRY FILLED", "PAPER POSITION ACTIVE", "T1 HIT", "T2 HIT", "T3 HIT", "STOP HIT", "EXIT / INVALIDATED", "EXPIRED", "NO FILL", "SUPERSEDED", "CLOSED"):
        assert k in T.LIFECYCLE


def test_transition_explains_removed_candidates():
    A = dict(snapshot_id="A", recommendations=[dict(symbol="X", rank=1)], pool=[]); B = dict(snapshot_id="B", recommendations=[dict(symbol="Y", rank=1)], pool=[dict(symbol="X", rank=5)])
    t = T.transitions([A, B]); assert {x["event"] for x in t} == {"REMOVED FROM TOP 3", "NEW IN TOP 3"} and any("pool rank 5" in x.get("reason", "") for x in t)


def test_published_track_record_is_consistent_with_the_ledger():
    f = C.ROOT / "docs" / "data" / "track_record.json"
    if not f.exists(): pytest.skip("needs built docs")
    d = json.loads(f.read_text()); led = json.loads((C.ROOT / "docs" / "data" / "ledger.json").read_text())["rows"]
    assert d["paper_replay_disagreements"] == 0 and d["snapshot_chain_ok"]
    assert len(d["records"]) == len(led)
    by = {r["row_hash"]: r for r in led}
    for r in d["records"]:   # originals are copied verbatim from the ledger, never recomputed
        L = by[r["row_hash"]]
        for k in ("entry", "entry_lo", "entry_hi", "stop", "t1", "t2", "t3"): assert r["original"][k] == L[k]
        if r["paper"] and r["paper"]["status"] == "NO_FILL": assert r["lifecycle"] == "NO FILL" and r["paper"].get("realised_r") is None
