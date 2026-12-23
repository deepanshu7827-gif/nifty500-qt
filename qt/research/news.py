"""Market-news intelligence. Only public RSS / announcement feeds that the publishers expose. No scraping of article pages, no logins.
LICENCE RULE: a feed's headline/excerpt may appear in a PUBLIC file only if FEEDS[...]['public_text'] is True. None is, because no redistribution
licence has been verified (each publisher's terms reserve their content). Public output therefore carries publisher, time, symbol, category,
our own automated label and the link to the original. The private page shows headline and excerpt for the user's own reading.
CLASSIFICATION is keyword-based on the headline/summary text. It is an automated label, NOT a verified fact."""
import re, json, hashlib, datetime as dt, email.utils
import xml.etree.ElementTree as ET
import requests, pandas as pd
from . import store, staleness as S
from .mapping import Mapper, norm_name
from .paths import public_data_dir

FEEDS = [
    dict(id="ET_MARKETS", publisher="Economic Times", url="https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms", public_text=False, licence="Bennett Coleman terms (feed notice: all rights reserved); redistribution licence NOT verified -> link only"),
    dict(id="MC_LATEST", publisher="Moneycontrol", url="https://www.moneycontrol.com/rss/latestnews.xml", public_text=False, licence="no redistribution licence verified -> link only"),
    dict(id="BS_MARKETS", publisher="Business Standard", url="https://www.business-standard.com/rss/markets-106.rss", public_text=False, licence="no redistribution licence verified -> link only"),
    dict(id="MINT_MARKETS", publisher="Mint", url="https://www.livemint.com/rss/markets", public_text=False, licence="no redistribution licence verified -> link only"),
    dict(id="NSE_ANN", publisher="NSE corporate announcements", url="https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml", public_text=False, licence="exchange data: redistribution terms not verified -> link only"),
    dict(id="SEBI", publisher="SEBI", url="https://www.sebi.gov.in/sebirss.xml", public_text=False, licence="regulator publication; reuse terms not verified -> link only"),
]
FEED_MAX_AGE_DAYS = 3        # a feed whose newest item is older than this is flagged FEED_STALE and ignored (one of the feeds above is years old)
CATEGORIES = [
    ("Earnings and financial results", r"\b(q[1-4]|quarter(ly)?|results?|net profit|net loss|earnings|revenue|ebitda|pat\b|financial results|margin)"),
    ("Large orders and contracts", r"\b(order win|bags? order|wins? (order|contract)|secures?|contract|letter of award|\bloa\b|order book|orders? worth)"),
    ("Mergers and acquisitions", r"\b(acqui(re|sition)|merger|demerger|amalgamation|takeover|buyout|stake sale|open offer|scheme of arrangement)"),
    ("Management changes", r"\b(appoints?|resign|steps down|ceo|cfo|md\b|managing director|chairman|key managerial|board change|cessation)"),
    ("Fundraising", r"\b(qip|rights issue|preferential|fund ?raise|raises? rs|ncd|bond issue|ipo|fpo|debenture|public issue)"),
    ("Regulatory actions", r"\b(sebi|rbi (penalty|fine)|show.cause|penalt(y|ies)|ban(s|ned)?|probe|investigation|licen[cs]e (cancel|suspend)|adjudication|\bed\b raid|\bcci\b)"),
    ("Litigation", r"\b(court|tribunal|nclt|nclat|litigation|lawsuit|petition|verdict|arbitration|appeal)"),
    ("Promoter transactions", r"\b(promoter|pledge|encumbrance|insider (trade|trading)|sast|stake (buy|sale)|block deal|bulk deal)"),
    ("FII/DII activity", r"\b(fii|fpi|dii|foreign (investors?|portfolio)|institutional (investors?|buying|selling)|net (sold|bought))"),
    ("RBI developments", r"\b(rbi|reserve bank|repo rate|mpc|monetary policy|crr\b|slr\b)"),
    ("Government policy", r"\b(government|union budget|gst|subsidy|tariff|duty|policy|cabinet|ministry|pli\b|finance minister|customs)"),
    ("Global macroeconomic developments", r"\b(fed\b|federal reserve|us dollar|dollar index|crude|brent|opec|inflation|gdp|treasury yield|china|ecb|tariff war|geopolit|rupee)"),
    ("Sector developments", r"\b(sector|industry|demand|prices? (rise|fall)|capacity|outlook for|monsoon)"),
]
NEG = r"\b(fall|falls|fell|drop|slump|plunge|loss|losses|decline|declines|weak|miss(es|ed)?|downgrade|cut(s)? (target|estimate)|penalt|probe|fraud|default|resign|ban|raid|fine[sd]?|tumble|concern|warning|pledge|lawsuit|sell(-| )?off|net sold)"
POS = r"\b(rise|rises|rose|surge|jump|gain|gains|record|beat(s)?|strong|upgrade|raises? target|order win|wins?|bags?|secures?|approval|profit (jumps|rises|up)|buy rating|net bought|dividend|bonus|launch)"

def classify(text):
    t = text.lower(); cat = next((c for c, pat in CATEGORIES if re.search(pat, t)), "Uncategorised")
    n, p = len(re.findall(NEG, t)), len(re.findall(POS, t)); sent = "Negative" if n > p else "Positive" if p > n else "Neutral"
    major = cat in ("Regulatory actions", "Litigation") or (cat == "Earnings and financial results" and sent == "Negative") or (cat == "Management changes" and sent == "Negative")
    impact = "HIGH (indicative)" if major and sent == "Negative" else "MEDIUM (indicative)" if cat in ("Earnings and financial results", "Large orders and contracts", "Mergers and acquisitions", "Fundraising", "Regulatory actions", "Litigation") else "LOW (indicative)"
    return cat, sent, impact

NSE_SUBJECTS = [(r"bagging|receiving of orders|order", "Large orders and contracts", "Positive"), (r"financial results|board meeting|results", "Earnings and financial results", "Neutral"), (r"fund raising|alteration of capital|allotment|preferential|qip|rights", "Fundraising", "Neutral"),
                (r"appointment|cessation|change in director|key managerial|resign", "Management changes", "Neutral"), (r"takeover|acquisition|amalgamation|scheme|merger|demerger", "Mergers and acquisitions", "Neutral"), (r"litigation|dispute|court|tribunal|arbitration", "Litigation", "Negative"),
                (r"insider|sast|pledge|encumbrance|promoter", "Promoter transactions", "Neutral"), (r"sebi|regulat|penalt|action", "Regulatory actions", "Neutral"),
                (r"trading window|newspaper|record date|esop|analyst|investor meet|clarification|spurt|price movement|general updates|press release|credit rating|updates|confirmation", "Routine filing", "Neutral")]

def classify_nse(item_text):
    m = re.search(r"SUBJECT:\s*(.*)$", item_text); subj = (m.group(1) if m else item_text).lower()
    for pat, cat, sent in NSE_SUBJECTS:
        if re.search(pat, subj): return cat, sent, ("MEDIUM (indicative)" if cat in ("Large orders and contracts", "Litigation", "Fundraising", "Mergers and acquisitions") else "LOW (indicative)")
    return "Uncategorised", "Neutral", "LOW (indicative)"

def _parse_date(s):
    if not s: return None
    try:
        d = email.utils.parsedate_to_datetime(s)
        return d if d.tzinfo else d.replace(tzinfo=dt.timezone(dt.timedelta(hours=5, minutes=30)))
    except Exception: pass
    for fmt in ("%d-%b-%Y %H:%M:%S", "%d %b, %Y %z", "%d %b %Y %H:%M:%S"):
        try: d = dt.datetime.strptime(s.strip(), fmt); return d if d.tzinfo else d.replace(tzinfo=dt.timezone(dt.timedelta(hours=5, minutes=30)))
        except Exception: continue
    return None

def parse_feed(xml_bytes, feed):
    root = ET.fromstring(xml_bytes); out = []
    for it in root.iter("item"):
        g = lambda t: (it.findtext(t) or "").strip()
        desc = re.sub(r"<[^>]+>", " ", re.sub(r"&lt;.*?&gt;", " ", g("description"))); desc = re.sub(r"\s+", " ", desc).strip()
        out.append(dict(headline=g("title"), excerpt=desc[:400], url=g("link"), published=_parse_date(g("pubDate")), publisher=feed["publisher"], feed=feed["id"], public_text=feed["public_text"]))
    return out

def attach_symbol(item, mp):
    title = item["headline"]
    if item["feed"] == "NSE_ANN":                      # the title IS the company name: exact map only
        s, _ = mp.map(name=title); return s, "EXACT_NAME" if s else "UNMAPPED"
    text = f"{title}. {item['excerpt']}"; s, why = mp.find_in_text(text)
    return s, why

def fetch(feed, session=None, timeout=20):
    r = (session or requests).get(feed["url"], headers={"User-Agent": "Mozilla/5.0 (personal research reader)"}, timeout=timeout); r.raise_for_status(); return r.content

def refresh(feeds=None, mapper=None, fetcher=None, now=None, max_per_feed=250):
    """Fetch every configured feed, classify, store. Returns a per-feed report (including stale / failed feeds)."""
    mp = mapper or Mapper(); db = store.conn(); now = now or dt.datetime.now(dt.timezone.utc); report = []
    for f in (feeds or FEEDS):
        try: items = parse_feed((fetcher or fetch)(f), f)
        except Exception as e: report.append(dict(feed=f["id"], status="FETCH_FAILED", error=str(e)[:200])); continue
        dated = [i for i in items if i["published"]]
        newest = max((i["published"] for i in dated), default=None)
        if not newest or (now - newest).days > FEED_MAX_AGE_DAYS:
            report.append(dict(feed=f["id"], status="FEED_STALE", items=len(items), newest=str(newest)[:10] if newest else None, note="newest item is older than the allowed age: feed ignored, nothing stored")); continue
        new = 0
        for i in dated[:max_per_feed]:
            sym, how = attach_symbol(i, mp)
            if i["feed"] == "NSE_ANN":
                if not sym: continue                       # exchange filings of companies outside the Nifty 500 (and fund NAV notices) are not stored
                cat, sent, impact = classify_nse(i["excerpt"])
            else: cat, sent, impact = classify(f"{i['headline']} {i['excerpt']}")
            h = hashlib.sha1((i["url"] or i["headline"]).encode()).hexdigest()
            try:
                db.execute("INSERT INTO news VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (h, i["publisher"], i["published"].astimezone(dt.timezone(dt.timedelta(hours=5, minutes=30))).strftime("%Y-%m-%d %H:%M IST"), store.now_ts(), i["headline"], i["excerpt"], i["url"], sym, mp.sector.get(sym) if sym else None, cat, sent, impact, int(i["public_text"]), f"symbol:{how}; keyword classification (automated, unverified)")); new += 1
            except Exception as e:
                if "UNIQUE" not in str(e): raise
        db.commit(); report.append(dict(feed=f["id"], status="OK", items=len(items), stored_new=new, newest=str(newest)[:16]))
    return report

def recent(days=14, symbol=None, now=None):
    now = now or dt.datetime.now(dt.timezone.utc); cutoff = (now + dt.timedelta(hours=5.5) - dt.timedelta(days=days)).strftime("%Y-%m-%d")
    q = "SELECT * FROM news WHERE substr(published,1,10)>=?" + (" AND symbol=?" if symbol else "") + " ORDER BY published DESC"
    return [dict(r) for r in store.conn().execute(q, (cutoff, symbol) if symbol else (cutoff,))]

def export_public(path=None, limit=300, days=7):
    """PUBLIC news file: link-only unless the feed's licence permits text. Never includes private data."""
    rows = [r for r in recent(days) if r["symbol"] or r["category"] != "Uncategorised"]; out = []
    for r in rows[:limit]:
        o = dict(publisher=r["publisher"], published=r["published"], symbol=r["symbol"], sector=r["sector"], category=r["category"], classification=r["sentiment"], impact=r["impact"], url=r["url"], link_type=("XML" if (r["url"] or "").lower().endswith(".xml") else "PDF" if (r["url"] or "").lower().endswith(".pdf") else "WEB"))
        if r["public_ok"]: o["headline"] = r["headline"]
        out.append(o)
    doc = dict(generated_at=store.now_ts(), note="Links to the original publishers. Headlines are not reproduced because no redistribution licence is held. Classification and impact are automated keyword labels on the article text, not verified facts.", items=out)
    p = path or (public_data_dir() / "news.json"); p.write_text(json.dumps(doc)) if hasattr(p, "write_text") else open(p, "w").write(json.dumps(doc)); return len(out)
