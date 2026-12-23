# Selection methodology v2 - pre-registration (selection-v2)

Written and fingerprinted BEFORE any selection-v2 backtest was run (selection-v1 results, published earlier, are preserved unchanged in
`data/archive/` and in the dashboard as "selection-v1"). Rules live in `qt/selection_v2.py`; its sha256 is pinned in `tests/test_selection.py`.
Weights and thresholds of v1 are NOT changed. Any later change needs selection-v3 and a new pre-registration.

## What changes (two controls only)
1. **Hard filter: historical gap stress <= 5% of entry (configurable).**
   `gap_stress% = max(structural stop distance %, |worst overnight gap of the last 250 sessions| %) + 0.2%` (exit costs/slippage buffer).
   Worst gap = adjusted open versus previous close, trailing 250 sessions, using only data up to the signal date.
   A candidate above the limit is excluded from the preferred shortlist and shown in a separate "GAP-RISK EXCLUDED" section. Stops are never tightened to pass.
   Because the estimate is always at least the stop distance + 0.2%, the filter is also a (slightly stricter) stop filter.
2. **Gap-aware sizing.** Per-share risk = max(entry - stop, entry x gap_stress% / 100).
   quantity = floor(permitted risk / per-share risk); position <= 10% of capital; per-position planned risk 0.5% and aggregate planned risk 1.5% are both enforced against this **stressed** risk.
   Backtest weight = min(10%, 0.5% / max(stop risk fraction, gap stress fraction)); aggregate stressed risk of held positions <= 1.5%.

Gap stress is an estimate from one stock's own recent history. It is not a maximum possible loss.

## Unchanged from selection-v1
Hard filters (VALIDATED / point-in-time gate, regime, 5% stop, liquidity, ATR), the 9-weight score, min score 40, max 1 per sector, pairwise correlation <= 0.70, max 3 positions,
execution engine and costs (0.11% + 0.10% per side), 2x/3x cost sensitivity.

## Backtest protocol (fixed in advance)
Same point-in-time protocol as v1, Top 1 / Top 2 / Top 3, window starting when 60 closed trades exist. Reported side by side: **v1 (published)**, **v2 = both controls**, and the
ablation **gap filter only** and **gap-aware sizing only** (1x costs) so the effect of each control is shown separately.
## Return reporting (changed for all versions)
Default performance reporting uses **0% on idle cash** (trading-only). A 6% p.a. cash return is an optional sensitivity, labelled as an assumption and not an earned return.
Benchmarks: Nifty 500 price index; exposure-matched = exposure x index return (0% cash).
## Known limits (unchanged)
Survivorship bias, price index not TRI, the 2023+ period was already seen in Research Round 2; the forward ledger is the genuine holdout.

## Addendum A (written AFTER the first raw selection-v2 run; disclosed, not hidden)
The first v2 run on the raw price history produced a -13.4R trade in MOTILALOFS (2024-01-01). Inspection showed a 1:4 stock split left unadjusted by the free price feed (1211.6 -> 302.9), which the engine
read as a -75% gap. A data-quality screen (`qt/corp_actions.py`) now detects such steps (open/previous close within 4% of 1/2, 1/3, 1/4, 1/5 or 1/10 that persists for 5 bars), excludes events whose 60-bar
indicator look-back or trade window overlaps one, and estimates gap stress on back-adjusted prices. It is applied identically to every version. The raw-data v2 results are published beside the screened ones
(`v2_on_raw_data`). This is a data-quality step, not a change to selection rules, weights or thresholds (selection_v2.py is unchanged and still pinned), but it was chosen after seeing a raw result, so it is a
researcher degree of freedom and is labelled post-hoc everywhere. Six symbols have such steps in the cached history; three (CGCL, GPIL, MOTILALOFS, all 2024-01-01) matter for the backtest window.
