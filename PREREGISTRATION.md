# Pre-registration: strategy research round 2 (written BEFORE any candidate was backtested)

Date written: 2026-12-19. Purpose: stop the research from becoming a search for whatever happened to work in 2018-2026.
Everything below is fixed in advance. Results are reported for **every** candidate, including failures. No rule or
parameter may be changed after seeing results; a bug fix is allowed only if it is logged in the report as a bug fix.

## 1. Universe, data, execution (identical for all candidates, including the 3 existing setups)
- All Nifty 500 constituents with >= 260 daily bars (flagged names excluded exactly as today), EOD adjusted data, entries from 2018-01-01.
- Signal on the close of day i -> market buy at the next open (no fill if it gaps above the buy range or through the stop).
- Stop, targets (fill + k x R, k = 1.5/2.5/4.0, scale out 1/3 each), breakeven/T1 stop moves, 20-session time exit, costs
  (0.11%/side) and slippage (0.10%/side) are the engine used for the existing model. Unchanged. No candidate gets its own exit.
- Trades are counted only when regime-on (index > 50d & 200d SMA and breadth > 40%), as for the existing setups.
  Regime-off trades are reported separately as a diagnostic only.
- One open signal per stock per setup (10-bar block), complete trades only; censored (still open) trades excluded.

## 2. Candidates (long-only, fixed canonical parameters, none tuned). Trials counted: 9
Existing (unchanged rules): BREAKOUT, PULLBACK, REVERSAL.
New (all also require `liquid` = price >= 50, 20d median turnover >= 5 cr, >= 260 bars; and ATR% <= 6):
- RS_ROTATION: stage-2 uptrend (close > SMA50 > SMA200, SMA200 slope > 0); rs_rank >= 0.90 today AND rs_rank <= 0.75 ten bars ago (a stock newly rotating into leadership).
- MOM_CONT (momentum continuation): stage-2 uptrend; rs_rank >= 0.80; within 10% of the 252-day high; 5-day return in (0, +8%); close > SMA20; ADX14 >= 20.
- VCP (volatility-contraction breakout): stage-2 uptrend; rs_rank >= 0.60; Bollinger-width squeeze (width <= 20th pct of its 120-day range) on at least one of the previous 5 bars; ATR14 <= 0.8 x its 60-bar average; close > prior 20-day high; volume >= 1.2 x 20-day average; close in the top 40% of the day's range.
- DIP_RSI2 (oversold dip in an uptrend): close > SMA200 and SMA50 > SMA200; rs_rank >= 0.50; RSI(2, Wilder) < 10.
- LEADER_PULLBACK (trend pullback in leaders): stage-2 uptrend; rs_rank >= 0.80; 3-day return <= -3%; close > SMA50; close >= EMA21 - 1 ATR.
- SECTOR_ROTATION: stage-2 uptrend; the stock's sector is in the top 3 of 20 by 21-day-smoothed average rs_rank; stock rs_rank >= 0.70; close >= 97% of its 20-day high; volume >= 1.0 x 20-day average.
Not tested: anything not listed here. An earlier 16-variant exploration (2018-2022) also exists and is counted in the multiple-testing discussion.

## 3. Evaluation protocol (same for all 9)
1. Net R per trade (after costs), mean, win rate, profit factor, median, block-bootstrap (weekly blocks) intervals.
2. Periods: discovery = entries before 2023-01-01; holdout = entries from 2023-01-01. By calendar year and by regime (ON/OFF).
3. Existing evidence tier function, unchanged (n >= 60, 10th-percentile lower bound of mean R > +0.05, PF > 1.10, last-3-year mean R > 0).
4. Placebo control: random liquid regime-on entries through the same engine (8 seeds); report each candidate minus placebo with a weekly-block 95% interval.
5. Cost sensitivity: net R at 1x, 2x and 3x the base fees AND slippage.
6. Family-wise test: joint weekly-block bootstrap "reality check" over all 9 trials for the maximum standardised mean net R (null: no candidate has positive mean). A candidate is "significant" only if its family-wise p < 0.05.
7. Walk-forward portfolio (existing gate + limits: 8 positions, 10% per position, 30% per sector, 100% gross, 0.75% risk) per candidate: CAGR, volatility, Sharpe, max drawdown, exposure.

## 4. Promotion bar (candidate may be considered for the Opportunities page ONLY if ALL hold)
- P1 existing VALIDATED tier on the full sample.
- P2 discovery mean net R > 0 AND holdout mean net R > 0 AND holdout 10th-percentile lower bound > 0.
- P3 family-wise reality-check p < 0.05 across the 9 trials.
- P4 candidate-minus-placebo 95% interval excludes zero (lower bound > 0).
- P5 consistency: mean net R > 0 in at least 60% of calendar years with n >= 30, and no such year worse than -0.30R.
- P6 mean net R still > 0 at 2x costs.
Failing any one means the candidate stays research-only. The validation standard is NOT to be relaxed to obtain a pass. If no candidate qualifies the verdict is NO TRADE.

## 5. Probability engine test (separate, pre-registered)
Walk-forward conditional model (regularised logistic regression on signal-day features: rs_rank, ATR%, volume ratio, close location, ADX, 21-day return,
distance from 252-day high, RSI14, stop distance %, market breadth, setup indicator), re-fit each quarter on trades CLOSED before the quarter starts, scored on that quarter's entries.
Target-specific probabilities for T1/T2/T3 may be displayed only if, out of sample, (a) Brier skill vs the walk-forward base rate is > 0 with the weekly-block 95% interval excluding 0,
and (b) the calibration slope is within 0.8-1.2. Otherwise only labelled setup-level base rates are shown.
