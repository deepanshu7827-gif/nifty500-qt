"""PRIVATE research routes for the EXISTING dashboard server (qt/server.py). Registered only when the server is started with --private, on your own
computer, bound to 127.0.0.1. Without --private these routes do not exist (404) and the public dashboard is exactly the published one.

Nothing here is ever written to docs/, to a public API, to the source ZIP or to the published artifact. The browser extension that draws the Broker
Research tab (web/private_ext.js) is served ONLY from here and is loaded by the page only after /private/api/ping answers from this backend."""
import json, re, datetime as dt, pathlib, tempfile
from flask import Blueprint, jsonify, request, abort, send_file, Response
from . import scorecard, toppicks, news, oos, store, trendlyne, ingest_any, staleness as S
from .. import config as C

bp = Blueprint("private_research", __name__, url_prefix="/private")
_cache = {}
LOCAL = ("127.0.0.1", "localhost", "[::1]")

@bp.before_request
def guard():
    host = (request.host or "").rsplit(":", 1)[0] if not request.host.startswith("[") else request.host.split("]")[0] + "]"
    if host not in LOCAL or request.remote_addr not in ("127.0.0.1", "::1"): abort(403)          # DNS-rebinding and remote access refused
    o = request.headers.get("Origin")
    if request.method == "POST" and o and o.split("//", 1)[-1].rsplit(":", 1)[0] not in LOCAL: abort(403)

@bp.after_request
def nocache(r): r.headers["Cache-Control"] = "no-store"; r.headers["X-Robots-Tag"] = "noindex, nofollow"; return r

def card():
    if "c" not in _cache: _cache["c"] = scorecard.build()
    return _cache["c"]

def _today(): return dt.date.today()

@bp.route("/api/ping")
def ping(): return jsonify(private=True, mode="LOCAL_PRIVATE_SESSION", note="Trendlyne research is read from your local private store only.")

@bp.route("/ext.js")
def ext(): return Response((C.ROOT / "web" / "private_ext.js").read_text(), mimetype="application/javascript")

# ---------- all reports (Broker Research tab) ----------
def _jl(v):
    if v is None or v == "": return None
    try: return json.loads(v)
    except Exception: return v

def reports():
    c = store.conn(); today = _today(); names = {r["symbol"]: (r["name"], r.get("price")) for r in card()["rows"]}
    rows = [dict(r) for r in c.execute("""SELECT b.report_id, b.symbol, b.broker, b.report_date, b.rating, b.cmp, b.target, b.upside_pct, b.permitted_use,
        m.tl_id, m.raw_rating, m.pdf_url, m.post_url, m.retrieved_at, e.read_level, e.pages, e.pages_read, e.price_ref, e.horizon, e.thesis, e.valuation, e.estimates, e.eps,
        e.drivers, e.catalysts, e.risks, e.note, e.extracted_at FROM broker_reports b LEFT JOIN tl_meta m ON m.report_id=b.report_id LEFT JOIN tl_extract e ON e.report_id=b.report_id
        WHERE b.permitted_use=? ORDER BY b.report_date DESC, b.report_id DESC""", (trendlyne.PERMITTED,))]
    by_sym = {}
    for r in rows: by_sym.setdefault(r["symbol"], []).append(r)
    counted = set()
    for sym, rs in by_sym.items():
        for r in rs: r["status"], r["age_days"] = S.broker_status(r["report_date"], today)
        for r in trendlyne.latest_per_group([dict(x) for x in rs]):
            if r["status"] in ("FRESH", "AGING"): counted.add(r["report_id"])
    out = []
    for r in rows:
        nm, live = names.get(r["symbol"], (None, None)); ref = r["price_ref"] if r["price_ref"] is not None else r["cmp"]
        for k in ("estimates", "eps", "drivers", "catalysts", "risks"): r[k] = _jl(r[k])
        out.append(dict(r, name=nm or r["symbol"], group=trendlyne.broker_group(r["broker"]), read_level=r["read_level"] or "INDEX_ONLY", report_price=ref,
                        upside_vs_report_pct=round((r["target"] / ref - 1) * 100, 1) if r["target"] and ref else None, live_price=live,
                        upside_vs_live_pct=round((r["target"] / live - 1) * 100, 1) if r["target"] and live else None,
                        in_consensus=r["report_id"] in counted, pdf_url=r["pdf_url"] if (r["pdf_url"] or "").startswith("https://trendlyne.com/") else None))
    return out

@bp.route("/api/broker/reports")
def broker_reports():
    rs = reports(); full = sum(1 for r in rs if r["read_level"] != "INDEX_ONLY")
    return jsonify(dict(generated_at=store.now_ts(), today=str(_today()), total=len(rs), extracted=full, stocks=len({r["symbol"] for r in rs}), brokers=len({r["group"] for r in rs}),
                        by_read_level={k: sum(1 for r in rs if r["read_level"] == k) for k in trendlyne.READ_LEVELS}, quota=__import__("qt.research.vault", fromlist=["x"]).quota(), reports=rs))

# ---------- per-stock panel ----------
def coverage(b):
    calls = b.get("calls") or []; st = b.get("stats")
    if not calls: return dict(status="NO_COVERAGE", text="No Trendlyne broker report has been retrieved for this stock yet (not the same as no brokers covering it).")
    latest = max(c["report_date"] for c in calls); age = min(c["age_days"] for c in calls if c["age_days"] is not None)
    if not st: return dict(status="STALE", text=f"Latest retrieved report is {age} days old ({latest}); older than 90 days, so it is history only and gives no current consensus.", latest=latest, age_days=age)
    if st["n_groups"] < 2: return dict(status="INSUFFICIENT", text=f"Only {st['n_groups']} independent broker view in the last 90 days: too thin to call a consensus.", latest=latest, age_days=age)
    if age > 30: return dict(status="AGING", text=f"Latest report is {age} days old ({latest}).", latest=latest, age_days=age)
    return dict(status="OK", text=f"{st['n_groups']} independent broker views; latest report {latest}.", latest=latest, age_days=age)

def panel(sym, levels=None):
    r = next((x for x in card()["rows"] if x["symbol"] == sym), None) or abort(404); b = r["C_broker_detail"]
    out = dict(symbol=sym, name=r["name"], live_price=r["price"], label=b["label"], stats=b.get("stats"), current=[_slim(c) for c in b.get("current") or []],
               calls=[_slim(c) for c in b["calls"]], changes=b.get("changes") or [], disagreement=b.get("disagreement") or [], coverage=coverage(b), formula=b.get("formula"))
    if levels:
        p = dict(levels); out["highlights"] = toppicks._highlights(b, p); out["vs_our_levels"] = toppicks._vs_targets(b, p)
        out["levels"] = {k: levels.get(k) for k in ("status", "setup", "entry_lo", "entry_hi", "stop", "t1", "t2", "t3")}
        out["note"] = "Informational. A broker view never changes our rank, entry, stop, targets or trading status."
    return out

def _slim(c):
    e = c.get("extract") or {}
    return dict(report_id=c["report_id"], broker=c["broker"], group=c.get("group"), rating=c["rating"], target=c["target"], report_date=c["report_date"], age_days=c["age_days"], status=c["status"],
                upside_vs_live_pct=c.get("upside_vs_live_pct"), read_level=c.get("read_level") or "INDEX_ONLY", pages=e.get("pages"), pages_read=e.get("pages_read"), price_ref=e.get("price_ref"),
                thesis=e.get("thesis"), valuation=e.get("valuation"), risks=e.get("risks"), catalysts=e.get("catalysts"), drivers=e.get("drivers"), pdf_url=c.get("pdf_url"))

@bp.route("/api/broker/stock/<sym>")
def broker_stock(sym):
    sym = re.sub(r"[^A-Za-z0-9&_-]", "", sym).upper(); return jsonify(panel(sym))

@bp.route("/api/broker/top3")
def broker_top3():
    """Panels for the stocks the page is showing in its Top-3 cards (symbols passed by the page), with our own engine levels for comparison."""
    syms = [re.sub(r"[^A-Za-z0-9&_-]", "", s).upper() for s in (request.args.get("symbols") or "").split(",") if s.strip()][:10]
    order = ("live_top3.json", "top3.json") if request.args.get("src") == "live" else ("top3.json", "live_top3.json")      # same file the page itself used for its cards
    top = next((t for t in (scorecard._load(n) for n in order) if t and any(p["symbol"] in syms for p in t.get("pool", []))), {}); pool = {p["symbol"]: p for p in top.get("pool", [])}
    return jsonify(dict(technical_source=card()["technical_source"], panels=[panel(s, pool.get(s, {})) for s in syms if any(x["symbol"] == s for x in card()["rows"])],
                        rule="Rank, entry, stop, targets and trading status come only from the existing engine; broker research cannot promote an unvalidated candidate."))

# ---------- the rest of the existing private research functions (unchanged behaviour) ----------
@bp.route("/api/scorecard/<sym>")
def scorecard_stock(sym):
    sym = re.sub(r"[^A-Za-z0-9&_-]", "", sym).upper(); r = next((x for x in card()["rows"] if x["symbol"] == sym), None) or abort(404)
    prov = [dict(x) for x in store.conn().execute("SELECT field,value_num,value_text,period,provider,source_file,data_date,import_ts FROM metrics WHERE symbol=? ORDER BY field, data_date DESC", (sym,))]
    return jsonify(dict(row={k: v for k, v in r.items() if k not in ("C_broker_detail",)}, provenance=prov))

@bp.route("/api/top3")
def t3(): return jsonify(toppicks.enrich(card()))

@bp.route("/api/imports")
def imports(): return jsonify([dict(r) | dict(report=None) for r in store.conn().execute("SELECT batch_id,kind,provider,source_file,import_ts,rows,mapped,inserted,duplicates,status FROM batches ORDER BY import_ts DESC LIMIT 100")])

@bp.route("/api/upload", methods=["POST"])
def upload():
    out = []; _cache.clear()
    for f in request.files.getlist("files"):
        name = re.sub(r"[^A-Za-z0-9._ -]", "_", pathlib.Path(f.filename or "upload").name)[:120]
        with tempfile.TemporaryDirectory() as td:
            p = pathlib.Path(td) / name; f.save(p)
            out.append(ingest_any.import_any(p, symbol=(request.form.get("symbol") or None), as_of=(request.form.get("as_of") or None), kind=(request.form.get("kind") or None)))
    return jsonify(out)

@bp.route("/api/news")
def nw(): return jsonify(news.recent(int(request.args.get("days", 7)), request.args.get("symbol") or None))

@bp.route("/api/oos")
def o(): return jsonify(oos.evaluate())

TAG = b'<script src="private/ext.js"></script>'

def _inject(resp):
    """Private session only: the page is served with one extra script tag. The files on disk (docs/index.html) are not changed, so the published site is byte-for-byte
    what it was and contains no trace of the private extension."""
    if request.path in ("/", "/index.html") and resp.status_code == 200 and resp.mimetype == "text/html":
        resp.direct_passthrough = False
        if b"</body>" not in resp.get_data(): return resp
        resp.set_data(resp.get_data().replace(b"</body>", TAG + b"</body>", 1)); resp.headers.pop("ETag", None); resp.headers.pop("Last-Modified", None); resp.headers["Cache-Control"] = "no-store"
    return resp

def register(app):
    if "private_research" not in app.blueprints:
        app.register_blueprint(bp); app.after_request(_inject)
    return app
