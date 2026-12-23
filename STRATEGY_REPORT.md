# Strategy performance report (generated 2026-12-23 data)

All numbers below are generated from `data/research2.json`, `data/topn.json` and `data/top3.json`. Costs: 0.11% fees + 0.10% slippage per side. Net R = multiple of initial risk after costs.

## 1. The nine strategies (one protocol, six pre-registered tests)

| Strategy | Trades | Net R | Win | PF | Lower bound (10th pct) | Discovery | Holdout | Family-wise p | Net R at 2x | Tests passed | Status |
|---|---|---|---|---|---|---|---|---|---|---|---|
| VCP | 98 | 0.147 | 53% | 1.34 | 0.007 | 0.026 | 0.423 | 0.49 | 0.100 | 2/6 | RESEARCH |
| RS_ROTATION | 361 | 0.114 | 52% | 1.32 | 0.032 | 0.005 | 0.218 | 0.21 | 0.071 | 4/6 | RESEARCH |
| LEADER_PULLBACK | 3049 | 0.071 | 46% | 1.14 | 0.020 | -0.024 | 0.157 | 0.29 | -0.004 | 1/6 | RESEARCH |
| MOM_CONT | 5658 | 0.061 | 48% | 1.14 | 0.021 | -0.005 | 0.114 | 0.16 | 0.007 | 2/6 | RESEARCH |
| BREAKOUT | 2429 | 0.050 | 48% | 1.12 | 0.007 | -0.019 | 0.102 | 0.37 | 0.006 | 2/6 | RESEARCH |
| SECTOR_ROTATION | 1798 | 0.037 | 46% | 1.08 | -0.014 | 0.064 | 0.017 | 0.68 | -0.015 | 0/6 | MONITOR |
| PULLBACK | 665 | 0.005 | 46% | 1.01 | -0.079 | 0.042 | -0.020 | 0.96 | -0.038 | 0/6 | MONITOR |
| DIP_RSI2 | 6070 | -0.051 | 41% | 0.92 | -0.104 | -0.112 | -0.001 | 1.00 | -0.157 | 0/6 | MONITOR |
| REVERSAL | 104 | -0.170 | 36% | 0.71 | -0.327 | -0.195 | -0.149 | 1.00 | -0.251 | 0/6 | MONITOR |

Strategies passing all six tests: **0** of 9. The bar was not relaxed.

## 2. How the platform would have been used: Top 1 / Top 2 / Top 3 (point in time)

Current rules `selection-v2` (sha256 `79df46953e51d22f...`, pre-registered in SELECTION_PREREG_V2.md before its first run) add two controls to selection-v1 (`8deaee17a0a92acb...`): a historical gap-stress limit of 5.0% of entry and gap-aware position sizing. Everything else is identical: stop distance <= 5.0%, regime on, sector and correlation limits, costs 0.11% + 0.10% per side. **Idle cash earns 0% in all headline numbers** (trading-only). A 6% idle-cash return is shown only as a labelled sensitivity: it is an assumption, not an earned return.

### 2a. selection-v2 (current rules, split-screened prices)

| Portfolio | Trades | Win | Net R/trade (90% CI) | PF | CAGR (0% cash) | Max DD | Sharpe | Sortino | Calmar | Avg exposure | Exposure-matched benchmark | CAGR 2x / 3x costs | CAGR if cash earned 6% (assumption) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_top1 | 68 | 54% | 0.17 (-0.08 to 0.41) | 1.34 | 0.9% | -4.3% | 0.51 | 0.82 | 0.21 | 5% | 0.1% | 0.3% / -0.2% | 6.5% |
| B_top2 | 112 | 50% | 0.16 (-0.06 to 0.36) | 1.30 | 1.6% | -3.7% | 0.61 | 0.94 | 0.43 | 8% | 0.2% | 0.6% / -0.2% | 7.0% |
| C_top3 | 149 | 47% | 0.07 (-0.13 to 0.27) | 1.12 | 0.7% | -7.0% | 0.23 | 0.33 | 0.10 | 10% | 0.1% | -0.6% / -1.5% | 6.0% |
| C_top3_by_technical_score_only | 159 | 43% | -0.03 (-0.22 to 0.15) | 0.95 | -0.1% | -10.6% | -0.02 | -0.03 | -0.01 | 11% | 0.3% | -1.5% / -2.5% | 5.1% |

### 2b. selection-v1 (as published, preserved; raw prices)

| Portfolio | Trades | Win | Net R/trade (90% CI) | PF | CAGR (0% cash) | Max DD | Sharpe | Sortino | Calmar | Avg exposure | Exposure-matched benchmark | CAGR 2x / 3x costs | CAGR if cash earned 6% (assumption) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_top1 | 78 | 53% | 0.29 (0.03 to 0.54) | 1.57 | 1.5% | -2.8% | 0.77 | 1.39 | 0.54 | 4% | 0.2% | 0.8% / 0.4% | 7.2% |
| B_top2 | 133 | 47% | 0.08 (-0.12 to 0.27) | 1.13 | 0.6% | -7.8% | 0.22 | 0.33 | 0.07 | 8% | -0.1% | -0.3% / -0.9% | 6.0% |
| C_top3 | 184 | 47% | 0.13 (-0.05 to 0.31) | 1.24 | 1.8% | -5.7% | 0.52 | 0.79 | 0.31 | 11% | -0.0% | 0.2% / -0.8% | 7.0% |
| C_top3_by_technical_score_only | 209 | 45% | 0.06 (-0.09 to 0.22) | 1.10 | 1.1% | -9.4% | 0.34 | 0.51 | 0.12 | 12% | -0.1% | -0.3% / -1.4% | 6.3% |

### 2c. What each new control changed (1x costs, split-screened prices)

| Portfolio | Version | Window start | Trades | Net R/trade | PF | CAGR (0% cash) | Max DD | Avg stop | Avg gap stress | Max gap stress taken | Worst trade (% of capital) | Avg position size |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| A_top1 | v1 (same data) | 2020-12-21 | 78 | 0.290 | 1.57 | 1.5% | -2.8% | 3.67% | 5.28% | 15.9% | -0.54% | 9.9% |
| A_top1 | + gap filter only | 2021-08-03 | 68 | 0.170 | 1.34 | 0.9% | -4.3% | 3.57% | 4.09% | 5.0% | -0.55% | 9.9% |
| A_top1 | + gap-aware sizing only | 2020-12-21 | 78 | 0.290 | 1.57 | 1.3% | -2.2% | 3.67% | 5.28% | 15.9% | -0.53% | 9.0% |
| A_top1 | v2 both | 2021-08-03 | 68 | 0.170 | 1.34 | 0.9% | -4.3% | 3.57% | 4.09% | 5.0% | -0.55% | 9.9% |
| A_top1 | v2 on RAW prices (post-hoc screen off) | 2021-08-03 | 69 | -0.069 | 0.90 | -0.6% | -7.9% | 3.56% | 4.08% | 5.0% | -6.70% | 9.9% |
| B_top2 | v1 (same data) | 2020-12-21 | 132 | 0.107 | 1.18 | 0.9% | -6.2% | 3.76% | 5.52% | 15.9% | -0.62% | 9.8% |
| B_top2 | + gap filter only | 2021-08-03 | 112 | 0.157 | 1.30 | 1.6% | -3.7% | 3.69% | 4.16% | 5.0% | -0.62% | 9.9% |
| B_top2 | + gap-aware sizing only | 2020-12-21 | 132 | 0.107 | 1.18 | 0.8% | -5.6% | 3.76% | 5.52% | 15.9% | -0.62% | 8.8% |
| B_top2 | v2 both | 2021-08-03 | 112 | 0.157 | 1.30 | 1.6% | -3.7% | 3.69% | 4.16% | 5.0% | -0.62% | 9.9% |
| B_top2 | v2 on RAW prices (post-hoc screen off) | 2021-08-03 | 114 | 0.002 | 1.00 | -0.1% | -8.7% | 3.68% | 4.15% | 5.0% | -6.70% | 9.9% |
| C_top3 | v1 (same data) | 2020-12-21 | 184 | 0.127 | 1.23 | 1.7% | -7.0% | 3.85% | 5.61% | 15.9% | -0.62% | 9.8% |
| C_top3 | + gap filter only | 2021-08-03 | 149 | 0.066 | 1.12 | 0.7% | -7.0% | 3.69% | 4.11% | 5.0% | -0.62% | 9.9% |
| C_top3 | + gap-aware sizing only | 2020-12-21 | 184 | 0.127 | 1.23 | 1.6% | -6.0% | 3.85% | 5.61% | 15.9% | -0.62% | 8.7% |
| C_top3 | v2 both | 2021-08-03 | 149 | 0.066 | 1.12 | 0.7% | -7.0% | 3.69% | 4.11% | 5.0% | -0.62% | 9.9% |
| C_top3 | v2 on RAW prices (post-hoc screen off) | 2021-08-03 | 151 | 0.037 | 1.06 | 0.5% | -8.1% | 3.67% | 4.10% | 5.0% | -0.62% | 9.9% |

**Data-quality screen (disclosed post-hoc).** The free price feed left some stock splits unadjusted (e.g. MOTILALOFS 1:4 on 2024-01-01 appears as a -75% overnight gap). Events whose indicator look-back (60 bars) or trade window overlaps a detected step are excluded, and gap estimates use back-adjusted prices. Applied identically to every version. The raw-data results are also shown. This screen was added after the first raw v2 run exposed a -13R artifact trade, so it is disclosed as a post-hoc data-quality step, not a strategy rule. Detected: {"CGCL": ["2024-01-01"], "CDSL": ["2017-07-03"], "GPIL": ["2024-01-01"], "INDIAMART": ["2019-10-29", "2020-11-17"], "J&KBANK": ["2017-02-27"], "MOTILALOFS": ["2024-01-01"]}; events excluded: 45.

Window 2021-08-03 to 2026-12-23 (v2 starts later than v1 because the gap filter removes early signals and the point-in-time gate needs 60 closed trades; CAGRs of different windows are not strictly comparable). Nifty 500 price index CAGR over the same window 10.5% (max drawdown -18.8%). Costs 0.11% + 0.10% per side; 2x/3x shown.

Regime / volatility breakdown (Top 3, net R per trade, n):

| Regime | n | Net R | | Volatility | n | Net R |
|---|---|---|---|---|---|---|
| BULL | 130 | -0.01 | | HIGH_VOL | 24 | 0.41 |
| SIDEWAYS | 19 | 0.61 | | LOW_VOL | 57 | -0.17 |
|  |  |  | | NORMAL | 68 | 0.14 |

Before 2023: n=14, net R 0.32; from 2023: n=135, net R 0.04. There is no bear-market sample.

### Honest reading

- Gap-aware sizing keeps exactly the same trades but sizes them smaller (Top 3 average position 9.8% -> 8.7%) and trimmed the maximum drawdown from -7.0% to -6.0%, at a small cost in return. This is the control that demonstrably reduces risk.
- The gap-stress filter removes about 19% of Top 3 trades and lowers modelled gap stress by construction (average 5.6% -> 4.1%). Realised net R per trade went 0.13 -> 0.07: the sample does not show that the filter improves results, and the worst realised trade was no better. It is a risk-policy choice, not a proven edge.
- Ranking by the pre-registered score still beat ranking by technical score alone (Top 3 net R 0.07 vs -0.03 per trade).
- The Top 3 net-R interval (-0.13 to 0.27) reaches zero. The result does not establish an edge. Capital was only 10% invested on average and trading-only CAGR is low (0.7%); with idle cash credited 6% it would look like 6.0%, which is mostly the assumed cash return.
- Survivorship bias: today's constituents were used (no free point-in-time membership list). Returns are likely overstated. The benchmark is the price index, not total return.
- The 2023+ period was already examined in Research Round 2. The untouched test is forward performance recorded in the append-only ledger.
- Gap stress is an estimate from each stock's own last 250 sessions. It is not a maximum possible loss.

## 3. Today's selection

As of 2026-12-23 (rules selection-v2): **NO VALIDATED TRADES**. Funnel: 83 signals -> 60 from VALIDATED/RESEARCH strategies -> 43 fail the 5.0% stop limit, 49 fail the 5.0% gap-stress limit (43 fail both).

Research / paper candidates (PAPER ONLY - zero allocation, not validated recommendations):

| # | Stock | Setup | Evidence | Score | Entry | Stop | Stop distance | Gap stress | Gap level | T1 / T2 / T3 | Failed validation tests |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | DIVISLAB | MOM_CONT | C | 47.0 | 12887.0 | 12302.94 | 4.53% | 4.73% | MEDIUM | 13763.09 / 14347.14 / 15223.23 | evidence tier VALIDATED; discovery and holdout both positive (holdout lower bound > 0); family-wise p < 0.05 across all 9 trials; consistent across calendar years |
| 2 | ETERNAL | MOM_CONT | C | 45.9 | 410.5 | 393.5 | 4.14% | 4.34% | MEDIUM | 436.01 / 453.01 / 478.51 | evidence tier VALIDATED; discovery and holdout both positive (holdout lower bound > 0); family-wise p < 0.05 across all 9 trials; consistent across calendar years |
| 3 | MARICO | MOM_CONT | C | 41.1 | 961.15 | 923.14 | 3.95% | 4.15% | MEDIUM | 1018.16 / 1056.17 / 1113.19 | evidence tier VALIDATED; discovery and holdout both positive (holdout lower bound > 0); family-wise p < 0.05 across all 9 trials; consistent across calendar years |

Excluded for a wide stop (stop is not tightened):

| Stock | Setup | Status | Stop distance | Worst gap 250d | Gap stress |
|---|---|---|---|---|---|
| SAILIFE | MOM_CONT | RESEARCH | 10.09% | -5.77% | 10.29% |
| GLENMARK | MOM_CONT | RESEARCH | 8.55% | -4.69% | 8.75% |
| PPLPHARMA | MOM_CONT | RESEARCH | 7.68% | -4.36% | 7.88% |
| ACUTAAS | MOM_CONT | RESEARCH | 8.7% | -4.94% | 8.9% |
| SUNPHARMA | MOM_CONT | RESEARCH | 6.31% | -3.67% | 6.51% |
| NEULANDLAB | MOM_CONT | RESEARCH | 9.03% | -6.41% | 9.23% |
| ZYDUSLIFE | MOM_CONT | RESEARCH | 7.33% | -3.04% | 7.53% |
| ATHERENERG | MOM_CONT | RESEARCH | 9.37% | -4.35% | 9.57% |
| CYIENT | MOM_CONT | RESEARCH | 8.75% | -4.7% | 8.95% |
| FORCEMOT | MOM_CONT | RESEARCH | 10.34% | -5.1% | 10.54% |

Excluded for HIGH gap stress (stop is not tightened):

| Stock | Setup | Status | Stop distance | Worst gap 250d | Gap stress |
|---|---|---|---|---|---|
| TECHM | LEADER_PULLBACK | RESEARCH | 3.04% | -6.75% | 6.95% |
| SANSERA | MOM_CONT | RESEARCH | 3.61% | -6.07% | 6.27% |
| PERSISTENT | LEADER_PULLBACK | RESEARCH | 2.83% | -7.05% | 7.25% |
| MCX | LEADER_PULLBACK | RESEARCH | 3.32% | -12.47% | 12.67% |
| ANGELONE | LEADER_PULLBACK | RESEARCH | 3.86% | -8.97% | 9.17% |
| BANKINDIA | LEADER_PULLBACK | RESEARCH | 4.23% | -8.32% | 8.52% |

Probabilities: T1 and profitable-trade models failed out-of-sample calibration (UNCALIBRATED, pooled setup frequency only). T2/T3 conditional models are shown only when their out-of-sample test passes in the refresh. Gap stress is an estimate, not a maximum possible loss. Nothing here is a recommendation: no strategy is validated, so allocation is zero.

## 4. Segments

- **cash_swing**: ACTIVE. Primary engine. 9 strategies, pre-registered validation, 500 stocks.
- **intraday**: PROVISIONAL_EQUITY_ONLY. Hourly refresh of the cash-equity scan (qt/intraday.py) uses the free Yahoo feed (60-minute bars plus a provisional daily bar). It is unofficial and may be delayed, partial-day volume under-detects volume setups, and intraday signals are paper-only and never enter the ledger. VWAP/opening-range strategies are still not validated (too little intraday history). Not an exchange feed.
- **futures**: UNAVAILABLE. Needs exchange-listed contract prices, open interest, lot sizes, margins and expiries. The free sources reachable here do not provide them (NSE blocks scripted access; Yahoo has no NSE futures). No theoretical futures prices are shown.
- **options**: UNAVAILABLE. Needs a real option chain (bid/ask, open interest, implied volatility). Yahoo's options endpoint requires a session crumb and carries no NSE chains; NSE's own chain is blocked for scripts. The 'Options (illustration)' tab is a Black-Scholes teaching aid on made-up inputs and is never a market recommendation.
