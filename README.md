# Gold SMC Bot for MetaTrader 5

Trades XAUUSD with your rules: **Liquidity sweep → CHoCH/BOS → FVG → price-action entry → SL beyond the sweep, TP at the previous liquidity.**

The exact rules the computer follows are written at the top of `goldbot/smc.py`. All numbers are in `config.toml`.

## Safety defaults (leave them on until the bot has proven itself)

| Setting | Default | What it does |
|---|---|---|
| `dry_run` | `true` | Logs what it *would* trade. Sends no orders. |
| `allow_live` | `false` | Refuses to run on a real-money account. |
| `max_daily_loss_percent` | 20 | Stops new trades for the day after this loss. |
| `max_trades_per_day` | 3 | |
| `max_spread` | 0.50 | Skips trades when the spread is wide (news, rollover). |
| `max_lots` | 5 | Hard cap on trade size. |

**About `risk_percent = 10`:** this is your setting. 5 losses in a row cost 41% of the account, and 10 in a row cost 65%. In the 60-day test, 3 losing trades took the account down 27%. Most traders use 0.5–2%.

## Files

```
config.toml              all settings
goldbot/smc.py           the strategy (sweep, CHoCH/BOS, FVG, entry, SL/TP)
goldbot/backtest.py      test the strategy on past prices
goldbot/live.py          the live bot (Windows + MT5)
goldbot/broker_mt5.py    talks to MT5
goldbot/broker_fake.py   pretend broker for practice mode
goldbot/practice.py      run the live bot against past candles
goldbot/risk.py          lot size from risk %
tools/download_sample.py 60 days of gold prices from Yahoo (for testing on a Mac)
tools/export_mt5_history.py  your broker's real gold history (Windows)
export_data.bat          Windows: export history to gold-data.zip on the Desktop
tests/                   checks every rule on hand-made candles
```

## Step 1: test on your Mac (works now)

```bash
python3 -m unittest discover tests                 # check the rules
python3 tools/download_sample.py                   # get sample gold prices
python3 -m goldbot.backtest data/gold_m15_sample.csv --risk 1 --trades data/trades.csv
```

### Practice mode: run the real live-bot code on your Mac

```bash
python3 -m goldbot.practice data/gold_m15_sample.csv --risk 1
```
Replays past candles through the exact code the live bot uses (safety checks, lot sizing,
daily limits) with a pretend broker. Nothing is sent anywhere.

## Updating the Windows server

Code is changed on the Mac and pushed to the GitHub repo. On Windows, double-click
`update.bat`, then restart the bot. `.env` never leaves the Windows server.

## Step 2: set up the Windows server (VPS)

1. Rent a small Windows VPS (2 GB RAM is enough). Pick one close to your broker's servers (usually London or New York).
2. On the VPS, install **MT5 from your broker** and log in to a **DEMO** account.
3. In MT5: Tools → Options → Expert Advisors → tick **"Allow algorithmic trading"**.
4. Install **Python 3.14** (64-bit, NOT 3.15: the MetaTrader5 package supports 3.10-3.14 only) from python.org and tick "Add python.exe to PATH".
5. Copy this folder to the VPS, then in a terminal inside it run:
   ```
   pip install -r requirements.txt
   copy .env.example .env
   notepad .env        (fill in your DEMO login, password and server)
   ```
6. In `config.toml`, set `symbol` to the exact gold name in your MT5 Market Watch.

## Step 3: get real history and backtest properly

On the Windows server, with MT5 open and logged in (Tools > Options > Charts > Max bars in chart =
Unlimited, then restart MT5), double-click `export_data.bat`. It exports M5, M15 and H1 gold candles
into `gold-data.zip` on the Desktop. Move that file to the Mac, unzip it into `data/`, then:

```bash
python3 -m goldbot.backtest data/XAUUSD_M5.csv --risk 1
```
You want **at least 100 trades** before trusting any result.

## Two-chart mode

Set `htf_minutes` in `config.toml` (e.g. 60 = liquidity from H1) and load a smaller chart
(e.g. `timeframe = "M5"`). See the comments in `config.toml` for a full example.

## Step 4: run the bot (demo, dry run)

```
python -m goldbot.live
```
It writes to `logs/bot.log`. Let it run for 2–4 weeks with `dry_run = true`, then set `dry_run = false` (still on demo). Only then, and only on purpose, consider `allow_live = true`.

## 1-minute version

`config_m1.toml` holds the same strategy for the M1 chart (waiting times scaled to the same
real time). Export M1 history with `export_m1.bat`, then:

```
python3 -m goldbot.backtest data/XAUUSD_M1.csv --config config_m1.toml --balance 200
python -m goldbot.live --config config_m1.toml      (Windows, demo; logs to logs/bot_m1.log)
```

## Known limits

- **No news filter yet.** US jobs reports, CPI and Fed days can jump gold $30+ in seconds. For now, stop the bot on those days.
- The backtest has no slippage beyond the spread, so real results will be a bit worse.
- Only one trade at a time.
