"""Maps imported rows to the Nifty 500 universe by ISIN first, then NSE symbol, then exact normalised company name. Never fuzzy-guesses."""
import re
from .. import universe

_DROP = re.compile(r"\b(limited|ltd|co|company|corporation|corp|inc|india|the|pvt|private)\b")
def norm_name(s) -> str:
    s = re.sub(r"[^a-z0-9& ]", " ", str(s).lower().replace("&", " and ")); s = _DROP.sub(" ", s); return re.sub(r"\s+", " ", s).strip()

COMMON = {"RBI", "SEBI", "NSE", "BSE", "GDP", "FII", "DII", "IPO", "QIP", "CEO", "CFO", "GST", "USD", "EPS", "ETF", "NAV", "FPI", "MPC", "PLI", "NCD", "AGM", "EGM", "FY", "PAT", "ESG", "AI", "US", "UK", "EV", "MD"}

class Mapper:
    def __init__(self, uni=None):
        u = uni if uni is not None else universe.load_universe()
        self.isin = {str(i).upper(): s for s, i in zip(u["symbol"], u["isin"])}
        self.sym = {s.upper(): s for s in u["symbol"]}
        self.name = {}
        for s, n in zip(u["symbol"], u["name"]): self.name.setdefault(norm_name(n), s)
        self.sector = dict(zip(u["symbol"], u["sector"])); self.names = dict(zip(u["symbol"], u["name"]))

    def map(self, isin=None, nse=None, name=None):
        if isin and str(isin).strip().upper() in self.isin: return self.isin[str(isin).strip().upper()], "ISIN"
        if nse:
            k = re.sub(r"^NSE[:\s]+", "", str(nse).strip().upper())
            if k in self.sym: return self.sym[k], "NSE_SYMBOL"
        if name and norm_name(name) in self.name: return self.name[norm_name(name)], "EXACT_NAME"
        return None, "UNMAPPED (no ISIN / NSE symbol / exact name match in the Nifty 500 list)"

    def find_in_text(self, text):
        m = re.search(r"\bINE[0-9A-Z]{9}\d\b", text)
        if m and m.group(0) in self.isin: return self.isin[m.group(0)], "ISIN_IN_TEXT"
        for m in re.finditer(r"\(?\b([A-Z0-9&\-]{2,15})\s+(?:IN|IS)\b\)?|NSE\s*[:\-]\s*([A-Z0-9&\-]{2,15})", text):
            k = (m.group(1) or m.group(2) or "").upper()
            if k in self.sym: return self.sym[k], "TICKER_IN_TEXT"
        toks = {t for t in re.findall(r"(?<![A-Za-z0-9&])([A-Z][A-Z0-9&]{2,14})(?![A-Za-z0-9&])", text) if t in self.sym and t not in COMMON}
        if len(toks) == 1: return self.sym[next(iter(toks))], "SYMBOL_TOKEN"
        low = norm_name(text)
        hits = [s for n, s in self.name.items() if len(n) > 5 and re.search(r"\b" + re.escape(n) + r"\b", low)]
        if len(set(hits)) == 1: return hits[0], "NAME_IN_TEXT"
        return None, "UNMAPPED" if not hits else "AMBIGUOUS: " + ", ".join(sorted(set(hits))[:5])
