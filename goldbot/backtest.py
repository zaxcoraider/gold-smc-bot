"""Replays the strategy on past bars and reports how it would have done.

Usage:  python3 -m goldbot.backtest data/gold_m15.csv [--risk 1] [--trades out.csv]

Rules of the simulation (kept on the cautious side):
- Trade opens at the NEXT candle's open after the signal, plus the spread.
- If SL and TP are both touched inside one candle, we count it as a LOSS.
- If a candle gaps past the SL, the exit is at that candle's open (worse than SL).
- One trade at a time, daily loss limit and max trades per day like the live bot.
"""
import argparse
import csv

from .config import load_config
from .data import load_csv
from .risk import lot_size
from .smc import find_signals


def exit_price_for(bar, direction, sl, tp, spread):
    """Exit price if this candle hits the SL or TP of an open trade, else None.

    Prices on the chart are BID. A buy closes at bid; a sell closes at ask (= bid + spread).
    If both are touched in one candle we assume the SL came first (worst case).
    """
    d = direction
    hi, lo, op = (bar.high, bar.low, bar.open) if d == 1 else (bar.high + spread, bar.low + spread, bar.open + spread)
    if d * (op - sl) <= 0:
        return op                                   # gapped through the stop
    if (lo <= sl) if d == 1 else (hi >= sl):
        return sl
    if (hi >= tp) if d == 1 else (lo <= tp):
        return tp
    return None


def run(bars, strat, risk_percent, start_balance, spread, contract_size, commission_per_lot,
        max_daily_loss_percent, max_trades_per_day):
    signals = {s.index: s for s in find_signals(bars, strat)}
    balance = peak = start_balance
    max_dd = 0.0
    trades, pos, pending = [], None, None
    day, day_start, day_trades = None, balance, 0

    for t, bar in enumerate(bars):
        if bar.time.date() != day:
            day, day_start, day_trades = bar.time.date(), balance, 0

        # Open the trade signalled by the previous candle.
        if pending and pos is None:
            s = pending
            entry = bar.open + spread if s.direction == 1 else bar.open
            daily_loss = (day_start - balance) / day_start * 100
            ok = (s.direction * (s.tp - entry) > 0 and s.direction * (entry - s.sl) > 0
                  and daily_loss < max_daily_loss_percent and day_trades < max_trades_per_day)
            lots = lot_size(balance, risk_percent, abs(entry - s.sl), contract_size) if ok else 0
            if lots > 0:
                pos = dict(sig=s, entry=entry, lots=lots, open_time=bar.time)
                day_trades += 1
        pending = None

        # Manage the open trade.
        if pos:
            s, d = pos["sig"], pos["sig"].direction
            exit_price = exit_price_for(bar, d, s.sl, s.tp, spread)
            if exit_price is not None:
                pnl = d * (exit_price - pos["entry"]) * contract_size * pos["lots"] - commission_per_lot * pos["lots"]
                balance += pnl
                trades.append(dict(open_time=pos["open_time"], close_time=bar.time,
                                   side="BUY" if d == 1 else "SELL", structure=s.structure,
                                   lots=pos["lots"], entry=round(pos["entry"], 2), sl=round(s.sl, 2),
                                   tp=round(s.tp, 2), exit=round(exit_price, 2), pnl=round(pnl, 2),
                                   balance=round(balance, 2)))
                pos = None
                peak = max(peak, balance)
                max_dd = max(max_dd, (peak - balance) / peak * 100)

        if t in signals and pos is None:
            pending = signals[t]

    return trades, balance, max_dd, len(signals)


def summarize(trades, start, end, max_dd, n_signals, risk):
    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] <= 0]
    gross_win = sum(t["pnl"] for t in wins)
    gross_loss = -sum(t["pnl"] for t in losses)
    streak = worst = 0
    for t in trades:
        streak = streak + 1 if t["pnl"] <= 0 else 0
        worst = max(worst, streak)
    print(f"--- Risk {risk}% per trade ---")
    print(f"Signals found        : {n_signals}")
    print(f"Trades taken         : {len(trades)}")
    if trades:
        print(f"Win rate             : {len(wins) / len(trades) * 100:.1f}%")
        print(f"Profit factor        : {gross_win / gross_loss:.2f}" if gross_loss else "Profit factor        : n/a (no losses)")
        print(f"Worst losing streak  : {worst} in a row")
    print(f"Start -> end balance : {start:,.2f} -> {end:,.2f}  ({(end - start) / start * 100:+.1f}%)")
    print(f"Biggest drop (max DD): {max_dd:.1f}%")


def main():
    ap = argparse.ArgumentParser(description="Backtest the gold SMC strategy on a CSV of bars.")
    ap.add_argument("csv", help="CSV with time,open,high,low,close (bid prices)")
    ap.add_argument("--risk", type=float, help="risk %% per trade (default: config.toml)")
    ap.add_argument("--config", default=None, help="settings file (default: config.toml)")
    ap.add_argument("--balance", type=float, help="starting balance (default: config.toml)")
    ap.add_argument("--trades", help="save the list of trades to this CSV file")
    args = ap.parse_args()

    cfg = load_config(args.config) if args.config else load_config()
    bt, rk = cfg["backtest"], cfg["risk"]
    risk = args.risk if args.risk is not None else rk["risk_percent"]
    if args.balance is not None:
        bt["starting_balance"] = args.balance
    bars = load_csv(args.csv)
    print(f"Bars: {len(bars)}  from {bars[0].time:%Y-%m-%d %H:%M} to {bars[-1].time:%Y-%m-%d %H:%M} UTC")

    trades, end, max_dd, n_sig = run(bars, cfg["strategy_obj"], risk, bt["starting_balance"], bt["spread"],
                                     bt["contract_size"], bt["commission_per_lot"],
                                     rk["max_daily_loss_percent"], rk["max_trades_per_day"])
    summarize(trades, bt["starting_balance"], end, max_dd, n_sig, risk)

    if args.trades and trades:
        with open(args.trades, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(trades[0]))
            w.writeheader()
            w.writerows(trades)
        print(f"Trades saved to {args.trades}")


if __name__ == "__main__":
    main()
