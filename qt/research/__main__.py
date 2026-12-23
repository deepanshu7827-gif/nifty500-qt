"""python -m qt.research import FILE [--symbol X] [--as-of YYYY-MM-DD] [--kind bulk|block|insider|...]"""
import sys, json, argparse
from . import ingest_any
ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["import"]); ap.add_argument("file"); ap.add_argument("--symbol"); ap.add_argument("--as-of"); ap.add_argument("--kind")
a = ap.parse_args(); print(json.dumps(ingest_any.import_any(a.file, symbol=a.symbol, as_of=a.as_of, kind=a.kind), indent=2, default=str))
