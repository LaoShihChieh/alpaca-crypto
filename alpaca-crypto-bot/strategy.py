"""Strategy interface + a starter RSI mean-reversion strategy.

The base class defines the contract: given a bars DataFrame and the
current position (or None), return a Signal. The runner handles execution,
risk sizing, and logging — strategies stay pure.

To try other strategies: subclass Strategy and swap the import in run_paper.py.
"""
from dataclasses import dataclass
from typing import Literal, Optional

import numpy as np
import pandas as pd

from config import CONFIG


Action = Literal["buy", "sell", "hold"]


@dataclass
class Signal:
    action: Action
    reason: str
    stop_price: Optional[float] = None
    take_profit_price: Optional[float] = None


class Strategy:
    """Abstract base. Subclass and implement decide()."""
    name: str = "abstract"

    def decide(self, bars: pd.DataFrame, position: Optional[dict]) -> Signal:
        raise NotImplementedError


def rsi(series: pd.Series, period: int = 14) -> pd.Series:
    """Standard Wilder-ish RSI on a price series."""
    delta = series.diff()
    gain = delta.clip(lower=0).rolling(period).mean()
    loss = (-delta.clip(upper=0)).rolling(period).mean()
    rs = gain / loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))


class RSIMeanReversion(Strategy):
    """Buy when RSI is oversold; exit on RSI overbought, stop, or take-profit.

    NOTE: This is a learning placeholder, not a profitable strategy.
    Mean-reversion edge in crypto is weak and regime-dependent. Expect to
    iterate substantially before anything is net-positive after fees.
    Use it to test the plumbing, then write something better.
    """
    name = "rsi_mean_reversion"

    def decide(self, bars: pd.DataFrame, position: Optional[dict]) -> Signal:
        if len(bars) < CONFIG.rsi_period + 2:
            return Signal("hold", "insufficient bars")

        close = bars["close"]
        rsi_now = float(rsi(close, CONFIG.rsi_period).iloc[-1])
        last_price = float(close.iloc[-1])

        # Flat — look for entry
        if position is None:
            if rsi_now < CONFIG.rsi_oversold:
                stop = last_price * (1 - CONFIG.stop_loss_pct)
                tp = last_price * (1 + CONFIG.take_profit_pct)
                return Signal("buy", f"rsi={rsi_now:.1f} < {CONFIG.rsi_oversold}",
                              stop_price=stop, take_profit_price=tp)
            return Signal("hold", f"rsi={rsi_now:.1f}, flat")

        # In a position — check exit conditions
        entry = position["avg_entry_price"]
        if last_price <= entry * (1 - CONFIG.stop_loss_pct):
            return Signal("sell", f"stop hit @ {last_price:.2f} (entry {entry:.2f})")
        if last_price >= entry * (1 + CONFIG.take_profit_pct):
            return Signal("sell", f"take-profit @ {last_price:.2f} (entry {entry:.2f})")
        if rsi_now > CONFIG.rsi_overbought:
            return Signal("sell", f"rsi exit: {rsi_now:.1f} > {CONFIG.rsi_overbought}")

        return Signal("hold", f"holding, rsi={rsi_now:.1f}, "
                              f"pnl={position['unrealized_plpc']:.2%}")
