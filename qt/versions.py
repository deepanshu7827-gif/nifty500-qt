"""Signal versioning. The ledger row for a signal is NEVER edited (append-only, hash-chained). Yahoo can revise adjusted history later, so every refresh
re-derives today's signals and compares them with the first version on file: an identical plan adds nothing; a changed plan is appended as a NEW version
(RECALC) next to the untouched original, with a hash of the price data and of the engine code used."""
import csv, hashlib, time, numpy as np
from . import config as C

PATH = C.ROOT / "data" / "signal_versions.csv"
COLS = ["asof_date", "symbol", "setup", "version", "kind", "recorded_utc", "engine_sha", "data_sha", "status", "entry", "stop", "t1", "t2", "t3"]


def engine_sha():
    h = hashlib.sha256()
    for f in ("signals.py", "plan.py", "candidates.py", "selection.py", "indicators.py"): h.update((C.ROOT / "qt" / f).read_bytes())
    return h.hexdigest()[:16]


def data_sha(f):
    return hashlib.sha256(np.round(f.close.iloc[-300:].values, 4).tobytes()).hexdigest()[:16]


def load():
    if not PATH.exists(): return []
    with open(PATH) as fh: return list(csv.DictReader(fh))


def record(d, cands):
    rows = load(); latest = {}
    for r in rows: latest[(r["asof_date"], r["symbol"], r["setup"])] = r
    es = engine_sha(); new = []
    for c in cands:
        if c["status"] == "MONITOR": continue
        k = (c["asof_date"], c["symbol"], c["setup"]); cur = latest.get(k)
        vals = dict(entry=c["entry"], stop=c["stop"], t1=c["t1"], t2=c["t2"], t3=c["t3"])
        if cur is None: ver, kind = 1, "FIRST"
        elif any(abs(float(cur[x]) - vals[x]) > 0.005 for x in vals): ver, kind = int(cur["version"]) + 1, "RECALC"
        else: continue
        new.append(dict(asof_date=k[0], symbol=k[1], setup=k[2], version=ver, kind=kind, recorded_utc=time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime()), engine_sha=es,
                        data_sha=data_sha(d["sig"][c["symbol"]]), status=c["status"], **vals))
    if new:
        write_header = not PATH.exists()
        with open(PATH, "a", newline="") as fh:
            w = csv.DictWriter(fh, COLS)
            if write_header: w.writeheader()
            w.writerows(new)
    return len(new)
