"""Append-only private store (SQLite). Rows are never updated or deleted by the importers: a new import adds new rows, the reader picks the latest
period/date. Every metric carries provenance."""
import sqlite3, json, hashlib, datetime as dt
from .paths import private_dir

SCHEMA = """
CREATE TABLE IF NOT EXISTS batches(batch_id TEXT PRIMARY KEY, kind TEXT, provider TEXT, source_file TEXT, sha256 TEXT, import_ts TEXT, rows INT, mapped INT, inserted INT, duplicates INT, status TEXT, report TEXT);
CREATE TABLE IF NOT EXISTS metrics(batch_id TEXT, symbol TEXT, isin TEXT, field TEXT, value_num REAL, value_text TEXT, period TEXT, provider TEXT, source_file TEXT, source_sha TEXT, data_date TEXT, import_ts TEXT, permitted_use TEXT, UNIQUE(symbol, field, period, provider, source_sha));
CREATE TABLE IF NOT EXISTS events(batch_id TEXT, symbol TEXT, kind TEXT, event_date TEXT, detail TEXT, provider TEXT, source_file TEXT, source_sha TEXT, import_ts TEXT, permitted_use TEXT, dh TEXT, UNIQUE(symbol, kind, event_date, dh));
CREATE TABLE IF NOT EXISTS broker_reports(report_id TEXT PRIMARY KEY, batch_id TEXT, symbol TEXT, broker TEXT, report_date TEXT, original_date TEXT, rating TEXT, cmp REAL, target REAL, horizon_months REAL, upside_pct REAL, sections TEXT, summary TEXT, source_file TEXT, source_sha TEXT, pages INT, import_ts TEXT, permitted_use TEXT);
CREATE TABLE IF NOT EXISTS tl_meta(report_id TEXT PRIMARY KEY, tl_id TEXT, raw_rating TEXT, pdf_url TEXT, post_url TEXT, title TEXT, retrieved_at TEXT, verified_doc TEXT);
CREATE TABLE IF NOT EXISTS tl_extract(report_id TEXT PRIMARY KEY, read_level TEXT, pages INT, chars INT, rating TEXT, target REAL, pub_date TEXT, price_ref REAL, horizon TEXT, thesis TEXT, valuation TEXT, estimates TEXT, eps TEXT, drivers TEXT, catalysts TEXT, risks TEXT, extracted_at TEXT, note TEXT, pages_read INT);
CREATE TABLE IF NOT EXISTS tl_quota(report_id TEXT PRIMARY KEY, opened_on TEXT, how TEXT);
CREATE TABLE IF NOT EXISTS news(url_hash TEXT PRIMARY KEY, publisher TEXT, published TEXT, fetched TEXT, headline TEXT, excerpt TEXT, url TEXT, symbol TEXT, sector TEXT, category TEXT, sentiment TEXT, impact TEXT, public_ok INT, basis TEXT);
"""

def conn():
    c = sqlite3.connect(str(private_dir() / "research.sqlite")); c.row_factory = sqlite3.Row; c.executescript(SCHEMA)
    if "pages_read" not in [r[1] for r in c.execute("PRAGMA table_info(tl_extract)")]: c.execute("ALTER TABLE tl_extract ADD COLUMN pages_read INT"); c.commit()   # older private databases
    return c

def now_ts() -> str: return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def sha256_file(p) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()

def keep_original(path, sha) -> str:
    """Copy the uploaded original into private/raw under its hash. Never overwritten."""
    import shutil, pathlib
    dst = private_dir() / "raw" / f"{sha[:12]}_{pathlib.Path(path).name}"
    if not dst.exists(): shutil.copy2(path, dst)
    return str(dst.name)

def batch_exists(sha):
    r = conn().execute("SELECT batch_id, import_ts, status FROM batches WHERE sha256=? AND status IN ('OK','PARTIAL')", (sha,)).fetchone(); return dict(r) if r else None

def latest_metrics(symbol=None):
    """Latest value per (symbol, field): newest data_date, then newest import."""
    q = "SELECT * FROM metrics" + (" WHERE symbol=?" if symbol else "") + " ORDER BY symbol, field, COALESCE(data_date,'') DESC, import_ts DESC"
    out = {}
    for r in conn().execute(q, (symbol,) if symbol else ()):
        out.setdefault(r["symbol"], {}).setdefault(r["field"], dict(r))
    return out

def history(symbol, field):
    return [dict(r) for r in conn().execute("SELECT * FROM metrics WHERE symbol=? AND field=? ORDER BY COALESCE(data_date,'') DESC, import_ts DESC", (symbol, field))]
