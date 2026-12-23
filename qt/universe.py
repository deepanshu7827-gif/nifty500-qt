import pandas as pd, requests
from . import config as C
from .errors import NoDataError

def refresh_universe() -> pd.DataFrame:
    """Download official NSE Nifty 500 list; fall back to the cached copy."""
    try:
        r = requests.get(C.UNIVERSE_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=20)
        r.raise_for_status()
        if r.text.startswith("Company Name"):
            C.UNIVERSE_CSV.write_text(r.text)
    except Exception as e:
        print("universe refresh failed, using cache:", e)
    if not C.UNIVERSE_CSV.exists(): raise NoDataError(f"NO_DATA: could not download the Nifty 500 list and no cached copy exists at {C.UNIVERSE_CSV}.")
    return load_universe()

def load_universe() -> pd.DataFrame:
    df = pd.read_csv(C.UNIVERSE_CSV)
    df = df.rename(columns={"Company Name": "name", "Industry": "sector", "Symbol": "symbol", "ISIN Code": "isin"})
    df = df.rename(columns={"Series": "series"})
    df["yahoo"] = df["symbol"].str.replace("&", "%26", regex=False) + ".NS"
    # Fallback ticker for non-EQ series (REIT 'RR' etc.): some trade on Yahoo as SYMBOL-SERIES.NS
    df["yahoo_alt"] = [f"{s_.replace('&', '%26')}-{se}.NS" if se != "EQ" else None for s_, se in zip(df["symbol"], df["series"])]
    return df[["symbol", "name", "sector", "isin", "series", "yahoo", "yahoo_alt"]]
