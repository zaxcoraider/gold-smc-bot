"""A pretend MT5 broker that replays past candles. Lets the LIVE bot code run on a Mac.

It has the same methods the live bot uses from MT5Broker, so `live.step()` can't tell
the difference. Orders fill at the last close (+ spread for buys) and are closed by
the same SL/TP rules as the backtest.
"""
from datetime import timedelta
from types import SimpleNamespace

from .backtest import exit_price_for


class FakeBroker:
    def __init__(self, bars, start_balance=10000.0, spread=0.30, contract_size=100, warmup=600,
                 bar_minutes=15):
        self.bars = bars
        self.i = min(warmup, len(bars))     # bars[:i] have closed
        self.balance = start_balance
        self.spread = spread
        self.contract_size = contract_size
        self.bar_minutes = bar_minutes
        self.pos = None
        self.closed_trades = []
        self.utc_offset_override = None
        self._ticket = 0

    # --- same interface as MT5Broker --------------------------------------------
    def connect(self):
        pass

    def shutdown(self):
        pass

    def now(self):
        return self.bars[self.i - 1].time + timedelta(minutes=self.bar_minutes)

    def _floating(self):
        if not self.pos:
            return 0.0
        price = self.tick("").bid if self.pos["dir"] == 1 else self.tick("").ask
        return self.pos["dir"] * (price - self.pos["entry"]) * self.contract_size * self.pos["lots"]

    def account(self):
        return SimpleNamespace(login=0, server="PRACTICE", balance=self.balance,
                               equity=self.balance + self._floating(), currency="USD", trade_mode=0)

    def is_demo(self):
        return True

    def symbol_info(self, symbol):
        return SimpleNamespace(trade_stops_level=0, point=0.01, volume_step=0.01, volume_min=0.01,
                               volume_max=100.0, digits=2, filling_mode=1,
                               trade_tick_value=self.contract_size * 0.01, trade_tick_size=0.01)

    def tick(self, symbol):
        last = self.bars[self.i - 1]
        return SimpleNamespace(bid=last.close, ask=last.close + self.spread, time=0)

    def closed_bars(self, symbol, timeframe, count):
        return self.bars[max(0, self.i - count):self.i]

    def money_per_point_per_lot(self, symbol):
        info = self.symbol_info(symbol)
        return info.trade_tick_value / info.trade_tick_size

    def positions(self, symbol, magic):
        return [self.pos] if self.pos else []

    def market_order(self, symbol, direction, lots, sl, tp, magic, max_slippage_points, comment=""):
        t = self.tick(symbol)
        entry = t.ask if direction == 1 else t.bid
        self._ticket += 1
        self.pos = dict(dir=direction, lots=lots, entry=entry, sl=sl, tp=tp, open_time=self.now(),
                        ticket=self._ticket)
        return SimpleNamespace(price=entry, order=self._ticket)

    # --- practice-only ----------------------------------------------------------
    def advance(self) -> bool:
        """Close the next candle. Returns False when the data runs out."""
        if self.i >= len(self.bars):
            return False
        bar = self.bars[self.i]
        if self.pos:
            p = self.pos
            exit_price = exit_price_for(bar, p["dir"], p["sl"], p["tp"], self.spread)
            if exit_price is not None:
                pnl = p["dir"] * (exit_price - p["entry"]) * self.contract_size * p["lots"]
                self.balance += pnl
                self.closed_trades.append(dict(open_time=p["open_time"], close_time=bar.time,
                                               side="BUY" if p["dir"] == 1 else "SELL", lots=p["lots"],
                                               entry=round(p["entry"], 2), exit=round(exit_price, 2),
                                               pnl=round(pnl, 2), balance=round(self.balance, 2)))
                self.pos = None
        self.i += 1
        return True
