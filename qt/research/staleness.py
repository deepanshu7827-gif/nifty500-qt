"""Documented staleness rules (METHODOLOGY_RESEARCH.md). Dates are ISO strings; 'today' is injectable for tests."""
import datetime as dt

BROKER_FRESH, BROKER_AGING = 30, 90          # days: <=30 fresh, 31-90 aging (shown, down-weighted), >90 STALE (never a current recommendation)
ANNUAL_STALE_DAYS, QUARTER_STALE_DAYS = 456, 150   # annual ~15 months, quarterly ~5 months since the period end / result date
MARKET_STALE_DAYS = 5                        # snapshot of price-type fields (PE, PB, price-derived) older than a week is not current market data

PRICE_TYPE = {"pe", "pb", "ev_ebitda", "industry_pe", "cmp", "mcap", "dvm_class", "durability_score", "valuation_score", "momentum_score", "rsi", "macd", "mfi", "sma50", "sma200", "consensus_target", "n_analysts", "consensus_rating"}
ANNUAL_TYPE = {"sales_growth_3y", "sales_growth_5y", "profit_growth_3y", "profit_growth_5y", "eps_growth", "roe", "roce", "opm", "npm", "debt_to_equity", "interest_coverage", "cfo", "fcf"}
QUARTER_TYPE = {"profit_growth_qtr_yoy", "sales_growth_qtr_yoy"}

def _d(s):
    try: return dt.date.fromisoformat(str(s)[:10])
    except Exception: return None

def age_days(date_s, today=None):
    d = _d(date_s); t = today or dt.date.today(); return None if d is None else (t - d).days

def broker_status(date_s, today=None):
    a = age_days(date_s, today)
    if a is None: return "DATE_UNKNOWN", None
    return ("FRESH" if a <= BROKER_FRESH else "AGING" if a <= BROKER_AGING else "STALE"), a

def metric_status(field, data_date, period, today=None):
    """Statement about the DATA the metric describes, not about when it was imported."""
    a = age_days(data_date, today)
    if field in PRICE_TYPE or period == "SNAPSHOT": return ("CURRENT_SNAPSHOT" if (a is not None and a <= MARKET_STALE_DAYS) else "STALE_SNAPSHOT" if a is not None else "DATE_UNKNOWN"), a
    if period in (None, "", "UNSPECIFIED"):
        if field in PRICE_TYPE and a is not None: return ("CURRENT_SNAPSHOT" if a <= MARKET_STALE_DAYS else "STALE_SNAPSHOT"), a
        return "PERIOD_UNKNOWN", a            # a financial ratio with no stated period is never presented as current
    if a is None: return "DATE_UNKNOWN", None
    lim = QUARTER_STALE_DAYS if field in QUARTER_TYPE else ANNUAL_STALE_DAYS if field in ANNUAL_TYPE else MARKET_STALE_DAYS * 6
    return ("FRESH" if a <= lim else "STALE_PERIOD"), a
