"""Portfolio allocation with HARD limits: max positions, per-position cap, sector concentration, gross exposure,
and liquidity (position value <= x% of 20d median traded value). Used by both the backtest and the dashboard calculator
(web/portfolio.js mirrors this logic; parity is enforced by tests/fixtures/portfolio_cases.json)."""
import math

DEFAULT_LIMITS = dict(max_positions=8, max_pos_pct=10.0, sector_cap_pct=30.0, max_gross_pct=100.0, adv_cap_pct=1.0, min_fill=0.5)


def clip_weight(w_risk, sector_used, gross_used, n_open, lim, adv_w=None):
    """w_risk: risk-based target weight in % of capital (risk_pct / stop_pct). Returns (weight, binding, skip_reason).
    The weight is clipped to every remaining limit; if clipping removes more than (1 - min_fill) of the intended size
    the position is skipped instead of being taken at a size the risk model did not intend."""
    if n_open >= lim["max_positions"]:
        return 0.0, "max_positions", f"max positions ({lim['max_positions']}) already reached"
    intended = min(w_risk, lim["max_pos_pct"])
    room = {"sector": lim["sector_cap_pct"] - sector_used, "gross": lim["max_gross_pct"] - gross_used}
    if adv_w is not None: room["liquidity"] = adv_w
    w = intended; binding = "position" if w_risk > lim["max_pos_pct"] else None
    for k, v in room.items():
        if v < w: w = max(v, 0.0); binding = k
    if w <= 1e-9 or w < lim["min_fill"] * intended:
        return 0.0, binding, f"{binding} limit leaves {max(w,0):.2f}% vs intended {intended:.2f}%"
    return w, binding, None


def allocate(cands, capital, risk_pct, lim=None):
    """cands: dicts with symbol, sector, entry, stop, score, optional turnover_cr. Higher score first.
    Returns dict(allocations, skipped, totals)."""
    lim = {**DEFAULT_LIMITS, **(lim or {})}
    used_sector = {}; gross = 0.0; out = []; skipped = []
    for c in sorted(cands, key=lambda x: -(x.get("score") or 0)):
        sd = (c["entry"] - c["stop"]) / c["entry"]
        if sd <= 0: skipped.append(dict(symbol=c["symbol"], reason="stop is not below entry")); continue
        w_risk = risk_pct / sd
        adv_w = None
        if c.get("turnover_cr"):
            adv_w = lim["adv_cap_pct"] / 100 * c["turnover_cr"] * 1e7 / capital * 100
        w, binding, why = clip_weight(w_risk, used_sector.get(c["sector"], 0.0), gross, len(out), lim, adv_w)
        if why: skipped.append(dict(symbol=c["symbol"], reason=why)); continue
        qty = math.floor(w / 100 * capital / c["entry"])
        if qty < 1: skipped.append(dict(symbol=c["symbol"], reason="allowed size is below one share")); continue
        w_act = qty * c["entry"] / capital * 100
        used_sector[c["sector"]] = used_sector.get(c["sector"], 0.0) + w_act; gross += w_act
        out.append(dict(symbol=c["symbol"], sector=c["sector"], entry=c["entry"], stop=c["stop"], qty=qty, value=qty * c["entry"],
                        weight_pct=w_act, risk_amt=qty * (c["entry"] - c["stop"]),
                        risk_pct_of_capital=qty * (c["entry"] - c["stop"]) / capital * 100, binding=binding))
    return dict(allocations=out, skipped=skipped, limits=lim,
                totals=dict(gross_pct=gross, risk_amt=sum(a["risk_amt"] for a in out), sector_pct=used_sector, n=len(out)))
