"""Backtest harness with realistic fees and slippage.

Pulls historical bars from Alpaca, walks them forward bar-by-bar, asks
the strategy for a decision, and simulates fills with taker fee + slippage.

Usage:
    python backtest.py BTC/USD 2025-01-01 2025-06-01
"""
import os
import sys
from datetime import datetime

import numpy as np
import pandas as pd
from alpaca.data.historical import CryptoHistoricalDataClient
from alpaca.data.requests import CryptoBarsRequest
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit
from dotenv import load_dotenv

from config import CONFIG
from strategy import TrendFollowDualEMA

load_dotenv()


def fetch_bars(symbol: str, start: datetime, end: datetime, timeframe_minutes: int) -> pd.DataFrame:
    client = CryptoHistoricalDataClient(os.environ["ALPACA_API_KEY"], os.environ["ALPACA_SECRET_KEY"])
    if timeframe_minutes % 60 == 0:
        tf = TimeFrame(amount=timeframe_minutes // 60, unit=TimeFrameUnit.Hour)
    else:
        tf = TimeFrame(amount=timeframe_minutes, unit=TimeFrameUnit.Minute)
    req = CryptoBarsRequest(symbol_or_symbols=symbol, timeframe=tf, start=start, end=end)
    df = client.get_crypto_bars(req).df
    if isinstance(df.index, pd.MultiIndex):
        df = df.xs(symbol, level=0)
    return df


def apply_slippage(price: float, side: str) -> float:
    slip = CONFIG.slippage_bps / 10_000
    return price * (1 + slip) if side == "buy" else price * (1 - slip)


def backtest_on_bars(bars: pd.DataFrame, strategy, symbol: str = "") -> dict:
    """Core backtest loop on pre-fetched bars.

    Separated from backtest() so grid searches can fetch bars once and
    run many parameter combinations without repeated network calls.
    """
    equity = CONFIG.starting_equity_usd
    position = None
    trades: list[dict] = []
    hold_bars_list: list[int] = []

    min_walk = getattr(strategy, "slow_period", CONFIG.rsi_period) + 2

    for i in range(min_walk, len(bars)):
        window = bars.iloc[: i + 1]
        signal = strategy.decide(window, position)
        last_price = float(window["close"].iloc[-1])
        ts = window.index[-1]

        if signal.action == "buy" and position is None:
            fill = apply_slippage(last_price, "buy")
            notional = min(equity * CONFIG.max_position_pct, equity * 0.95)
            qty = notional / fill
            fee = notional * CONFIG.taker_fee_pct
            equity -= fee
            position = {"qty": qty, "avg_entry_price": fill, "entry_ts": ts, "entry_bar": i}
            trades.append({"ts": ts, "side": "buy", "price": fill, "qty": qty,
                           "fee": fee, "reason": signal.reason})

        elif signal.action == "sell" and position is not None:
            fill = apply_slippage(last_price, "sell")
            proceeds = position["qty"] * fill
            fee = proceeds * CONFIG.taker_fee_pct
            pnl = proceeds - fee - (position["qty"] * position["avg_entry_price"])
            equity += pnl
            hold_bars_list.append(i - position["entry_bar"])
            trades.append({"ts": ts, "side": "sell", "price": fill, "qty": position["qty"],
                           "fee": fee, "pnl": pnl, "reason": signal.reason})
            position = None

    if position is not None:
        last_price = float(bars["close"].iloc[-1])
        fill = apply_slippage(last_price, "sell")
        proceeds = position["qty"] * fill
        fee = proceeds * CONFIG.taker_fee_pct
        pnl = proceeds - fee - (position["qty"] * position["avg_entry_price"])
        equity += pnl
        hold_bars_list.append(len(bars) - 1 - position["entry_bar"])
        trades.append({"ts": bars.index[-1], "side": "sell", "price": fill,
                       "qty": position["qty"], "fee": fee, "pnl": pnl,
                       "reason": "final close"})

    trades_df = pd.DataFrame(trades)
    sells = trades_df[trades_df["side"] == "sell"] if not trades_df.empty else pd.DataFrame()
    bh = (float(bars["close"].iloc[-1]) - float(bars["close"].iloc[0])) / float(bars["close"].iloc[0]) * 100
    avg_hold_bars = int(np.mean(hold_bars_list)) if hold_bars_list else 1

    return {
        "symbol": symbol,
        "starting_equity": CONFIG.starting_equity_usd,
        "ending_equity": round(equity, 4),
        "strategy_return_pct": round((equity - CONFIG.starting_equity_usd) / CONFIG.starting_equity_usd * 100, 2),
        "buy_hold_return_pct": round(bh, 2),
        "num_round_trips": len(sells),
        "win_rate_pct": round((sells["pnl"] > 0).mean() * 100, 1) if len(sells) else 0.0,
        "total_fees_paid": round(float(trades_df["fee"].sum()), 4) if not trades_df.empty else 0.0,
        "avg_hold_bars": avg_hold_bars,
        "_bars": bars,
    }


def backtest(symbol: str, start: datetime, end: datetime, strategy=None) -> dict:
    bars = fetch_bars(symbol, start, end, CONFIG.bar_timeframe_minutes)
    if bars.empty:
        return {"error": "no bars returned — check date range and symbol"}
    if strategy is None:
        strategy = TrendFollowDualEMA()
    result = backtest_on_bars(bars, strategy, symbol)
    result["start"] = start.isoformat()
    result["end"] = end.isoformat()
    return result


def random_baseline(bars: pd.DataFrame, num_trades: int, avg_hold_bars: int, n_seeds: int = 100) -> tuple[float, float]:
    """Run n_seeds random-entry simulations matching strategy trade count and avg hold.
    Returns (mean_return_pct, stdev_return_pct).
    """
    closes = bars["close"].values
    n = len(closes)
    max_entry = n - avg_hold_bars - 1
    if max_entry < 1:
        return 0.0, 0.0
    safe_trades = min(num_trades, max_entry)

    results = []
    for seed in range(n_seeds):
        rng = np.random.default_rng(seed)
        equity = CONFIG.starting_equity_usd
        for idx in sorted(rng.choice(max_entry, size=safe_trades, replace=False)):
            exit_idx = min(idx + avg_hold_bars, n - 1)
            entry_fill = apply_slippage(float(closes[idx]), "buy")
            exit_fill = apply_slippage(float(closes[exit_idx]), "sell")
            notional = min(equity * CONFIG.max_position_pct, equity * 0.95)
            qty = notional / entry_fill
            equity -= notional * CONFIG.taker_fee_pct
            proceeds = qty * exit_fill
            equity += proceeds - proceeds * CONFIG.taker_fee_pct - qty * entry_fill
        results.append((equity - CONFIG.starting_equity_usd) / CONFIG.starting_equity_usd * 100)

    return float(np.mean(results)), float(np.std(results))


def block_shuffle_test(
    bars: pd.DataFrame,
    strategy,
    n_shuffles: int = 200,
    block_size: int = 48,
    seed: int = 0,
) -> dict:
    """Monte Carlo block bootstrap null test.

    Shuffles bar log-returns in non-overlapping blocks of `block_size` hourly
    bars. Within each block the return sequence is preserved (keeps local
    volatility clustering); the block ORDER is randomised (destroys longer-range
    serial memory — trends, regime persistence). A synthetic price series is
    reconstructed for each shuffle and the strategy is run on it.

    Works with any object implementing Strategy.decide(bars, position).
    OHLCV columns other than 'close' are rescaled by the close ratio so
    intrabar structure is approximately preserved; strategies that only
    use 'close' (e.g. RegimeSwitchingFractal) get an exact reconstruction.

    Args:
        bars:       Pre-fetched OHLCV DataFrame (hourly recommended).
        strategy:   Any Strategy subclass.
        n_shuffles: Monte Carlo draws (200 gives stable percentiles).
        block_size: Block length in bars; 48 = 2 calendar days of hourly bars.
        seed:       Base RNG seed; shuffle i uses seed+i for reproducibility.

    Returns:
        dict with keys: n_shuffles, block_size, mean, std,
                        p5, p25, p50, p75, p95, returns (full list).

    Signature:
        block_shuffle_test(bars, strategy, n_shuffles=200, block_size=48, seed=0)
    """
    closes = bars["close"].values.astype(float)
    log_rets = np.diff(np.log(closes))          # length n-1

    n_blocks = len(log_rets) // block_size
    if n_blocks < 2:
        raise ValueError(
            f"block_shuffle_test: need >= {block_size * 2 + 1} bars, got {len(closes)}"
        )
    usable = n_blocks * block_size
    blocks = log_rets[:usable].reshape(n_blocks, block_size)   # (n_blocks, block_size)

    # Pre-compute intrabar OHLCV ratios relative to close for scaling
    n_synth = usable + 1
    orig_close = closes[:n_synth]
    intrabar: dict[str, np.ndarray] = {}
    for col in ("open", "high", "low"):
        if col in bars.columns:
            intrabar[col] = bars[col].values[:n_synth].astype(float) / orig_close
    keep_vol = "volume" in bars.columns
    synth_index = bars.index[:n_synth]

    has_fast_path = hasattr(strategy, "_fast_backtest")

    shuffle_returns: list[float] = []
    for i in range(n_shuffles):
        rng = np.random.default_rng(seed + i)
        synth_log_rets = blocks[rng.permutation(n_blocks)].ravel()
        synth_close = orig_close[0] * np.exp(
            np.concatenate([[0.0], np.cumsum(synth_log_rets)])
        )

        if has_fast_path:
            ret_pct, _ = strategy._fast_backtest(synth_close)
        else:
            synth_dict: dict[str, np.ndarray] = {"close": synth_close}
            for col, ratio in intrabar.items():
                synth_dict[col] = ratio * synth_close
            if keep_vol:
                synth_dict["volume"] = bars["volume"].values[:n_synth]
            synth_df = pd.DataFrame(synth_dict, index=synth_index)
            ret_pct = backtest_on_bars(synth_df, strategy)["strategy_return_pct"]

        shuffle_returns.append(ret_pct)

    arr = np.array(shuffle_returns)
    return {
        "n_shuffles": n_shuffles,
        "block_size": block_size,
        "mean":    round(float(arr.mean()), 3),
        "std":     round(float(arr.std()),  3),
        "p5":      round(float(np.percentile(arr,  5)), 3),
        "p25":     round(float(np.percentile(arr, 25)), 3),
        "p50":     round(float(np.percentile(arr, 50)), 3),
        "p75":     round(float(np.percentile(arr, 75)), 3),
        "p95":     round(float(np.percentile(arr, 95)), 3),
        "returns": [round(float(r), 3) for r in arr],
    }


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("Usage: python backtest.py SYMBOL START_DATE END_DATE")
        print("Example: python backtest.py BTC/USD 2025-01-01 2026-05-27")
        sys.exit(1)

    symbol = sys.argv[1]
    start = datetime.fromisoformat(sys.argv[2])
    end = datetime.fromisoformat(sys.argv[3])

    strategy = TrendFollowDualEMA()
    print(f"\n=== Strategy: {strategy.name} ===")
    for k, v in strategy.params().items():
        print(f"  {k:>16s}: {v}")

    result = backtest(symbol, start, end, strategy)
    bars = result.pop("_bars")

    print(f"\n=== Backtest Results ({symbol}) ===")
    for k, v in result.items():
        print(f"  {k:>22s}: {v}")

    rand_mean, rand_std = random_baseline(
        bars, result["num_round_trips"], result["avg_hold_bars"]
    )

    print(f"\n  --- Baselines ---")
    print(f"  {'cash_return_pct':>22s}: 0.00%")
    print(f"  {'random_mean_pct':>22s}: {rand_mean:+.2f}%")
    print(f"  {'random_stdev_pct':>22s}: {rand_std:.2f}%  (±1σ: {rand_mean-rand_std:+.2f}% to {rand_mean+rand_std:+.2f}%)")

    print()
    diff = result["strategy_return_pct"] - result["buy_hold_return_pct"]
    verdict = "BEAT" if diff > 0 else "LOST TO"
    print(f"  Strategy {verdict} buy-and-hold by {abs(diff):.2f} pp")

    s = result["strategy_return_pct"]
    print(f"  Beats cash (0%):  {'YES' if s > 0 else 'NO'} ({s:+.2f}%)")
    print(f"  Beats random:     {'YES' if s > rand_mean else 'NO'} (strat {s:+.2f}% vs random {rand_mean:+.2f}%)")
