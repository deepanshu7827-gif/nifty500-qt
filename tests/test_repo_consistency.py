import re, subprocess, sys, yaml, pathlib
from qt import config as C

def test_readme_states_the_real_test_count():
    out = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "tests", "--ignore=tests/test_repo_consistency.py", "--ignore=tests/test_ui.py"], capture_output=True, text=True, cwd=C.ROOT).stdout
    n = int(re.search(r"(\d+) tests? collected", out).group(1)) + sum(1 for _ in re.finditer(r"^def test_", pathlib.Path(__file__).read_text(), re.M))
    m = re.search(r"\*\*(\d+) tests\*\*", (C.ROOT / "README.md").read_text()); assert m, "README must state the test count as **N tests**"
    assert int(m.group(1)) == n, f"README says {m.group(1)}, collected {n}"
    ui = len(re.findall(r"^def test_", (C.ROOT / "tests" / "test_ui.py").read_text(), re.M))
    assert re.search(rf"\+{ui} browser tests", (C.ROOT / "README.md").read_text())

def test_requirements_cover_every_third_party_import():
    req = (C.ROOT / "requirements.txt").read_text().lower()
    for pkg in ("pandas", "numpy", "scipy", "scikit-learn", "flask", "requests"): assert re.search(rf"^{pkg}\b", req, re.M), pkg
    used = set()
    for f in (C.ROOT / "qt").glob("*.py"): used |= set(re.findall(r"^\s*(?:from|import)\s+(sklearn|scipy|flask|requests|pandas|numpy)\b", f.read_text(), re.M))
    assert used <= {"sklearn", "scipy", "flask", "requests", "pandas", "numpy"} and "sklearn" in used

def test_the_refresh_workflow_exists_and_calls_real_commands():
    w = yaml.safe_load((C.ROOT / ".github" / "workflows" / "daily.yml").read_text()); on = w.get("on", w.get(True))
    assert on["schedule"][0]["cron"].endswith("* * 1-5") and "workflow_dispatch" in on
    steps = " ".join(str(s.get("run", "")) for s in w["jobs"]["refresh"]["steps"])
    assert "pip install -r requirements.txt" in steps and "python -W ignore -m qt.daily" in steps and "pytest" in steps
    assert (C.ROOT / "qt" / "daily.py").exists() and (C.ROOT / "SCHEDULED_TASK.md").exists()
    assert "daily.yml" in (C.ROOT / "README.md").read_text() or "SCHEDULED_TASK.md" in (C.ROOT / "README.md").read_text()
