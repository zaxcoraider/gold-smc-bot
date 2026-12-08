"""Checks the strategy rules on hand-made candles.  Run:  python3 -m unittest discover tests"""
import unittest
from datetime import datetime, timedelta, timezone

from goldbot.backtest import run
from goldbot.data import Bar
from goldbot.risk import lot_size
from goldbot.smc import StrategyConfig, _mirror, find_signals

CFG = StrategyConfig(swing_length=2, min_fvg_atr=0, sl_buffer_atr=0, min_rr=1.5,
                     session_start_hour_utc=0, session_end_hour_utc=24)

# (open, high, low, close)
BULLISH_SETUP = [
    (100, 101, 99, 100),
    (100, 102, 99.5, 101),
    (101, 140, 100, 108),       # 2: swing high 140 = buy-side liquidity (the TP target)
    (108, 108.5, 104, 105),
    (105, 106, 102, 103),
    (103, 104, 100, 101),
    (101, 102, 97, 98),
    (98, 99, 95, 96),           # 7: swing low 95 = sell-side liquidity
    (96, 104, 96.5, 103),       # 8: swing high 104 = a LOWER high -> breaking it is a CHoCH
    (103, 103.5, 99, 100),
    (100, 101, 97, 98),
    (98, 99, 94, 98.5),         # 11: SWEEP - wick to 94 below 95, close back above
    (98.5, 103, 98, 102.5),
    (102.5, 109, 104.5, 108.5), # 13: closes above 104 = CHoCH, and leaves FVG 99 -> 104.5
    (108.5, 109.5, 106, 107),
    (107, 107.5, 103, 106),     # 15: dips into FVG but bearish candle -> no entry
    (106, 107, 102, 106.5),     # 16: dips into FVG and closes bullish -> ENTRY
    (106.5, 112, 106, 111),
    (111, 125, 110, 124),
    (124, 141, 123, 139),       # 19: reaches 140 -> TP
    (139, 140, 135, 136),
]


def make_bars(rows):
    t0 = datetime(2026, 1, 5, 8, 0, tzinfo=timezone.utc)
    return [Bar(t0 + timedelta(minutes=15 * i), *r) for i, r in enumerate(rows)]


class StrategyTests(unittest.TestCase):
    def test_bullish_setup(self):
        sigs = find_signals(make_bars(BULLISH_SETUP), CFG)
        self.assertEqual(len(sigs), 1)
        s = sigs[0]
        self.assertEqual((s.index, s.direction, s.structure), (16, 1, "CHoCH"))
        self.assertEqual((s.swept_level, s.sweep_extreme), (95, 94))
        self.assertEqual((s.fvg_low, s.fvg_high), (99, 104.5))
        self.assertEqual((s.entry, s.sl, s.tp), (106.5, 94, 140))

    def test_bearish_is_mirror_image(self):
        sigs = find_signals(_mirror(make_bars(BULLISH_SETUP)), CFG)
        self.assertEqual(len(sigs), 1)
        s = sigs[0]
        self.assertEqual((s.index, s.direction, s.structure), (16, -1, "CHoCH"))
        self.assertEqual((s.entry, s.sl, s.tp), (-106.5, -94, -140))
        self.assertEqual((s.fvg_low, s.fvg_high), (-104.5, -99))

    def test_choch_then_bos_immediate_entry(self):
        """Sweep at 11, CHoCH at 13 (breaks lower high 104), swing high 109.5 forms at 14,
        BOS at 17 (closes 111 > 109.5) -> enter right away at 17. FVG 99-104.5 from the move."""
        cfg = StrategyConfig(**{**CFG.__dict__, "structure": "choch_then_bos", "entry": "immediate"})
        sigs = [s for s in find_signals(make_bars(BULLISH_SETUP), cfg) if s.direction == 1]
        self.assertEqual(len(sigs), 1)
        s = sigs[0]
        self.assertEqual((s.index, s.structure), (17, "CHoCH+BOS"))
        self.assertEqual((s.fvg_low, s.fvg_high), (99, 104.5))
        self.assertEqual((s.entry, s.sl, s.tp), (111, 94, 140))

    def test_choch_then_bos_needs_the_second_break(self):
        rows = list(BULLISH_SETUP[:17]) + [(106.5, 109, 106, 108.5), (108.5, 109.4, 107, 109)]  # never > 109.5
        cfg = StrategyConfig(**{**CFG.__dict__, "structure": "choch_then_bos", "entry": "immediate"})
        self.assertEqual([s for s in find_signals(make_bars(rows), cfg) if s.direction == 1], [])

    def test_no_signal_if_sweep_fails(self):
        rows = list(BULLISH_SETUP)
        rows[12] = (98.5, 99, 93, 93.5)  # closes back below the swept level -> setup cancelled
        self.assertEqual([s for s in find_signals(make_bars(rows), CFG) if s.direction == 1], [])

    def test_no_signal_outside_session(self):
        cfg = StrategyConfig(**{**CFG.__dict__, "session_start_hour_utc": 13, "session_end_hour_utc": 20})
        self.assertEqual(find_signals(make_bars(BULLISH_SETUP), cfg), [])

    def test_min_rr_filter(self):
        cfg = StrategyConfig(**{**CFG.__dict__, "min_rr": 3})  # RR here is 33.5/12.5 = 2.68
        self.assertEqual(find_signals(make_bars(BULLISH_SETUP), cfg), [])

    def test_no_lookahead(self):
        """Signals must not change when future candles are added."""
        bars = make_bars(BULLISH_SETUP)
        self.assertEqual(find_signals(bars[:17], CFG), find_signals(bars, CFG))

    def test_backtest_hits_tp(self):
        trades, end, _, _ = run(make_bars(BULLISH_SETUP), CFG, 1.0, 10000, 0.0, 100, 0, 100, 10)
        self.assertEqual(len(trades), 1)
        self.assertEqual(trades[0]["exit"], 140)
        self.assertGreater(end, 10000)


class TwoChartTests(unittest.TestCase):
    def random_walk(self, n=3000, seed=7):
        import random
        rnd = random.Random(seed)
        t0 = datetime(2026, 1, 5, 0, 0, tzinfo=timezone.utc)
        bars, price = [], 2000.0
        for i in range(n):
            o = price
            c = o + rnd.gauss(0, 2)
            h, l = max(o, c) + abs(rnd.gauss(0, 1)), min(o, c) - abs(rnd.gauss(0, 1))
            bars.append(Bar(t0 + timedelta(minutes=5 * i), o, h, l, c))
            price = c
        return bars

    def test_two_chart_has_no_lookahead(self):
        bars = self.random_walk()
        cfg = StrategyConfig(htf_minutes=60, reclaim_bars=3, bos_timeout=36, entry_timeout=36, min_rr=1.0,
                             session_start_hour_utc=0, session_end_hour_utc=24, cancel_on="wick", sl_at="fvg")
        full = find_signals(bars, cfg)
        self.assertGreater(len(full), 0)
        for k in (900, 1700, 2500):
            self.assertEqual(find_signals(bars[:k], cfg), [s for s in full if s.index < k])

    def test_htf_swing_only_ready_after_bigger_candles_close(self):
        from goldbot.smc import _htf_swings
        bars = self.random_walk(600)
        highs, lows, group_of = _htf_swings(bars, 60, 3)
        for ready, _, gi in highs + lows:
            # ready = last 5-minute candle of the H1 candle 3 hours after the swing candle
            self.assertEqual(group_of[ready], gi + 3)
            self.assertEqual(bars[ready].time.minute, 55)


class PracticeModeTests(unittest.TestCase):
    def test_live_step_places_and_closes_trade(self):
        from goldbot.broker_fake import FakeBroker
        from goldbot.config import load_config
        from goldbot.live import step
        cfg = load_config()
        cfg["strategy_obj"] = CFG
        cfg["bot"]["dry_run"] = False
        cfg["risk"].update(risk_percent=1.0, max_spread=1.0)
        broker = FakeBroker(make_bars(BULLISH_SETUP), 10000, spread=0.0, warmup=17)  # bar 16 just closed
        state = {}
        step(broker, cfg, state, None, persist=False)
        self.assertIsNotNone(broker.pos)
        self.assertEqual((broker.pos["dir"], broker.pos["lots"]), (1, 0.08))  # $100 risk / $12.50 stop / $100
        while broker.advance():
            pass
        self.assertEqual(len(broker.closed_trades), 1)
        self.assertEqual(broker.closed_trades[0]["exit"], 140)


class RiskTests(unittest.TestCase):
    def test_lot_size(self):
        # $10,000 x 1% = $100 risk; $10 stop x $100 per lot = $1000/lot -> 0.10 lots
        self.assertEqual(lot_size(10000, 1, 10, 100), 0.10)
        self.assertEqual(lot_size(10000, 10, 10, 100), 1.00)
        self.assertEqual(lot_size(100, 1, 10, 100), 0.0)  # too small for 0.01 lot


if __name__ == "__main__":
    unittest.main()


class HistoryDownloadTests(unittest.TestCase):
    def test_history_bars_in_pieces(self):
        """Pretend MT5 has 50,000 bars and rejects requests bigger than 8,000."""
        from types import SimpleNamespace
        import goldbot.broker_mt5 as bm
        T0 = 1_700_000_000

        def copy_rates_from_pos(symbol, tf, pos, n):
            total = 50_000
            if n > 8000 or pos > total:
                return None
            newest = total - pos               # index of the newest bar in this piece
            oldest = max(0, newest - n + 1)
            return [dict(time=T0 + 300 * i, open=1, high=2, low=0.5, close=1.5) for i in range(oldest, newest + 1)]

        fake = SimpleNamespace(TIMEFRAME_M5=5, copy_rates_from_pos=copy_rates_from_pos, last_error=lambda: (-2, "x"))
        old, bm.mt5 = bm.mt5, fake
        try:
            broker = bm.MT5Broker(None, None, None)
            broker.utc_offset_override = 0
            bars = broker.history_bars("XAUUSD", "M5", 250_000)
        finally:
            bm.mt5 = old
        self.assertEqual(len(bars), 50_000)
        self.assertEqual(bars[0].time.timestamp(), T0)
        self.assertTrue(all(bars[i].time < bars[i + 1].time for i in range(len(bars) - 1)))
