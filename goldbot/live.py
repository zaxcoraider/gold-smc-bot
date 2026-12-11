"""The live bot. Run on the Windows machine where MT5 is installed:

    python -m goldbot.live

Every time a candle closes it re-runs the strategy on the latest bars. If the candle that
just closed is an entry candle, it checks the safety rules and places the trade
(or only logs it when dry_run = true).
"""
import json
import logging
import os
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

from .broker_mt5 import BrokerError, MT5Broker
from .config import ROOT, load_config, load_env
from .risk import lot_size
from .smc import find_signals, pending_setups

LOG_DIR = ROOT / "logs"
STATE_FILE = LOG_DIR / "state.json"
LOG_FILE = LOG_DIR / "bot.log"
log = logging.getLogger("goldbot")


def setup_logging():
    LOG_DIR.mkdir(exist_ok=True)
    fmt = logging.Formatter("%(asctime)s  %(levelname)-7s %(message)s")
    for h in (logging.StreamHandler(sys.stdout), logging.FileHandler(LOG_FILE, encoding="utf-8")):
        h.setFormatter(fmt)
        log.addHandler(h)
    log.setLevel(logging.INFO)


def load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps({k: v for k, v in state.items() if not k.startswith("_")}, indent=2))


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Run the gold SMC bot on MT5.")
    ap.add_argument("--config", default=None, help="settings file (default: config.toml)")
    args = ap.parse_args()
    global LOG_FILE, STATE_FILE
    if args.config:  # e.g. config_m1.toml -> logs/bot_m1.log + logs/state_m1.json, so two bots don't mix
        suffix = Path(args.config).stem.replace("config", "").strip("_-") or "alt"
        LOG_FILE, STATE_FILE = LOG_DIR / f"bot_{suffix}.log", LOG_DIR / f"state_{suffix}.json"
    setup_logging()
    load_env()
    cfg = load_config(args.config) if args.config else load_config()
    mk, rk, bot, strat = cfg["market"], cfg["risk"], cfg["bot"], cfg["strategy_obj"]
    symbol, tf, magic = mk["symbol"], mk["timeframe"], bot["magic_number"]

    # With a .env login the bot logs in itself; without one it uses the MT5 window that is
    # already open and logged in (simplest for a demo account).
    login = os.environ.get("MT5_LOGIN")
    broker = MT5Broker(int(login) if login else None, os.environ.get("MT5_PASSWORD"), os.environ.get("MT5_SERVER"),
                       os.environ.get("MT5_TERMINAL_PATH") or None)
    if not login:
        log.info("No .env login: using the MT5 window that is already open and logged in.")
    if bot.get("server_utc_offset_hours") not in (None, "auto"):
        broker.utc_offset_override = float(bot["server_utc_offset_hours"])
    broker.connect()

    acct = broker.account()
    demo = broker.is_demo()
    log.info("Connected: account %s on %s | %s | balance %.2f %s", acct.login, acct.server,
             "DEMO" if demo else "REAL MONEY", acct.balance, acct.currency)
    if not demo and not bot["allow_live"]:
        broker.shutdown()
        sys.exit("This is a REAL-MONEY account and allow_live = false in config.toml. Stopping.")
    broker.symbol_info(symbol)
    log.info("Trading %s %s | risk %.1f%% | dry_run=%s", symbol, tf, rk["risk_percent"], bot["dry_run"])
    if rk["risk_percent"] > 2:
        log.warning("Risk per trade is %.1f%%. Five losses in a row would cost about %.0f%% of the account.",
                    rk["risk_percent"], (1 - (1 - rk["risk_percent"] / 100) ** 5) * 100)

    state = load_state()
    last_bar_time = None
    errors_in_a_row = 0
    try:
        while True:
            try:
                new_time = step(broker, cfg, state, last_bar_time)
                if last_bar_time is None and new_time is not None:
                    log.info("Watching. Last closed candle: %s UTC. A status line follows every hour.",
                             new_time.strftime("%Y-%m-%d %H:%M"))
                last_bar_time = new_time
                errors_in_a_row = 0
            except BrokerError as e:
                errors_in_a_row += 1
                log.error("%s", e)
                if errors_in_a_row >= 3:  # MT5 probably lost its connection: reconnect instead of waiting forever
                    log.warning("%d errors in a row: reconnecting to MT5.", errors_in_a_row)
                    try:
                        broker.shutdown()
                        broker.connect()
                        log.info("Reconnected to MT5.")
                        errors_in_a_row = 0
                    except BrokerError as e2:
                        log.error("Reconnect failed (will try again): %s", e2)
                        time.sleep(30)
            except Exception:  # never die silently: log the full error and keep going
                log.exception("Unexpected error (bot keeps running, please send this to Claude)")
            time.sleep(bot["poll_seconds"])
    except KeyboardInterrupt:
        log.info("Stopped by user.")
    finally:
        broker.shutdown()


def step(broker, cfg: dict, state: dict, last_bar_time, persist: bool = True):
    """Handle one poll. `broker` is MT5Broker (real) or FakeBroker (practice mode)."""
    mk, rk, bot, strat = cfg["market"], cfg["risk"], cfg["bot"], cfg["strategy_obj"]
    symbol, magic = mk["symbol"], bot["magic_number"]

    bars = broker.closed_bars(symbol, mk["timeframe"], bot["bars_to_load"])
    if bars[-1].time == last_bar_time:
        return last_bar_time  # no new candle yet

    # Daily bookkeeping (UTC day).
    acct = broker.account()
    today = broker.now().date().isoformat()
    if state.get("day") != today:
        state.update(day=today, day_start_balance=acct.balance, trades_today=0)
        log.info("NEW TRADING DAY %s (UTC): trade count reset to 0 of %d. Start balance %.2f.",
                 today, rk["max_trades_per_day"], acct.balance)
        if persist:
            save_state(state)

    # Tell the user what the bot is waiting for, whenever that changes.
    tf_minutes = {"M1": 1, "M5": 5, "M15": 15, "M30": 30, "H1": 60, "H4": 240}.get(mk["timeframe"].upper(), 5)
    watching = pending_setups(bars, strat, tf_minutes)
    before = state.get("_watching")
    if watching != before:
        before = before or {}
        for side in ("BUY", "SELL"):
            if watching.get(side) != before.get(side):
                if side in watching:
                    log.info("WATCHING %s: %s", side, watching[side])
                elif side in before:
                    log.info("WATCHING %s: setup ended (traded, cancelled or ran out of time).", side)
        if not watching and not state.get("_watching_said_nothing"):
            log.info("WATCHING nothing yet: no liquidity sweep in progress.")
        state["_watching_said_nothing"] = not watching
        state["_watching"] = watching

    signals = [s for s in find_signals(bars, strat) if s.index == len(bars) - 1]
    if not signals:
        msg_level = logging.INFO if bars[-1].time.minute == 0 else logging.DEBUG  # heartbeat once an hour
        log.log(msg_level, "Candle %s UTC closed: no setup. Balance %.2f, equity %.2f, trades today %d.",
                bars[-1].time.strftime("%Y-%m-%d %H:%M"), acct.balance, acct.equity, state["trades_today"])
        return bars[-1].time
    s = signals[0]
    side = "BUY" if s.direction == 1 else "SELL"
    log.info("SIGNAL %s (%s) | sweep %.2f | FVG %.2f-%.2f | SL %.2f | TP %.2f | RR %.2f",
             side, s.structure, s.swept_level, s.fvg_low, s.fvg_high, s.sl, s.tp, s.rr)

    # --- safety checks -----------------------------------------------------------
    daily_loss = (state["day_start_balance"] - acct.equity) / state["day_start_balance"] * 100
    if broker.positions(symbol, magic):
        return skip("a trade is already open", bars)
    if daily_loss >= rk["max_daily_loss_percent"]:
        return skip(f"daily loss limit hit ({daily_loss:.1f}%). {next_day_text(broker)}", bars)
    if state["trades_today"] >= rk["max_trades_per_day"]:
        return skip(f"{state['trades_today']} of {rk['max_trades_per_day']} trades used today. "
                    f"{next_day_text(broker)}", bars)

    tick = broker.tick(symbol)
    spread = tick.ask - tick.bid
    if spread > rk["max_spread"]:
        return skip(f"spread too wide ({spread:.2f} > {rk['max_spread']})", bars)

    entry = tick.ask if s.direction == 1 else tick.bid
    risk_dist, reward_dist = s.direction * (entry - s.sl), s.direction * (s.tp - entry)
    if risk_dist <= 0 or reward_dist <= 0 or reward_dist / risk_dist < strat.min_rr:
        return skip(f"price moved; RR at {entry:.2f} is no longer good enough", bars)

    info = broker.symbol_info(symbol)
    min_dist = info.trade_stops_level * info.point
    if risk_dist < min_dist or reward_dist < min_dist:
        return skip("SL/TP too close for the broker's minimum stop distance", bars)

    base = acct.equity if rk.get("risk_base", "balance") == "equity" else acct.balance
    lots = lot_size(base, rk["risk_percent"], risk_dist, broker.money_per_point_per_lot(symbol),
                    info.volume_step, info.volume_min, min(info.volume_max, rk["max_lots"]))
    if lots <= 0:
        return skip("account too small for the minimum lot at this risk", bars)

    if bot["dry_run"]:
        log.info("DRY RUN: would %s %.2f lots at %.2f (SL %.2f, TP %.2f). No order sent.",
                 side, lots, entry, s.sl, s.tp)
    else:
        res = broker.market_order(symbol, s.direction, lots, s.sl, s.tp, magic, bot["max_slippage_points"],
                                  comment=f"gold-smc {mk['timeframe']}")
        log.info("ORDER FILLED: %s %.2f lots at %.2f, ticket %s", side, lots, res.price, res.order)
    state["trades_today"] += 1
    log.info("Trades today: %d of %d.", state["trades_today"], rk["max_trades_per_day"])
    if persist:
        save_state(state)
    return bars[-1].time


def next_day_text(broker) -> str:
    now = broker.now()
    midnight = datetime(now.year, now.month, now.day, tzinfo=now.tzinfo) + timedelta(days=1)
    hours = (midnight - now).total_seconds() / 3600
    return f"Trading starts again at 00:00 UTC (in {hours:.1f} h). The bot keeps running."


def skip(reason: str, bars):
    log.info("Skipped: %s", reason)
    return bars[-1].time


if __name__ == "__main__":
    main()
