# Pre-registration: technical research engine v3 (SHADOW MODE)

Written and hashed BEFORE any v3 backtest was run. Nothing below may be changed after seeing results; a change means a new version (v4) and a new count of trials.

## What this is
A versioned technical ranking engine (`qt/tech_v3.py`) that runs BESIDE the existing engine. It does not change the live Top 3, the ledger, any threshold, validation test or risk control. It cannot enable trading. Its output is a 0-100 score with every sub-score shown, plus a market regime label.

## Fixed score (weights sum to 100; all inputs use data up to and including the signal day's close)
| Sub-score | Weight | Definition (0 to 1, then times weight) |
|---|---|---|
| Weekly structure | 20 | close above the 30-week average AND that average rising over 4 weeks (completed weeks only) |
| Daily trend stack | 15 | 0.50 close>50DMA, 0.25 50DMA>200DMA, 0.25 200DMA rising over 20 days |
| Relative strength 63d | 15 | cross-sectional percentile (among all stocks with data that day) of 63-day return minus Nifty 500 63-day return |
| Relative strength 126d | 10 | same, 126 days |
| Nearness to 52-week high | 10 | 1 at the high, falling linearly to 0 at 20% below |
| Volatility contraction | 10 | 1 minus the percentile rank of ATR% within its own last 120 days |
| Volume evidence | 10 | 20-day up-day volume / down-day volume, mapped linearly 0 at 0.8 to 1 at 1.5 |
| Trend strength | 10 | ADX(14) mapped linearly 0 at 15 to 1 at 30 |
| Penalty: extension | -10 | close more than 12% above the 21-day EMA |
| Penalty: overbought | -5 | RSI(14) above 80 |

Market regime (label only): UPTREND = Nifty 500 above its 200DMA and at least 50% of stocks above their own 50DMA; DOWNTREND = Nifty 500 below its 200DMA and under 40% of stocks above their 50DMA; otherwise NEUTRAL.

Not built in v3 (stated so nobody assumes they are): delivery %, volume profile, anchored VWAP, Wyckoff/supply-demand zones, 60-minute structure. Delivery % and intraday history are not available from free sources here.

## Test (one primary trial)
* Rebalance every 10 sessions from 2018-01-02 (non-overlapping cohorts). Eligible stock = at least 250 sessions of history and 60-session median traded value of at least Rs 2 crore, both measured strictly before the signal day.
* Primary trial: buy the 3 highest-scoring eligible stocks, equal weight, at the NEXT session's open, sell at the close of the 10th session after entry. No stops, because this tests ranking power, not a trade plan.
* Costs: the engine's standard 0.11% fees and taxes plus 0.10% slippage per side, plus the liquidity-tier extra slippage used in the corrected backtest (Rs 5-25 cr: +0.10%, Rs 2-5 cr: +0.25% per side).
* Descriptive only (not eligible for promotion): top 10, and results split by regime label.

## Promotion bar (all must hold, nothing relaxed)
1. Mean net return per trade above the same-date eligible-universe average (excess), with the weekly-cohort block-bootstrap 95% interval above zero, over the whole sample.
2. Excess positive in the discovery period (before 2023) AND in the holdout (2023 onward).
3. Excess still positive at 2x costs.
4. Beats random: the strategy's mean net return is above the 95th percentile of 2,000 random draws of 3 eligible stocks per cohort.
5. Excess positive in at least 60% of calendar years that have 10 or more cohorts.

If any item fails the verdict is NOT PROMOTED and v3 stays a shadow research tool. A failed result is reported as plainly as a passed one.

## Known limits (disclosed in advance)
Survivorship: only today's index members have prices; delisted names are absent, so every result is biased upward. Prices are an unofficial adjusted Yahoo feed. Eligibility is a proxy for point-in-time membership, which is not available from free sources.
