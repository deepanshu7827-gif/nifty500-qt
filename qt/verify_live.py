"""Read-only checks of the latest docs/data/live.json. Prints PASS/FAIL per check. Changes nothing."""
import json, csv, hashlib, sys
from . import config as C
def main(ledger_ref=None, sv_ref=None):
    L = json.load(open(C.ROOT / "docs/data/live.json")); res = {}
    res["mode is LIVE (not demo)"] = L["mode"] == "LIVE"
    res["daily data >= 475 of 500"] = L["daily_ok"] >= 475
    res["current-session hourly data >= 475"] = L["current_session_hourly"] >= 475
    ages = [z["quote_age_min"] for z in L["provenance"].values() if z["quote_age_min"] is not None and z["quote_age_min"] < 1440]
    res["quotes within 20 min >= 475"] = sum(a <= 20 for a in ages) >= 475
    res["every state row has a stop below entry"] = all(s["anchor"]["stop"] < s["anchor"]["lo"] for s in L["states"] if "anchor" in s)
    keys = [(r["trade_date"], r["symbol"], r["setup"], r["run_utc"][:13]) for r in csv.DictReader(open(C.ROOT / "data/intraday_log.csv"))]
    res["no duplicate paper signals in the live log"] = len(keys) == len(set(keys))
    if ledger_ref: res["ledger.csv unchanged"] = hashlib.sha256(open(C.ROOT / "data/ledger.csv", "rb").read()).hexdigest() == hashlib.sha256(open(ledger_ref, "rb").read()).hexdigest()
    if sv_ref: res["signal_versions.csv unchanged"] = hashlib.sha256(open(C.ROOT / "data/signal_versions.csv", "rb").read()).hexdigest() == hashlib.sha256(open(sv_ref, "rb").read()).hexdigest()
    for k, v in res.items(): print("PASS" if v else "FAIL", k)
    print("freshness sample:", sorted(L["provenance"].items())[:3]); print("ALL PASS" if all(res.values()) else "NOT VERIFIED"); return all(res.values())
if __name__ == "__main__": sys.exit(0 if main(*sys.argv[1:3]) else 1)
