# Free automatic refresh - two routes (both cost nothing)

**Status: CREATED, NOT YET VERIFIED. The Claude scheduled task `Nifty 500 weekday refresh` (id trig_01KD3WqZmqznp3LmtBz1dK59) was created on 2026-12-19 for 14:27 Dubai time, Monday to Friday (cron `CRON_TZ=Asia/Dubai 27 14 * * 1-5`); its first run is Monday 2026-12-21 at 14:27 Dubai. An earlier attempt the same day was blocked by the platform's auto-mode check. No scheduled execution has completed yet, so automatic refresh is NOT confirmed working: treat the dashboard as manually refreshed until `data/refresh.json` shows a refresh time that the scheduled run produced.** Route A (GitHub Actions) has never run.

## Route A - GitHub Actions + GitHub Pages (file included: `.github/workflows/daily.yml`)
1. Create a public GitHub repository and push this folder to it (free).
2. Settings > Pages > "Deploy from a branch" > branch `main`, folder `/docs`.
3. The workflow runs weekdays 10:30 UTC (14:30 Dubai, 16:00 IST), runs the tests, runs `python -m qt.daily`, and commits `docs/` + `data/ledger.csv`.
4. Limits (honest): this workflow has NOT been executed on GitHub from here (no GitHub access in this session); only its YAML syntax and the commands it calls were checked. The Pages address is `https://<user>.github.io/<repo>/`, which is a different link from the Claude artifact link.

## Route B - Claude scheduled task, same artifact link (what the dry run proved)
A scheduled run starts in an empty environment, so it rebuilds from the artifact itself. The prompt to schedule (weekdays ~14:30 Dubai):

```
Refresh the public Nifty 500 dashboard (Claude artifact slug b5f78181-6c51-46f6-8e65-0cddf34a4720, title "Nifty 500 Quant Intelligence", URL https://claude.ai/artifact/PUGDBrWoU1Q3paJwRrctG7). Unattended run: do not ask questions; free services only; do NOT change any trading rule, indicator, threshold, validation requirement, probability restriction, selection weight, gap-stress limit or backtest assumption.
1. Bootstrap: get_artifact, then read_file ["source/nifty500-qt-src.zip.b64.txt","state/ledger.csv","state/signal_versions.csv"]; base64-decode and unzip the source, cd nifty500-qt, pip install -r requirements.txt pytest --break-system-packages; copy state/ledger.csv and state/signal_versions.csv into data/.
2. python -W ignore -m pytest tests -q --ignore=tests/test_ui.py - on any failure stop, publish nothing, report it.
3. python -W ignore -m qt.daily (about 8 minutes). Non-zero exit leaves the old site untouched (NO_DATA, <90% ingest, any failure). Retry once, then stop WITHOUT publishing.
4. Check docs/data/refresh.json: SUCCESS, ingested_ok >= 450, ledger_chain_ok true, no duplicate (symbol, setup, asof_date) ledger rows.
5. publish_files to the SAME slug (base_version from get_artifact, shared_live "public", artifact_title "Nifty 500 Quant Intelligence"): all docs/ files, data/ledger.csv as state/ledger.csv, data/signal_versions.csv as state/signal_versions.csv, a fresh source archive (python -m qt.package /tmp/src.zip --src; base64 -w0) as source/nifty500-qt-src.zip.b64.txt. Never publish partial data.
6. Verify the public URL returns HTTP 200 without login.
7. Report timestamp, data as-of date, x/500 ingested, verdict, validated trades, top research candidates (stop distance and gap-stress %), new ledger rows, chain status, duplicates, published version, URL status. Never claim success unless steps 3-6 passed.
```

Also restore `state/signal_versions.csv` to `data/signal_versions.csv` (append-only record of signal versions) before running, and publish it back with the ledger.

## Behaviour on failure (both routes)
`qt.daily` aborts with a clear message (NO_DATA, <90% ingested, provider down) and writes `docs/data/refresh.json` only on full success, so the last good site stays online and its "last refresh" stamp stays honest.

## Hourly intraday refresh (added 2026-12-21) - STATUS: BUILT, DEMONSTRATED AFTER THE CLOSE ONLY, SCHEDULE **NOT ACTIVATED**
Engine: `python -W ignore -m qt.intraday` (about 85 s warm; a cold scheduled session adds a ~1 min dependency install). Gate: weekday, 09:15-15:35 IST, and the Nifty 50 feed must carry a bar dated today (holiday-safe without a hard-coded list). Outside that it exits "SKIPPED" and publishes nothing.
Proposed cron (NOT created): `CRON_TZ=Asia/Kolkata 25 10,11,12,13,14,15 * * 1-5` (about 10 minutes after each 60-minute NSE candle completes). It is only to be created after one successful run DURING market hours shows 500/500 scanned, a sane quote age and an unchanged ledger. Tomorrow's first session is the earliest possible proof.
Publishes only: `docs/data/live.json`, `docs/index.html` (unchanged), `state/intraday_log.csv`. Never `state/ledger.csv`, never `state/signal_versions.csv`.
The end-of-day task (14:27 Dubai, above) stays separate: it confirms the daily candles, re-ingests (overwriting today's provisional bar), and is the only writer of the ledger.

### Record separation (2026-12-21)
`data/intraday_log.csv` holds LIVE hourly records only and is the only file forward-performance statistics may read. `data/intraday_demo_log.csv` holds DEMO_AFTER_CLOSE records and is never used for statistics. Each row carries a `mode` column; `live.json` carries `used_for_statistics`.

### Hourly task prompt (prepared, NOT created; create only after one LIVE run passes)
```
Hourly intraday refresh of the public Nifty 500 dashboard (slug b5f78181-6c51-46f6-8e65-0cddf34a4720, title "Nifty 500 Quant Intelligence"). Unattended; free services only; change no rule, threshold, validation or risk control.
1. get_artifact; read_file source/nifty500-qt-src.zip.b64.txt, state/ledger.csv, state/signal_versions.csv, state/intraday_log.csv. Decode+unzip, pip install -r requirements.txt pytest --break-system-packages, copy state files into data/ (state/intraday_log.csv -> data/intraday_log.csv). If a state file is absent, stop.
2. python -W ignore -m pytest tests -q --ignore=tests/test_ui.py ; on failure stop.
3. python -W ignore -m qt.intraday . If it prints status SKIPPED (closed/holiday) report that and publish NOTHING. Never use --demo.
4. Require docs/data/live.json mode LIVE, daily_ok >= 475, hourly_with_today_bars reported, ledger.csv and signal_versions.csv byte-identical to the downloaded copies.
5. publish_files (same slug, base_version from a fresh get_artifact, shared_live public, artifact_title as above) ONLY docs/data/live.json, docs/data/live_top3.json and state/intraday_log.csv. Never the ledger.
6. Verify HTTP 200 unauthenticated; report counts, freshness and published version.
```

### Live proof procedure (Tue 22 Dec 2026, after the 10:15 IST candle)
1. `python -W ignore -m qt.intraday` (no --demo). 2. `python -m qt.verify_live /tmp/ledger_before.csv /tmp/sv_before.csv` must print ALL PASS (mode LIVE, >=475 current-session hourly, >=475 quotes within 20 min by the provider's own timestamps, no duplicate log rows, ledger and signal versions byte-identical). 3. Only then publish docs/data/live.json + docs/data/live_top3.json + state/intraday_log.csv to the same slug and create the hourly schedule. Any FAIL: no schedule, report the numbers.

### Status (22 Dec 2026)
- First LIVE run 10:25 IST: verify_live ALL PASS (500/500 daily, 498 current-session hourly, quotes median 0.6 min, max 4.4 min). Published to the same slug (version 1797915415-749b).
- Weekday hourly task created: trig_016tChptMLdqvd8VdTX1pEW3, CRON_TZ=Asia/Kolkata 25 10,11,12,13,14,15 * * 1-5. First scheduled fire: 11:25 IST. NOT yet verified as automatic operation: that needs one scheduled run to publish live data.
- End-of-day task trig_01KD3WqZmqznp3LmtBz1dK59: fired 21 Dec 14:27 Dubai but no run record exists and it published nothing; the 21 Dec end-of-day run was done manually.
