"""Builds the deliverable ZIP with an EXPLICIT include list and verifies it. (An earlier hand-made `zip -x '*/data/backtest.json'` also matched
docs/data/backtest.json and silently dropped the file the Accuracy tab needs.)   python -m qt.package [out.zip] [--src]"""
import sys, zipfile, pathlib
from . import config as C

ROOT = C.ROOT
CODE = ["qt", "tests", "web", "README.md", "PREREGISTRATION.md", "RESEARCH_ROUND2.md", "DRYRUN_LOG.txt", "requirements.txt", "SCHEDULED_TASK.md", "START_LIVE_MONITOR.bat", "START_LIVE_MONITOR.command", "START_PRIVATE_RESEARCH.bat", "START_PRIVATE_RESEARCH.command", "METHODOLOGY_RESEARCH.md", "SELECTION_PREREG.md", "SELECTION_PREREG_V2.md", "STRATEGY_REPORT.md", "PREREG_TECH_V3.md", "CORRECTED_BACKTEST.md", "TECH_V3_RESULTS.md", ".github", ".gitignore"]
DATA_FILES = ["data/intraday_log.csv", "data/intraday_demo_log.csv", "data/ind_nifty500list.csv", "data/ledger.csv", "data/analysis_v2.json", "data/research2.json", "data/research2_portfolio.json", "data/research2_prob.json", "data/prob_model.json", "data/backtest.json", "data/research2_bench.csv", "data/topn.json", "data/topn_v1.json", "data/archive/topn_selection_v1_as_published_2026-12-19.json", "data/top3.json", "data/signal_versions.csv"]
REQUIRED = ["qt/stream.py", "qt/states.py", "web/live.html", "qt/intraday.py", "qt/scan.py", "qt/research2.py", "qt/probmodel.py", "qt/candidates.py", "PREREGISTRATION.md", "RESEARCH_ROUND2.md", "docs/index.html", "docs/data/backtest.json", "docs/data/research.json",
            "docs/data/signals.json", "docs/data/screener.json", "docs/data/overview.json", "docs/data/ledger.json", "docs/data/refresh.json", "docs/data/top3.json", "docs/data/topn.json", "docs/data/segments.json", "SELECTION_PREREG.md", "SELECTION_PREREG_V2.md", "STRATEGY_REPORT.md", "qt/selection.py", "qt/selection_v2.py", "qt/corp_actions.py", "data/topn_v1.json", "qt/top3.py", "qt/topn.py", "data/ledger.csv", "data/research2.json", "data/research2_bench.csv", ".github/workflows/daily.yml", "SCHEDULED_TASK.md", "START_LIVE_MONITOR.bat", "START_LIVE_MONITOR.command", "tests/conftest.py", ".gitignore"]
SKIP_PARTS = {"__pycache__", ".pytest_cache", "private"}; SKIP_SUFFIX = {".pyc", ".sqlite", ".pkl", ".log"}


def files(src_only=False):
    out = []
    for item in CODE + DATA_FILES + ([] if src_only else ["docs"]):
        p = ROOT / item
        if p.is_dir(): out += [q for q in p.rglob("*") if q.is_file()]
        elif p.exists(): out.append(p)
    return [q for q in out if not (SKIP_PARTS & set(q.parts)) and q.suffix not in SKIP_SUFFIX]


def build(out, src_only=False):
    out = pathlib.Path(out)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for q in files(src_only): z.write(q, "nifty500-qt/" + q.relative_to(ROOT).as_posix())
    names = set(zipfile.ZipFile(out).namelist()); need = [r for r in REQUIRED if not (src_only and r.startswith("docs/"))]
    leaked = [n for n in names if "/private/" in n or n.endswith("research.sqlite") or "/raw/" in n and "private" in n]
    if leaked: out.unlink(); raise SystemExit(f"REFUSED: private research data would be in the ZIP: {leaked[:5]}")
    missing = [r for r in need if "nifty500-qt/" + r not in names]
    if missing: out.unlink(); raise SystemExit(f"ZIP incomplete, missing: {missing}")
    return out, len(names)


if __name__ == "__main__":
    a = [x for x in sys.argv[1:] if not x.startswith("--")]; o, n = build(a[0] if a else ROOT.parent / "nifty500-qt.zip", "--src" in sys.argv); print(o, n, "files OK")
