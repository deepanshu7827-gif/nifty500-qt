@echo off
rem Integrated private dashboard: the existing Nifty 500 dashboard plus your private Trendlyne Broker Research (this computer only).
cd /d "%~dp0"
python -m pip install -q -r requirements.txt >nul 2>&1
start "" http://127.0.0.1:8765/
python -m qt.server --private
pause
