@echo off
REM Lists the bot's closed trades (last 14 days) and opens them in Notepad so you can copy them.
REM Read-only: it never places or changes trades. The bots can keep running.
cd /d "%~dp0"
python tools\trade_report.py %*
if errorlevel 1 (
  echo.
  echo Report failed - copy the text above and send it to Claude.
  pause
  exit /b 1
)
start notepad logs\trade_report.txt
