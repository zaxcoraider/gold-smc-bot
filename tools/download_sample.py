"""Downloads GOLD FUTURES prices (GC=F) from Yahoo Finance, for testing on a Mac.

    python3 tools/download_sample.py            # 15-minute candles, last 60 days (Yahoo's limit)
    python3 tools/download_sample.py 1h 730d    # hourly candles, last 2 years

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

interval = sys.argv[1] if len(sys.argv) > 1 else "15m"
period = sys.argv[2] if len(sys.argv) > 2 else "60d"
URL = f"https://query1.finance.yahoo.com/v8/finance/chart/GC=F?interval={interval}&range={period}"
name = {"15m": "m15", "1h": "h1", "60m": "h1", "5m": "m5"}.get(interval, interval)
OUT = Path(__file__).resolve().parent.parent / "data" / f"gold_{name}_sample.csv"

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
