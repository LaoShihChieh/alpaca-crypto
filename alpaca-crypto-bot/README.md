# Alpaca Crypto Paper-Trading Bot

A learning-mode scaffold for algorithmic crypto trading on Alpaca, designed
to be used with Claude Code. Small enough to read in one sitting, opinionated
enough to be useful.

**This is paper-trading scaffolding, not a profitable strategy.** The bundled
RSI mean-reversion is plumbing-test material. Expect to iterate strategies
substantially before anything is net-positive after fees.

## Setup

1. **Get paper API keys.** Sign up at <https://alpaca.markets>, then go to
   the Paper Trading dashboard and generate keys. Paper keys are separate
   from live keys.

2. **Install dependencies:**
   ```bash
   python -m venv .venv
   source .venv/bin/activate         # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```

3. **Configure credentials:**
   ```bash
   cp .env.example .env
   # edit .env with your PAPER keys; leave ALPACA_PAPER=true
   ```

## Run

**Backtest first. Always.**
```bash
python backtest.py BTC/USD 2025-01-01 2025-06-01
```
If the strategy doesn't beat buy-and-hold in backtest, paper-trading it
won't change that. Read the result, tweak parameters in `config.py`, repeat.

**Then paper-trade:**
```bash
python run_paper.py
```

**Emergency stop:**
```bash
touch KILL          # clean halt on next loop tick + flatten
# OR
python scripts/flatten.py   # close all positions right now
```

## Project layout

| File | Purpose |
|---|---|
| `config.py` | All tunables: symbols, risk limits, fees, timing |
| `broker.py` | Alpaca SDK wrapper: account, bars, orders |
| `strategy.py` | Base class + RSI mean-reversion starter |
| `risk.py` | Position sizing, daily loss halt, kill switch |
| `logger.py` | SQLite trade/event/equity log |
| `backtest.py` | Historical replay with fees + slippage |
| `run_paper.py` | Live paper-trading loop |
| `scripts/flatten.py` | Emergency close-all |

## Inspecting results

Trades, events, and equity snapshots all land in `trades.db`:
```bash
sqlite3 trades.db
> SELECT * FROM trades ORDER BY ts DESC LIMIT 20;
> SELECT * FROM events WHERE kind='halt' OR kind='error';
> SELECT ts, equity FROM equity_snapshots ORDER BY ts;
```

## Using this with Claude Code

The scaffold is designed to be modified. From this directory, try prompts like:

- *"Add a new strategy in `strategy.py` that uses Bollinger Band breakouts.
  Keep the existing `Strategy` interface and add a unit test."*
- *"Modify `backtest.py` to print a monthly P&L breakdown, a Sharpe ratio
  (assume 365 trading days for crypto), and max drawdown."*
- *"Add maker-only limit orders in `broker.py`. Alpaca's crypto maker fee
  is 0.15% — adapt the strategy to prefer limit entries."*
- *"Write `scripts/analyze.py` that reads `trades.db` and prints win rate,
  average winner, average loser, profit factor, and an ASCII equity curve."*
- *"Add a Telegram notifier — message me when a trade fires, when the
  daily-loss halt triggers, or on any error."*

## Risk defaults (in `config.py`)

| Knob | Default | Why |
|---|---|---|
| `max_position_pct` | 20% | One position can't dominate the account |
| `risk_per_trade_pct` | 1% | A losing streak doesn't kill you |
| `stop_loss_pct` | 2% | Bounded loss per trade |
| `daily_loss_halt_pct` | 5% | Bad day stops being a catastrophic day |
| `max_trades_per_day` | 10 | Cap fee bleed on the $100 account |
| `taker_fee_pct` | 0.25% | Real Alpaca crypto taker fee |

## Honest expectations

Compounding 1%/day is roughly 3,778%/year. The best quant funds on earth
target 20–40%/year. If a backtest shows >5% net monthly, suspect a bug —
the usual suspects are look-ahead bias (using a bar's close to decide on
that same bar) and missing/under-applied fees.

The goal of this scaffold isn't to print money. It's to give you a clean
loop where you can test strategies honestly, learn what doesn't work, and
keep your account intact while you do.

## What's intentionally NOT included

- Live trading guardrails beyond a startup warning. You flip the flag
  yourself. Don't.
- A web UI. ~50 lines of FastAPI if you want one — ask Claude Code.
- Multi-strategy / portfolio logic. One strategy at a time keeps the
  mental model clean.
- "AI signals." Stay focused on infrastructure quality before adding
  more sources of bugs.
