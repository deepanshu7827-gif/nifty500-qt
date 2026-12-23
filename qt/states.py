"""Pure state logic for paper monitoring. Signal parameters (entry range, stop, targets) are passed in and NEVER modified here."""
FRESH_S = 60            # a provider event older than this is not 'live'

def freshness(now, event_ts, recv_ts, market_open):
    """LIVE / DELAYED / STALE / NO DATA from the PROVIDER's own event time, never from when we asked."""
    if event_ts is None: return "NO DATA"
    if not market_open: return "CLOSED"
    if now - recv_ts > FRESH_S: return "STALE"
    return "LIVE" if now - event_ts <= FRESH_S else "DELAYED"

def paper_state(p, price, fresh, active=False, high=None, low=None):
    """p: dict(entry_lo, entry_hi, stop, t1, t2, t3). Returns (state, detail). No signal is produced from non-LIVE data."""
    if fresh != "LIVE": return "NO TRADE", f"no live signal from {fresh} data"
    hi = max(price, high or price); lo = min(price, low or price)
    if lo <= p["stop"]: return "STOP-LOSS HIT", f"traded at/below the stop {p['stop']}"
    if active:
        n = sum(hi >= p[k] for k in ("t1", "t2", "t3"))
        return ("TARGET REACHED", f"{n} of 3 targets touched") if n else ("ACTIVE PAPER TRADE", "open paper position, no target yet")
    if price > p["entry_hi"]: return "WAIT FOR ENTRY", f"above the entry range high {p['entry_hi']}; the rule would void an open above it"
    return "READY FOR ENTRY", "inside the entry zone and above the stop; the rule enters at the NEXT SESSION OPEN, not at this price"
