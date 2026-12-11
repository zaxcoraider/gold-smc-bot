"""Thin wrapper around the official MetaTrader5 Python package (Windows only)."""
import time
from datetime import datetime, timezone

from .data import Bar

try:
    import MetaTrader5 as mt5
except ImportError:  # on Mac/Linux: backtesting still works, live trading does not
    mt5 = None


class BrokerError(RuntimeError):
    pass


class MT5Broker:
    def __init__(self, login: int, password: str, server: str, terminal_path: str | None = None):
        if mt5 is None:
            raise BrokerError("MetaTrader5 package not installed. Live trading needs Windows: "
                              "pip install MetaTrader5")
        self.login, self.password, self.server, self.path = login, password, server, terminal_path
        self.utc_offset_override = None

    # --- connection -----------------------------------------------------------------
    def connect(self) -> None:
        # Without a login we attach to the MT5 window that is already open and logged in.
        kwargs = dict(login=self.login, password=self.password, server=self.server) if self.login else {}
        if self.path:
            kwargs["path"] = self.path
        if not mt5.initialize(**kwargs):
            raise BrokerError(f"Could not connect to MT5: {mt5.last_error()}")

    def shutdown(self) -> None:
        mt5.shutdown()

    def now(self) -> datetime:
        return datetime.now(timezone.utc)

    def account(self):
        info = mt5.account_info()
        if info is None:
            raise BrokerError(f"No account info: {mt5.last_error()}")
        return info

    def is_demo(self) -> bool:
        return self.account().trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO

    # --- market data ----------------------------------------------------------------
    def symbol_info(self, symbol: str):
        if not mt5.symbol_select(symbol, True):
            raise BrokerError(f"Symbol '{symbol}' not found. Check the exact gold name in Market Watch "
                              f"(e.g. XAUUSD, GOLD, XAUUSD.m) and put it in config.toml.")
        return mt5.symbol_info(symbol)

    def tick(self, symbol: str):
        t = mt5.symbol_info_tick(symbol)
        if t is None:
            raise BrokerError(f"No price for {symbol}: {mt5.last_error()}")
        return t

    def server_utc_offset_seconds(self, symbol: str) -> int:
        """MT5 bar times are in the broker's server time zone. Work out the gap to UTC."""
        if self.utc_offset_override is not None:
            return int(self.utc_offset_override * 3600)
        # The last tick's time minus now = the offset minus the tick's age. When the market is quiet or
        # closed the tick can be old, so only trust a fresh tick (within 2 minutes of a whole hour) and
        # otherwise keep the last good answer.
        diff = self.tick(symbol).time - time.time()
        hours = round(diff / 3600)
        if abs(diff - hours * 3600) <= 120 or getattr(self, "_offset_cache", None) is None:
            self._offset_cache = hours * 3600
        return self._offset_cache

    @staticmethod
    def _timeframe(timeframe: str):
        tf = getattr(mt5, f"TIMEFRAME_{timeframe.upper()}", None)
        if tf is None:
            raise BrokerError(f"Unknown timeframe {timeframe}")
        return tf

    def _to_bars(self, symbol: str, rates) -> list[Bar]:
        offset = self.server_utc_offset_seconds(symbol)
        return [Bar(datetime.fromtimestamp(int(r["time"]) - offset, tz=timezone.utc),
                    float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])) for r in rates]

    def closed_bars(self, symbol: str, timeframe: str, count: int) -> list[Bar]:
        rates = mt5.copy_rates_from_pos(symbol, self._timeframe(timeframe), 1, count)  # 1 = skip the unfinished candle
        if rates is None or len(rates) == 0:
            raise BrokerError(f"No bars for {symbol}: {mt5.last_error()}")
        return self._to_bars(symbol, rates)

    def history_bars(self, symbol: str, timeframe: str, max_bars: int, chunk: int = 20000) -> list[Bar]:
        """Up to `max_bars` closed candles, fetched in pieces (MT5 rejects very large single requests).
        Walks back in time until MT5 has no older data. If MT5 rejects a piece, the piece size is halved."""
        tf = self._timeframe(timeframe)
        pieces, pos, total = [], 1, 0
        while total < max_bars:
            n = min(chunk, max_bars - total)
            rates = mt5.copy_rates_from_pos(symbol, tf, pos, n)
            if rates is None or len(rates) == 0:
                if chunk > 500:
                    chunk //= 2          # maybe too big a piece: try smaller
                    continue
                break                    # no older history
            pieces.append(rates)
            pos += len(rates)
            total += len(rates)
            if len(rates) < n:
                break                    # reached the oldest candle
        if not pieces:
            raise BrokerError(f"No bars for {symbol} {timeframe}: {mt5.last_error()}")
        seen, bars = set(), []
        for b in self._to_bars(symbol, [r for piece in reversed(pieces) for r in piece]):
            if b.time not in seen:       # a new candle closing mid-download can shift one bar
                seen.add(b.time)
                bars.append(b)
        bars.sort(key=lambda b: b.time)
        return bars

    # --- trading --------------------------------------------------------------------
    def money_per_point_per_lot(self, symbol: str) -> float:
        info = self.symbol_info(symbol)
        return info.trade_tick_value / info.trade_tick_size

    def positions(self, symbol: str, magic: int) -> list:
        return [p for p in (mt5.positions_get(symbol=symbol) or []) if p.magic == magic]

    @staticmethod
    def _filling(info):
        if info.filling_mode & 1:
            return mt5.ORDER_FILLING_FOK
        if info.filling_mode & 2:
            return mt5.ORDER_FILLING_IOC
        return mt5.ORDER_FILLING_RETURN

    def _send(self, request):
        result = mt5.order_send(request)
        if result is None:
            raise BrokerError(f"order_send failed: {mt5.last_error()}")
        if result.retcode != mt5.TRADE_RETCODE_DONE:
            raise BrokerError(f"Order rejected, code {result.retcode}: {result.comment}")
        return result

    def close_position(self, position, max_slippage_points: int = 50, comment: str = "gold-smc close"):
        """Close an open position at market."""
        info = self.symbol_info(position.symbol)
        tick = self.tick(position.symbol)
        is_buy = position.type == mt5.POSITION_TYPE_BUY
        return self._send({
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": position.symbol,
            "position": position.ticket,
            "volume": float(position.volume),
            "type": mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY,
            "price": tick.bid if is_buy else tick.ask,
            "deviation": int(max_slippage_points),
            "magic": int(position.magic),
            "comment": comment[:31],
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": self._filling(info),
        })

    def market_order(self, symbol: str, direction: int, lots: float, sl: float, tp: float,
                     magic: int, max_slippage_points: int, comment: str = "gold-smc"):
        info = self.symbol_info(symbol)
        tick = self.tick(symbol)
        filling = self._filling(info)
        request = {
            "action": mt5.TRADE_ACTION_DEAL,
            "symbol": symbol,
            "volume": float(lots),
            "type": mt5.ORDER_TYPE_BUY if direction == 1 else mt5.ORDER_TYPE_SELL,
            "price": tick.ask if direction == 1 else tick.bid,
            "sl": round(sl, info.digits),
            "tp": round(tp, info.digits),
            "deviation": int(max_slippage_points),
            "magic": int(magic),
            "comment": comment[:31],
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": filling,
        }
        return self._send(request)
