"""Live paper-trading loop.

What this does each tick:
  1. Snapshot equity to SQLite.
  2. Check risk halt (kill file, daily loss, trade count). Flatten if halted.
  3. For each symbol:
     - fetch recent bars
     - ask the strategy for a Signal
     - size with the risk manager and execute
     - log the trade

Run:    python run_paper.py
Halt:   touch KILL    (in another terminal)
"""
import time
import traceback
from datetime import datetime

from broker import Broker
from config import CONFIG
from logger import TradeLogger
from risk import RiskManager
from strategy import RSIMeanReversion


def run() -> None:
    broker = Broker()
    log = TradeLogger()
    strategy = RSIMeanReversion()

    starting_equity = broker.equity()
    risk = RiskManager(starting_equity)

    log.log_event("startup",
                  f"strategy={strategy.name} paper={broker.paper} equity={starting_equity:.2f}")
    print(f"Starting | equity=${starting_equity:.2f} | paper={broker.paper} | strategy={strategy.name}")
    print(f"Watching: {CONFIG.symbols}")
    print("Touch ./KILL in another terminal to halt cleanly.\n")

    while True:
        try:
            equity = broker.equity()
            cash = broker.cash()
            log.snapshot_equity(equity, cash)

            halt = risk.check_halt(equity)
            if halt:
                log.log_event("halt", halt)
                print(f"[{datetime.utcnow().isoformat()}] HALTED: {halt}")
                results = broker.close_all()
                for r in results:
                    log.log_trade(r["symbol"], "sell",
                                  reason=f"halt flatten ({halt})", order_id=r.get("id"))
                break

            for symbol in CONFIG.symbols:
                lookback = CONFIG.bar_timeframe_minutes * (CONFIG.rsi_period + 20)
                bars = broker.bars(symbol, lookback_minutes=lookback,
                                   timeframe_minutes=CONFIG.bar_timeframe_minutes)
                if bars.empty:
                    continue

                position = broker.position(symbol)
                signal = strategy.decide(bars, position)

                ts = datetime.utcnow().strftime("%H:%M:%S")
                print(f"[{ts}] {symbol:8s}  {signal.action:5s}  {signal.reason}")

                if signal.action == "buy" and position is None:
                    last = float(bars["close"].iloc[-1])
                    stop = signal.stop_price or (last * (1 - CONFIG.stop_loss_pct))
                    notional = risk.position_size_usd(equity, last, stop)
                    if notional < 1.0:  # Alpaca crypto minimum is ~$1 notional
                        log.log_event("skip", f"{symbol} sized below min: ${notional:.2f}")
                        continue
                    order = broker.market_buy(symbol, notional)
                    risk.record_trade()
                    log.log_trade(symbol, "buy", notional=notional, price=last,
                                  order_id=order["id"], reason=signal.reason)

                elif signal.action == "sell" and position is not None:
                    order = broker.market_sell(symbol, position["qty"])
                    risk.record_trade()
                    log.log_trade(symbol, "sell", qty=position["qty"],
                                  price=float(bars["close"].iloc[-1]),
                                  order_id=order["id"], reason=signal.reason)

            time.sleep(CONFIG.poll_interval_seconds)

        except KeyboardInterrupt:
            log.log_event("shutdown", "keyboard interrupt")
            print("\nShutting down.")
            break
        except Exception as e:
            log.log_event("error", str(e), traceback=traceback.format_exc())
            print(f"ERROR: {e}")
            time.sleep(CONFIG.poll_interval_seconds)


if __name__ == "__main__":
    run()
