"""Broker research report importer (PDF / HTML the user legitimately downloaded). Extracts structured fields and page-referenced pointers.
Excerpts kept are SHORT (<=35 words) and private; the full report is never copied into any public file. A narrative summary is not auto-generated
here: the structured fields below are, and a written summary can be produced on request from the original document."""
import re, json, hashlib, pathlib, datetime as dt
from . import store, staleness as S
from .mapping import Mapper
from .paths import PERMITTED_PRIVATE

BROKERS = ["ICICI Securities", "Motilal Oswal", "Kotak Institutional Equities", "Kotak", "Axis Securities", "Axis Capital", "HDFC Securities", "Nuvama", "Jefferies", "Nomura", "CLSA", "Goldman Sachs", "Morgan Stanley", "JM Financial", "Emkay", "Prabhudas Lilladher", "PL Capital", "Antique", "Sharekhan", "Anand Rathi", "Systematix", "Elara", "Choice", "Geojit", "Ambit", "IIFL", "Investec", "Macquarie", "Bernstein", "UBS", "Citi", "J.P. Morgan", "JP Morgan", "BNP Paribas", "SBI Securities", "Centrum", "Dolat", "Equirus", "Religare", "Edelweiss", "Yes Securities", "Arihant", "Sunidhi", "SampleBroker Securities"]
RATING_MAP = {"BUY": "BUY", "ADD": "BUY", "ACCUMULATE": "BUY", "OUTPERFORM": "BUY", "OVERWEIGHT": "BUY", "HOLD": "HOLD", "NEUTRAL": "HOLD", "MARKET PERFORM": "HOLD", "REDUCE": "SELL", "SELL": "SELL", "UNDERPERFORM": "SELL", "UNDERWEIGHT": "SELL"}
SECTIONS = {"executive_summary": r"executive summary|summary|key takeaways|result review|our view|highlights", "investment_thesis": r"investment thesis|investment view|our thesis|thesis|investment rationale|why we like",
            "valuation": r"valuation|we value|sum.of.the.parts|sotp|dcf|target price (derivation|basis)", "growth_drivers": r"growth drivers|key drivers|catalysts?|triggers|growth outlook", "risks": r"key risks|downside risks|risks?\b|risk to"}
MON = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

def _date(s):
    s = s.strip().replace(",", " ")
    for pat, f in ((r"(\d{4})-(\d{2})-(\d{2})", lambda m: (m[1], m[2], m[3])), (r"(\d{1,2})[/.](\d{1,2})[/.](\d{4})", lambda m: (m[3], m[2], m[1])),
                   (r"(\d{1,2})[ -]([A-Za-z]{3})[a-z]*[ -](\d{2,4})", lambda m: (m[3], MON.get(m[2].lower()), m[1])), (r"([A-Za-z]{3})[a-z]*\.? (\d{1,2}) (\d{4})", lambda m: (m[3], MON.get(m[1].lower()), m[2]))):
        m = re.search(pat, s)
        if m:
            y, mo, d = f(m)
            try:
                y = int(y); y = y + 2000 if y < 100 else y
                return dt.date(y, int(mo), int(d)).isoformat()
            except (TypeError, ValueError): continue
    return None

def _num(s): return float(s.replace(",", ""))

def read_pages(path):
    p = pathlib.Path(path); ext = p.suffix.lower()
    if ext == ".pdf":
        from pypdf import PdfReader
        r = PdfReader(str(p)); return [(i + 1, (pg.extract_text() or "")) for i, pg in enumerate(r.pages)], "page"
    if ext in (".html", ".htm"):
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(p.read_text(errors="replace"), "html.parser")
        for t in soup(["script", "style", "noscript"]): t.decompose()
        parts, cur = [], []
        for el in soup.find_all(["h1", "h2", "h3", "p", "li", "td", "div"]):
            if el.name in ("h1", "h2") and cur: parts.append("\n".join(cur)); cur = []
            if el.name != "div" or not el.find(["p", "h1", "h2", "li", "td"]): cur.append(el.get_text(" ", strip=True))
        if cur: parts.append("\n".join(cur))
        return [(i + 1, t) for i, t in enumerate(parts or [soup.get_text("\n")])], "section"
    raise ValueError(f"unsupported file type {ext}")

def _excerpt(text, n=35): w = text.split(); return " ".join(w[:n]) + (" ..." if len(w) > n else "")

def parse(path, mapper=None, symbol=None):
    pages, unit = read_pages(path); first = "\n".join(t for _, t in pages[:2]); full = "\n".join(t for _, t in pages)
    out = dict(pages=len(pages), page_unit=unit, flags=[])
    mp = mapper or Mapper()
    if symbol: out["symbol"], out["mapped_by"] = (mp.sym.get(symbol.upper()), "USER_SUPPLIED") if mp.sym.get(symbol.upper()) else (None, "USER_SYMBOL_NOT_IN_UNIVERSE")
    else: out["symbol"], out["mapped_by"] = mp.find_in_text(full[:6000])
    out["broker"] = next((b for b in BROKERS if re.search(re.escape(b), first, re.I)), None) or next((b for b in BROKERS if re.search(re.escape(b), pathlib.Path(path).name, re.I)), None)
    if not out["broker"]: out["broker"] = "UNKNOWN"; out["flags"].append("broker not identified")
    m = re.search(r"\b(BUY|ADD|ACCUMULATE|OUTPERFORM|OVERWEIGHT|HOLD|NEUTRAL|MARKET PERFORM|REDUCE|SELL|UNDERPERFORM|UNDERWEIGHT)\b", first)
    out["rating_raw"] = m.group(1) if m else None; out["rating"] = RATING_MAP.get(m.group(1)) if m else None
    if not m: out["flags"].append("recommendation not found")
    m = re.search(r"(?:target price|price target|\bTP\b|target)\s*(?:\([^)]*\))?\s*(?:of|:|at|-)?\s*(?:Rs\.?|INR|₹)?\s*([\d,]+(?:\.\d+)?)", first, re.I) or re.search(r"(?:target price|price target|\bTP\b|target)\s*(?:of|:|at|-)?\s*(?:Rs\.?|INR|₹)?\s*([\d,]+(?:\.\d+)?)", full, re.I)
    out["target"] = _num(m.group(1)) if m else None
    m = re.search(r"(?:\bCMP\b|current market price|market price|last close|closing price)\s*(?:\([^)]*\))?\s*(?:of|:|at|-)?\s*(?:Rs\.?|INR|₹)?\s*([\d,]+(?:\.\d+)?)", full, re.I)
    out["cmp"] = _num(m.group(1)) if m else None
    out["upside_pct"] = round((out["target"] / out["cmp"] - 1) * 100, 1) if out["target"] and out["cmp"] else None
    if out["target"] is None: out["flags"].append("target price not found")
    m = re.search(r"(?:report date|date of report|published|date)\s*[:\-]?\s*([0-9A-Za-z ,./-]{6,20})", first, re.I)
    out["report_date"] = (_date(m.group(1)) if m else None) or _date(first[:600])
    if not out["report_date"]: out["flags"].append("report date not found: age cannot be computed and the call is NOT treated as current")
    m = re.search(r"original (?:report )?(?:date|published)[^0-9A-Za-z]{0,5}([0-9A-Za-z ,./-]{6,20})", full, re.I); out["original_date"] = _date(m.group(1)) if m else None
    m = re.search(r"(\d{1,2})\s*[- ]?\s*(?:months?|mths?)\b(?=[^.\n]{0,40}(?:target|horizon|view))|(?:target|horizon)[^.\n]{0,40}?(\d{1,2})\s*[- ]?\s*(?:months?|mths?)", full, re.I)
    out["horizon_months"] = float(m.group(1) or m.group(2)) if m else None
    if out["horizon_months"] is None: out["flags"].append("target-price horizon not stated in text")
    sec = {k: [] for k in SECTIONS}
    for pg, text in pages:
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        for i, l in enumerate(lines):
            if len(l) > 70: continue
            for k, pat in SECTIONS.items():
                if re.search(pat, l, re.I) and len(sec[k]) < 4:
                    body = " ".join(lines[i + 1:i + 6]); 
                    if body: sec[k].append(dict(page=pg, heading=l, excerpt=_excerpt(body)))
    out["sections"] = sec; out["missing_sections"] = [k for k, v in sec.items() if not v]
    return out

def import_report(path, symbol=None, mapper=None, today=None):
    path = pathlib.Path(path); sha = store.sha256_file(path); ts = store.now_ts(); rep = dict(file=path.name, sha256=sha[:16], errors=[], warnings=[])
    prev = store.batch_exists(sha)
    if prev: rep.update(status="DUPLICATE_FILE", message=f"identical file already imported at {prev['import_ts']}; nothing changed"); return rep
    try: p = parse(path, mapper, symbol)
    except Exception as e: rep.update(status="REJECTED", errors=[f"cannot read report: {e}"]); return rep
    if not p["symbol"]: rep.update(status="REJECTED", errors=[f"could not map the report to a Nifty 500 stock ({p['mapped_by']}). Re-upload with the NSE symbol supplied."], parsed=p); return rep
    store.keep_original(path, sha); status, age = S.broker_status(p["report_date"], today)
    summary = (f"{p['broker']}: {p['rating'] or 'rating n/a'}" + (f", target Rs {p['target']:,.0f}" if p["target"] else "") + (f" vs reference price Rs {p['cmp']:,.0f} ({p['upside_pct']:+.1f}%)" if p["upside_pct"] is not None else "")
               + (f", {p['horizon_months']:.0f}-month horizon" if p["horizon_months"] else "") + f". Report dated {p['report_date'] or 'UNKNOWN'}; call is {status}" + (f" ({age} days old)" if age is not None else "") + ".")
    rid = f"R{sha[:12]}"; db = store.conn(); batch = f"R{ts.replace('-', '').replace(':', '')}-{sha[:6]}"
    db.execute("INSERT INTO broker_reports VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (rid, batch, p["symbol"], p["broker"], p["report_date"], p["original_date"], p["rating"], p["cmp"], p["target"], p["horizon_months"], p["upside_pct"], json.dumps(p["sections"]), summary, path.name, sha, p["pages"], ts, PERMITTED_PRIVATE))
    rep.update(status="OK" if not p["flags"] else "PARTIAL", symbol=p["symbol"], mapped_by=p["mapped_by"], broker=p["broker"], rating=p["rating"], target=p["target"], report_date=p["report_date"], call_status=status, age_days=age, flags=p["flags"], missing_sections=p["missing_sections"], summary=summary, batch_id=batch, import_ts=ts, provider="Broker report")
    db.execute("INSERT INTO batches VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", (batch, "broker_report", "Broker report", path.name, sha, ts, p["pages"], 1, 1, 0, rep["status"], json.dumps(rep, default=str))); db.commit(); return rep
