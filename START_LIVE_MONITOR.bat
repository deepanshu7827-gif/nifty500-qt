@echo off
REM One-click: starts the free local second-by-second monitor and opens it in your browser.
cd /d "%~dp0"
python -m pip install -r requirements.txt --quiet
start "" http://127.0.0.1:8800/live.html
python -m qt.stream
pause
