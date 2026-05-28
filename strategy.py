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


def atr_series(bars: pd.DataFrame, period: int = 14) -> pd.Series:
    high, low, close = bars["high"], bars["low"], bars["close"]
    prev_close = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs(),
    ], axis=1).max(axis=1)
    return tr.ewm(span=period, adjust=False).mean()


class TrendFollowDualEMA(Strategy):
    """Hourly dual-EMA trend-following strategy.

    Entry: fast EMA crosses above slow EMA.
    Exit:  fast EMA crosses below slow EMA (death cross), OR
           close falls below highest-close-since-entry minus atr_mult×ATR(atr_period).
           Trailing stop only activates after min_hold_bars bars to avoid premature exits.
    No take-profit — let winners run.
    """
    name = "trend_follow_dual_ema"

    def __init__(
        self,
        fast_period: int = 15,
        slow_period: int = 100,
        atr_period: int = 14,
        atr_mult: float = 3.0,
        min_hold_bars: int = 0,
    ) -> None:
        self.fast_period = fast_period
        self.slow_period = slow_period
        self.atr_period = atr_period
        self.atr_mult = atr_mult
        self.min_hold_bars = min_hold_bars

    def params(self) -> dict:
        return {
            "fast_period": self.fast_period,
            "slow_period": self.slow_period,
            "atr_period": self.atr_period,
            "atr_mult": self.atr_mult,
            "min_hold_bars": self.min_hold_bars,
        }

    def decide(self, bars: pd.DataFrame, position: Optional[dict]) -> Signal:
        if len(bars) < self.slow_period + 2:
            return Signal("hold", "insufficient bars")

        close = bars["close"]
        ema_fast = close.ewm(span=self.fast_period, adjust=False).mean()
        ema_slow = close.ewm(span=self.slow_period, adjust=False).mean()
        last_price = float(close.iloc[-1])
        cur_atr = float(atr_series(bars, self.atr_period).iloc[-1])

        if position is None:
            cross_up = (float(ema_fast.iloc[-2]) <= float(ema_slow.iloc[-2]) and
                        float(ema_fast.iloc[-1]) > float(ema_slow.iloc[-1]))
            if cross_up:
                return Signal("buy",
                              f"ema_cross fast={ema_fast.iloc[-1]:.2f} slow={ema_slow.iloc[-1]:.2f}")
            return Signal("hold",
                          f"no_cross fast={ema_fast.iloc[-1]:.2f} slow={ema_slow.iloc[-1]:.2f}")

        # Death-cross exit
        if float(ema_fast.iloc[-1]) < float(ema_slow.iloc[-1]):
            return Signal("sell",
                          f"ema_death_cross fast={ema_fast.iloc[-1]:.2f} slow={ema_slow.iloc[-1]:.2f}")

        # Trailing stop activates after min_hold_bars
        bars_held = len(bars) - 1 - position["entry_bar"]
        if bars_held >= self.min_hold_bars:
            max_close = float(bars["close"].iloc[position["entry_bar"]:].max())
            trailing_stop = max_close - self.atr_mult * cur_atr
            if last_price <= trailing_stop:
                return Signal("sell",
                              f"trail_stop={trailing_stop:.2f} max={max_close:.2f} atr={cur_atr:.2f}")

        plpc = (last_price - position["avg_entry_price"]) / position["avg_entry_price"]
        return Signal("hold",
                      f"holding fast={ema_fast.iloc[-1]:.2f} slow={ema_slow.iloc[-1]:.2f} "
                      f"pnl={plpc:.2%}")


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

        plpc = (last_price - position["avg_entry_price"]) / position["avg_entry_price"]
        return Signal("hold", f"holding, rsi={rsi_now:.1f}, pnl={plpc:.2%}")


# ---------------------------------------------------------------------------
# Hurst DFA estimator
# ---------------------------------------------------------------------------

def hurst_dfa(series: np.ndarray, min_window: int = 8, max_window: int = None) -> float:
    """Estimate the Hurst exponent via Detrended Fluctuation Analysis (DFA).

    H > 0.5  -> persistent / trending
    H ~ 0.5  -> random walk
    H < 0.5  -> anti-persistent / mean-reverting

    Accepts a price series; converts to log-returns internally (same convention
    as hurst_rs). Lower bias and variance than R/S on short windows.

    Steps:
      1. Compute log returns from the price series.
      2. Build profile: cumulative sum of mean-centered log returns.
      3. For log-spaced window sizes n, split the profile into non-overlapping
         windows, detrend each with a linear fit, compute RMS of residuals F(n).
      4. H = slope of log F(n) vs log(n) via polyfit.
    """
    rets = np.diff(np.log(series))
    m = len(rets)

    if max_window is None:
        max_window = m // 4
    if max_window < min_window or m < min_window * 2:
        return 0.5

    # Profile: integrate mean-centered log returns
    profile = np.cumsum(rets - rets.mean())

    # Log-spaced window sizes — ~4 points per octave for a stable slope estimate
    n_octaves = np.log2(max_window / min_window)
    n_scales = max(8, int(n_octaves * 4) + 1)
    sizes = np.unique(
        np.round(np.logspace(np.log2(min_window), np.log2(max_window),
                             num=n_scales, base=2)).astype(int)
    )
    sizes = sizes[(sizes >= min_window) & (sizes <= max_window)]
    if len(sizes) < 2:
        return 0.5

    fluct = []
    valid_sizes = []
    for w in sizes:
        n_segs = m // w
        if n_segs < 1:
            continue
        xw = np.arange(w, dtype=float)
        # Vectorised: reshape profile into (n_segs, w), detrend each row
        segs = profile[: n_segs * w].reshape(n_segs, w)
        xm = xw - xw.mean()
        xm2 = (xm ** 2).sum()
        slopes = (segs * xm).sum(axis=1) / xm2
        intercepts = segs.mean(axis=1) - slopes * xw.mean()
        trend = intercepts[:, None] + slopes[:, None] * xw[None, :]
        residuals = segs - trend
        F = float(np.sqrt((residuals ** 2).mean()))
        if F > 0:
            fluct.append(F)
            valid_sizes.append(w)

    if len(fluct) < 2:
        return 0.5

    slope = np.polyfit(np.log(valid_sizes), np.log(fluct), 1)[0]
    return float(slope)


# ---------------------------------------------------------------------------
# Hurst R/S estimator
# ---------------------------------------------------------------------------

def hurst_rs(series: np.ndarray, min_chunk: int = 8, max_chunks: int = 8) -> float:
    """Estimate the Hurst exponent via rescaled-range (R/S) analysis.

    H > 0.5  -> persistent / trending
    H ~ 0.5  -> random walk
    H < 0.5  -> anti-persistent / mean-reverting

    NOISY on short windows (~0.06 stdev on 200 bars). Treat as a weak,
    laggy signal. R/S has a small-sample upward bias: random walks read
    ~0.57, not 0.50, on 200-bar windows.
    """
    n = len(series)
    if n < min_chunk * 2:
        return 0.5

    rets = np.diff(np.log(series))
    n = len(rets)
    if n < min_chunk * 2:
        return 0.5

    sizes: list[int] = []
    size = min_chunk
    while size <= n // 2 and len(sizes) < max_chunks:
        sizes.append(size)
        size *= 2
    if len(sizes) < 2:
        return 0.5

    rs_values: list[float] = []
    for w in sizes:
        n_chunks = n // w
        # Vectorised: reshape all chunks into a matrix, compute R/S in parallel
        chunks = rets[: n_chunks * w].reshape(n_chunks, w)      # (n_chunks, w)
        means = chunks.mean(axis=1, keepdims=True)
        devs = np.cumsum(chunks - means, axis=1)                 # (n_chunks, w)
        R = devs.max(axis=1) - devs.min(axis=1)                  # (n_chunks,)
        S = chunks.std(axis=1, ddof=0)                           # (n_chunks,)
        mask = S > 0
        if mask.any():
            rs_values.append(float((R[mask] / S[mask]).mean()))

    if len(rs_values) < 2:
        return 0.5

    logs = np.log(sizes[: len(rs_values)])
    logrs = np.log(rs_values)
    slope = np.polyfit(logs, logrs, 1)[0]
    return float(slope)


# ---------------------------------------------------------------------------
# Regime-switching fractal strategy
# ---------------------------------------------------------------------------

class RegimeSwitchingFractal(Strategy):
    """Regime-switching strategy gated on the Hurst exponent.

    Mode A (trending, H > h_upper):
        Entry  — buy when price breaks above rolling mean + boundary_std*std.
        Exit   — sell when H drops to h_exit (trend memory exhausted).

    Mode B (mean-reverting, H < h_lower):
        Entry  — spec calls for a short on upside spikes; DISABLED because
                 Alpaca is long-only spot. Returns hold with note.
        Exit   — if already long and H < h_lower, sell when price >= mean
                 (take profit at reversion target).

    Hard stop on all positions: sell if price <= entry * (1 - stop_loss_pct).
    """
    name = "regime_switching_fractal"

    def __init__(
        self,
        lookback: int = 200,
        h_upper: float = 0.55,
        h_lower: float = 0.45,
        boundary_std: float = 2.0,
        h_exit: float = 0.50,
        use_dfa: bool = False,
    ) -> None:
        self.lookback = lookback
        self.h_upper = h_upper
        self.h_lower = h_lower
        self.boundary_std = boundary_std
        self.h_exit = h_exit
        self.use_dfa = use_dfa
        self._hurst = hurst_dfa if use_dfa else hurst_rs

    def params(self) -> dict:
        return {
            "lookback": self.lookback,
            "h_upper": self.h_upper,
            "h_lower": self.h_lower,
            "boundary_std": self.boundary_std,
            "h_exit": self.h_exit,
            "use_dfa": self.use_dfa,
        }

    def decide(self, bars: pd.DataFrame, position: Optional[dict]) -> Signal:
        if len(bars) < self.lookback + 2:
            return Signal("hold", "insufficient bars")

        close = bars["close"]
        window = close.iloc[-self.lookback :]
        last_price = float(close.iloc[-1])

        H = self._hurst(window.values)
        roll_mean = float(window.mean())
        roll_std = float(window.std())
        upper = roll_mean + self.boundary_std * roll_std
        lower = roll_mean - self.boundary_std * roll_std  # noqa: F841  (used in future long Mode B)

        if position is not None:
            entry = position["avg_entry_price"]

            # Hard stop — unconditional
            if last_price <= entry * (1 - CONFIG.stop_loss_pct):
                return Signal("sell",
                              f"hard_stop price={last_price:.2f} entry={entry:.2f} H={H:.3f}")

            # Mode A exit: trend memory exhausted
            if H <= self.h_exit:
                return Signal("sell",
                              f"mode_a_exit H={H:.3f} <= h_exit={self.h_exit}")

            # Mode B exit: mean-reversion has pulled price back to mean
            if H < self.h_lower and last_price >= roll_mean:
                return Signal("sell",
                              f"mode_b_exit H={H:.3f} price={last_price:.2f} >= mean={roll_mean:.2f}")

            plpc = (last_price - entry) / entry
            return Signal("hold",
                          f"holding H={H:.3f} pnl={plpc:.2%} mean={roll_mean:.2f}")

        # Flat — look for entry
        # Mode A: trending breakout
        if H > self.h_upper and last_price > upper:
            stop = last_price * (1 - CONFIG.stop_loss_pct)
            return Signal("buy",
                          f"mode_a H={H:.3f}>{self.h_upper} price={last_price:.2f}>upper={upper:.2f}",
                          stop_price=stop)

        # Mode B: mean-reversion short — DISABLED (Alpaca long-only spot)
        if H < self.h_lower and last_price > upper:
            return Signal("hold",
                          f"mode_b_short_disabled H={H:.3f}<{self.h_lower} "
                          f"price={last_price:.2f}>upper={upper:.2f}")

        return Signal("hold", f"no_signal H={H:.3f} price={last_price:.2f} upper={upper:.2f}")

    def _fast_backtest(self, close_arr: np.ndarray) -> tuple[float, int]:
        """O(n) backtest on a raw close array. Used by block_shuffle_test and grid search
        to avoid O(n²) pandas growing-window overhead of backtest_on_bars.
        Returns (return_pct, num_round_trips).
        """
        slip = CONFIG.slippage_bps / 10_000
        n = len(close_arr)
        equity = CONFIG.starting_equity_usd
        position: Optional[dict] = None
        num_trades = 0
        for i in range(self.lookback + 1, n):
            window = close_arr[i - self.lookback: i]
            price = float(close_arr[i])
            H = self._hurst(window)
            roll_mean = float(window.mean())
            roll_std = float(window.std())
            upper = roll_mean + self.boundary_std * roll_std
            if position is not None:
                entry = position["avg_entry_price"]
                should_exit = (
                    price <= entry * (1 - CONFIG.stop_loss_pct)
                    or H <= self.h_exit
                    or (H < self.h_lower and price >= roll_mean)
                )
                if should_exit:
                    exit_fill = price * (1 - slip)
                    proceeds = position["qty"] * exit_fill
                    fee = proceeds * CONFIG.taker_fee_pct
                    equity += proceeds - fee - position["qty"] * entry
                    position = None
                    num_trades += 1
            else:
                if H > self.h_upper and price > upper:
                    entry_fill = price * (1 + slip)
                    notional = min(equity * CONFIG.max_position_pct, equity * 0.95)
                    qty = notional / entry_fill
                    equity -= notional * CONFIG.taker_fee_pct
                    position = {"qty": qty, "avg_entry_price": entry_fill}
        if position is not None:
            exit_fill = float(close_arr[-1]) * (1 - slip)
            proceeds = position["qty"] * exit_fill
            fee = proceeds * CONFIG.taker_fee_pct
            equity += proceeds - fee - position["qty"] * position["avg_entry_price"]
            num_trades += 1
        return_pct = (equity - CONFIG.starting_equity_usd) / CONFIG.starting_equity_usd * 100
        return return_pct, num_trades
