# Research-intelligence layer: methodology, data rights and limits

Created and owned by Deepanshu. © 2026 Deepanshu. All rights reserved.

## What this layer is
A PRIVATE add-on that runs on your computer (`START_PRIVATE_RESEARCH.bat` / `.command`, then open http://127.0.0.1:8765/ — the same dashboard plus a Broker Research tab, stock-page panels and Top-3 panels; private data is read from the local private store and never published). It imports Screener and
Trendlyne exports and broker reports you downloaded yourself, reads public news/announcement feeds, and shows six separate scores per stock.
It does not touch the trading engine, strategy rules, thresholds, Top-3 selection, risk filters, ledger, hourly monitor or the public page layout.

## Data separation (mandatory)
| Layer | Where | Contains |
|---|---|---|
| PUBLIC | `docs/`, the published Artifact, the source ZIP | independently calculated research, public market data, news **links** with our own automated labels, links out to Trendlyne / Screener / Moneycontrol / brokers |
| PRIVATE | `private/` (git-ignored, excluded from the ZIP, never published) | your uploaded exports, broker reports, extracted fields, summaries, scores built from them, import history |

Enforced by: the private server binds to 127.0.0.1 only and rejects other Host/Origin headers; `qt/package.py` skips `private/` and refuses to
build a ZIP that contains it; the publish step only uploads named public files; tests plant a canary string in sample private files and fail
if it appears in any public file, the ZIP file list, or any public server response.
No browser scraping, stored cookies or password collection is used for any subscription account. No paid plan, API or hosting is used.

## Rights flags (need your decision, nothing was implemented around them)
* **Trendlyne / Screener / broker reports:** a personal subscription is not a redistribution licence. Nothing derived from them is published. If you
  want any of it on the public page you need written permission or an official redistribution licence first.
* **News:** none of the feeds' terms was verified to allow republishing headlines or excerpts, so public output is link-only plus our own labels.
  Economic Times' feed carries an all-rights-reserved notice. Moneycontrol's feed currently returns items from April 2024, so it is ignored as stale.
  NSE and SEBI items are treated as link-only until their reuse terms are confirmed.
* **Screener has no general API;** only CSV/Excel exports you create are imported.

## Provenance
Every imported metric row stores: provider, original file name and hash, the date the data describes, import timestamp, field, permitted use,
and a staleness status computed when read. Imports are append-only: re-importing never overwrites or deletes earlier rows; an identical file is rejected as a duplicate.

## Staleness rules
Broker call: FRESH <= 30 days, AGING 31-90, STALE > 90 (listed, never scored, never called current). No readable report date: treated as not current.
Financial ratios: annual stale after ~15 months, quarterly after ~5 months from the stated period/result date. Screener screen exports do not state the period:
without an as-of date or a result-date column the ratio is `PERIOD_UNKNOWN` and is never presented as current. Price-type fields (PE, PB, DVM, consensus) are
dated snapshots, stale after 5 days. Annual data is never shown as current market data.

## The six scores (each 0-100, shown separately)
* **A Technical** - the existing engine score, unchanged.
* **B Fundamental quality** - 100 x tests passed / tests available, from fixed tests: sales growth >= 15%, profit growth >= 15%, EPS growth >= 10%, ROE >= 15%, ROCE >= 15%,
  operating margin >= 15%, debt/equity <= 0.5, interest cover >= 4x (the last two skipped for Financial Services), operating cash flow > 0, free cash flow > 0, promoter pledge <= 5%.
  Missing data is excluded, not scored as a fail. Needs >= 4 tests. Labels (high growth, consistent compounder, improving/deteriorating profitability, strong balance sheet,
  cash-generative, excessively valued, high pledge) use the thresholds printed on the Methodology tab.
* **C Broker sentiment** - 50 + 50 x age-weighted mean of BUY/HOLD/SELL (+1/0/-1), weight = 1 - age/91. ONE vote per broker group (the latest rated report; brokerages under one parent, e.g. ICICI Direct and ICICI Securities, count once). Reports over 90 days old, superseded reports and unrated event notes are shown as history only. Upside is recomputed against the live price. Rating and target changes by the same broker group within 90 days are listed (upgrade, downgrade, target up, target cut), as are disagreements (BUY vs SELL, wide target range). On the Top 3 these appear as highlights next to the engine's own levels; a broker BUY never changes rank, entry, stop, targets or status.
* **D Ownership trend** - 50 + 10 x (promoter + FII + DII change in percentage points), minus 10 if pledging rose.
* **E News/event risk** - rule-based on the last 14 days (higher = riskier). The labels are keyword rules, not verified facts.
* **F Evidence quality** - how much current supporting data exists (not whether the stock is good).

An informational weighted view (technical 35, fundamental 25, broker 10, ownership 10, news safety 10, evidence 10) shows each factor's contribution.
**These weights are not validated and are not used for selection.** Top-3 membership, order, entry, stop, targets, sizing and validation status come only from the existing engine.
Positive broker consensus cannot make a stock a validated BUY; it produces a note instead.

## Does it help? (measured before any weight changes)
`qt/research/oos.py` stores daily score snapshots and, once at least 6 snapshots are over 31 days old, measures each score's rank correlation with the following 21-session return.
Until then the verdict is `INSUFFICIENT_HISTORY` and the ranking is unchanged. Additional data is not assumed to improve returns.

## Limits
* Column names of real Screener/Trendlyne exports were matched by pattern and tested only on synthetic samples; the first real file may show unmapped columns in the import report: send that report and the mapping is adjusted.
* Broker PDF extraction is heuristic (text PDFs only; scanned PDFs need OCR). A narrative summary is not auto-written: structured fields and page-referenced excerpts (<= 35 words) are stored, and a written summary can be produced from the original on request.
* News mapping to a stock uses company names in the text; headlines naming several companies can be mapped to one. Labels are unverified.
