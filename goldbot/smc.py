"""Smart Money Concepts strategy, turned into exact rules a computer can follow.

The steps for a BUY (a SELL is the exact mirror image):

1. Liquidity    - every confirmed swing low is "sell-side liquidity" (stops sit below it).
                  A swing low is a candle whose low is lower than `swing_length` candles on each side.
                  TWO-CHART MODE (htf_minutes > 0): liquidity comes from the BIGGER chart
                  (e.g. H1 swing lows, using `htf_swing_length`), everything else from the loaded chart.
2. Sweep        - a candle wicks BELOW an untouched liquidity level, and within `reclaim_bars`
                  candles (0 = the same candle) price CLOSES back above it.
3. CHoCH / BOS  - within `bos_timeout` candles, a candle CLOSES above the last swing high of the
                  loaded chart. If that swing high was a lower high (downtrend) it's a CHoCH,
                  otherwise a BOS. With structure = "choch_then_bos" BOTH are required: the first
                  break must be a CHoCH, then within `bos_timeout` more candles price must close
                  above the newest swing high formed after it (the BOS). If price first closes back below the swept level
                  (cancel_on = "level") or below the sweep wick (cancel_on = "wick"), it's cancelled.
4. FVG          - in the move from the sweep to the break (the sweep candle itself may be the
                  middle candle of the gap), find the latest bullish gap:
                  high of candle[i-2] < low of candle[i]. Gap must be >= `min_fvg_atr` x ATR.
5. Entry        - entry = "retest": within `entry_timeout` candles, price dips into the FVG and
                  that candle closes bullish without closing below the FVG.
                  entry = "immediate": straight away, on the close of the breaking candle.
                  Either way the trade is entered at the next candle's open.
6. SL / TP      - SL just below the sweep low (+ `sl_buffer_atr` x ATR), or with
                  sl_at = "fvg", just below the bottom of the FVG (tighter stop), or with
                  sl_at = "swing", just below the previous swing low under the FVG.
                  tp_mode = "first_at_rr": TP at the first liquidity at least min_rr x risk away.
                  TP at the previous liquidity: the nearest untouched liquidity high above entry
                  (from the bigger chart in two-chart mode). Skip if reward/risk < `min_rr`.

No step looks at future candles: a swing only counts after `swing_length` more candles have
closed, and a bigger-chart candle only counts once it has fully closed.
"""
from dataclasses import dataclass, replace

from .data import Bar


@dataclass
class StrategyConfig:
    swing_length: int = 3
    liquidity_lookback: int = 300  # in candles of the liquidity chart (the bigger one in two-chart mode)
    structure_lookback: int = 300  # in candles of the loaded chart, for the CHoCH/BOS swing high
    bos_timeout: int = 20
    entry_timeout: int = 20
    min_fvg_atr: float = 0.10
    sl_buffer_atr: float = 0.10
    min_rr: float = 1.5
    sl_at: str = "sweep"           # "sweep" = beyond the sweep wick, "fvg" = beyond the far edge of the FVG,
                                   # "swing" = beyond the previous swing low (high for sells) outside the FVG
    tp_mode: str = "nearest"       # "nearest" = nearest liquidity, "first_at_rr" = first liquidity >= min_rr x risk away
    atr_period: int = 14
    session_start_hour_utc: int = 7
    session_end_hour_utc: int = 20
    htf_minutes: int = 0           # 0 = one chart. 60 = liquidity from H1, 240 = from H4
    htf_swing_length: int = 3
    reclaim_bars: int = 0          # candles allowed to close back after the sweep wick (0 = same candle)
    structure: str = "either"      # "either" = one break (CHoCH or BOS), "choch_then_bos" = a CHoCH, then a BOS
    entry: str = "retest"          # "retest" = wait for price to dip into the FVG, "immediate" = enter on the break
    cancel_on: str = "level"       # before the CHoCH/BOS, cancel if a candle closes below:
                                   #   "level" = the swept liquidity level, "wick" = the sweep wick low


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
    index: int            # position on the chart the swing came from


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


def _htf_swings(bars: list[Bar], htf_minutes: int, L: int):
    """Builds bigger-chart candles from the loaded ones and finds their swing points.

    Returns (highs, lows, group_of):
      highs/lows: lists of (ready_index, price, htf_index), where ready_index is the loaded-chart
                  candle after which the swing is confirmed (all candles it needs have closed)
      group_of:   for each loaded candle, the index of the bigger-chart candle it belongs to
    """
    period = htf_minutes * 60
    step = min((bars[i].time - bars[i - 1].time).total_seconds() for i in range(1, min(len(bars), 50))) \
        if len(bars) > 1 else 60
    groups, group_of = [], []   # group: [key, first, last, high, low]
    for i, b in enumerate(bars):
        key = int(b.time.timestamp() // period)
        if groups and groups[-1][0] == key:
            g = groups[-1]
            g[2], g[3], g[4] = i, max(g[3], b.high), min(g[4], b.low)
        else:
            groups.append([key, i, i, b.high, b.low])
        group_of.append(len(groups) - 1)

    # When is each bigger candle known to be finished?
    done_at = []
    for gi, (key, first, last, _, _) in enumerate(groups):
        if bars[last].time.timestamp() + step >= (key + 1) * period:
            done_at.append(last)                   # its final small candle has closed
        elif gi + 1 < len(groups):
            done_at.append(groups[gi + 1][1])      # a gap (e.g. weekend): known once the next one starts
        else:
            done_at.append(None)                   # still forming

    highs, lows = [], []
    for p in range(L, len(groups) - L):
        ready = done_at[p + L]
        if ready is None:
            continue
        before, after = groups[p - L:p], groups[p + 1:p + L + 1]
        if groups[p][3] > max(g[3] for g in before) and groups[p][3] >= max(g[3] for g in after):
            highs.append((ready, groups[p][3], p))
        if groups[p][4] < min(g[4] for g in before) and groups[p][4] <= min(g[4] for g in after):
            lows.append((ready, groups[p][4], p))
    highs.sort()
    lows.sort()
    return highs, lows, group_of


def _bullish_signals(bars: list[Bar], cfg: StrategyConfig, want_setup: bool = False):
    """Buy signals. With want_setup=True returns (signals, the setup still in progress at the end)."""
    L = cfg.swing_length
    atr = atr_series(bars, cfg.atr_period)
    two_chart = cfg.htf_minutes > 0
    if two_chart:
        htf_highs, htf_lows, group_of = _htf_swings(bars, cfg.htf_minutes, cfg.htf_swing_length)
        hp = lp = 0

    def liq_pos(t):  # where we are, in candles of the liquidity chart
        return group_of[t] if two_chart else t

    own_highs: list[_Swing] = []      # loaded-chart swing highs (for CHoCH/BOS)
    own_lows: list[_Swing] = []       # loaded-chart swing lows (for sl_at = "swing")
    liq_highs: list[_Swing] = []      # untouched buy-side liquidity (TP targets)
    liq_lows: list[_Swing] = []       # untouched sell-side liquidity (sweep candidates)
    pending = []                      # levels wicked through, waiting for a close back above
    setup = None
    signals = []

    for t, bar in enumerate(bars):
        now = liq_pos(t)

        # 0. Liquidity this candle trades through is used up.
        liq_highs = [s for s in liq_highs if bar.high <= s.price]
        swept = [s for s in liq_lows if bar.low < s.price]
        if swept:
            liq_lows = [s for s in liq_lows if bar.low >= s.price]
            pending += [dict(level=s.price, extreme=bar.low, index=t, expires=t + cfg.reclaim_bars)
                        for s in swept if now - s.index <= cfg.liquidity_lookback]
        for p in pending:
            p["extreme"] = min(p["extreme"], bar.low)
        reclaimed = [p for p in pending if bar.close > p["level"]]
        pending = [p for p in pending if bar.close <= p["level"] and p["expires"] > t]

        def try_signal(setup):
            """Signal on this candle's close if SL/TP/session/RR rules allow it."""
            if cfg.sl_at == "sweep":
                sl_base = setup["sweep_extreme"]
            elif cfg.sl_at == "fvg":
                sl_base = setup["fvg_low"]
            else:  # previous swing low below the FVG (falls back to the sweep wick)
                below = [s for s in own_lows if s.price < setup["fvg_low"]]
                sl_base = below[-1].price if below else setup["sweep_extreme"]
            sl = sl_base - cfg.sl_buffer_atr * atr[t]
            targets = sorted(s.price for s in liq_highs
                             if s.price > bar.close and now - s.index <= cfg.liquidity_lookback)
            if cfg.tp_mode == "first_at_rr":
                targets = [p for p in targets if p - bar.close >= cfg.min_rr * (bar.close - sl)]
            if targets and _in_session(bar, cfg) and bar.close > sl:
                sig = Signal(t, bar.time, 1, bar.close, sl, targets[0], setup["swept_level"],
                             setup["sweep_extreme"], setup["structure"], setup["fvg_low"], setup["fvg_high"])
                if sig.rr >= cfg.min_rr:
                    signals.append(sig)

        # 5 + 6. Waiting for price to return into the FVG (entry = "retest").
        if setup and setup["stage"] == "entry":
            if t > setup["deadline"] or bar.low <= setup["sweep_extreme"] or bar.close < setup["fvg_low"]:
                setup = None
            elif bar.low <= setup["fvg_high"] and bar.close > bar.open:
                try_signal(setup)
                setup = None

        # 3 + 4. Waiting for the structure break(s) after a sweep.
        elif setup and setup["stage"] in ("bos", "bos2"):
            line = setup["swept_level"] if cfg.cancel_on == "level" else setup["sweep_extreme"]
            if setup["stage"] == "bos2":
                # After the CHoCH: the BOS level is the newest swing high formed since the CHoCH.
                newer = [s for s in own_highs if s.index >= setup["choch_index"]]
                setup["bos_level"] = newer[-1].price if newer else None
            if bar.close < line or t > setup["deadline"]:
                setup = None
            elif setup["bos_level"] is None:
                setup["sweep_extreme"] = min(setup["sweep_extreme"], bar.low)
            elif setup["stage"] == "bos" and cfg.structure == "choch_then_bos" and bar.close > setup["bos_level"]:
                setup["sweep_extreme"] = min(setup["sweep_extreme"], bar.low)
                if setup["structure"] == "CHoCH":       # first break must be a reversal (CHoCH) ...
                    setup.update(stage="bos2", choch_index=t, bos_level=None, deadline=t + cfg.bos_timeout)
                else:
                    setup = None
            else:
                setup["sweep_extreme"] = min(setup["sweep_extreme"], bar.low)
                if bar.close > setup["bos_level"]:      # ... then (or only) the BOS
                    if setup["stage"] == "bos2":
                        setup["structure"] = "CHoCH+BOS"
                    fvg = None
                    # FVG = gap between candle i-2 and candle i; the sweep candle may be the middle one
                    for i in range(t, setup["sweep_index"], -1):
                        lo, hi = bars[i - 2].high, bars[i].low
                        if hi - lo < max(cfg.min_fvg_atr * atr[i], 1e-9):
                            continue
                        if any(bars[j].low < lo for j in range(i + 1, t + 1)):
                            continue  # gap already fully filled
                        fvg = (lo, hi)
                        break
                    if fvg and cfg.entry == "immediate":
                        setup.update(fvg_low=fvg[0], fvg_high=fvg[1])
                        try_signal(setup)
                        setup = None
                    elif fvg:
                        setup.update(stage="entry", fvg_low=fvg[0], fvg_high=fvg[1],
                                     deadline=t + cfg.entry_timeout)
                    else:
                        setup = None

        # 2. A new sweep (only replaces a setup that is still waiting for its break).
        if reclaimed and (setup is None or setup["stage"] == "bos"):
            above = [s for s in own_highs if s.price > bar.close and t - s.index <= cfg.structure_lookback]
            if above:
                last = above[-1]
                before = [s for s in own_highs if s.index < last.index]
                structure = "CHoCH" if before and last.price < before[-1].price else "BOS"
                setup = dict(stage="bos", sweep_index=min(p["index"] for p in reclaimed),
                             sweep_extreme=min(p["extreme"] for p in reclaimed),
                             swept_level=min(p["level"] for p in reclaimed), bos_level=last.price,
                             structure=structure, deadline=t + cfg.bos_timeout)

        # 1. Confirm swing points now that enough candles after them have closed.
        p = t - L
        if p >= L:
            if bars[p].high > max(b.high for b in bars[p - L:p]) and bars[p].high >= max(b.high for b in bars[p + 1:t + 1]):
                own_highs.append(_Swing(bars[p].high, p))
                if not two_chart:
                    liq_highs.append(_Swing(bars[p].high, p))
            if bars[p].low < min(b.low for b in bars[p - L:p]) and bars[p].low <= min(b.low for b in bars[p + 1:t + 1]):
                own_lows.append(_Swing(bars[p].low, p))
                if not two_chart:
                    liq_lows.append(_Swing(bars[p].low, p))
        if two_chart:
            while hp < len(htf_highs) and htf_highs[hp][0] <= t:
                _, price, gi = htf_highs[hp]
                if bar.high <= price:
                    liq_highs.append(_Swing(price, gi))
                hp += 1
            while lp < len(htf_lows) and htf_lows[lp][0] <= t:
                _, price, gi = htf_lows[lp]
                if bar.low >= price:
                    liq_lows.append(_Swing(price, gi))
                lp += 1

        # Keep the lists short (old levels are ignored anyway).
        if t % 200 == 0:
            own_highs = [s for s in own_highs if t - s.index <= cfg.structure_lookback]
            own_lows = [s for s in own_lows if t - s.index <= cfg.structure_lookback]
            liq_highs = [s for s in liq_highs if now - s.index <= cfg.liquidity_lookback]
            liq_lows = [s for s in liq_lows if now - s.index <= cfg.liquidity_lookback]

    return (signals, setup) if want_setup else signals


def _mirror(bars: list[Bar]) -> list[Bar]:
    return [Bar(b.time, -b.open, -b.low, -b.high, -b.close) for b in bars]


def find_signals(bars: list[Bar], cfg: StrategyConfig) -> list[Signal]:
    """All buy and sell signals in the bars, oldest first."""
    buys = _bullish_signals(bars, cfg)
    sells = [replace(s, direction=-1, entry=-s.entry, sl=-s.sl, tp=-s.tp, swept_level=-s.swept_level,
                     sweep_extreme=-s.sweep_extreme, fvg_low=-s.fvg_high, fvg_high=-s.fvg_low)
             for s in _bullish_signals(_mirror(bars), cfg)]
    return sorted(buys + sells, key=lambda s: s.index)


def pending_setups(bars: list[Bar], cfg: StrategyConfig, bar_minutes: int) -> dict:
    """Plain-English description of the buy and sell setups still being built on the last candle,
    as {"BUY": text, "SELL": text} (a side is missing when nothing is in progress)."""
    from datetime import timedelta
    out = {}
    last_t = len(bars) - 1

    def when(index):
        if index <= last_t:
            return bars[index].time.strftime("%d %b %H:%M")
        return (bars[-1].time + timedelta(minutes=bar_minutes * (index - last_t))).strftime("%d %b %H:%M")

    for side, data, sign in (("BUY", bars, 1), ("SELL", _mirror(bars), -1)):
        _, st = _bullish_signals(data, cfg, want_setup=True)
        if not st:
            continue
        up, down = ("above", "below") if sign == 1 else ("below", "above")
        px = lambda v: abs(v)
        swept = f"swept {'sell' if sign == 1 else 'buy'}-side liquidity {px(st['swept_level']):.2f} " \
                f"(wick {px(st['sweep_extreme']):.2f}) at {when(st['sweep_index'])} UTC"
        line = st["swept_level"] if cfg.cancel_on == "level" else st["sweep_extreme"]
        if st["stage"] in ("bos", "bos2"):
            if st.get("bos_level") is None:
                out[side] = (f"{swept}. CHoCH done; waiting for a new swing point to form for the BOS "
                           f"(until {when(st['deadline'])} UTC).")
            else:
                out[side] = (f"{swept}. Waiting for a candle to CLOSE {up} {px(st['bos_level']):.2f} "
                           f"({'CHoCH' if st['structure'] == 'CHoCH' else 'BOS'}) until {when(st['deadline'])} UTC. "
                           f"Cancelled if a candle closes {down} {px(line):.2f}.")
        elif st["stage"] == "entry":
            lo, hi = sorted((px(st["fvg_low"]), px(st["fvg_high"])))
            out[side] = (f"{swept}. {st['structure']} done. FVG {lo:.2f}-{hi:.2f}. Waiting for price to come "
                       f"back into the FVG and a {'bullish' if sign == 1 else 'bearish'} candle to close there, "
                       f"until {when(st['deadline'])} UTC. Cancelled if a candle closes {down} "
                       f"{px(st['fvg_low']):.2f} or price goes past the sweep wick {px(st['sweep_extreme']):.2f}.")
    return out
