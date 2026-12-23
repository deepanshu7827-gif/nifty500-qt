"""LOCAL live monitor (free, run on your own computer):  python -m qt.stream   then open http://127.0.0.1:8800/live.html
Connects to Yahoo's unofficial streaming feed for all constituents (+ indices), keeps per-stock provider timestamps, classifies freshness,
and shows a new price ONLY when a genuinely new provider event arrived. It cannot run inside the public Claude artifact (no server, restricted network).
Not an exchange feed; ticks for illiquid stocks are naturally rare. Swing-strategy monitoring only, not a validated intraday strategy."""
import asyncio, base64, csv, json, struct, threading, time, http.server, functools, datetime as dt, pathlib
from . import config as C, states
from .universe import load_universe
WS = "wss://streamer.finance.yahoo.com/?version=2"; PORT = 8800; ALERTS = C.ROOT / "data" / "alerts_log.csv"

def _varint(b, i):
    r = s = 0
    while True:
        c = b[i]; i += 1; r |= (c & 0x7f) << s; s += 7
        if not c & 0x80: return r, i

def _sint(n): return (n >> 1) ^ -(n & 1)

def decode(b):
    """Minimal protobuf reader for Yahoo's PricingData: 1 id, 2 price, 3 time(ms), 9 day_volume, 12 change, 8 change%, 23 bid, 25 ask, 10/11 day high/low, 15 open, 16 prev close."""
    i = 0; o = {}
    while i < len(b):
        k, i = _varint(b, i); f, w = k >> 3, k & 7
        if w == 0: v, i = _varint(b, i)
        elif w == 1: v = struct.unpack("<d", b[i:i + 8])[0]; i += 8
        elif w == 2: n, i = _varint(b, i); v = b[i:i + n]; i += n
        elif w == 5: v = struct.unpack("<f", b[i:i + 4])[0]; i += 4
        else: break
        o[f] = v
    q = dict(symbol=o.get(1, b"").decode(), price=o.get(2), event_ms=_sint(o[3]) if 3 in o else None, volume=_sint(o[9]) if 9 in o else None, change=o.get(12), change_pct=o.get(8),
             bid=o.get(23), ask=o.get(25), day_high=o.get(10), day_low=o.get(11), open=o.get(15), prev_close=o.get(16))
    return q

def market_open(t=None):
    t = t or dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30)))
    return t.weekday() < 5 and dt.time(9, 15) <= t.time() <= dt.time(15, 30)

class Book:
    def __init__(self, syms):
        self.q = {s: dict(symbol=s, price=None, bid=None, ask=None, volume=None, change_pct=None, event_ts=None, recv_ts=None, updates=0, source="Yahoo streaming (unofficial)") for s in syms}
        self.recent = []; self.reconnects = 0; self.ws_status = "CONNECTING"; self.monitor = {}; self.alerts = []; self.picks = []

    def on_tick(self, t, now=None):
        now = now or time.time(); s = t["symbol"]; r = self.q.get(s)
        if r is None or t["price"] is None or t["event_ms"] is None: return False
        ev = t["event_ms"] / 1000
        if r["event_ts"] is not None and ev <= r["event_ts"] and t["price"] == r["price"] and t["volume"] == r["volume"]: return False   # same old event: NOT a new update
        r.update(price=t["price"], bid=t["bid"], ask=t["ask"], volume=t["volume"], change_pct=t["change_pct"], day_high=t["day_high"], day_low=t["day_low"], event_ts=ev, recv_ts=now); r["updates"] += 1
        self.recent.append(now); self.recent = [x for x in self.recent if now - x <= 60]; self.evaluate(s, now); return True

    def evaluate(self, s, now):
        r = self.q[s]; mo = market_open()
        for p in self.picks:
            if p["symbol"] != s: continue
            fr = states.freshness(now, r["event_ts"], r["recv_ts"], mo)
            st, why = states.paper_state(p, r["price"], fr, p.get("active", False), r.get("day_high"), r.get("day_low"))
            prev = self.monitor.get(s, {}).get("state")
            self.monitor[s] = dict(symbol=s, state=st, detail=why, price=r["price"], params=p["params"])
            if prev is not None and prev != st:
                a = dict(ts=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), symbol=s, old=prev, new=st, price=r["price"], event_ts=r["event_ts"]); self.alerts.append(a); self.alerts = self.alerts[-100:]
                new = not ALERTS.exists()
                with open(ALERTS, "a", newline="") as fh:
                    w = csv.DictWriter(fh, list(a))
                    if new: w.writeheader()
                    w.writerow(a)      # append-only; original signal parameters are never rewritten

    def snapshot(self, now=None):
        now = now or time.time(); mo = market_open(); rows = []; cnt = dict.fromkeys(("LIVE", "DELAYED", "STALE", "NO DATA", "CLOSED"), 0)
        ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
        for p in self.picks:                                   # freshness can decay without a new tick: re-evaluate the watched picks every poll
            if p["symbol"] in self.q: self.evaluate(p["symbol"], now)
        for s, r in self.q.items():
            fr = states.freshness(now, r["event_ts"], r["recv_ts"], mo); cnt[fr] += 1
            rows.append(dict(r, fresh=fr, age_s=None if r["event_ts"] is None else round(now - r["event_ts"], 1),
                             event_ist=None if r["event_ts"] is None else dt.datetime.fromtimestamp(r["event_ts"], ist).strftime("%d %b %H:%M:%S")))
        got = [x for x in rows if x["event_ts"] is not None]; recent = sorted(got, key=lambda x: -x["event_ts"])[:25]
        mon = []
        for p in self.picks:
            m = self.monitor.get(p["symbol"], dict(state="NO TRADE", price=None)); r = next((x for x in rows if x["symbol"] == p["symbol"]), {})
            mon.append(dict(symbol=p["symbol"], state=m["state"], price=m.get("price"), event_ist=r.get("event_ist"), age_s=r.get("age_s"), fresh=r.get("fresh", "NO DATA"), **{k: p["params"][k] for k in ("entry_lo", "entry_hi", "stop", "t1", "t2", "t3")}))
        return dict(now=now, market_open=mo, ws=dict(status=self.ws_status, reconnects=self.reconnects, ticks=sum(r["updates"] for r in self.q.values())), subscribed=len(self.q), with_tick=len(got), counts=cnt,
                    updates=dict(last_1s=sum(1 for x in self.recent if now - x <= 1), last_10s=sum(1 for x in self.recent if now - x <= 10), last_60s=len(self.recent)),
                    frequency_note="Frequency = genuine provider events received. A stock with no new event is STALE, never shown as live. Not an exchange feed.",
                    monitor=mon, alerts=self.alerts[-30:], recent=recent)

def load_picks():
    T = json.loads((C.ROOT / "docs" / "data" / "top3.json").read_text()); out = []
    for p in T["top_trading_opportunities"] + T["research_candidates"]:
        out.append(dict(symbol=p["symbol"] + ".NS", params={k: p[k] for k in ("entry_lo", "entry_hi", "stop", "t1", "t2", "t3")}, **{k: p[k] for k in ("entry_lo", "entry_hi", "stop", "t1", "t2", "t3")}, asof=p["asof_date"]))
    return out

async def run_ws(book, syms):
    import websockets
    delay = 1
    while True:
        try:
            async with websockets.connect(WS, open_timeout=15, ping_interval=20) as ws:
                await ws.send(json.dumps({"subscribe": syms})); book.ws_status = "CONNECTED"; delay = 1
                async for m in ws:
                    j = json.loads(m)
                    if j.get("type") == "pricing": book.on_tick(decode(base64.b64decode(j["message"])))
        except Exception as e:
            book.ws_status = f"RECONNECTING ({type(e).__name__})"; book.reconnects += 1
        await asyncio.sleep(delay); delay = min(delay * 2, 30)           # automatic reconnection with back-off, re-subscribes everything

def serve(book):
    web = C.ROOT / "web"
    class H(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a): pass
        def do_GET(self):
            if self.path.startswith("/state.json"):
                b = json.dumps(book.snapshot()).encode(); self.send_response(200); self.send_header("Content-Type", "application/json"); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(b)
            else: super().do_GET()
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(H, directory=str(web))); threading.Thread(target=srv.serve_forever, daemon=True).start(); return srv

def main():
    u = load_universe(); syms = [y.replace("%26", "&") for y in u.yahoo] + [C.NIFTY50_SYMBOL, C.BENCHMARK_SYMBOL]
    book = Book(syms); book.picks = load_picks(); serve(book)
    print(f"Live monitor: http://127.0.0.1:{PORT}/live.html  ({len(syms)} symbols; Ctrl+C to stop)")
    asyncio.run(run_ws(book, syms))

if __name__ == "__main__": main()
