"""Proves the bot can trade: opens and closes a tiny BUY, then a tiny SELL, on a DEMO account.

    python tools/test_trade.py            (or double-click test_trade.bat)

Uses the MT5 window that is open and logged in. Refuses to run on a real-money account.
Each test trade is the smallest size (0.01 lot) with an SL and TP attached, held ~10 seconds.
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from goldbot.broker_mt5 import BrokerError, MT5Broker, mt5  # noqa: E402
from goldbot.config import load_config  # noqa: E402

TEST_MAGIC = 770099


def main():
    cfg = load_config()
    symbol = cfg["market"]["symbol"]
    broker = MT5Broker(None, None, None)
    broker.connect()
    acct = broker.account()
    print(f"Account {acct.login} on {acct.server} | balance {acct.balance:.2f} {acct.currency}")
    if not broker.is_demo():
        broker.shutdown()
        sys.exit("STOP: this is a REAL-MONEY account. The test only runs on demo.")
    info = broker.symbol_info(symbol)
    if not mt5.terminal_info().trade_allowed:
        broker.shutdown()
        sys.exit("STOP: 'Algo Trading' is OFF in MT5. Click the Algo Trading button so it turns green, then retry.")
    lots = info.volume_min
    gap = max(5.0, info.trade_stops_level * info.point * 2)   # SL/TP $5 away (or more if the broker needs it)
    ok = True
    for direction, name in ((1, "BUY"), (-1, "SELL")):
        tick = broker.tick(symbol)
        price = tick.ask if direction == 1 else tick.bid
        sl, tp = price - direction * gap, price + direction * gap
        print(f"\n{name} test: opening {lots} lot at ~{price:.2f} (SL {sl:.2f}, TP {tp:.2f}) ...")
        try:
            res = broker.market_order(symbol, direction, lots, sl, tp, TEST_MAGIC, 50, comment="gold-smc TEST")
            print(f"  OPENED  ticket {res.order} at {res.price:.2f}")
            time.sleep(10)
            pos = broker.positions(symbol, TEST_MAGIC)
            if not pos:
                print("  (position already closed by SL/TP)")
                continue
            close = broker.close_position(pos[0], comment="gold-smc TEST close")
            print(f"  CLOSED  at {close.price:.2f}  -> {name} works")
        except BrokerError as e:
            ok = False
            print(f"  FAILED: {e}")
    broker.shutdown()
    print("\nRESULT:", "the bot CAN open and close trades on this account." if ok
          else "something failed - send the lines above to Claude.")


if __name__ == "__main__":
    main()
