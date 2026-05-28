"""Backtest harness with realistic fees and slippage.

Pulls historical bars from Alpaca, walks them forward bar-by-bar, asks
the strategy for a decision, and simulates fills with taker fee + slippage.

Usage:
    python backtest.py BTC/USD 2025-01-01 2025-06-01
"""
import os
import sys
from datetime import datetime

import pandas as pd
from alpaca.data.historical import CryptoHistoricalDataClient
from alpaca.data.requests import CryptoBarsRequest
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit
from dotenv import load_dotenv

from config import CONFIG
from strategy import RSIMeanReversion

load_dotenv()


def fetch_bars(symbol: str, start: datetime, end: datetime, timeframe_minutes: int) -> pd.DataFrame:
    client = CryptoHistoricalDataClient(os.environ["ALPACA_API_KEY"], os.environ["ALPACA_SECRET_KEY"])
    tf = TimeFrame(amount=timeframe_minutes, unit=TimeFrameUnit.Minute)
    req = CryptoBarsRequest(symbol_or_symbols=symbol, timeframe=tf, start=start, end=end)
    df = client.get_crypto_bars(req).df
    if isinstance(df.index, pd.MultiIndex):
        df = df.xs(symbol, level=0)
    return df


def apply_slippage(price: float, side: str) -> float:
    slip = CONFIG.slippage_bps / 10_000
    return price * (1 + slip) if side == "buy" else price * (1 - slip)


def backtest(symbol: str, start: datetime, end: datetime) -> dict:
    bars = fetch_bars(symbol, start, end, CONFIG.bar_timeframe_minutes)
    if bars.empty:
        return {"error": "no bars returned — check date range and symbol"}

    strategy = RSIMeanReversion()
    equity = CONFIG.starting_equity_usd
    position = None
    trades: list[dict] = []
    equity_curve: list[dict] = []

    min_bars = CONFIG.rsi_period + 2
    for i in range(min_bars, len(bars)):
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
            position = {"qty": qty, "avg_entry_price": fill, "entry_ts": ts}
            trades.append({"ts": ts, "side": "buy", "price": fill, "qty": qty,
                           "fee": fee, "reason": signal.reason})

        elif signal.action == "sell" and position is not None:
            fill = apply_slippage(last_price, "sell")
            proceeds = position["qty"] * fill
            fee = proceeds * CONFIG.taker_fee_pct
            pnl = proceeds - fee - (position["qty"] * position["avg_entry_price"])
            equity += pnl
            trades.append({"ts": ts, "side": "sell", "price": fill, "qty": position["qty"],
                           "fee": fee, "pnl": pnl, "reason": signal.reason})
            position = None

        mtm = equity if position is None else \
              equity + position["qty"] * (last_price - position["avg_entry_price"])
        equity_curve.append({"ts": ts, "equity": mtm})

    # Force-close any open position at the end so we have a complete picture
    if position is not None:
        last_price = float(bars["close"].iloc[-1])
        fill = apply_slippage(last_price, "sell")
        proceeds = position["qty"] * fill
        fee = proceeds * CONFIG.taker_fee_pct
        pnl = proceeds - fee - (position["qty"] * position["avg_entry_price"])
        equity += pnl
        trades.append({"ts": bars.index[-1], "side": "sell", "price": fill,
                       "qty": position["qty"], "fee": fee, "pnl": pnl,
                       "reason": "final close"})

    trades_df = pd.DataFrame(trades)
    sells = trades_df[trades_df["side"] == "sell"] if not trades_df.empty else pd.DataFrame()

    bh = (float(bars["close"].iloc[-1]) - float(bars["close"].iloc[0])) / float(bars["close"].iloc[0]) * 100

    return {
        "symbol": symbol,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "starting_equity": CONFIG.starting_equity_usd,
        "ending_equity": round(equity, 4),
        "strategy_return_pct": round((equity - CONFIG.starting_equity_usd) / CONFIG.starting_equity_usd * 100, 2),
        "buy_hold_return_pct": round(bh, 2),
        "num_round_trips": len(sells),
        "win_rate_pct": round((sells["pnl"] > 0).mean() * 100, 1) if len(sells) else 0.0,
        "total_fees_paid": round(float(trades_df["fee"].sum()), 4) if not trades_df.empty else 0.0,
    }


if __name__ == "__main__":
    if len(sys.argv) < 4:
        print("Usage: python backtest.py SYMBOL START_DATE END_DATE")
        print("Example: python backtest.py BTC/USD 2025-01-01 2025-06-01")
        sys.exit(1)

    symbol = sys.argv[1]
    start = datetime.fromisoformat(sys.argv[2])
    end = datetime.fromisoformat(sys.argv[3])

    result = backtest(symbol, start, end)
    print("\n=== Backtest Results ===")
    for k, v in result.items():
        print(f"  {k:>22s}: {v}")
    print()
    if "strategy_return_pct" in result and "buy_hold_return_pct" in result:
        diff = result["strategy_return_pct"] - result["buy_hold_return_pct"]
        verdict = "BEAT" if diff > 0 else "LOST TO"
        print(f"  Strategy {verdict} buy-and-hold by {abs(diff):.2f} pp")
