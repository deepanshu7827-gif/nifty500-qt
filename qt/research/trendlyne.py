"""Trendlyne Broker Reports -> private store (Private use only; never exported to public files).
Index rows are read from the user's own signed-in Trendlyne session in the built-in browser and passed
in as JSON. Both the broker's original publication date and the actual retrieval time are kept."""
import json, re, datetime as dt, statistics as st
from . import store
from .staleness import broker_status
from .mapping import Mapper

PERMITTED = "PRIVATE_SUBSCRIBER_TRENDLYNE"
RATE = {"buy": "BUY", "accumulate": "BUY", "add": "BUY", "outperform": "BUY", "hold": "HOLD", "neutral": "HOLD",
        "sell": "SELL", "reduce": "SELL", "not rated": "NOT_RATED"}
MON = {m: i for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}

def parse_date(s):
    m = re.match(r"(\d{1,2}) ([A-Z]{3}) (\d{4})", s.strip().upper())
    return dt.date(int(m[3]), MON[m[2]], int(m[1])).isoformat()

def ingest(rows, retrieved_at=None):
    """rows: dicts {tl_id, symbol, date, broker, rating, target, price_at_reco, title?, post_url?, pdf_url?}.
    Returns counts; duplicates (same Trendlyne report id) are skipped, never overwritten."""
    c = store.conn(); ts = retrieved_at or store.now_ts()
    c.execute("CREATE TABLE IF NOT EXISTS tl_meta(report_id TEXT PRIMARY KEY, tl_id TEXT, raw_rating TEXT, pdf_url TEXT, post_url TEXT, title TEXT, retrieved_at TEXT, verified_doc TEXT)")
    new = dup = 0; mp = Mapper()
    for r in rows:
        rid = "TL" + str(r["tl_id"])
        if c.execute("SELECT 1 FROM broker_reports WHERE report_id=?", (rid,)).fetchone(): dup += 1; continue
        raw = (r.get("rating") or "").strip(); rating = RATE.get(raw.lower(), raw.upper() or "NOT_RATED")
        tgt = r.get("target"); px = r.get("price_at_reco")
        up = round((tgt / px - 1) * 100, 2) if tgt and px else None
        c.execute("INSERT INTO broker_reports VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                  (rid, "trendlyne-" + ts[:10], r["symbol"], r["broker"], parse_date(r["date"]), parse_date(r["date"]), rating, px, tgt, None, up,
                   None, r.get("title"), "trendlyne:report/%s" % r["tl_id"], None, None, ts, PERMITTED))
        c.execute("INSERT OR IGNORE INTO tl_meta VALUES(?,?,?,?,?,?,?,?)", (rid, str(r["tl_id"]), raw, r.get("pdf_url"), r.get("post_url"), r.get("title"), ts, r.get("verified_doc")))
        new += 1
    c.commit(); return {"new": new, "duplicates_skipped": dup}

def consensus(symbol, today=None):
    """Per-broker LATEST view only (same brokerage = one vote). Excludes STALE (>90d) from the headline count."""
    c = store.conn()
    rs = [dict(x) for x in c.execute("SELECT * FROM broker_reports WHERE symbol=? AND permitted_use=? ORDER BY report_date DESC", (symbol, PERMITTED))]
    latest = {}
    for r in rs: latest.setdefault(r["broker"], r)
    cur = []
    for r in latest.values():
        s, a = broker_status(r["report_date"], today); r["status"], r["age_days"] = s, a
        if s != "STALE": cur.append(r)
    tg = [r["target"] for r in cur if r["target"]]
    cnt = {k: sum(1 for r in cur if r["rating"] == k) for k in ("BUY", "HOLD", "SELL")}
    return {"symbol": symbol, "reports_total": len(rs), "brokers_total": len(latest), "brokers_current": len(cur), "counts": cnt,
            "target_mean": round(st.mean(tg), 1) if tg else None, "target_median": st.median(tg) if tg else None,
            "target_high": max(tg) if tg else None, "target_low": min(tg) if tg else None,
            "most_recent_report": rs[0]["report_date"] if rs else None, "per_broker": sorted(latest.values(), key=lambda r: r["report_date"], reverse=True),
            "note": "One latest view per brokerage; reports older than 90 days are excluded from counts. Not independent of each other and not a probability."}

def changes(symbol):
    """Rating/target revisions between consecutive reports by the SAME broker."""
    c = store.conn(); out = []
    rs = [dict(x) for x in c.execute("SELECT * FROM broker_reports WHERE symbol=? AND permitted_use=? ORDER BY broker, report_date", (symbol, PERMITTED))]
    prev = {}
    for r in rs:
        p = prev.get(r["broker"])
        if p and p["rating"] != "NOT_RATED" and r["rating"] != "NOT_RATED":
            kind = "UPGRADE" if r["rating"] != p["rating"] and ["SELL", "HOLD", "BUY"].index(r["rating"]) > ["SELL", "HOLD", "BUY"].index(p["rating"]) else "DOWNGRADE" if r["rating"] != p["rating"] else ("TARGET_UP" if (r["target"] or 0) > (p["target"] or 0) else "TARGET_DOWN" if (r["target"] or 0) < (p["target"] or 0) else None)
            if kind: out.append({"broker": r["broker"], "date": r["report_date"], "change": kind, "from": (p["rating"], p["target"]), "to": (r["rating"], r["target"])})
        prev[r["broker"]] = r
    return sorted(out, key=lambda x: x["date"], reverse=True)

# ---- full-report extraction records (read from the PDF text in the user's signed-in browser) ----
EXT_SCHEMA = """CREATE TABLE IF NOT EXISTS tl_extract(report_id TEXT PRIMARY KEY, read_level TEXT, pages INT, chars INT, rating TEXT, target REAL, pub_date TEXT,
 price_ref REAL, horizon TEXT, thesis TEXT, valuation TEXT, estimates TEXT, eps TEXT, drivers TEXT, catalysts TEXT, risks TEXT, extracted_at TEXT, note TEXT, pages_read INT)"""
READ_LEVELS = ("FULL_TEXT", "PARTIAL_TEXT", "COVER_ONLY", "INDEX_ONLY")

def save_extract(rec):
    """rec['read_level'] must be honest: FULL_TEXT only if the analysis body was read. Fields not stated in the report stay None."""
    assert rec["read_level"] in READ_LEVELS
    c = store.conn(); c.execute(EXT_SCHEMA)
    cols = ["report_id","read_level","pages","chars","rating","target","pub_date","price_ref","horizon","thesis","valuation","estimates","eps","drivers","catalysts","risks","note","pages_read"]
    vals = [json.dumps(rec.get(k)) if isinstance(rec.get(k), (list, dict)) else rec.get(k) for k in cols]
    c.execute("INSERT OR REPLACE INTO tl_extract(%s,extracted_at) VALUES(%s,?)" % (",".join(cols), ",".join("?"*len(cols))), vals + [store.now_ts()])
    c.commit()

def get_extract(report_id):
    c = store.conn(); c.execute(EXT_SCHEMA)
    r = c.execute("SELECT * FROM tl_extract WHERE report_id=?", (report_id,)).fetchone(); return dict(r) if r else None


# ---- broker independence, recency weighting, disagreements (used by the scorecard and the Top-3 layer) ----
_GROUP = {"icici direct": "ICICI Securities group", "icici securities limited": "ICICI Securities group", "icici securities": "ICICI Securities group",
          "axis direct": "Axis group", "axis capital": "Axis group", "iifl holdings": "IIFL group", "iifl securities": "IIFL group",
          "bp wealth": "BP Wealth group", "stoxbox - bp wealth": "BP Wealth group", "hdfc securities": "HDFC Securities", "kotak securities": "Kotak Securities",
          "asit c mehta investment intermediates": "Asit C Mehta group", "asit c mehta investment interrmediates": "Asit C Mehta group",
          "bob capital markets ltd.": "BOB Capital", "motilal oswal": "Motilal Oswal", "geojit bnp paribas": "Geojit"}
VALID = ("BUY", "HOLD", "SELL")

def broker_group(name):
    """Brokerages under one parent are ONE view, never counted as independent."""
    k = re.sub(r"\s+", " ", (name or "").strip().lower()); return _GROUP.get(k, (name or "").strip())

def latest_per_group(rows):
    """rows newest first -> one latest RATED report per broker group; unrated notes and no-rating rows never vote."""
    seen, out = set(), []
    for r in rows:
        if r.get("rating") not in VALID: continue
        g = broker_group(r["broker"])
        if g in seen: continue
        seen.add(g); out.append(dict(r, group=g))
    return out

def weight(age_days, aging=90):
    """Same documented rule as the scorecard: weight = 1 - age/91 for reports up to 90 days old; older reports get 0 (history only)."""
    return 0.0 if age_days is None or age_days > aging else round(1 - age_days / (aging + 1), 3)

def changes_by_group(rows_all, today=None, window=90):
    """Rating/target moves between consecutive RATED reports from the SAME research desk (exact broker name) within the window. Votes are counted per broker
    GROUP, but a revision is only a revision when one desk changes its own call: ICICI Direct (retail) and ICICI Securities (institutional) publish different
    targets at the same time, and comparing them would invent a 'target cut'."""
    import datetime as _d
    today = today or _d.date.today(); by = {}
    for r in sorted((x for x in rows_all if x.get("rating") in VALID), key=lambda x: x["report_date"] or ""):
        by.setdefault(re.sub(r"\s+", " ", (r["broker"] or "").strip().lower()), []).append(r)
    order = {"SELL": 0, "HOLD": 1, "BUY": 2}; out = []
    for g, lst in by.items():
        for p, r in zip(lst, lst[1:]):
            age = (today - _d.date.fromisoformat(r["report_date"])).days
            if age > window: continue
            if r["rating"] != p["rating"]: kind = "UPGRADE" if order[r["rating"]] > order[p["rating"]] else "DOWNGRADE"
            elif r["target"] and p["target"] and r["target"] != p["target"]: kind = "TARGET_UP" if r["target"] > p["target"] else "TARGET_DOWN"
            else: continue
            out.append(dict(group=broker_group(r["broker"]), broker=r["broker"], date=r["report_date"], age_days=age, change=kind, from_rating=p["rating"], from_target=p["target"], to_rating=r["rating"], to_target=r["target"]))
    return sorted(out, key=lambda x: x["date"], reverse=True)
