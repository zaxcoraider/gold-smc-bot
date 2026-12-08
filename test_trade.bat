@echo off
REM Opens and closes a tiny BUY and a tiny SELL on your DEMO account to prove the bot can trade.
cd /d "%~dp0"
git pull
python tools\test_trade.py
pause
