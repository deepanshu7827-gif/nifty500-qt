import struct, time
from qt import stream, states

def _v(n):
    o = b""
    while True:
        b = n & 0x7f; n >>= 7
        o += bytes([b | (0x80 if n else 0)])
        if not n: return o
def _zz(n): return (n << 1) ^ (n >> 63)
def frame(sym, price, ms, vol, bid=None, ask=None):
    b = b"\x0a" + _v(len(sym)) + sym.encode() + b"\x15" + struct.pack("<f", price) + b"\x18" + _v(_zz(ms)) + b"\x48" + _v(_zz(vol))
    if bid: b += b"\xbd\x01" + struct.pack("<f", bid)       # field 23, wire type 5
    if ask: b += b"\xcd\x01" + struct.pack("<f", ask)       # field 25
    return b

def test_decode_known_frame():
    t = stream.decode(frame("DLF.NS", 793.5, 1766300000000, 12345, 793.4, 793.6))
    assert t["symbol"] == "DLF.NS" and abs(t["price"] - 793.5) < 1e-3 and t["event_ms"] == 1766300000000 and t["volume"] == 12345 and abs(t["bid"] - 793.4) < 1e-3

def test_same_provider_event_is_not_a_new_update():
    b = stream.Book(["DLF.NS"]); t = stream.decode(frame("DLF.NS", 793.5, 1766300000000, 100))
    assert b.on_tick(t, now=1766300001) is True
    assert b.on_tick(t, now=1766300002) is False and b.q["DLF.NS"]["updates"] == 1          # a repeated old price is never counted as live
    assert b.on_tick(stream.decode(frame("DLF.NS", 794.0, 1766300003000, 150)), now=1766300004) is True

def test_freshness_labels():
    assert states.freshness(1000, None, None, True) == "NO DATA"
    assert states.freshness(1000, 995, 996, True) == "LIVE"
    assert states.freshness(1000, 800, 999, True) == "DELAYED"       # arriving now, but the provider's own event time is old
    assert states.freshness(1000, 900, 900, True) == "STALE"
    assert states.freshness(1000, 995, 996, False) == "CLOSED"

P = dict(entry_lo=98, entry_hi=102, stop=95, t1=106, t2=110, t3=116)
def test_states_and_no_signal_from_stale_data():
    assert states.paper_state(P, 100, "STALE")[0] == "NO TRADE"
    assert states.paper_state(P, 100, "LIVE")[0] == "READY FOR ENTRY"
    assert states.paper_state(P, 104, "LIVE")[0] == "WAIT FOR ENTRY"
    assert states.paper_state(P, 94.9, "LIVE")[0] == "STOP-LOSS HIT"
    assert states.paper_state(P, 100, "LIVE", active=True)[0] == "ACTIVE PAPER TRADE"
    assert states.paper_state(P, 107, "LIVE", active=True)[0] == "TARGET REACHED"

def test_alert_logged_on_state_change_and_parameters_unchanged(tmp_path, monkeypatch):
    monkeypatch.setattr(stream, "ALERTS", tmp_path / "a.csv"); monkeypatch.setattr(stream, "market_open", lambda t=None: True)
    b = stream.Book(["DLF.NS"]); b.picks = [dict(symbol="DLF.NS", params=dict(P), **P)]; now = time.time()
    b.on_tick(stream.decode(frame("DLF.NS", 100.0, int(now * 1000), 1)), now=now)
    b.on_tick(stream.decode(frame("DLF.NS", 94.0, int(now * 1000) + 1000, 2)), now=now + 1)
    assert b.monitor["DLF.NS"]["state"] == "STOP-LOSS HIT" and len((tmp_path / "a.csv").read_text().splitlines()) == 2
    assert b.picks[0]["params"] == P                                                  # original parameters untouched; the change is only an alert row

def test_websocket_reconnects_and_resubscribes(monkeypatch):
    import asyncio, json, sys, types
    sent, calls = [], [0]
    class WS:
        async def __aenter__(s): return s
        async def __aexit__(s, *a): return False
        async def send(s, m): sent.append(json.loads(m))
        def __aiter__(s): return s
        async def __anext__(s): raise ConnectionError("dropped")
    def connect(*a, **k):
        calls[0] += 1
        if calls[0] == 1: raise OSError("refused")
        return WS()
    monkeypatch.setitem(sys.modules, "websockets", types.SimpleNamespace(connect=connect))
    b = stream.Book(["A.NS"])
    try: asyncio.run(asyncio.wait_for(stream.run_ws(b, ["A.NS"]), 4.5))
    except asyncio.TimeoutError: pass
    assert b.reconnects >= 2 and len(sent) >= 1 and sent[0] == {"subscribe": ["A.NS"]}   # retried after a refusal and after a drop, re-subscribing each time
