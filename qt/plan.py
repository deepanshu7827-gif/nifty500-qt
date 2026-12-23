"""Trade plan + execution simulator (long side, cash delivery).

Execution model (all rules fixed a priori, none tuned on results):
  * Signal is computed on the close of bar i. The order is a market buy at the OPEN of bar i+1.
  * No fill if the open is above the entry range ceiling, or at/below the stop.
  * Fill price F = open * (1 + slippage).  The stop S is the structural stop fixed at signal time.
  * Actual risk R = F - S.  Targets are anchored on the ACTUAL fill:  T_k = F + k * R  for k in (1.5, 2.5, 4.0).
    Hence a "1.5R target" is exactly 1.5 x the risk really taken, in rupees, at the fill.
  * Targets are limit orders: filled at T_k (or at the open if the bar gaps above T_k).  No slippage on limits.
  * Stops / time exits are market orders: stop fills at S (or at the open if the bar gaps below S), less slippage.
  * Scale-out 1/3 at each target. After T1 the stop on the remainder moves to F (break-even); after T2 to T1.
    A raised stop takes effect from the NEXT bar (intrabar order is unknown).
  * If the stop and a target are both inside one bar, the stop is assumed to hit first (conservative).
  * Hard time exit at the close of the 20th bar (entry bar counts as bar 1).
  * Costs (fees/taxes) are charged on traded value, both sides.
  * A trade whose 20-bar window extends past the last available bar and which has not hit its stop / T3 is
    INCOMPLETE (right-censored): complete=False, and it must never be counted as a finished trade.
"""
import numpy as np
from . import config as C

TARGET_R = (1.5, 2.5, 4.0)
MAX_HOLD = 20
FRACS = (1 / 3, 1 / 3, 1 / 3)


def make_plan(row, risk_pct=C.DEFAULT_RISK_PER_TRADE_PCT):
    """Signal-time plan. The stop is a fixed price; entry/targets here are INDICATIVE (anchored on the signal close).
    The real targets are re-anchored on the actual fill (see targets_for_fill)."""
    ref = float(row.close); atr = float(row.atr14)
    struct = float(row.ll10) - 0.1 * atr
    stop = min(max(struct, ref - 3.0 * atr), ref - 1.0 * atr)
    R = ref - stop
    sd = R / ref
    pos = min(C.MAX_POSITION_PCT, risk_pct / sd) if sd > 0 else 0.0   # risk_pct is in % of capital, sd is a fraction
    hi = ref + 0.5 * atr
    return dict(atr=atr, ref=ref, lo=ref - 0.25 * atr, hi=hi, stop=stop, R=R,
                t1=ref + TARGET_R[0] * R, t2=ref + TARGET_R[1] * R, t3=ref + TARGET_R[2] * R,
                t_at_hi=targets_for_fill(hi, stop), pos_pct=round(pos, 2), stop_pct=sd * 100)


def targets_for_fill(fill, stop):
    R = fill - stop
    return [fill + k * R for k in TARGET_R]


def simulate(plan, o, h, l, c, i_sig, n, slippage=None, cost=None):
    """Simulate one trade for a signal on bar i_sig. Returns a dict with status in
    {'PENDING' (no next bar yet), 'NO_FILL', 'FILLED'}."""
    sl = C.SLIPPAGE_PER_SIDE if slippage is None else slippage
    cs = C.COST_PER_SIDE if cost is None else cost
    j = i_sig + 1
    if j >= n: return dict(status="PENDING")
    if o[j] > plan["hi"] or o[j] <= plan["stop"]: return dict(status="NO_FILL")
    fill = o[j] * (1 + sl); stop0 = plan["stop"]
    R = fill - stop0
    if R <= 0: return dict(status="NO_FILL")
    T = targets_for_fill(fill, stop0)
    last_bar = j + MAX_HOLD - 1
    end = min(last_bar, n - 1)
    stp = stop0; rem = 1.0; hits = 0; proceeds = 0.0; nominal = 0.0   # nominal = sum(frac*px) without fees
    reason = None; exit_i = None; marks = []
    for k in range(j, end + 1):
        raised = stp                                   # stop level in force for this whole bar
        if o[k] <= raised:
            px = o[k] * (1 - sl); proceeds += rem * px; nominal += rem * px; rem = 0.0
            reason = _stop_reason(hits); exit_i = k
        elif l[k] <= raised:
            px = raised * (1 - sl); proceeds += rem * px; nominal += rem * px; rem = 0.0
            reason = _stop_reason(hits); exit_i = k
        else:
            while hits < 3 and h[k] >= T[hits]:
                px = max(o[k], T[hits]); fr = FRACS[hits]
                proceeds += fr * px; nominal += fr * px; rem -= fr; hits += 1
            if hits >= 1: stp = max(stp, fill if hits == 1 else T[0])
            if hits == 3: rem = 0.0; reason = "T3"; exit_i = k
        if rem <= 1e-12:
            marks.append(proceeds); break
        if k == last_bar:                              # hard time exit at the close, market order
            px = c[k] * (1 - sl); proceeds += rem * px; nominal += rem * px; rem = 0.0
            reason = "TIME"; exit_i = k; marks.append(proceeds); break
        marks.append(proceeds + rem * c[k])
    complete = rem <= 1e-12
    entry_cost = fill * (1 + cs)
    out = dict(status="FILLED", complete=bool(complete), fill=fill, stop=stop0, R=R, targets=T, entry_i=j, hits=hits,
               bars=len(marks), risk_frac=R / fill, open_stop=stp,
               last_close=None if complete else float(c[end]))
    if complete:
        net = proceeds * (1 - cs)
        out.update(exit_i=exit_i, reason=reason, r_gross=(nominal - fill) / R, r_net=(net - entry_cost) / R,
                   ret=net / entry_cost - 1)
    else:
        out.update(exit_i=None, reason="OPEN", r_gross=None, r_net=None, ret=None)
    vals = np.array(marks) * (1 - cs)
    out["daily"] = np.diff(np.concatenate([[entry_cost], vals])) / entry_cost
    return out


def _stop_reason(hits):
    return ("STOP", "STOP_AFTER_T1", "STOP_AFTER_T2")[hits]
