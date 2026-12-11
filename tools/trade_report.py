"""Lists the bot's closed trades from MT5 so you can paste them to Claude (Windows only).

    python tools/trade_report.py            # last 14 days
    python tools/trade_report.py --days 30

Uses the MT5 window that is open and logged in. Read-only: it never places or changes orders.
Writes the same text to logs\\trade_report.txt.
"""
import argparse
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from goldbot.broker_mt5 import BrokerError, MT5Broker, mt5  # noqa: E402
from goldbot.config import ROOT, load_config  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--days", type=int, default=14)
args = ap.parse_args()

cfg = load_config()
symbol = cfg["market"]["symbol"]
BOTS = {770011: "M5", 770012: "M1"}
for name in ("config.toml", "config_m1.toml"):  # pick up the real magic numbers if they were changed
    try:
        c = load_config(str(ROOT / name))
        BOTS[c["bot"]["magic_number"]] = c["market"]["timeframe"].upper()
    except Exception:
        pass

broker = MT5Broker(None, None, None)
try:
    broker.connect()
except BrokerError as e:
    sys.exit(f"{e}\nOpen MT5 and log in first.")

acct = broker.account()
offset = broker.server_utc_offset_seconds(symbol)
now = datetime.now(timezone.utc)
# MT5 wants server-time datetimes; ask a little wider and filter afterwards.
deals = mt5.history_deals_get(now - timedelta(days=args.days + 1), now + timedelta(days=1)) or []

REASON = {getattr(mt5, "DEAL_REASON_SL", 4): "SL", getattr(mt5, "DEAL_REASON_TP", 5): "TP",
          getattr(mt5, "DEAL_REASON_SO", 6): "STOP-OUT", getattr(mt5, "DEAL_REASON_CLIENT", 0): "closed by hand",
          getattr(mt5, "DEAL_REASON_EXPERT", 3): "closed by bot"}


def utc(server_ts):
    return datetime.fromtimestamp(int(server_ts) - offset, tz=timezone.utc)


by_pos = defaultdict(list)
for d in deals:
    if d.symbol == symbol and d.position_id:
        by_pos[d.position_id].append(d)

rows, still_open = [], 0
for pos_id, ds in by_pos.items():
    ins = [d for d in ds if d.entry == mt5.DEAL_ENTRY_IN]
    outs = [d for d in ds if d.entry in (mt5.DEAL_ENTRY_OUT, mt5.DEAL_ENTRY_OUT_BY)]
    if not ins:
        continue
    d_in = ins[0]
    if not outs:
        still_open += 1
        continue
    d_out = outs[-1]
    orders = mt5.history_orders_get(position=pos_id) or []
    sl = next((o.sl for o in orders if o.sl), 0.0)
    tp = next((o.tp for o in orders if o.tp), 0.0)
    pnl = sum(d.profit + d.commission + d.swap + getattr(d, "fee", 0.0) for d in ds)
    comment = (d_in.comment or "")
    bot = "TEST" if "TEST" in comment.upper() else BOTS.get(d_in.magic, f"other (magic {d_in.magic})")
    rows.append(dict(open=utc(d_in.time), close=utc(d_out.time), bot=bot,
                     side="BUY" if d_in.type == mt5.DEAL_TYPE_BUY else "SELL", lots=d_in.volume,
                     entry=d_in.price, sl=sl, tp=tp, exit=d_out.price,
                     how=REASON.get(d_out.reason, f"reason {d_out.reason}"), pnl=pnl))

since = now - timedelta(days=args.days)
rows = sorted((r for r in rows if r["close"] >= since), key=lambda r: r["open"])
others = [r for r in rows if r["bot"].startswith("other")]  # trades by hand or by other programs
rows = [r for r in rows if not r["bot"].startswith("other")]

lines = [f"Gold bot trades, last {args.days} days | account {acct.login} "
         f"{'DEMO' if broker.is_demo() else 'REAL'} | balance {acct.balance:.2f} {acct.currency} | "
         f"made {now:%Y-%m-%d %H:%M} UTC",
         "",
         f"{'#':>2}  {'opened (UTC)':16}  {'closed (UTC)':16}  {'bot':4}  {'side':4}  {'lots':>4}  "
         f"{'entry':>8}  {'SL':>8}  {'TP':>8}  {'exit':>8}  {'result':14}  {'P/L':>8}"]
for i, r in enumerate(rows, 1):
    lines.append(f"{i:>2}  {r['open']:%Y-%m-%d %H:%M}  {r['close']:%Y-%m-%d %H:%M}  {r['bot']:4}  {r['side']:4}  "
                 f"{r['lots']:>4.2f}  {r['entry']:>8.2f}  {r['sl']:>8.2f}  {r['tp']:>8.2f}  {r['exit']:>8.2f}  "
                 f"{r['how']:14}  {r['pnl']:>+8.2f}")
lines.append("")
for bot in sorted({r["bot"] for r in rows}):
    rs = [r for r in rows if r["bot"] == bot]
    wins = sum(r["pnl"] > 0 for r in rs)
    lines.append(f"{bot:4}: {len(rs)} trades, {wins} won, {len(rs) - wins} lost, net {sum(r['pnl'] for r in rs):+.2f}")
if others:
    lines.append(f"Not from this bot (by hand or another program): {len(others)} trades, "
                 f"net {sum(r['pnl'] for r in others):+.2f}, last one closed {max(r['close'] for r in others):%Y-%m-%d %H:%M} UTC")
if not rows:
    lines.append("No closed bot trades found in this period.")
if still_open:
    lines.append(f"Still open right now: {still_open} trade(s).")

text = "\n".join(lines)
print(text)
out = ROOT / "logs" / "trade_report.txt"
out.parent.mkdir(exist_ok=True)
out.write_text(text + "\n", encoding="utf-8")
print(f"\nSaved to {out}")
broker.shutdown()
