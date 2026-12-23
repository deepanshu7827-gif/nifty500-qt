# Nifty 500 Quant Intelligence

A long-only, end-of-day, cash-equity swing research platform for the Nifty 500. It is allowed to say **NO TRADE** and, at the time of writing, does.

Quick start (clean install, Python 3.12+)
```
pip install -r requirements.txt pytest
python -W ignore -m pytest tests -q        # no market data needed; uses a synthetic market inside the tests
python -W ignore -m qt.daily               # ingest 500 stocks (~6 min), research, scan, export to docs/
python -m http.server -d docs 8800         # then open http://localhost:8800
```
If the database is empty or the data provider returns nothing, the pipeline stops with a clear **NO_DATA** message (exit code 2), the API answers HTTP 503 `{"state":"NO_DATA"}`, and the page shows a NO_DATA card. Nothing is guessed.

Automatic refresh: see `SCHEDULED_TASK.md` (GitHub Actions workflow included; Claude scheduled-task route documented). The recurring schedule is not activated until the owner approves.

## What the dashboard tells you first (Opportunities tab)
1. **A - Top trading opportunities:** at most 3, validated strategies only. Today: NO VALIDATED TRADES.
2. **B - Top research / paper candidates:** at most 3, zero allocation, with full entry/stop/targets, downside %, gap-risk warning, failed validation tests.
3. **Wide stop-loss / research:** names whose structural stop is farther than the limit (default 5%, editable in the page). Stops are never tightened to fit.
4. **E - Portfolio risk and the capital calculator:** enter capital, risk per trade (0.5%), aggregate risk (1.5%), position cap (10%), stop limit (5%). Quantity = floor(permitted risk / (entry - stop)).
5. **Top 1 / 2 / 3 point-in-time backtest** and the usual legacy lists, screener (all 500), strategy leaderboard, accuracy tracker (append-only ledger; signal versions in `data/signal_versions.csv`).

Selection rules and weights: **selection-v2** (`SELECTION_PREREG_V2.md` / `qt/selection_v2.py`) = selection-v1 (`SELECTION_PREREG.md` / `qt/selection.py`, preserved) plus two risk controls, both pinned by tests (changing them requires a new version):
- **Gap-stress filter:** gap stress = max(structural stop distance, worst overnight gap of the last 250 sessions) + 0.2% costs. Above 5% of entry (configurable) the stock leaves the preferred shortlist and is shown under "HIGH GAP-RISK / EXCLUDED". Stops are never tightened to pass either the 5% stop filter or this one. Gap stress is an estimate from the stock's own history, not a maximum possible loss.
- **Gap-aware sizing** (Python `qt/top3.py` and browser `web/portfolio.js`, with parity tests): quantity = floor(permitted risk / max(entry - stop, entry x gap stress)); the 0.5% per-position and 1.5% aggregate limits are enforced on the stressed risk.
- **Returns:** headline CAGR credits **0% on idle cash** (trading only). 6% cash is an optional, labelled assumption.
- A data-quality screen (`qt/corp_actions.py`) excludes backtest events overlapping unadjusted stock splits in the free price feed (disclosed as post-hoc in SELECTION_PREREG_V2.md, Addendum A).
Full results: `STRATEGY_REPORT.md` (generated from the JSON outputs).
Segments: cash swing is the only active engine. Intraday, futures and options are marked UNAVAILABLE on screen because free data cannot support them (see `STRATEGY_REPORT.md` section 4). The options tab is a teaching illustration, never a recommendation.

Design rules
- No fabricated data. Prices = unofficial Yahoo feed (EOD, delayed). Every screen shows data quality + as-of date.
- Setup rules and trade-plan parameters (stop = swing low/ATR clamp 1-3 ATR; targets 1.5R/2.5R/4R; 20-session max) were fixed before testing.
- Backtest: next-open entry, gap handling, stop-before-target in ambiguous bars, 0.11%+0.10% per side costs, weekly-block bootstrap CIs, walk-forward gating.
- Nine setups are tested (BREAKOUT, PULLBACK, REVERSAL + RS_ROTATION, MOM_CONT, VCP, DIP_RSI2, LEADER_PULLBACK, SECTOR_ROTATION; rules fixed in PREREGISTRATION.md before testing).
- VALIDATED requires all six pre-registered tests (evidence tier n>=60 / bootstrap lower bound > +0.05R / PF>1.1 / positive last 3y; discovery and holdout both positive; family-wise p<0.05 over 9 trials; beats random-entry placebo; year consistency; positive at 2x costs). Only VALIDATED setups can be actionable or get a position size. RESEARCH = positive net R and >=1 test passed: paper-logged, 0% allocation. MONITOR = shown in Screener/Stock pages only.
- Probabilities: target-hit probabilities come from a walk-forward logistic model and are shown per signal only if that model's out-of-sample calibration test passes in the current refresh. T1 currently FAILS, so T1 shows only the pooled setup rate labelled UNCALIBRATED. Probability of reaching a target is not probability of profit; net expectancy and P(profit) are separate and also gated.
- Ledger (table recs) is append-only and hash-chained; outcomes are replayed with the backtest simulator. Tampering is detected.
Known limits: survivorship bias (today's constituents), price index not TRI (a TRI CSV at data/nifty500_tri.csv is used if present), unofficial Yahoo data that is revised between pulls, no live/F&O/intraday data.

Hosting: the live copy is a Claude artifact (free with an existing plan). `docs/` is a complete static site that also works on any free static host.


## Methodology corrections (v2)
- All 500 constituents are kept; names with too little or stale history are flagged (SHORT_HISTORY / STALE / NO_DATA) and have signals disabled.
- Backtest uses complete trades only; trades still open at the data end are censored and excluded; unfilled orders are counted separately.
- Targets are re-anchored on the actual fill: T = fill + k x (fill - stop), k = 1.5 / 2.5 / 4.0. Stops and time exits carry slippage; targets are limit orders.
- Setup-level hit rates are checked walk-forward out-of-sample; stock-specific target probabilities are shown only where the model's OOS calibration passes (see above).
- Portfolio limits (positions, per-position, sector, gross exposure, liquidity) are enforced in Python and in the browser (web/portfolio.js), with parity tests.
- Benchmark: the price index ^CRSLDX (labelled as such); a niftyindices.com TRI CSV at data/nifty500_tri.csv is used if present. Index CAGRs are always computed over the same window as the portfolio they are compared with.
- Intraday, futures and options-chain analysis are NOT implemented. The options tab is a Black-Scholes illustration only.

## Tests
`python -W ignore -m pytest tests -q` runs **261 tests** (+11 browser tests when playwright is installed) from a clean install with no downloaded data (indicators, execution, backtest, calibration, portfolio incl. JS parity via node, ledger hash chain, benchmark reconciliation, universe coverage, NO TRADE guards, NO_DATA handling, pinned rule hashes, workflow/README consistency). Browser UI tests need `playwright` and are skipped if it is absent; the node parity test is skipped without node.

## Data frequency (read this before trusting any "live" label)
* **Hosted public page:** hourly scan of all 500 stocks during NSE hours (scheduled task), plus the end-of-day confirmation. It is NOT second-by-second: the hosted page cannot hold a streaming connection and its network access is restricted.
* **Optional free local monitor:** `pip install websockets`, then `python -m qt.stream` and open `http://127.0.0.1:8800/live.html`. It subscribes to the provider's unofficial streaming feed for the 500 stocks plus Nifty 50/500, shows per-stock provider timestamp, age and freshness (LIVE / DELAYED / STALE / NO DATA), counts genuine updates in the last 1/10/60 s, reconnects automatically, and appends state changes to `data/alerts_log.csv`. Ticks have NOT yet been verified during a market session; until they are, treat it as unproven. Original entry/stop/targets are never rewritten.

© 2026 Deepanshu. All rights reserved. Created and owned by Deepanshu.

## Second-by-second monitor (verified 22 Dec 2026)
Double-click `START_LIVE_MONITOR.bat` (Windows) or `START_LIVE_MONITOR.command` (Mac/Linux) during NSE hours (09:15-15:30 IST). It opens http://127.0.0.1:8800/live.html with live ticks from the free, unofficial Yahoo feed. Verified in a 40-second test at 10:29 IST: 812 ticks from 92 of 502 symbols, with provider timestamps. Illiquid stocks tick rarely, so they will not move every second. This runs on your computer only; the public Claude page cannot stream.

## Private research layer (Trendlyne, Screener, broker reports, news)
Runs on your own computer only: `START_PRIVATE_RESEARCH.bat` (Windows) or `START_PRIVATE_RESEARCH.command` (Mac/Linux), `python -m qt.server --private`, then open http://127.0.0.1:8765/ — the same dashboard plus a Broker Research tab, stock-page panels and Top-3 panels; private data is read from the local private store and never published.
Import Screener CSV/Excel, Trendlyne Excel and broker PDF/HTML you downloaded yourself; get six separate scores per stock, Top-3 enrichment with conflict warnings, and
a private news view. Your files are stored in `private/` (git-ignored, excluded from the ZIP, never published). The trading engine, Top-3 rules and public page are unchanged.
Full method, rights flags and limits: `METHODOLOGY_RESEARCH.md`. Synthetic sample files for a dry run: `tests/samples/`.

### Moving your private Trendlyne broker research to your own computer
The source ZIP never contains broker data. Your reports, extracted fields, original-report links and download log live in `private/research.sqlite`. To carry them to your own machine, use the separate private bundle (for your own use under your Trendlyne subscription; never publish or share it):

    python -m qt.research.vault import TrendlyneBrokerResearch_PRIVATE.json    # on your computer, after unzipping the source
    python -m qt.research.vault extract-dir                                      # (re)load private/extractions/TL*.json records
    python -m qt.research.vault status                                           # per-stock coverage and today's / this month's report-open count
    python -m qt.research.vault export                                           # make a fresh bundle from your private database

The bundle carries a checksum (an altered file is refused), import is repeatable (nothing is duplicated and a shallower read never replaces a deeper one) and `qt.package` refuses any ZIP that would contain private data. Original-report links open in your own signed-in Trendlyne session. Report opens are logged against Trendlyne's 70-a-day / 300-a-month limits (a 5-report buffer is kept below the daily cap).
