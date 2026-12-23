"""Corporate actions: originals preserved, units bridged, unverified actions surfaced. Synthetic data only."""
import numpy as np, pandas as pd, pytest
from qt import corpact as CA, ledger as L, plan as P

T = CA.TABLE


def test_bosch_is_verified_with_combined_factor_20():
    rows = [r for r in CA.load() if r["symbol"] == "BOSCHLTD"]
    assert {r["kind"] for r in rows} == {"SPLIT", "BONUS"} and all(r["ex_date"] == "2026-12-23" and r["source"] for r in rows)
    assert CA.factor_after("BOSCHLTD", "2026-12-18", "2026-12-23") == 20.0
    assert CA.factor_after("BOSCHLTD", "2026-12-23", "2026-12-23") == 1.0          # a signal ON the ex-date is already in new units
    assert CA.factor_after("BOSCHLTD", "2026-12-18", "2026-12-22") == 1.0          # ex-date not yet in the data: nothing to bridge
    assert CA.factor_after("RELIANCE", "2026-12-18", "2026-12-23") == 1.0


def test_levels_convert_without_touching_the_original():
    rec = dict(entry_hi=59742.77, stop=55243.41); assert CA.to_current_units("BOSCHLTD", "2026-12-18", rec["entry_hi"], "2026-12-23") == pytest.approx(2987.14, abs=0.01)
    assert rec == dict(entry_hi=59742.77, stop=55243.41)


def test_volume_restated_only_before_ex_date():
    idx = pd.to_datetime(["2026-12-21", "2026-12-22", "2026-12-23"]); df = pd.DataFrame({"volume": [100.0, 200.0, 300.0]}, index=idx)
    g = CA.adjust_volume("BOSCHLTD", df); assert list(g.volume) == [2000.0, 4000.0, 300.0] and list(df.volume) == [100.0, 200.0, 300.0]
    assert CA.adjust_volume("TCS", df) is df


def test_replay_in_today_units_reproduces_the_original_trade_and_unbridged_replay_does_not():
    o = np.array([100, 100, 101, 102, 104, 106, 90.0, 88.0]); h, l, c = o * 1.02, o * 0.99, o.copy(); n = len(o); fx = 20.0
    recorded = dict(hi=101.5, stop=95.0)                                                       # original levels, old units, never edited
    ref = P.simulate(recorded, o, h, l, c, 0, n)                                                # the trade as it would have run with no split
    wrong = P.simulate(recorded, o / fx, h / fx, l / fx, c / fx, 0, n)                          # feed restated history by 1/fx; levels left in old units
    right = P.simulate(dict(hi=recorded["hi"] / fx, stop=recorded["stop"] / fx), o / fx, h / fx, l / fx, c / fx, 0, n)
    assert ref["status"] == "FILLED" and ref["complete"] and wrong["status"] == "NO_FILL"         # this is exactly the BOSCHLTD failure
    assert right["status"] == ref["status"] and right["exit_i"] == ref["exit_i"] and right["reason"] == ref["reason"] and right["r_net"] == pytest.approx(ref["r_net"], rel=1e-9)


def test_suspects_flags_unverified_unit_changes_only():
    idx = pd.to_datetime(["2026-12-17", "2026-12-18", "2026-12-23"])
    frames = {"BOSCHLTD": pd.DataFrame({"raw_close": [2897.5, 2955.0, 3270.0]}, index=idx), "XYZ": pd.DataFrame({"raw_close": [100.0, 50.0, 55.0]}, index=idx)}
    rows = [dict(symbol="BOSCHLTD", asof_date="2026-12-18", entry="59100.0"), dict(symbol="XYZ", asof_date="2026-12-18", entry="100.0")]
    s = CA.suspects(rows, frames); assert [x["symbol"] for x in s] == ["XYZ"] and s[0]["ratio"] == 2.0


def test_ledger_replay_uses_the_bridge(tmp_path, monkeypatch):
    import inspect; src = inspect.getsource(L.update_outcomes); assert "CA.factor_after" in src and "entry_hi\"] / fx" in src
