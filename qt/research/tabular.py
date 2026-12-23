"""Importer for Screener (CSV/Excel screen exports) and Trendlyne (Data Downloader Excel) files. No scraping, no logins: only files the user supplies.
Column names are matched by documented patterns; every unmapped column and every missing expected column is reported, never silently dropped."""
import re, json, hashlib, pathlib, datetime as dt
import pandas as pd, numpy as np
from . import store, staleness as S
from .mapping import Mapper
from .paths import PERMITTED_PRIVATE

# ordered (regex on the normalised header = lowercase letters/digits only, canonical field, kind)
CHG = r"(chg|change|qoq|yoy|diff)"
PATTERNS = [
    (r"promoter.*pledg|pledg", "promoter_pledge", "num"),
    (rf"promoter.*{CHG}|{CHG}.*promoter", "promoter_change", "num"), (rf"(fii|fpi|foreign).*{CHG}|{CHG}.*(fii|fpi)", "fii_change", "num"), (rf"(dii|domestic).*{CHG}|{CHG}.*dii", "dii_change", "num"),
    (r"promoter(holding|hold|s)?$|promoterholding", "promoter_holding", "num"), (r"^(fii|fpi)(holding|hold)?$|fiiholding|foreigninst", "fii_holding", "num"), (r"^dii(holding|hold)?$|diiholding|domesticinst", "dii_holding", "num"),
    (r"(sales|revenue).*(growth|var).*5", "sales_growth_5y", "num"), (r"(sales|revenue).*(growth|var).*3", "sales_growth_3y", "num"),
    (r"(qtr|quarter|qoq).*(sales|revenue).*(growth|var|yoy)|(sales|revenue).*(qtr|quarter|qoq|yoy)", "sales_growth_qtr_yoy", "num"), (r"(sales|revenue)(growth|var)", "sales_growth_3y", "num"),
    (r"(qtr|quarter|qoq).*(profit|pat).*(growth|var|yoy)|(profit|pat).*(qtr|quarter|qoq|yoy)", "profit_growth_qtr_yoy", "num"),
    (r"(profit|pat).*(growth|var).*5", "profit_growth_5y", "num"), (r"(profit|pat).*(growth|var).*3", "profit_growth_3y", "num"), (r"(profit|pat).*(growth|var)", "profit_growth_3y", "num"),
    (r"eps.*(growth|var)", "eps_growth", "num"),
    (r"^(roe|returnonequity)", "roe", "num"), (r"^(roce|returnoncapital)", "roce", "num"), (r"debt.*equity|^de$", "debt_to_equity", "num"), (r"interestcoverage|icr$", "interest_coverage", "num"),
    (r"^(opm|operatingprofitmargin|operatingmargin)", "opm", "num"), (r"netprofitmargin|^npm|netmargin|^pat.?margin", "npm", "num"),
    (r"cash.*operat|^cfo|operatingcashflow", "cfo", "num"), (r"freecashflow|^fcf", "fcf", "num"),
    (r"evebitda|evtoebitda", "ev_ebitda", "num"), (r"industry.*(pe|priceto)", "industry_pe", "num"), (r"^(pe|priceearning|pricetoearning|stockpe|peratio)", "pe", "num"), (r"pricetobook|^pb$|pbratio", "pb", "num"),
    (r"^(currentprice|cmp|ltp|price)$", "cmp", "num"), (r"marketcap", "mcap", "num"),
    (r"durability", "durability_score", "num"), (r"valuationscore|trendlynevaluation", "valuation_score", "num"), (r"momentumscore|trendlynemomentum", "momentum_score", "num"), (r"dvm", "dvm_class", "text"),
    (r"^rsi", "rsi", "num"), (r"^macd", "macd", "num"), (r"^mfi", "mfi", "num"), (r"sma.?50|50.?dma", "sma50", "num"), (r"sma.?200|200.?dma", "sma200", "num"),
    (r"(consensus|average|avg|mean).*target|targetprice.*consensus", "consensus_target", "num"), (r"(numberof|no.?of|total)?analyst", "n_analysts", "num"), (r"consensus.*(rating|recommend)|recommendation", "consensus_rating", "text"),
    (r"(revenue|sales).*(est|forecast)", "revenue_estimate", "num"), (r"eps.*(est|forecast)", "eps_estimate", "num"), (r"(est|forecast).*(profit|pat|earning)|(profit|pat|earning).*(est|forecast)", "earnings_estimate", "num"),
    (r"(revision|upgrade|downgrade)", "estimate_revision", "text"),
]
ID_COLS = {"isin": r"^isin", "nse": r"nse(code|symbol|ticker)?$|^symbol$|^ticker$", "bse": r"bse(code)?$", "name": r"^(name|company|companyname|stockname|stock)$"}
DATE_COLS = r"(latest|last|recent).*(result|quarter|period).*(date)?|resultdate|periodend|asondate|^date$"
EXPECTED = {"screener": ["sales_growth_3y", "profit_growth_3y", "eps_growth", "roe", "roce", "debt_to_equity", "interest_coverage", "opm", "npm", "cfo", "fcf", "promoter_holding", "promoter_pledge", "fii_holding", "dii_holding", "pe", "pb", "ev_ebitda", "industry_pe"],
            "trendlyne": ["durability_score", "valuation_score", "momentum_score", "consensus_target", "n_analysts", "consensus_rating", "promoter_change", "fii_change", "dii_change"]}
EVENT_KINDS = [("bulk", "BULK_DEAL"), ("block", "BLOCK_DEAL"), ("insider", "INSIDER_TRADE"), ("sast", "INSIDER_TRADE"), ("dividend", "CORPORATE_ACTION"), ("split", "CORPORATE_ACTION"), ("bonus", "CORPORATE_ACTION"), ("corporate", "CORPORATE_ACTION"), ("announce", "ANNOUNCEMENT")]

def nh(s): return re.sub(r"[^a-z0-9]", "", str(s).lower().replace("%", "pct").replace("&", "and"))

def to_num(v):
    if v is None or (isinstance(v, float) and np.isnan(v)): return None
    if isinstance(v, (int, float, np.integer, np.floating)): return float(v)
    s = re.sub(r"[,%₹\s]|Rs\.?|Cr\.?", "", str(v))
    if s in ("", "-", "NA", "N/A", "nan", "None"): return None
    m = re.fullmatch(r"\(([\d.]+)\)", s)
    if m: return -float(m.group(1))
    try: return float(s)
    except ValueError: return None

def read_table(path):
    p = pathlib.Path(path); ext = p.suffix.lower()
    if ext == ".csv": raw = pd.read_csv(p, header=None, dtype=object, encoding_errors="replace")
    elif ext in (".xlsx", ".xlsm", ".xls"): raw = pd.read_excel(p, header=None, dtype=object)
    else: raise ValueError(f"unsupported file type {ext}")
    for i in range(min(10, len(raw))):                    # header = first row with >=3 text cells (exports often have title rows)
        if sum(isinstance(x, str) and x.strip() != "" for x in raw.iloc[i]) >= 3: break
    else: raise ValueError("could not find a header row (need at least 3 text column names)")
    df = raw.iloc[i + 1:].copy(); df.columns = [str(c).strip() for c in raw.iloc[i]]; df = df.dropna(how="all").reset_index(drop=True)
    return df, i + 1

def detect(df, path):
    cols = " ".join(nh(c) for c in df.columns); fn = nh(pathlib.Path(path).name)
    if re.search(r"client|buysell|acquirer|insider|transactiontype|exdate|purpose|subject", cols) and re.search(r"date", cols): return "events"
    if re.search(r"dvm|durability|trendlyne", cols + fn): return "trendlyne"
    return "screener"

def classify_cols(df):
    ids, fields, date_col, unmapped = {}, {}, None, []
    for c in df.columns:
        h = nh(c)
        hit = next((k for k, pat in ID_COLS.items() if k not in ids and re.search(pat, h)), None)
        if hit: ids[hit] = c; continue
        if date_col is None and re.search(DATE_COLS, h): date_col = c; continue
        m = next(((f, t) for pat, f, t in PATTERNS if re.search(pat, h)), None)
        if m and m[0] not in fields: fields[m[0]] = (c, m[1])
        else: unmapped.append(str(c))
    return ids, fields, date_col, unmapped

def _iso(v):
    if v is None or (isinstance(v, float) and np.isnan(v)): return None
    try: return pd.to_datetime(v, dayfirst=not re.match(r"\s*\d{4}-", str(v)), errors="raise").date().isoformat()
    except Exception: return None

def import_table(path, provider=None, as_of=None, kind_hint=None, mapper=None, today=None):
    """as_of = date the DATA describes (ISO). Screener screen exports carry no period; if neither as_of nor a result-date column exists the
    ratios are stored with period 'UNSPECIFIED' and shown as PERIOD_UNKNOWN (never as current)."""
    path = pathlib.Path(path); mp = mapper or Mapper(); sha = store.sha256_file(path); ts = store.now_ts(); today = today or dt.date.today()
    rep = dict(file=path.name, sha256=sha[:16], errors=[], warnings=[])
    prev = store.batch_exists(sha)
    if prev: rep.update(status="DUPLICATE_FILE", message=f"identical file already imported at {prev['import_ts']} (batch {prev['batch_id']}); nothing changed"); return rep
    try: df, hdr = read_table(path)
    except Exception as e: rep.update(status="REJECTED", errors=[f"cannot read file: {e}"]); return rep
    kind = detect(df, path.name); provider = provider or ("Trendlyne" if kind in ("trendlyne", "events") else "Screener")
    if kind == "events" or kind_hint == "events": return _import_events(path, df, provider, mp, sha, ts, rep, kind_hint)
    ids, fields, date_col, unmapped = classify_cols(df)
    if not ids: rep.update(status="REJECTED", errors=["no identifier column (need ISIN, NSE code/symbol, or company name)"]); return rep
    if not fields: rep.update(status="REJECTED", errors=["no recognised metric columns"], unmapped_columns=unmapped); return rep
    expected = EXPECTED["trendlyne" if provider == "Trendlyne" else "screener"]; missing = [f for f in expected if f not in fields]
    rep.update(provider=provider, header_row=hdr, rows=len(df), unmapped_columns=unmapped, missing_columns=missing, columns_mapped={f: str(c) for f, (c, _) in fields.items()})
    base_date = as_of or None; fallback_note = None
    if not base_date and not date_col:
        base_date = _iso(dt.datetime.fromtimestamp(path.stat().st_mtime)); fallback_note = f"no as-of date given and no date column: file modified date {base_date} used as the data date; financial period stored as UNSPECIFIED"
        rep["warnings"].append(fallback_note)
    store.keep_original(path, sha); db = store.conn(); bid = f"B{ts.replace('-', '').replace(':', '')}-{sha[:6]}"; ins = dup = mapped = 0; seen = set(); how = {}
    for i, row in df.iterrows():
        sym, why = mp.map(*(row.get(ids.get(k)) if ids.get(k) is not None else None for k in ("isin", "nse", "name")))
        if sym is None and ids.get("bse") is not None and False: pass
        if sym is None: rep["errors"].append(f"row {i + hdr + 2}: {why} [{row.get(ids.get('name'), row.get(ids.get('nse'), ''))}]"); continue
        if sym in seen: rep["errors"].append(f"row {i + hdr + 2}: duplicate row for {sym} in this file (first kept)"); continue
        seen.add(sym); mapped += 1; how[why] = how.get(why, 0) + 1
        rd = _iso(row.get(date_col)) if date_col else None; data_date = rd or base_date; period = rd or ("UNSPECIFIED" if not as_of else as_of)
        isin = str(row.get(ids["isin"])).strip().upper() if "isin" in ids else None
        snap = base_date or _iso(dt.datetime.fromtimestamp(path.stat().st_mtime))      # market-type fields describe the export day, never the result period
        for f, (c, typ) in fields.items():
            v = row.get(c); fdate, fper = (snap, "SNAPSHOT") if f in S.PRICE_TYPE else (data_date, period)
            num = to_num(v) if typ == "num" else None; txt = None if typ == "num" else (None if v is None or (isinstance(v, float) and np.isnan(v)) else str(v).strip())
            if num is None and txt is None: continue
            try:
                cur = db.execute("INSERT INTO metrics VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", (bid, sym, isin, f, num, txt, fper, provider, path.name, sha, fdate, ts, PERMITTED_PRIVATE)); ins += 1
            except Exception as e:
                if "UNIQUE" in str(e): dup += 1
                else: raise
    status = "OK" if not rep["errors"] and ins else "PARTIAL" if ins else "REJECTED"
    rep.update(status=status, mapped=mapped, mapped_by=how, inserted=ins, duplicates=dup, batch_id=bid, import_ts=ts)
    db.execute("INSERT INTO batches VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (bid, kind, provider, path.name, sha, ts, len(df), mapped, ins, dup, status, json.dumps(rep, default=str))); db.commit()
    return rep

def _import_events(path, df, provider, mp, sha, ts, rep, kind_hint):
    fn = nh(path.name); kind = kind_hint if kind_hint and kind_hint.isupper() else next((k for w, k in EVENT_KINDS if w in fn or any(w in nh(c) for c in df.columns)), "EVENT")
    ids, _, _, _ = classify_cols(df); dcol = next((c for c in df.columns if re.search(r"date", nh(c))), None)
    if not ids or dcol is None: rep.update(status="REJECTED", errors=["event file needs an identifier column and a date column"]); return rep
    store.keep_original(path, sha); db = store.conn(); bid = f"E{ts.replace('-', '').replace(':', '')}-{sha[:6]}"; ins = dup = mapped = 0
    for i, row in df.iterrows():
        sym, why = mp.map(*(row.get(ids.get(k)) if ids.get(k) is not None else None for k in ("isin", "nse", "name")))
        if sym is None: rep["errors"].append(f"row {i + 2}: {why}"); continue
        mapped += 1; detail = {str(c): (None if pd.isna(v) else str(v)) for c, v in row.items()}; dh = hashlib.sha1(json.dumps(detail, sort_keys=True).encode()).hexdigest()[:16]
        try: db.execute("INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?)", (bid, sym, kind, _iso(row.get(dcol)), json.dumps(detail), provider, path.name, sha, ts, PERMITTED_PRIVATE, dh)); ins += 1
        except Exception as e:
            if "UNIQUE" in str(e): dup += 1
            else: raise
    status = "OK" if not rep["errors"] and ins else "PARTIAL" if ins else "REJECTED"
    rep.update(status=status, kind=kind, rows=len(df), mapped=mapped, inserted=ins, duplicates=dup, batch_id=bid, import_ts=ts, provider=provider)
    db.execute("INSERT INTO batches VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (bid, "events:" + kind, provider, path.name, sha, ts, len(df), mapped, ins, dup, status, json.dumps(rep, default=str))); db.commit(); return rep
