#!/bin/bash
# One-click (Mac/Linux): starts the free local second-by-second monitor and opens it in your browser.
cd "$(dirname "$0")"
python3 -m pip install -r requirements.txt --quiet
(sleep 3; (open http://127.0.0.1:8800/live.html || xdg-open http://127.0.0.1:8800/live.html) >/dev/null 2>&1) &
python3 -m qt.stream
