# Technical engine v3 - the single pre-registered test

Pre-registration sha256 `ec63d73cdc26f01e`. 221 non-overlapping 10-session cohorts, 2018-01-02 to 2026-12-02. Verdict: **NOT PROMOTED - stays in shadow mode**.

| Measure | Result |
|---|---|
| Top-3 mean net return per 10-session trade | +0.33% |
| Eligible-universe average, same dates | +0.09% |
| Excess per trade (95% interval) | +0.24% (-0.42% to +0.88%) |
| Excess before 2023 / 2023 onward | +0.14% / +0.35% |
| Excess at 2x costs | +0.26% |
| Random 3-stock picks: mean / 95th percentile | +0.09% / +0.55% (strategy sits at the 80th percentile) |
| Years with positive excess | 56% |
| Chained annual return: top 3 / universe / Nifty 500 TRI | +3.4% / -0.0% / +12.2% |
| Max drawdown of the chained top-3 / universe | -59.5% / -62.7% |

## Promotion bar

- FAIL: P1_excess_ci_above_zero
- PASS: P2_discovery_and_holdout_positive
- PASS: P3_positive_at_2x
- FAIL: P4_beats_random_p95
- FAIL: P5_years_positive_60pct

## By market regime (descriptive only)

| Regime | Cohorts | Top-3 net | Universe net | Excess |
|---|---|---|---|---|
| DOWNTREND | 34 | -1.17% | +0.08% | -1.25% |
| NEUTRAL | 78 | +0.32% | -0.14% | +0.47% |
| UPTREND | 109 | +0.80% | +0.27% | +0.53% |

## By year (excess per trade)

| Year | Cohorts | Excess |
|---|---|---|
| 2018 | 25 | -0.70% |
| 2019 | 24 | +1.02% |
| 2020 | 25 | +0.42% |
| 2021 | 25 | +0.72% |
| 2022 | 25 | -0.71% |
| 2023 | 24 | -0.12% |
| 2024 | 25 | +1.47% |
| 2025 | 25 | -0.07% |
| 2026 | 23 | +0.10% |

Top 10 (descriptive): mean net +0.69%, excess +0.60%.

Limits: survivorship (delisted names absent), unofficial Yahoo prices, eligibility is a proxy for point-in-time membership. Results are optimistic, never pessimistic.
