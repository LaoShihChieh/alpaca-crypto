"""In-sample parameter grid search — 2024 data only.

Optimises TrendFollowDualEMA. After this script prints LOCKED PARAMETERS,
those values must not change based on out-of-sample results.

Score = average strategy_return_pct across BTC and ETH.
Constraint: both symbols must have 5 <= num_round_trips <= 80.

Performance: indicators are pre-computed once per (symbol × fast/slow/atr_period)
tuple, making each backtest O(n) instead of O(n²).
"""
import os
from datetime import datetime
from itertools import product

import numpy as np
import pandas as pd
from dotenv import load_dotenv

from backtest import fetch_bars, apply_slippage
from config import CONFIG

load_dotenv()

SYMBOLS = ["BTC/USD", "ETH/USD"]
IS_START = datetime(2024, 1, 1)
IS_END   = datetime(2024, 12, 31)

GRID = {
    "fast_period":   [10, 15, 20],
    "slow_period":   [30, 50, 70, 100],
    "atr_mult":      [1.5, 2.0, 2.5, 3.0],
    "min_hold_bars": [0, 12, 24],
}
MIN_TRADES = 5
MAX_TRADES = 80


def precompute(bars: pd.DataFrame, fast: int, slow: int, atr_period: int) -> dict:
    """Compute EMA and ATR arrays once for the full bar set."""
    close = bars["close"]
    high, low = bars["high"], bars["low"]
    prev_close = close.shift(1)
    tr = pd.concat([high - low,
                    (high - prev_close).abs(),
                    (low - prev_close).abs()], axis=1).max(axis=1)
    return {
        "close":    close.values.astype(float),
        "ema_fast": close.ewm(span=fast, adjust=False).mean().values.astype(float),
        "ema_slow": close.ewm(span=slow, adjust=False).mean().values.astype(float),
        "atr":      tr.ewm(span=atr_period, adjust=False).mean().values.astype(float),
    }


def run_combo(ind: dict, atr_mult: float, min_hold_bars: int,
              slow_period: int) -> dict:
    """O(n) backtest loop using pre-computed indicator arrays."""
    close_vals  = ind["close"]
    ema_fast    = ind["ema_fast"]
    ema_slow    = ind["ema_slow"]
    atr_vals    = ind["atr"]
    n           = len(close_vals)

    equity      = CONFIG.starting_equity_usd
    position    = None
    trades      = []
    hold_bars_list = []

    for i in range(slow_period + 2, n):
        price = close_vals[i]

        if position is None:
            if ema_fast[i - 1] <= ema_slow[i - 1] and ema_fast[i] > ema_slow[i]:
                fill    = apply_slippage(price, "buy")
                notional = min(equity * CONFIG.max_position_pct, equity * 0.95)
                qty     = notional / fill
                fee     = notional * CONFIG.taker_fee_pct
                equity -= fee
                position = {
                    "qty":             qty,
                    "avg_entry_price": fill,
                    "entry_bar":       i,
                    "max_close":       price,
                }
                trades.append({"side": "buy", "fee": fee})
        else:
            position["max_close"] = max(position["max_close"], price)

            exit_reason = None
            if ema_fast[i] < ema_slow[i]:
                exit_reason = "death_cross"
            elif (i - position["entry_bar"]) >= min_hold_bars:
                trailing_stop = position["max_close"] - atr_mult * atr_vals[i]
                if price <= trailing_stop:
                    exit_reason = "trail_stop"

            if exit_reason:
                fill     = apply_slippage(price, "sell")
                proceeds = position["qty"] * fill
                fee      = proceeds * CONFIG.taker_fee_pct
                pnl      = proceeds - fee - position["qty"] * position["avg_entry_price"]
                equity  += pnl
                hold_bars_list.append(i - position["entry_bar"])
                trades.append({"side": "sell", "fee": fee, "pnl": pnl})
                position = None

    if position is not None:
        price    = close_vals[-1]
        fill     = apply_slippage(price, "sell")
        proceeds = position["qty"] * fill
        fee      = proceeds * CONFIG.taker_fee_pct
        pnl      = proceeds - fee - position["qty"] * position["avg_entry_price"]
        equity  += pnl
        hold_bars_list.append(n - 1 - position["entry_bar"])
        trades.append({"side": "sell", "fee": fee, "pnl": pnl})

    sells = [t for t in trades if t["side"] == "sell"]
    bh    = (close_vals[-1] - close_vals[0]) / close_vals[0] * 100

    return {
        "strategy_return_pct": round((equity - CONFIG.starting_equity_usd) / CONFIG.starting_equity_usd * 100, 3),
        "buy_hold_return_pct": round(bh, 2),
        "num_round_trips":     len(sells),
        "win_rate_pct":        round(float(np.mean([t["pnl"] > 0 for t in sells])) * 100, 1) if sells else 0.0,
        "total_fees":          round(sum(t["fee"] for t in trades), 4),
        "avg_hold_bars":       int(np.mean(hold_bars_list)) if hold_bars_list else 1,
    }


if __name__ == "__main__":
    print("IN-SAMPLE GRID SEARCH")
    print(f"Period : {IS_START.date()} to {IS_END.date()}")
    print(f"Symbols: {', '.join(SYMBOLS)}")
    print(f"Metric : avg strategy_return_pct  "
          f"(constraint: {MIN_TRADES}–{MAX_TRADES} trades per symbol)\n")

    print("Fetching 2024 bars (one call per symbol)…")
    raw_bars = {s: fetch_bars(s, IS_START, IS_END, CONFIG.bar_timeframe_minutes)
                for s in SYMBOLS}
    for s, b in raw_bars.items():
        bh = (float(b["close"].iloc[-1]) - float(b["close"].iloc[0])) / float(b["close"].iloc[0]) * 100
        print(f"  {s}: {len(b)} bars  B&H 2024 = {bh:+.1f}%")

    # Pre-compute indicators for every unique (fast, slow, atr_period=14) combo.
    # atr_period is fixed at 14 in the grid, so cache key = (symbol, fast, slow).
    print("\nPre-computing indicators…")
    ind_cache: dict = {}
    for sym in SYMBOLS:
        for fast in GRID["fast_period"]:
            for slow in GRID["slow_period"]:
                key = (sym, fast, slow)
                ind_cache[key] = precompute(raw_bars[sym], fast, slow, atr_period=14)
    print(f"  Cached {len(ind_cache)} indicator sets\n")

    keys   = list(GRID.keys())
    combos = list(product(*[GRID[k] for k in keys]))
    print(f"Running {len(combos)} × {len(SYMBOLS)} = {len(combos)*len(SYMBOLS)} backtests…\n")

    rows = []
    for combo in combos:
        params = dict(zip(keys, combo))
        sym_results = {}
        for sym in SYMBOLS:
            ind = ind_cache[(sym, params["fast_period"], params["slow_period"])]
            sym_results[sym] = run_combo(
                ind,
                atr_mult      = params["atr_mult"],
                min_hold_bars = params["min_hold_bars"],
                slow_period   = params["slow_period"],
            )

        btc = sym_results["BTC/USD"]
        eth = sym_results["ETH/USD"]
        valid = (MIN_TRADES <= btc["num_round_trips"] <= MAX_TRADES and
                 MIN_TRADES <= eth["num_round_trips"] <= MAX_TRADES)
        score = float(np.mean([btc["strategy_return_pct"], eth["strategy_return_pct"]])) if valid else float("-inf")

        rows.append({
            **params,
            "score":    score,
            "btc_ret":  btc["strategy_return_pct"],
            "eth_ret":  eth["strategy_return_pct"],
            "btc_n":    btc["num_round_trips"],
            "eth_n":    eth["num_round_trips"],
            "btc_wr":   btc["win_rate_pct"],
            "eth_wr":   eth["win_rate_pct"],
        })

    df       = pd.DataFrame(rows).sort_values("score", ascending=False)
    valid_df = df[df["score"] > float("-inf")]
    print(f"{len(valid_df)}/{len(combos)} combos within trade-count constraint\n")

    hdr = (f"{'fast':>5} {'slow':>5} {'atr_x':>6} {'min_h':>6}"
           f"  {'score':>7} {'btc%':>7} {'eth%':>7}"
           f"  {'btc_n':>5} {'eth_n':>5} {'bwr%':>6} {'ewr%':>6}")
    print("Top 15 combinations (2024 in-sample):")
    print(hdr)
    print("-" * len(hdr))
    for _, r in valid_df.head(15).iterrows():
        print(f"  {int(r['fast_period']):>3} {int(r['slow_period']):>5} {r['atr_mult']:>6}"
              f" {int(r['min_hold_bars']):>6}"
              f"  {r['score']:>7.2f} {r['btc_ret']:>7.2f} {r['eth_ret']:>7.2f}"
              f"  {int(r['btc_n']):>5} {int(r['eth_n']):>5}"
              f" {r['btc_wr']:>6.1f} {r['eth_wr']:>6.1f}")

    best = valid_df.iloc[0]
    print(f"\n{'='*60}")
    print("LOCKED PARAMETERS (do not adjust after seeing out-of-sample)")
    print(f"{'='*60}")
    print(f"  fast_period   = {int(best['fast_period'])}")
    print(f"  slow_period   = {int(best['slow_period'])}")
    print(f"  atr_mult      = {best['atr_mult']}")
    print(f"  min_hold_bars = {int(best['min_hold_bars'])}")
    print(f"\n  in-sample avg return (2024) : {best['score']:+.2f}%")
    print(f"  btc={best['btc_ret']:+.2f}%  eth={best['eth_ret']:+.2f}%"
          f"   trades: btc={int(best['btc_n'])} eth={int(best['eth_n'])}")
    print(f"{'='*60}")
    print("\nNext — lock params in strategy.py, then run out-of-sample:")
    print("  python backtest.py BTC/USD 2025-01-01 2026-05-27")
    print("  python backtest.py ETH/USD 2025-01-01 2026-05-27")
