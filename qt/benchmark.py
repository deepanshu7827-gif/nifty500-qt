"""Benchmark loader. Uses Nifty 500 TRI when a TRI file is present, else the Nifty 500 PRICE index, and always says which."""
import pandas as pd
from . import config as C


def parse_tri_csv(path):
    df = pd.read_csv(path)
    if df.shape[1] < 2: raise ValueError("TRI file needs a date column and a value column")
    dcol = df.columns[0]
    for fmt in ("%d %b %Y", "%d-%b-%Y", "%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y"):
        d = pd.to_datetime(df[dcol].astype(str).str.strip(), format=fmt, errors="coerce")
        if d.notna().mean() > 0.95: break
    else: raise ValueError("cannot parse dates in the TRI file")
    num = [c for c in df.columns[1:] if pd.to_numeric(df[c].astype(str).str.replace(",", ""), errors="coerce").notna().mean() > 0.95]
    if not num: raise ValueError("no numeric value column in the TRI file")
    pref = [c for c in num if any(t in c.lower() for t in ("total", "tri", "close"))]
    v = pd.to_numeric(df[(pref or num)[-1]].astype(str).str.replace(",", ""), errors="coerce")
    s = pd.Series(v.values, index=d).dropna(); s = s[~s.index.isna()].sort_index(); s = s[~s.index.duplicated()]
    if len(s) < 250 or (s <= 0).any(): raise ValueError("TRI series too short or has non-positive values")
    return s


def load_benchmark(price, path=None):
    """price: Nifty 500 price-index series. Returns (series, info)."""
    path = path or C.TRI_CSV
    if path.exists():
        try:
            s = parse_tri_csv(path)
            return s, dict(name="Nifty 500 TRI (from user-supplied niftyindices.com file)", is_tri=True, start=str(s.index[0].date()), end=str(s.index[-1].date()),
                           note="Comparison is restricted to the dates the TRI file covers.")
        except Exception as e:
            note = f"TRI file present but unusable ({e}); fell back to the price index."
    else:
        note = ("Nifty 500 TRI is not available automatically from free sources (niftyindices.com blocks scripted access). "
                "Download the 'Total Returns Index' CSV for NIFTY 500 from niftyindices.com > Historical data and save it as "
                "data/nifty500_tri.csv to enable it.")
    return price, dict(name="Nifty 500 PRICE index (^CRSLDX), NOT total return", is_tri=False, start=str(price.index[0].date()), end=str(price.index[-1].date()),
                       note=note + " The price index understates the benchmark by its dividend yield, so alpha vs it is overstated.")
