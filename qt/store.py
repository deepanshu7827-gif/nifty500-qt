import sqlite3, time
import pandas as pd
from . import config as C

SCHEMA = """
CREATE TABLE IF NOT EXISTS bars(
  symbol TEXT, tf TEXT, ts INTEGER, open REAL, high REAL, low REAL, close REAL, adj_close REAL, volume REAL,
  provider TEXT, fetched_at INTEGER, PRIMARY KEY(symbol, tf, ts));
CREATE TABLE IF NOT EXISTS ingest_log(symbol TEXT, tf TEXT, fetched_at INTEGER, n_bars INTEGER, status TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS recs(
  id INTEGER PRIMARY KEY AUTOINCREMENT, created_at INTEGER, asof_date TEXT, symbol TEXT, setup TEXT, side TEXT,
  entry REAL, entry_lo REAL, entry_hi REAL, stop REAL, t1 REAL, t2 REAL, t3 REAL, rr REAL, hold_days TEXT,
  pos_pct REAL, tier TEXT, actionable INTEGER, prob REAL, prob_kind TEXT, prob_lb REAL, prob_n INTEGER, method TEXT, score REAL, reasons TEXT, data_quality TEXT,
  status TEXT DEFAULT 'PENDING', outcome TEXT, exit_price REAL, exit_date TEXT, r_multiple REAL, bars_held INTEGER,
  max_t_hit INTEGER DEFAULT 0, row_hash TEXT);
CREATE TABLE IF NOT EXISTS setup_stats(setup TEXT PRIMARY KEY, computed_at INTEGER, json TEXT);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
"""

def conn():
    c = sqlite3.connect(C.DB_PATH, timeout=60)
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript(SCHEMA)
    return c

def save_bars(c, symbol, tf, df, provider):
    now = int(time.time())
    rows = [(symbol, tf, int(r.ts), r.open, r.high, r.low, r.close, r.adj_close, r.volume, provider, now) for r in df.itertuples()]
    c.executemany("INSERT OR REPLACE INTO bars VALUES (?,?,?,?,?,?,?,?,?,?,?)", rows)

def load_bars(c, symbol, tf="1d") -> pd.DataFrame:
    df = pd.read_sql_query("SELECT ts,open,high,low,close,adj_close,volume FROM bars WHERE symbol=? AND tf=? ORDER BY ts", c, params=(symbol, tf))
    if df.empty: return df
    df["date"] = pd.to_datetime(df["ts"], unit="s", utc=True).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    if tf == "1d": df["date"] = df["date"].dt.normalize()
    return df.set_index("date")
