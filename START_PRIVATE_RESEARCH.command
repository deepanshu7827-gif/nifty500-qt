#!/bin/bash
# Integrated private dashboard: the existing Nifty 500 dashboard plus your private Trendlyne Broker Research (this computer only).
cd "$(dirname "$0")"
python3 -m pip install -q -r requirements.txt >/dev/null 2>&1
(sleep 2; (open http://127.0.0.1:8765/ || xdg-open http://127.0.0.1:8765/) >/dev/null 2>&1) &
python3 -m qt.server --private
