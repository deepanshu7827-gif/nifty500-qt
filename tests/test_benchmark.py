import numpy as np, pandas as pd, pytest
from qt import benchmark as BM

def price(n=600):
    idx = pd.bdate_range("2020-01-01", periods=n); return pd.Series(np.linspace(100, 150, n), index=idx)

def write(tmp_path, header, dates, vals, fmt):
    p = tmp_path / "tri.csv"; pd.DataFrame({header[0]: [d.strftime(fmt) for d in dates], header[1]: vals}).to_csv(p, index=False); return p

def test_falls_back_to_price_index_and_says_so(tmp_path):
    s, info = BM.load_benchmark(price(), path=tmp_path / "missing.csv")
    assert info["is_tri"] is False and "PRICE" in info["name"] and "dividend" in info["note"] and s.iloc[-1] == price().iloc[-1]

@pytest.mark.parametrize("fmt", ["%d %b %Y", "%d-%b-%Y", "%Y-%m-%d", "%d-%m-%Y"])
def test_loads_tri_file_in_common_niftyindices_date_formats(tmp_path, fmt):
    idx = pd.bdate_range("2019-01-01", periods=500); p = write(tmp_path, ["Date", "Total Returns Index"], idx, np.linspace(1000, 1500, 500), fmt)
    s, info = BM.load_benchmark(price(), path=p)
    assert info["is_tri"] is True and "TRI" in info["name"] and len(s) == 500 and s.index[0] == idx[0] and s.iloc[-1] == pytest.approx(1500)

def test_thousands_separators_and_extra_columns(tmp_path):
    idx = pd.bdate_range("2019-01-01", periods=400); p = tmp_path / "t.csv"
    pd.DataFrame({"Date": [d.strftime("%d %b %Y") for d in idx], "Index Name": "NIFTY 500", "Total Returns Index": [f"{v:,.2f}" for v in np.linspace(20000, 30000, 400)]}).to_csv(p, index=False)
    s, info = BM.load_benchmark(price(), path=p); assert info["is_tri"] and s.iloc[0] == pytest.approx(20000)

def test_unusable_file_falls_back_with_a_warning(tmp_path):
    p = tmp_path / "bad.csv"; p.write_text("Date,Value\nnot-a-date,abc\n")
    s, info = BM.load_benchmark(price(), path=p); assert info["is_tri"] is False and "unusable" in info["note"]

def test_short_tri_file_is_rejected(tmp_path):
    idx = pd.bdate_range("2024-01-01", periods=50); p = write(tmp_path, ["Date", "TRI"], idx, np.linspace(1, 2, 50), "%Y-%m-%d")
    assert BM.load_benchmark(price(), path=p)[1]["is_tri"] is False
