"""Data providers. Every fetch returns (DataFrame, quality_label). No synthetic data, ever."""
import time, requests, pandas as pd
H = {"User-Agent": "Mozilla/5.0"}

class YahooProvider:
    name = "yahoo_chart_api"
    # Quality labels shown in the UI.  Yahoo's NSE feed is delayed / not exchange-licensed.
    QUALITY = {"1d": "HISTORICAL_EOD (adjusted, unofficial feed)", "1wk": "HISTORICAL_EOD", "15m": "DELAYED_INTRADAY (unofficial, ~60d)", "5m": "DELAYED_INTRADAY (unofficial, ~60d)", "1h": "DELAYED_INTRADAY (unofficial, ~730d)"}

    def fetch(self, ysym, rng="10y", interval="1d", retries=3):
        last = None
        for a in range(retries):
            try:
                r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{ysym}",
                                 params={"range": rng, "interval": interval, "events": "div,splits"}, headers=H, timeout=25)
                if r.status_code == 429:
                    time.sleep(2 + 3 * a); continue
                r.raise_for_status()
                res = r.json()["chart"]["result"]
                if not res: raise ValueError("empty result")
                d = res[0]; q = d["indicators"]["quote"][0]
                df = pd.DataFrame({"ts": d["timestamp"], "open": q["open"], "high": q["high"], "low": q["low"], "close": q["close"], "volume": q["volume"]})
                adj = d["indicators"].get("adjclose")
                df["adj_close"] = adj[0]["adjclose"] if adj else df["close"]
                df = df.dropna(subset=["open", "high", "low", "close"])
                df = df[(df[["open", "high", "low", "close"]] > 0).all(axis=1)]
                df["volume"] = df["volume"].fillna(0)
                return df.drop_duplicates("ts"), self.QUALITY.get(interval, "UNKNOWN"), d["meta"]
            except Exception as e:
                last = e; time.sleep(1 + a)
        raise RuntimeError(f"{ysym}: {last}")
