"""PRIVATE research vault: move your Trendlyne broker research (index rows, original-report links, extracted fields, download log) between
machines, and re-import extraction records, without ever touching the public dashboard or the public source ZIP.

  python -m qt.research.vault export [file]      write one private bundle (default private/exports/TrendlyneBrokerResearch_PRIVATE.json)
  python -m qt.research.vault import <file>      load a bundle into private/research.sqlite (idempotent; never overwrites a better read)
  python -m qt.research.vault extract-dir [dir]  load private/extractions/TL*.json records for reports already indexed
  python -m qt.research.vault status             what is stored, per stock, and today's / this month's report-open quota

The bundle holds YOUR subscription research (broker names, targets, extracted summaries, links). It is for your own use under your Trendlyne
subscription. It is never written into docs/, never packaged, and qt.package refuses any ZIP that contains it."""
import json, sys, hashlib, datetime as dt, pathlib
from . import store, trendlyne as TL
from .paths import private_dir

DAILY_CAP, MONTHLY_CAP, SAFETY = 70, 300, 5          # Trendlyne: max 70 reports a day, 300 a month. SAFETY keeps a buffer below the daily cap.
RANK = {"INDEX_ONLY": 0, "COVER_ONLY": 1, "PARTIAL_TEXT": 2, "FULL_TEXT": 3}
NOTICE = "PRIVATE. Trendlyne subscriber research for the account holder's own use. Not for redistribution. Never publish, package or upload."

def _tables(c):
    rows = [dict(r) for r in c.execute("SELECT * FROM broker_reports WHERE permitted_use=? ORDER BY report_id", (TL.PERMITTED,))]
    ids = [r["report_id"] for r in rows]; q = ",".join("?" * len(ids)) or "''"
    g = lambda t: [dict(r) for r in c.execute(f"SELECT * FROM {t} WHERE report_id IN ({q}) ORDER BY report_id", ids)]
    return {"broker_reports": rows, "tl_meta": g("tl_meta"), "tl_extract": g("tl_extract"), "tl_quota": g("tl_quota")}

def export_bundle(path=None):
    c = store.conn(); body = _tables(c)
    out = pathlib.Path(path) if path else private_dir() / "exports" / "TrendlyneBrokerResearch_PRIVATE.json"; out.parent.mkdir(parents=True, exist_ok=True)
    payload = {"notice": NOTICE, "format": 1, "exported_at": store.now_ts(), "counts": {k: len(v) for k, v in body.items()}, "tables": body}
    payload["sha256"] = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    out.write_text(json.dumps(payload, indent=1)); return out, payload["counts"]

def import_bundle(path):
    d = json.loads(pathlib.Path(path).read_text())
    if d.get("format") != 1 or "tables" not in d: raise SystemExit("not a Trendlyne private bundle")
    if hashlib.sha256(json.dumps(d["tables"], sort_keys=True).encode()).hexdigest() != d.get("sha256"): raise SystemExit("bundle checksum mismatch: file was altered or damaged; nothing imported")
    c = store.conn(); n = dict(reports_new=0, reports_dup=0, meta_new=0, extract_new=0, extract_upgraded=0, extract_kept=0, quota_new=0)
    for r in d["tables"]["broker_reports"]:
        if r.get("permitted_use") != TL.PERMITTED: continue
        if c.execute("SELECT 1 FROM broker_reports WHERE report_id=?", (r["report_id"],)).fetchone(): n["reports_dup"] += 1; continue
        cols = list(r); c.execute(f"INSERT INTO broker_reports({','.join(cols)}) VALUES({','.join('?'*len(cols))})", [r[k] for k in cols]); n["reports_new"] += 1
    for m in d["tables"]["tl_meta"]:
        cur = c.execute("INSERT OR IGNORE INTO tl_meta VALUES(?,?,?,?,?,?,?,?)", [m.get(k) for k in ("report_id","tl_id","raw_rating","pdf_url","post_url","title","retrieved_at","verified_doc")]); n["meta_new"] += cur.rowcount
    for e in d["tables"]["tl_extract"]:
        old = c.execute("SELECT read_level FROM tl_extract WHERE report_id=?", (e["report_id"],)).fetchone(); cols = list(e)
        if old and RANK[old["read_level"]] >= RANK[e["read_level"]]: n["extract_kept"] += 1; continue
        c.execute(f"INSERT OR REPLACE INTO tl_extract({','.join(cols)}) VALUES({','.join('?'*len(cols))})", [e[k] for k in cols]); n["extract_upgraded" if old else "extract_new"] += 1
    for q in d["tables"]["tl_quota"]: n["quota_new"] += c.execute("INSERT OR IGNORE INTO tl_quota VALUES(?,?,?)", [q.get(k) for k in ("report_id","opened_on","how")]).rowcount
    c.commit(); return n

def import_extractions(folder=None):
    """Repeatable workflow: each TL<id>.json record is validated and stored. A record is refused (not guessed) when its report has no index row,
    when the read level is not one of the four honest labels, or when it would replace a deeper read with a shallower one."""
    c = store.conn(); folder = pathlib.Path(folder) if folder else private_dir() / "extractions"; n = dict(saved=0, kept=0, refused=[])
    for f in sorted(folder.glob("TL*.json")):
        rec = json.loads(f.read_text()); rid = rec.get("report_id")
        if not c.execute("SELECT 1 FROM broker_reports WHERE report_id=?", (rid,)).fetchone(): n["refused"].append((f.name, "no index row for this report")); continue
        if rec.get("read_level") not in TL.READ_LEVELS: n["refused"].append((f.name, "read_level must be one of %s" % (TL.READ_LEVELS,))); continue
        old = c.execute("SELECT read_level FROM tl_extract WHERE report_id=?", (rid,)).fetchone()
        if old and RANK[old["read_level"]] > RANK[rec["read_level"]]: n["kept"] += 1; continue
        TL.save_extract(rec); n["saved"] += 1; c.commit()
    return n

# ---- download quota (Trendlyne: 70 a day, 300 a month). Opening a report PDF counts. Index pages do not. ----
def quota(today=None):
    today = today or dt.date.today().isoformat(); c = store.conn()
    d = c.execute("SELECT COUNT(*) FROM tl_quota WHERE opened_on=?", (today,)).fetchone()[0]
    m = c.execute("SELECT COUNT(*) FROM tl_quota WHERE substr(opened_on,1,7)=?", (today[:7],)).fetchone()[0]
    return dict(today=d, month=m, daily_left=max(0, DAILY_CAP - SAFETY - d), monthly_left=max(0, MONTHLY_CAP - SAFETY - m), daily_cap=DAILY_CAP, monthly_cap=MONTHLY_CAP, safety_buffer=SAFETY)

def can_open(n=1, today=None):
    q = quota(today); return n <= q["daily_left"] and n <= q["monthly_left"]

def record_open(report_id, today=None, how="browser"):
    """Call BEFORE opening a report PDF. Refuses (returns False) when the daily or monthly cap would be exceeded; already-opened reports are free."""
    c = store.conn(); today = today or dt.date.today().isoformat()
    if c.execute("SELECT 1 FROM tl_quota WHERE report_id=?", (report_id,)).fetchone(): return True
    if not can_open(1, today): return False
    c.execute("INSERT INTO tl_quota VALUES(?,?,?)", (report_id, today, how)); c.commit(); return True

def backfill_quota():
    """Reports already read before the log existed are counted on the day they were retrieved (conservative)."""
    c = store.conn(); k = 0
    for r in c.execute("SELECT report_id, substr(retrieved_at,1,10) d FROM tl_meta WHERE report_id IN (SELECT report_id FROM tl_extract WHERE read_level!='INDEX_ONLY')").fetchall():
        k += c.execute("INSERT OR IGNORE INTO tl_quota VALUES(?,?,?)", (r["report_id"], r["d"], "backfill")).rowcount
    c.commit(); return k

def status(today=None):
    c = store.conn()
    per = [dict(r) for r in c.execute("SELECT b.symbol, COUNT(*) reports, SUM(CASE WHEN e.read_level='FULL_TEXT' THEN 1 ELSE 0 END) full_text, MAX(b.report_date) latest FROM broker_reports b LEFT JOIN tl_extract e ON e.report_id=b.report_id WHERE b.permitted_use=? GROUP BY b.symbol ORDER BY reports DESC", (TL.PERMITTED,))]
    return dict(stocks=per, reports=sum(p["reports"] for p in per), full_text=sum(p["full_text"] or 0 for p in per), quota=quota(today))

if __name__ == "__main__":
    a = sys.argv[1:]; cmd = a[0] if a else "status"
    if cmd == "export": o, n = export_bundle(a[1] if len(a) > 1 else None); print("written", o, n)
    elif cmd == "import": print(import_bundle(a[1]))
    elif cmd == "extract-dir": print(import_extractions(a[1] if len(a) > 1 else None))
    else: print(json.dumps(status(), indent=1))
