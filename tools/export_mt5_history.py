"""Exports your broker's real gold candles from MT5 to a CSV for backtesting (Windows only).

    python tools/export_mt5_history.py            # uses symbol/timeframe from config.toml
    python tools/export_mt5_history.py 100000     # ask for more bars

Tip: MT5 only gives as many bars as "Tools > Options > Charts > Max bars in chart" allows.
Copy the CSV to your Mac and run:  python3 -m goldbot.backtest data/<file>.csv
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from goldbot.broker_mt5 import MT5Broker  # noqa: E402
from goldbot.config import ROOT, load_config, load_env  # noqa: E402
from goldbot.data import save_csv  # noqa: E402

load_env()
cfg = load_config()
symbol, tf = cfg["market"]["symbol"], cfg["market"]["timeframe"]
count = int(sys.argv[1]) if len(sys.argv) > 1 else 50000

broker = MT5Broker(int(os.environ["MT5_LOGIN"]), os.environ["MT5_PASSWORD"], os.environ["MT5_SERVER"],
                   os.environ.get("MT5_TERMINAL_PATH") or None)
broker.connect()
broker.symbol_info(symbol)
bars = broker.closed_bars(symbol, tf, count)
broker.shutdown()

out = ROOT / "data" / f"{symbol}_{tf}.csv"
out.parent.mkdir(exist_ok=True)
save_csv(str(out), bars)
print(f"Saved {len(bars)} bars ({bars[0].time:%Y-%m-%d} to {bars[-1].time:%Y-%m-%d}) to {out}")
