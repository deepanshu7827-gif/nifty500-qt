# Selection methodology - pre-registration (selection-v1)

Written and fingerprinted BEFORE any top-1 / top-2 / top-3 portfolio backtest was run. The rules live in `qt/selection.py`; its sha256 is pinned in
`tests/test_selection.py`. Changing any number requires a new version (selection-v2) and a new pre-registration. Weights are never edited to improve results.

## Hard filters (a stock failing any is not eligible for the preferred shortlist)
1. Setup must be VALIDATED (live: all six promotion tests passed). Backtest proxy: point-in-time gate - using only trades CLOSED before the decision date, the setup has n >= 60, mean net R > +0.05, profit factor > 1.10. (The six-test promotion needs a holdout and cannot be recomputed at every historical date; the proxy is stated, not hidden.)
2. Market regime ON (Nifty 500 above 50d and 200d average and breadth > 40%).
3. Entry-to-stop distance <= 5% (configurable). The stop is the structural stop (swing low / ATR clamp, 1-3 ATR) and is never tightened to pass. Stocks above the limit go to a separate WIDE STOP-LOSS / RESEARCH list.
4. 20-day median traded value >= 10 crore; ATR <= 5% of price.
5. Fresh data (last bar = market date), >= 260 bars.

## Ranking score (0-100), fixed weights
| Input | Points | Normalisation (fixed) |
|---|---|---|
| Conservative expectancy (setup, net of costs) | 25 | clip(lower bound / 0.25R) |
| Profit factor (setup) | 15 | clip(PF - 1) |
| Win rate (setup) | 10 | clip((win - 35%) / 25%) |
| Relative strength rank vs Nifty 500 | 15 | rank 0-1 |
| Stop quality | 10 | 1 - stop% / limit |
| Sector strength (sector rank among sectors) | 10 | 1 - (rank-1)/(n-1) |
| Liquidity | 5 | log10(turnover / 10 cr) |
| Volatility | 5 | 1 - ATR% / 5 |
| Technical score | 5 | score / 100 |

Probabilities (T1, T2, T3, stop-first, profitable) are displayed with each pick but carry **0 points**: T1 and profit models fail out-of-sample calibration; a calibrated T2/T3 value is not available point-in-time for each historical signal.

## Selection
Greedy by score. Max 3 positions. Min score 40 (below it nothing is shown). Max 1 stock per sector among held + selected. Reject if 60-session return correlation with any held / selected stock > 0.70. Fewer than 3 (or none) is the normal outcome when fewer qualify.

## Sizing (defaults, all configurable)
Risk 0.5% of capital per trade; aggregate initial stop risk <= 1.5%; position <= 10% of capital; quantity = floor(permitted risk / (actual entry - stop)).

## Backtest protocol
Decision at each close using only information up to that close; entry at next open (same execution engine: gap/no-fill handling, 0.11% + 0.10% per side, stops, T1/T2/T3 in thirds, breakeven trailing, 20-bar exit). Portfolios A/B/C hold at most 1/2/3 stocks. Ablation: same filters, ranked by technical score alone. Costs 1x/2x/3x. Discovery < 2023, later period reported separately. Benchmarks: Nifty 500 price index, cash (assumed 6% p.a.), and an exposure-matched benchmark.

## Known limits (stated in advance)
Today's constituents (survivorship bias, no free point-in-time membership list); price index not TRI; the 2023+ period was already examined for strategy promotion in Research Round 2, so it is not an untouched holdout - the genuinely untouched test is forward performance from this date, recorded in the ledger.
