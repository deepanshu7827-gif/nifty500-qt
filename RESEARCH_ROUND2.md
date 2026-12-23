# Research round 2 - strategy comparison (generated from data/research2*.json; as of 2026-12-23)

Pre-registration: PREREGISTRATION.md, sha256 `67d82cbee66599d901974db48c58c9ace04c4316515ebb2da8e8170629703dfc` (unchanged since before any result). 9 trials, one engine, costs 0.11% fees + 0.10% slippage per side, regime-on, complete trades only.
Reproduce: `python -W ignore -m qt.research2 all` then `python -W ignore -m qt.research2 report`. Promotion needs ALL six tests; nothing is relaxed.

## Table 1 - every trial, net of costs (R = multiple of initial risk)
| Strategy | Status | Tests | n | Net R | Gross R | PF | Win % | Lower bound | Discovery <2023 | Holdout 2023+ | vs random | 2x costs | 3x costs | Family-wise p |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| VCP | RESEARCH | 2/6 | 98 | +0.147 | +0.176 | 1.34 | 53.1 | +0.007 | +0.026 | +0.423 | +0.171 | +0.100 | +0.026 | 0.492 |
| RS_ROTATION | RESEARCH | 4/6 | 361 | +0.114 | +0.136 | 1.32 | 52.4 | +0.032 | +0.005 | +0.218 | +0.138 | +0.071 | +0.035 | 0.208 |
| LEADER_PULLBACK | RESEARCH | 1/6 | 3049 | +0.071 | +0.110 | 1.14 | 46.2 | +0.020 | -0.024 | +0.157 | +0.094 | -0.004 | -0.064 | 0.286 |
| MOM_CONT | RESEARCH | 2/6 | 5658 | +0.061 | +0.090 | 1.14 | 47.7 | +0.021 | -0.005 | +0.114 | +0.084 | +0.007 | -0.044 | 0.160 |
| BREAKOUT | RESEARCH | 2/6 | 2429 | +0.050 | +0.073 | 1.12 | 47.8 | +0.007 | -0.019 | +0.102 | +0.073 | +0.006 | -0.037 | 0.366 |
| SECTOR_ROTATION | MONITOR | 0/6 | 1798 | +0.037 | +0.065 | 1.08 | 46.1 | -0.014 | +0.064 | +0.017 | +0.060 | -0.015 | -0.065 | 0.684 |
| PULLBACK | MONITOR | 0/6 | 665 | +0.005 | +0.033 | 1.01 | 45.7 | -0.079 | +0.042 | -0.020 | +0.029 | -0.038 | -0.083 | 0.958 |
| DIP_RSI2 | MONITOR | 0/6 | 6070 | -0.051 | +0.012 | 0.92 | 41.4 | -0.104 | -0.112 | -0.001 | -0.027 | -0.157 | -0.251 | 1.000 |
| REVERSAL | MONITOR | 0/6 | 104 | -0.170 | -0.128 | 0.71 | 35.6 | -0.327 | -0.195 | -0.149 | -0.146 | -0.251 | -0.310 | 1.000 |

Random-entry placebo through the same engine: -0.023R over 27491 trades.

## Table 2 - portfolios, each against the index over the SAME window
| Portfolio | Trades | Own window | CAGR | Index CAGR (same window) | CAGR from common start | Index CAGR from common start | Vol | Max DD | Index max DD | Exposure |
|---|---|---|---|---|---|---|---|---|---|---|
| Walk-forward gated, all 9 | 7278 | 2020-08-28 to 2026-12-23 | 5.9% | 15.4% | 5.9% | 12.8% | 9.3% | -19.3% | -18.8% | 36% |
| Walk-forward gated, original 3 | 1544 | 2021-01-20 to 2026-12-23 | 0.5% | 12.2% | 0.6% | 12.8% | 8.3% | -17.7% | -18.8% | 28% |
| BREAKOUT alone (no gate) | 640 | 2018-01-09 to 2026-12-23 | 1.6% | 10.7% | - | - | 8.7% | -24.8% | -38.3% | 35% |
| PULLBACK alone (no gate) | 420 | 2018-01-23 to 2026-12-23 | 0.2% | 10.4% | - | - | 6.5% | -21.7% | -38.3% | 23% |
| REVERSAL alone (no gate) | 104 | 2018-02-01 to 2026-12-23 | -1.1% | 10.7% | - | - | 2.6% | -11.0% | -38.3% | 5% |
| RS_ROTATION alone (no gate) | 328 | 2018-01-09 to 2026-12-23 | 3.2% | 10.7% | - | - | 6.0% | -17.9% | -38.3% | 16% |
| MOM_CONT alone (no gate) | 739 | 2018-01-09 to 2026-12-23 | 6.0% | 10.7% | - | - | 9.7% | -17.6% | -38.3% | 38% |
| VCP alone (no gate) | 98 | 2018-01-10 to 2026-12-23 | 0.9% | 10.7% | - | - | 2.9% | -9.0% | -38.3% | 6% |
| DIP_RSI2 alone (no gate) | 1115 | 2018-01-09 to 2026-12-23 | 2.8% | 10.7% | - | - | 9.2% | -21.0% | -38.3% | 44% |
| LEADER_PULLBACK alone (no gate) | 846 | 2018-01-09 to 2026-12-23 | 4.7% | 10.7% | - | - | 9.5% | -18.4% | -38.3% | 36% |
| SECTOR_ROTATION alone (no gate) | 583 | 2018-01-09 to 2026-12-23 | 0.8% | 10.7% | - | - | 8.3% | -23.1% | -38.3% | 31% |

### Correction (benchmark CAGR discrepancy)
The first version of this report compared the gated portfolios with an index CAGR of 11.0%. That figure was the index over 2018-2026 (the window of the ungated single-strategy portfolios). The gated portfolios cannot trade until 60 closed trades exist, so they start in Aug 2020 (all 9) or Jan 2021 (original 3), and over THEIR windows the index returned 15.7% and 12.4%. `research2_portfolio.json` always measured each portfolio against the index over its own window, so the JSON was right and the narrative was wrong. Both are now generated from the JSON, and a common-window comparison is added. The correction makes the gated result look worse, not better.

## Table 3 - probability models (walk-forward out of sample, quarterly refit)
| Event | OOS trades | Base rate | Skill vs pooled setup rate | Brier gain 95% CI (x1e-3) | Calibration slope | Test |
|---|---|---|---|---|---|---|
| T1 | 18576 | 31.1% | +1.62% | 1.61 to 5.24 | 0.72 | FAIL |
| T2 | 18576 | 14.9% | +2.40% | 1.74 to 4.37 | 0.78 | FAIL |
| T3 | 18576 | 5.3% | +1.49% | 0.33 to 1.27 | 0.81 | PASS |
| PROFIT | 18576 | 46.5% | +0.58% | -0.73 to 3.48 | 0.42 | FAIL |

T1 stays uncalibrated (failed). The profitable-trade model also failed, so no stock-level profitability probability is shown. Probability of reaching a target is not probability of profit: predicted T1 probability and net R are uncorrelated (-0.02), because skill is largely mechanical (tight stop = nearer target).
Reproducibility note: Yahoo revises adjusted history between pulls, so numbers move by a few trades / a few hundredths of R from refresh to refresh. No verdict has ever changed because of that, but the gated-portfolio CAGRs are the most sensitive figures.
