"""Central configuration. All thresholds that affect trading decisions live here."""
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "qt.sqlite"
UNIVERSE_CSV = ROOT / "data" / "ind_nifty500list.csv"
UNIVERSE_URL = "https://archives.nseindia.com/content/indices/ind_nifty500list.csv"
BENCHMARK_SYMBOL = "^CRSLDX"          # Nifty 500 PRICE index (not TRI) - labelled as such everywhere
NIFTY50_SYMBOL = "^NSEI"
TRI_CSV = ROOT / "data" / "nifty500_tri.csv"   # optional user-supplied TRI (Date,Close)

# Realistic India cash-delivery round-trip costs (fractions of traded value)
COST_PER_SIDE = 0.0011      # brokerage+STT(0.1% delivery)+exchange+GST+stamp ~ conservative 0.11% per side
SLIPPAGE_PER_SIDE = 0.0010  # 10 bps impact/slippage per side on liquid names

MIN_HISTORY_BARS = 260        # signals need >= ~1y of bars (52w high, 200d SMA, 126d RS); shorter histories are FLAGGED, not removed

# Liquidity gates
MIN_PRICE = 50.0
MIN_AVG_TURNOVER_CR = 5.0   # 20d median traded value, INR crore
MAX_POSITION_PCT_OF_ADV = 0.01

# Risk
DEFAULT_RISK_PER_TRADE_PCT = 0.75   # % of capital risked per trade
MAX_POSITION_PCT = 10.0
MAX_OPEN_POSITIONS = 8
MAX_SECTOR_PCT = 30.0
MIN_RR_TARGET2 = 2.0                # minimum R multiple at target 2 to be actionable

# Calibration
MIN_SAMPLES_FOR_PROB = 60           # below this -> "insufficient evidence"
MIN_LOWER_BOUND_EDGE = 0.0          # setup must have positive expectancy lower bound

# Evidence tiers (safety-margin design; stated before live use, see README)
TIER_MIN_N = 60
TIER_VALIDATED_LB = 0.05     # block-bootstrap 10th-pct mean R must exceed +0.05R (margin for survivorship bias / data error)
TIER_MIN_PF = 1.10
