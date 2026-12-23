"""Scheduled hourly refresh runner with stage logging, a heartbeat and an honest last_success.
  python -m qt.scheduled_refresh start                 write status/heartbeat.json (+ log) FIRST, so a run that dies later is still visible
  python -m qt.scheduled_refresh run                   environment -> bootstrap check -> tests -> fetch -> scan -> risk filter -> live file -> verify; stages go to out/logs/refresh_run.log
  python -m qt.scheduled_refresh finalize --version V --http 200   ONLY after publish_files succeeded and the public URL answered; writes status/last_success.json
Nothing here changes a trading rule, threshold, validation test or risk limit. last_success is never written by `run`: only `finalize`, after publication.
Every status file is public-safe (timestamps, counts, hashes, error text); no credentials or private data are ever written here."""
import sys, os, json, time, hashlib, platform, subprocess, shutil, datetime as dt, re, argparse
from pathlib import Path
from . import config as C

OUT = C.ROOT / "out"; ST = OUT / "status"; LG = OUT / "logs"; LOGF = LG / "refresh_run.log"; RUNJ = ST / "run_result.json"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
STAGES = ["START", "ENV", "BOOTSTRAP", "TESTS", "FETCH", "SCAN", "RISK", "LIVE_FILE", "VERIFY", "READY_TO_PUBLISH"]


def now(): return dt.datetime.now(dt.timezone.utc)
def stamp(t=None): t = t or now(); return dict(utc=t.strftime("%Y-%m-%dT%H:%M:%SZ"), ist=t.astimezone(IST).strftime("%Y-%m-%d %H:%M:%S IST"))
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def wj(p, o): Path(p).parent.mkdir(parents=True, exist_ok=True); Path(p).write_text(json.dumps(o, indent=1, default=str))


def log(stage, msg, **kv):
    LG.mkdir(parents=True, exist_ok=True); s = stamp()
    line = f"{s['utc']} [{stage}] {msg}" + ("  " + json.dumps(kv, default=str) if kv else "")
    with open(LOGF, "a") as f: f.write(line + "\n")
    print(line, flush=True)


def run_id():
    p = ST / "heartbeat.json"
    return json.loads(p.read_text())["run_id"] if p.exists() else "no-heartbeat"


def start():
    t = now(); rid = t.strftime("%Y%m%dT%H%M%SZ")
    LG.mkdir(parents=True, exist_ok=True)
    if LOGF.exists(): LOGF.unlink()
    wj(ST / "heartbeat.json", dict(run_id=rid, started=stamp(t), stage="START", note="written at the very start of the run, before any work; if last_success is older than this, the run did not publish"))
    log("START", f"scheduled refresh started run_id={rid}", cwd=os.getcwd())


def fail(stage, err, **kv):
    log(stage, f"FAILED: {err}", **kv)
    wj(RUNJ, dict(run_id=run_id(), status="FAILED", failed_stage=stage, error=str(err)[:1500], finished=stamp(), **kv))
    sys.exit(f"FAILED at {stage}: {err}")


def tests_gate():
    """Integrity tests that do not need a built docs/ folder. Tests that read built outputs skip (and are COUNTED as skipped, never hidden)."""
    r = subprocess.run([sys.executable, "-W", "ignore", "-m", "pytest", "tests", "-q", "--ignore=tests/test_ui.py", "-p", "no:cacheprovider"], capture_output=True, text=True, cwd=C.ROOT, timeout=900)
    tail = r.stdout.strip().splitlines()[-1] if r.stdout.strip() else ""
    n = {k: int(v) for v, k in re.findall(r"(\d+) (passed|failed|skipped|error)", tail)}
    return r.returncode, n, tail, r.stdout[-1500:]


def run():
    t0 = time.time(); ST.mkdir(parents=True, exist_ok=True)
    if not (ST / "heartbeat.json").exists(): start()
    try:
        import pandas, numpy, requests
        log("ENV", "environment", python=sys.version.split()[0], platform=platform.platform(), cwd=os.getcwd(), root=str(C.ROOT), pandas=pandas.__version__, numpy=numpy.__version__,
            requests=requests.__version__, disk_free_mb=int(shutil.disk_usage(C.ROOT).free / 1e6), writable=os.access(C.ROOT, os.W_OK), tz=time.tzname)
    except Exception as e: fail("ENV", f"dependency import failed: {e!r}")
    need = [C.ROOT / "data" / n for n in ("ledger.csv", "signal_versions.csv", "intraday_log.csv", "ind_nifty500list.csv")]
    miss = [str(p.name) for p in need if not p.exists()]
    if miss: fail("BOOTSTRAP", f"state files missing: {miss}")
    led0 = {p.name: sha(p) for p in need[:2]}; log("BOOTSTRAP", "state files present", ledger_sha=led0["ledger.csv"][:16], versions_sha=led0["signal_versions.csv"][:16])
    code, n, tail, out = tests_gate()
    log("TESTS", tail or "no pytest summary", exit=code, **n)
    if code != 0 or n.get("failed", 0) or n.get("error", 0): fail("TESTS", f"test gate failed: {tail}", tests=n, output_tail=out)
    log("TESTS", f"{n.get('skipped', 0)} tests skipped because they read built docs/ outputs (they run in the daily full build)")
    p = subprocess.Popen([sys.executable, "-W", "ignore", "-m", "qt.intraday", "."], cwd=C.ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    lines = []; tfetch = time.time()
    try:
        for ln in p.stdout:
            ln = ln.rstrip(); lines.append(ln)
            if ln.startswith("done tf=") or ln.startswith("{") or "Error" in ln or "Traceback" in ln: log("FETCH", ln[:400])
            if time.time() - tfetch > 1200: p.kill(); fail("FETCH", "timeout after 1200s")
        p.wait()
    except SystemExit: raise
    except Exception as e: p.kill(); fail("FETCH", repr(e))
    if p.returncode != 0: fail("FETCH", f"qt.intraday exit {p.returncode}: {' | '.join(lines[-4:])[:600]}")
    last = next((l for l in reversed(lines) if l.startswith("{")), "")
    try: info = json.loads(last.split(" log_rows")[0])
    except Exception: fail("SCAN", f"no result line from qt.intraday: {lines[-3:]}")
    if info.get("status") == "SKIPPED":
        log("SCAN", f"market closed/holiday, nothing to publish: {info.get('reason')}"); wj(RUNJ, dict(run_id=run_id(), status="SKIPPED", reason=info.get("reason"), finished=stamp())); return
    log("SCAN", "technical scan complete", scanned=info["scanned"], signal_eligible=info["signal_eligible"], hourly_ok=info["hourly_ok"], daily_ok=info["daily_ok"])
    log("RISK", "risk filters / Top-3 selection complete", verdict=info["verdict"], counts=info.get("counts"))
    live = C.ROOT / "docs" / "data" / "live.json"; top = live.parent / "live_top3.json"
    if info.get("mode") != "LIVE": fail("LIVE_FILE", f"mode is {info.get('mode')}, not LIVE")
    if info["daily_ok"] < 475: fail("LIVE_FILE", f"daily_ok {info['daily_ok']} < 475")
    if not live.exists() or not top.exists(): fail("LIVE_FILE", "live.json / live_top3.json were not written")
    log("LIVE_FILE", "live file generated", refreshed_at_ist=info["refreshed_at_ist"], live_sha=sha(live)[:16], top3_sha=sha(top)[:16], bytes=live.stat().st_size)
    led1 = {p_.name: sha(p_) for p_ in need[:2]}
    if led1 != led0: fail("VERIFY", "ledger or signal_versions changed during an intraday run; refusing to publish")
    log("VERIFY", "ledger and signal_versions byte-identical; mode LIVE; daily_ok >= 475")
    out = OUT / "publish"; out.mkdir(parents=True, exist_ok=True)
    shutil.copy(live, out / "live.json"); shutil.copy(top, out / "live_top3.json"); shutil.copy(C.ROOT / "data" / "intraday_log.csv", out / "intraday_log.csv")
    res = dict(run_id=run_id(), status="READY_TO_PUBLISH", finished=stamp(), refreshed_at_ist=info["refreshed_at_ist"], securities_updated=info["daily_ok"], scanned=info["scanned"], verdict=info["verdict"],
               live_sha256=sha(out / "live.json"), duration_s=round(time.time() - t0, 1), note="last_success is NOT written yet: it is written only by `finalize` after publication is verified")
    wj(RUNJ, res); log("READY_TO_PUBLISH", "files staged in out/publish; publish them, then run finalize", **{k: res[k] for k in ("refreshed_at_ist", "securities_updated", "verdict", "duration_s")})


def finalize(version, http, by="manual"):
    r = json.loads(RUNJ.read_text()) if RUNJ.exists() else {}
    if r.get("status") != "READY_TO_PUBLISH": sys.exit(f"refusing to write last_success: run status is {r.get('status')}")
    if int(http) != 200: sys.exit(f"refusing to write last_success: public URL answered {http}")
    s = stamp(); ok = dict(run_id=r["run_id"], run_by=by, published=s, published_version=version, public_http=int(http), refreshed_at_ist=r["refreshed_at_ist"], securities_updated=r["securities_updated"],
                           verdict=r["verdict"], live_sha256=r["live_sha256"])
    wj(ST / "last_success.json", ok); r["status"] = "PUBLISHED"; r["published_version"] = version; wj(RUNJ, r)
    log("PUBLISHED", f"publication verified, version {version}, http {http}, run_by={by}"); print(json.dumps(ok))


if __name__ == "__main__":
    a = argparse.ArgumentParser(); a.add_argument("cmd", choices=["start", "run", "finalize"]); a.add_argument("--version"); a.add_argument("--http"); a.add_argument("--by", default="manual", choices=["manual", "scheduled"])
    g = a.parse_args()
    {"start": start, "run": run}.get(g.cmd, lambda: finalize(g.version, g.http, g.by))()
