"""Configuration and risk parameters.

Edit these to tune behavior. Never commit .env (which holds the API keys).
Everything here is intentionally a single dataclass so Claude Code can
reason about it in one shot.
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Optional


@dataclass(frozen=True)
class Config:
    # ---- Trading universe ----
    symbols: tuple = ("BTC/USD", "ETH/USD")

    # ---- Paper-account simulated equity cap ----
    # Alpaca paper accounts are pre-funded with $100k. Set this to simulate
    # a smaller account: position sizing and the daily-loss halt will be
    # computed against this cap, not against actual broker equity.
    # Set to None to use real broker equity (e.g. once you fund a live account).
    paper_equity_cap_usd: Optional[float] = 100.0

    # ---- Strategy parameters ----
    bar_timeframe_minutes: int = 15
    rsi_period: int = 14
    rsi_oversold: float = 30.0
    rsi_overbought: float = 70.0

    # ---- Risk parameters (tuned for a small account) ----
    starting_equity_usd: float = 100.0
    max_position_pct: float = 0.20        # cap any single position at 20% of equity
    risk_per_trade_pct: float = 0.01      # risk 1% of equity per trade
    stop_loss_pct: float = 0.02           # 2% below entry
    take_profit_pct: float = 0.03         # 3% above entry

    # ---- Kill switches ----
    daily_loss_halt_pct: float = 0.05     # halt for the day at -5%
    max_trades_per_day: int = 10          # cap trade count to avoid fee bleed

    # ---- Execution / cost assumptions ----
    taker_fee_pct: float = 0.0025         # Alpaca crypto taker fee (0.25%)
    maker_fee_pct: float = 0.0015         # Alpaca crypto maker fee (0.15%)
    slippage_bps: float = 5.0             # backtest slippage assumption (5 bps)

    # ---- Files ----
    db_path: Path = Path("trades.db")
    kill_file: Path = Path("KILL")        # touch this file to halt the bot

    # ---- Loop timing ----
    poll_interval_seconds: int = 60


CONFIG = Config()
