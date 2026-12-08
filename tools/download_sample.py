"""Downloads ~60 days of 15-minute GOLD FUTURES prices (GC=F) from Yahoo Finance, for testing on a Mac.

    python3 tools/download_sample.py

This is NOT the same as your broker's XAUUSD (futures trade a few dollars above spot and the
session hours differ), but it is close enough to check the logic. For real results, export
your broker's data with tools/export_mt5_history.py on the Windows machine.
"""
import json
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from goldbot.data import Bar, save_csv  # noqa: E402

URL = "https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval=15m&range=60d"
OUT = Path(__file__).resolve().parent.parent / "data" / "gold_m15_sample.csv"

req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
with urllib.request.urlopen(req, timeout=30) as r:
    result = json.load(r)["chart"]["result"][0]

q = result["indicators"]["quote"][0]
bars = [Bar(datetime.fromtimestamp(ts, tz=timezone.utc), o, h, l, c)
        for ts, o, h, l, c in zip(result["timestamp"], q["open"], q["high"], q["low"], q["close"])
        if None not in (o, h, l, c)]
OUT.parent.mkdir(exist_ok=True)
save_csv(str(OUT), bars)
print(f"Saved {len(bars)} bars to {OUT}")
