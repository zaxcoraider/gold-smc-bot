"""Practice mode: run the REAL live-bot code against past candles, on any computer.

    python3 -m goldbot.practice data/gold_m15_sample.csv [--risk 1] [--verbose]

Uses the same step() as the live bot (safety checks, lot sizing, daily limits, spread
filter), but with a pretend broker. Nothing is sent anywhere.
"""
import argparse
import logging
import sys

from .broker_fake import FakeBroker
from .config import load_config
from .data import load_csv
from .live import log, step


def main():
    ap = argparse.ArgumentParser(description="Run the live bot against past candles (no real orders).")
    ap.add_argument("csv")
    ap.add_argument("--risk", type=float, help="risk %% per trade (default: config.toml)")
    ap.add_argument("--config", default=None, help="settings file (default: config.toml)")
    ap.add_argument("--balance", type=float, help="starting balance (default: config.toml)")
    ap.add_argument("--last", type=int, help="only use the last N candles (practice mode is slow on huge files)")
    ap.add_argument("--verbose", action="store_true", help="also show the hourly 'no setup' lines")
    args = ap.parse_args()

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    log.addHandler(handler)
    log.setLevel(logging.INFO if args.verbose else logging.WARNING + 1)

    cfg = load_config(args.config) if args.config else load_config()
    if args.risk is not None:
        cfg["risk"]["risk_percent"] = args.risk
    cfg["bot"]["dry_run"] = False  # "orders" go to the pretend broker
    bt = cfg["backtest"]
    if args.balance is not None:
        bt["starting_balance"] = args.balance
    bars = load_csv(args.csv)
    if args.last:
        bars = bars[-(args.last + cfg["bot"]["bars_to_load"]):]
    broker = FakeBroker(bars, bt["starting_balance"], bt["spread"], bt["contract_size"],
                        warmup=cfg["bot"]["bars_to_load"])

    # Show signals, skips and orders even when not verbose.
    class Important(logging.Filter):
        def filter(self, record):
            return args.verbose or record.msg.startswith(("SIGNAL", "Skipped", "ORDER", "DRY RUN", "WATCHING", "NEW TRADING DAY", "Trades today"))
    handler.addFilter(Important())
    log.setLevel(logging.INFO)

    print(f"Practice run on {len(bars)} candles, risk {cfg['risk']['risk_percent']}% "
          f"(first {broker.i} candles are warm-up)\n")
    state, last = {}, None
    while True:
        last = step(broker, cfg, state, last, persist=False)
        if not broker.advance():
            break

    trades = broker.closed_trades
    print(f"\nClosed trades: {len(trades)}")
    for t in trades:
        print(f"  {t['open_time']:%Y-%m-%d %H:%M}  {t['side']:4}  {t['lots']:.2f} lots  "
              f"{t['entry']:.2f} -> {t['exit']:.2f}  P/L {t['pnl']:+.2f}")
    if broker.pos:
        print(f"  (still open: {'BUY' if broker.pos['dir'] == 1 else 'SELL'} {broker.pos['lots']:.2f} lots)")
    start = bt["starting_balance"]
    print(f"Balance: {start:,.2f} -> {broker.balance:,.2f}  ({(broker.balance - start) / start * 100:+.1f}%)")


if __name__ == "__main__":
    main()
