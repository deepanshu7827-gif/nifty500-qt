# Corrected backtest (Phase 2b)

Generated from data/corrected_backtest.json. Benchmark: Nifty 500 Total Return Index, 2718 daily values 2016-01-01 to 2026-12-21 (niftyindices.com, sha256 `bfb1ccabcfc2ea8c`), CAGR 13.5%.

Nothing about the strategy changed. Only the measurement was corrected, one step at a time.

## Walk-forward gated, all 9 strategies

| Step | Gated trades | Mean R | Strategy CAGR | Benchmark CAGR (same window) | Max DD | Benchmark max DD | Excess vs TRI per year (95% CI) | 2023+ holdout CAGR vs TRI |
|---|---|---|---|---|---|---|---|---|
| As published (price-index benchmark) | 7446 | +0.035 | 5.3% | 15.3% | -21.1% | -18.8% | -10.0% (-20.5% to 1.7%) | 10.0% vs 11.3% |
| + Nifty 500 Total Return benchmark | 7446 | +0.035 | 5.3% | 16.6% | -21.1% | -18.6% | -11.1% (-21.6% to 0.6%) | 10.0% vs 12.6% |
| + point-in-time eligibility proxy | 7411 | +0.030 | 5.9% | 16.6% | -23.7% | -18.6% | -10.5% (-21.5% to 1.5%) | 11.7% vs 12.6% |
| + liquidity-tiered slippage (corrected baseline) | 6848 | +0.017 | 3.9% | 16.6% | -19.9% | -18.6% | -12.5% (-23.0% to -0.4%) | 10.8% vs 12.6% |
| S3 under 2x costs | 1098 | -0.108 | 1.0% | 12.5% | -12.4% | -18.6% | -11.9% (-23.8% to -1.1%) | 2.2% vs 12.6% |

## Walk-forward gated, original 3 (production)

| Step | Gated trades | Mean R | Strategy CAGR | Benchmark CAGR (same window) | Max DD | Benchmark max DD | Excess vs TRI per year (95% CI) | 2023+ holdout CAGR vs TRI |
|---|---|---|---|---|---|---|---|---|
| As published (price-index benchmark) | 1548 | +0.010 | 0.6% | 12.1% | -17.8% | -18.8% | -11.8% (-22.5% to -2.2%) | 2.8% vs 11.3% |
| + Nifty 500 Total Return benchmark | 1548 | +0.010 | 0.6% | 13.4% | -17.8% | -18.6% | -13.0% (-23.5% to -3.2%) | 2.8% vs 12.6% |
| + point-in-time eligibility proxy | 1547 | +0.011 | 0.7% | 13.4% | -17.8% | -18.6% | -12.9% (-23.5% to -3.2%) | 3.0% vs 12.6% |
| + liquidity-tiered slippage (corrected baseline) | 1446 | +0.003 | 0.9% | 13.7% | -13.8% | -18.6% | -13.1% (-23.0% to -2.6%) | 4.7% vs 12.6% |
| S3 under 2x costs | 144 | -0.277 | -3.1% | 12.5% | -17.6% | -18.6% | -16.3% (-28.5% to -4.7%) | -2.5% vs 12.6% |

## Multiple-testing control (corrected trades, 9 candidates, weekly block bootstrap)

| Strategy | n | Mean R | 2023+ mean R | Family-wise adjusted p |
|---|---|---|---|---|
| BREAKOUT | 2432 | +0.044 | +0.099 | 0.470 |
| PULLBACK | 664 | +0.002 | -0.021 | 0.965 |
| REVERSAL | 102 | -0.156 | -0.131 | 1.000 |
| RS_ROTATION | 359 | +0.089 | +0.203 | 0.439 |
| MOM_CONT | 5643 | +0.056 | +0.110 | 0.206 |
| VCP | 98 | +0.141 | +0.418 | 0.534 |
| DIP_RSI2 | 6059 | -0.063 | -0.008 | 1.000 |
| LEADER_PULLBACK | 3038 | +0.059 | +0.151 | 0.464 |
| SECTOR_ROTATION | 1798 | +0.030 | +0.010 | 0.774 |

## Limits

- Historical Nifty 500 membership is not available from free sources; the screen above is a point-in-time PROXY (seasoning + liquidity), not membership.
- Delisted / dropped-out stocks have no prices here, so survivorship bias is reduced, not removed. Results are therefore still optimistic.
- Prices are an unofficial Yahoo feed (adjusted). Traded value uses raw close x volume.
- Strategy cash earns 0%; the TRI is fully invested. A cash-adjusted comparison would improve the strategy by at most the idle-cash yield.
- Slippage tiers are assumptions chosen before looking at results; the 2x stress shows sensitivity to them.
