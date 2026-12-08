"""Smart Money Concepts strategy, turned into exact rules a computer can follow.

The steps for a BUY (a SELL is the exact mirror image):

1. Liquidity    - every confirmed swing low is "sell-side liquidity" (stops sit below it).
                  A swing low is a bar whose low is lower than `swing_length` bars on each side.
2. Sweep        - a candle wicks BELOW an untouched swing low but CLOSES back above it.
3. CHoCH / BOS  - within `bos_timeout` bars, a candle CLOSES above the last swing high.
                  If that swing high was a lower high (downtrend) it's a CHoCH, otherwise a BOS.
                  If price closes back below the swept level first, the setup is cancelled.
4. FVG          - in the move from the sweep to the break, find the latest bullish gap:
                  high of candle[i-2] < low of candle[i]. Gap must be >= `min_fvg_atr` x ATR.
5. Entry        - within `entry_timeout` bars, price dips into the FVG and that candle
                  closes bullish (close > open) without closing below the FVG.
                  Trade is entered at the next candle's open.
6. SL / TP      - SL just below the sweep low (+ `sl_buffer_atr` x ATR), or with
                  sl_at = "fvg", just below the bottom of the FVG (tighter stop).
                  TP at the previous liquidity: the nearest untouched swing high above entry.
                  Skip the trade if reward/risk < `min_rr` or there is no target.

No step looks at future candles: a swing only counts after `swing_length` more bars have closed.
"""
from dataclasses import dataclass, replace

from .data import Bar


@dataclass
class StrategyConfig:
    swing_length: int = 3
    liquidity_lookback: int = 300
    bos_timeout: int = 20
    entry_timeout: int = 20
    min_fvg_atr: float = 0.10
    sl_buffer_atr: float = 0.10
    min_rr: float = 1.5
    sl_at: str = "sweep"          # "sweep" = beyond the sweep wick, "fvg" = beyond the far edge of the FVG
    atr_period: int = 14
    session_start_hour_utc: int = 7
    session_end_hour_utc: int = 20


@dataclass
class Signal:
    index: int            # bar index of the entry candle (trade opens at the NEXT bar)
    time: object
    direction: int        # +1 buy, -1 sell
    entry: float          # close of the entry candle (reference price)
    sl: float
    tp: float
    swept_level: float
    sweep_extreme: float
    structure: str        # "CHoCH" or "BOS"
    fvg_low: float
    fvg_high: float

    @property
    def rr(self) -> float:
        return abs(self.tp - self.entry) / abs(self.entry - self.sl)


@dataclass
class _Swing:
    price: float
    index: int
    taken: bool = False


def atr_series(bars: list[Bar], period: int) -> list[float]:
    out, trs = [], []
    for i, b in enumerate(bars):
        tr = b.high - b.low if i == 0 else max(b.high - b.low, abs(b.high - bars[i - 1].close),
                                                abs(b.low - bars[i - 1].close))
        trs.append(tr)
        window = trs[-period:]
        out.append(sum(window) / len(window))
    return out


def _in_session(bar: Bar, cfg: StrategyConfig) -> bool:
    start, end, h = cfg.session_start_hour_utc, cfg.session_end_hour_utc, bar.time.hour
    return start <= h < end if start <= end else (h >= start or h < end)


def _bullish_signals(bars: list[Bar], cfg: StrategyConfig) -> list[Signal]:
    L = cfg.swing_length
    atr = atr_series(bars, cfg.atr_period)
    highs: list[_Swing] = []
    lows: list[_Swing] = []
    setup = None
    signals = []

    for t, bar in enumerate(bars):
        # 0. Mark liquidity that this candle trades through.
        for s in highs:
            if not s.taken and bar.high > s.price:
                s.taken = True
        swept = []
        for s in lows:
            if not s.taken and bar.low < s.price:
                s.taken = True
                if t - s.index <= cfg.liquidity_lookback:
                    swept.append(s)

        # 5 + 6. Waiting for price to return into the FVG.
        if setup and setup["stage"] == "entry":
            if t > setup["deadline"] or bar.low <= setup["sweep_extreme"] or bar.close < setup["fvg_low"]:
                setup = None
            elif bar.low <= setup["fvg_high"] and bar.close > bar.open:
                sl_base = setup["sweep_extreme"] if cfg.sl_at == "sweep" else setup["fvg_low"]
                sl = sl_base - cfg.sl_buffer_atr * atr[t]
                targets = [s.price for s in highs
                           if not s.taken and s.price > bar.close and t - s.index <= cfg.liquidity_lookback]
                if targets and _in_session(bar, cfg) and bar.close > sl:
                    sig = Signal(t, bar.time, 1, bar.close, sl, min(targets), setup["swept_level"],
                                 setup["sweep_extreme"], setup["structure"], setup["fvg_low"], setup["fvg_high"])
                    if sig.rr >= cfg.min_rr:
                        signals.append(sig)
                setup = None

        # 3 + 4. Waiting for the structure break after a sweep.
        elif setup and setup["stage"] == "bos":
            if bar.close < setup["swept_level"] or t > setup["deadline"]:
                setup = None
            else:
                setup["sweep_extreme"] = min(setup["sweep_extreme"], bar.low)
                if bar.close > setup["bos_level"]:
                    fvg = None
                    for i in range(t, setup["sweep_index"] + 1, -1):
                        lo, hi = bars[i - 2].high, bars[i].low
                        if hi - lo < max(cfg.min_fvg_atr * atr[i], 1e-9):
                            continue
                        if any(bars[j].low < lo for j in range(i + 1, t + 1)):
                            continue  # gap already fully filled
                        fvg = (lo, hi)
                        break
                    if fvg:
                        setup.update(stage="entry", fvg_low=fvg[0], fvg_high=fvg[1],
                                     deadline=t + cfg.entry_timeout)
                    else:
                        setup = None

        # 2. A new sweep (only replaces a setup that is still waiting for its break).
        reclaimed = [s for s in swept if bar.close > s.price]
        if reclaimed and (setup is None or setup["stage"] == "bos"):
            confirmed_highs = [s for s in highs if s.price > bar.close]
            if confirmed_highs:
                last = confirmed_highs[-1]
                before = [s for s in highs if s.index < last.index]
                structure = "CHoCH" if before and last.price < before[-1].price else "BOS"
                setup = dict(stage="bos", sweep_index=t, sweep_extreme=bar.low,
                             swept_level=min(s.price for s in reclaimed), bos_level=last.price,
                             structure=structure, deadline=t + cfg.bos_timeout)

        # 1. Confirm the swing point from L bars ago (now that L bars after it have closed).
        p = t - L
        if p >= L:
            if bars[p].high > max(b.high for b in bars[p - L:p]) and bars[p].high >= max(b.high for b in bars[p + 1:t + 1]):
                highs.append(_Swing(bars[p].high, p))
            if bars[p].low < min(b.low for b in bars[p - L:p]) and bars[p].low <= min(b.low for b in bars[p + 1:t + 1]):
                lows.append(_Swing(bars[p].low, p))

    return signals


def _mirror(bars: list[Bar]) -> list[Bar]:
    return [Bar(b.time, -b.open, -b.low, -b.high, -b.close) for b in bars]


def find_signals(bars: list[Bar], cfg: StrategyConfig) -> list[Signal]:
    """All buy and sell signals in the bars, oldest first."""
    buys = _bullish_signals(bars, cfg)
    sells = [replace(s, direction=-1, entry=-s.entry, sl=-s.sl, tp=-s.tp, swept_level=-s.swept_level,
                     sweep_extreme=-s.sweep_extreme, fvg_low=-s.fvg_high, fvg_high=-s.fvg_low)
             for s in _bullish_signals(_mirror(bars), cfg)]
    return sorted(buys + sells, key=lambda s: s.index)
