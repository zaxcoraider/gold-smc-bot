"""Exports your broker's real gold candles from MT5 to CSV files for backtesting (Windows only).

    python tools/export_mt5_history.py                 # M5, M15 and H1, as many bars as MT5 allows
    python tools/export_mt5_history.py M5 H1 --bars 300000

Before running:
  1. MT5 is open and logged in (a demo account is fine). No .env needed for this.
  2. MT5: Tools > Options > Charts > "Max bars in chart" = Unlimited, then restart MT5.
     Otherwise MT5 only hands out the most recent ~100,000 bars.

The files land in data\\ . Copy them to the Mac (or push them, see README).
"""
import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from goldbot.broker_mt5 import BrokerError, MT5Broker  # noqa: E402
from goldbot.config import ROOT, load_config, load_env  # noqa: E402
from goldbot.data import save_csv  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("timeframes", nargs="*", default=["M5", "M15", "M30", "H1"])
ap.add_argument("--bars", type=int, default=250000, help="max candles per timeframe")
args = ap.parse_args()

load_env()
cfg = load_config()
symbol = cfg["market"]["symbol"]
login = os.environ.get("MT5_LOGIN")
broker = MT5Broker(int(login) if login else None, os.environ.get("MT5_PASSWORD"), os.environ.get("MT5_SERVER"),
                   os.environ.get("MT5_TERMINAL_PATH") or None)
broker.connect()
broker.symbol_info(symbol)

for tf in args.timeframes:
    bars = []
    for attempt in range(4):  # MT5 downloads old history in the background; ask again until it stops growing
        try:
            got = broker.history_bars(symbol, tf, args.bars)
        except BrokerError as e:
            print(f"{tf}: {e} (retrying)")
            got = []
        if got:
            print(f"{tf}: got {len(got)} bars back to {got[0].time:%Y-%m-%d}")
        if bars and len(got) <= len(bars):
            break
        bars = got or bars
        time.sleep(5)
    if not bars:
        print(f"{tf}: no data")
        continue
    out = ROOT / "data" / f"{symbol}_{tf}.csv"
    out.parent.mkdir(exist_ok=True)
    save_csv(str(out), bars)
    print(f"{tf}: {len(bars)} bars ({bars[0].time:%Y-%m-%d} to {bars[-1].time:%Y-%m-%d}) -> {out}")

broker.shutdown()
