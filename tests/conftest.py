"""Shared fixtures. The suite must pass on a clean checkout with only `pip install -r requirements.txt` (+ pytest): no downloaded market data is needed.
`synthetic_market` builds a small deterministic market in a temp database (the real pipeline/scanner/server code runs against it):
  10 normal stocks, 1 SHORT_HISTORY, 1 STALE, 1 NO_DATA, plus the two benchmarks. Synthetic prices are used ONLY inside tests, never in the product."""
import numpy as np, pandas as pd, pytest, pathlib
from qt import config as C, pipeline, store

END = pd.Timestamp("2026-12-18")


def _bars(n, seed, end=END, drift=0.0004, vol=0.015, p0=200.0):
    r = np.random.default_rng(seed); idx = pd.bdate_range(end=end, periods=n)
    c = p0 * np.exp(np.cumsum(r.normal(drift, vol, n))); o = c * (1 + r.normal(0, 0.004, n)); h = np.maximum(o, c) * (1 + abs(r.normal(0, 0.004, n))); l = np.minimum(o, c) * (1 - abs(r.normal(0, 0.004, n)))
    return pd.DataFrame({"ts": idx.as_unit("s").asi8 + 4 * 3600, "open": o, "high": h, "low": l, "close": c, "adj_close": c, "volume": r.integers(2_000_000, 5_000_000, n).astype(float)})


@pytest.fixture
def synthetic_market(tmp_path):
    root = tmp_path; mp = pytest.MonkeyPatch()
    rows = [(f"Stock {i} Ltd.", ["Financial Services", "Capital Goods", "Healthcare"][i % 3], f"SYN{i:02d}", "EQ", f"INE000SYN{i:02d}") for i in range(10)]
    rows += [("Short Co.", "Healthcare", "SHORT1", "EQ", "INE000SHRT1"), ("Stale Co.", "Capital Goods", "STALE1", "EQ", "INE000STAL1"), ("Nodata Co.", "Financial Services", "NODATA1", "EQ", "INE000NODA1")]
    pd.DataFrame(rows, columns=["Company Name", "Industry", "Symbol", "Series", "ISIN Code"]).to_csv(root / "universe.csv", index=False)
    mp.setattr(C, "DB_PATH", root / "qt.sqlite"); mp.setattr(C, "UNIVERSE_CSV", root / "universe.csv"); mp.setattr(pipeline, "CACHE", root / "panel.pkl")
    c = store.conn()
    for i in range(10): store.save_bars(c, f"SYN{i:02d}", "1d", _bars(1500, i, drift=0.0006 if i % 2 else 0.0002), "synthetic")
    store.save_bars(c, "SHORT1", "1d", _bars(100, 50), "synthetic"); store.save_bars(c, "STALE1", "1d", _bars(1500, 51, end=END - pd.Timedelta(days=14)), "synthetic")
    store.save_bars(c, C.BENCHMARK_SYMBOL, "1d", _bars(1500, 90, drift=0.0004, vol=0.009, p0=20000), "synthetic"); store.save_bars(c, C.NIFTY50_SYMBOL, "1d", _bars(1500, 91, drift=0.0004, vol=0.009, p0=20000), "synthetic")
    c.commit(); c.close()
    yield dict(root=root, symbols=[r[2] for r in rows], flagged={"SHORT1": "SHORT_HISTORY", "STALE1": "STALE", "NODATA1": "NO_DATA"})
    mp.undo()


@pytest.fixture
def empty_market(tmp_path, monkeypatch):
    """A fresh install: universe file present, but the price database has never been filled."""
    import shutil
    shutil.copy(pathlib.Path(__file__).resolve().parent.parent / "data" / "ind_nifty500list.csv", tmp_path / "universe.csv")
    monkeypatch.setattr(C, "DB_PATH", tmp_path / "qt.sqlite"); monkeypatch.setattr(C, "UNIVERSE_CSV", tmp_path / "universe.csv"); monkeypatch.setattr(pipeline, "CACHE", tmp_path / "panel.pkl")
    return tmp_path


# Tests that read BUILT outputs (docs/data/*.json from `qt.daily`). A source checkout without a build (as in the scheduled hourly task) has none, so they are SKIPPED with a
# visible reason (never silently passed) and always run in the daily full build and locally. Their list is tests/needs_build.txt.
NEEDS_BUILD = set((pathlib.Path(__file__).parent / "needs_build.txt").read_text().split())


def pytest_collection_modifyitems(config, items):
    if (C.ROOT / "docs" / "data" / "top3.json").exists(): return
    skip = pytest.mark.skip(reason="needs built docs/ outputs (runs in the daily full build)")
    for it in items:
        if it.nodeid in NEEDS_BUILD: it.add_marker(skip)


def pytest_configure(config):
    config.addinivalue_line("markers", "research_compare: recomputed research compared with an archived original; run and reported separately from the daily-data publication gate (pytest -m research_compare)")
