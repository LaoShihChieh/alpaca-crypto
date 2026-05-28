"""Risk management.

Three independent guardrails:
  1. Per-trade position sizing — risk a fixed % of equity per trade, capped.
  2. Daily loss halt — if today's drawdown >= threshold, halt and flatten.
  3. Kill switch — touch ./KILL to flatten and halt on the next loop tick.

Equity cap: Alpaca paper accounts are pre-funded with $100k. When
CONFIG.paper_equity_cap_usd is set (e.g. 100.0), the risk manager treats
the account as if it had that much equity for BOTH sizing AND daily-loss
math. The daily loss is tracked as absolute dollar P&L against the cap,
because a $5 loss on a $100k actual balance is invisible as a percentage.

The runner consults check_halt() before each cycle and passes
position_size_usd() the real broker equity — capping is internal.
"""
from datetime import date
from typing import Optional

from config import CONFIG


class RiskManager:
    def __init__(self, starting_equity: float) -> None:
        self.day_start_actual_equity = starting_equity
        self.day_start_date = date.today()
        self.trades_today = 0
        self.halted_reason: Optional[str] = None
        self.cap = CONFIG.paper_equity_cap_usd  # None disables capping

        if self.cap is not None:
            print(f"RiskManager: simulating ${self.cap:.2f} account "
                  f"(actual broker equity ${starting_equity:.2f})")

    # ---- internal helpers ----

    def _effective_equity(self, actual_equity: float) -> float:
        """Equity used for sizing decisions."""
        if self.cap is None:
            return actual_equity
        return min(actual_equity, self.cap)

    def _daily_pnl_pct(self, actual_equity: float) -> float:
        """Daily P&L as a fraction.

        With a cap active: dollar P&L divided by the cap (so a $5 loss on
        a $100 simulated account reads as -5% even if actual is $99,995).
        Without a cap: standard pct change against day-start equity.
        """
        pnl_dollars = actual_equity - self.day_start_actual_equity
        if self.cap is not None:
            return pnl_dollars / self.cap
        return pnl_dollars / self.day_start_actual_equity

    def _maybe_roll_day(self, current_actual_equity: float) -> None:
        today = date.today()
        if today != self.day_start_date:
            self.day_start_date = today
            self.day_start_actual_equity = current_actual_equity
            self.trades_today = 0
            self.halted_reason = None

    # ---- public API ----

    def check_halt(self, current_actual_equity: float) -> Optional[str]:
        """Return halt reason if trading should stop, else None."""
        self._maybe_roll_day(current_actual_equity)

        if CONFIG.kill_file.exists():
            return "KILL file present"

        if self.halted_reason:
            return self.halted_reason

        daily_pnl_pct = self._daily_pnl_pct(current_actual_equity)
        if daily_pnl_pct <= -CONFIG.daily_loss_halt_pct:
            self.halted_reason = f"daily loss halt: {daily_pnl_pct:.2%}"
            return self.halted_reason

        if self.trades_today >= CONFIG.max_trades_per_day:
            self.halted_reason = f"trade count cap: {self.trades_today}"
            return self.halted_reason

        return None

    def position_size_usd(self, current_actual_equity: float,
                          entry_price: float, stop_price: float) -> float:
        """Size so that hitting the stop costs `risk_per_trade_pct` of equity.

        Uses _effective_equity_ so a $100k paper account sizes like $100.
        """
        equity = self._effective_equity(current_actual_equity)
        risk_dollars = equity * CONFIG.risk_per_trade_pct
        price_risk_pct = abs(entry_price - stop_price) / entry_price
        if price_risk_pct == 0:
            return 0.0

        size_by_risk = risk_dollars / price_risk_pct
        size_by_cap = equity * CONFIG.max_position_pct
        return min(size_by_risk, size_by_cap)

    def record_trade(self) -> None:
        self.trades_today += 1
