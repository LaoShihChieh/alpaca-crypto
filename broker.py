"""Alpaca client wrapper: account, market data, orders.

All trading methods default to paper mode. Live requires ALPACA_PAPER=false
in .env and we print a loud warning at startup so it's hard to do by accident.
"""
import os
from datetime import datetime, timedelta
from typing import Optional

import pandas as pd
from alpaca.data.historical import CryptoHistoricalDataClient
from alpaca.data.requests import CryptoBarsRequest
from alpaca.data.timeframe import TimeFrame, TimeFrameUnit
from alpaca.trading.client import TradingClient
from alpaca.trading.enums import OrderSide, TimeInForce
from alpaca.trading.requests import MarketOrderRequest
from dotenv import load_dotenv

load_dotenv()


class Broker:
    def __init__(self) -> None:
        api_key = os.environ["ALPACA_API_KEY"]
        secret = os.environ["ALPACA_SECRET_KEY"]
        paper = os.environ.get("ALPACA_PAPER", "true").lower() == "true"

        self.paper = paper
        self.trading = TradingClient(api_key, secret, paper=paper)
        self.data = CryptoHistoricalDataClient(api_key, secret)

        if not paper:
            print("⚠️  LIVE TRADING MODE — real money is at risk")

    # ----- account state -----

    def equity(self) -> float:
        return float(self.trading.get_account().equity)

    def cash(self) -> float:
        return float(self.trading.get_account().cash)

    def position(self, symbol: str) -> Optional[dict]:
        """Return current position dict for symbol, or None if flat.

        Alpaca's position endpoint uses the slash-less symbol ('BTCUSD'),
        but orders and market data use 'BTC/USD'. We hide that here.
        """
        sym = symbol.replace("/", "")
        try:
            p = self.trading.get_open_position(sym)
            return {
                "symbol": symbol,
                "qty": float(p.qty),
                "avg_entry_price": float(p.avg_entry_price),
                "market_value": float(p.market_value),
                "unrealized_pl": float(p.unrealized_pl),
                "unrealized_plpc": float(p.unrealized_plpc),
            }
        except Exception:
            return None

    # ----- market data -----

    def bars(self, symbol: str, lookback_minutes: int, timeframe_minutes: int = 15) -> pd.DataFrame:
        end = datetime.utcnow()
        start = end - timedelta(minutes=lookback_minutes)
        if timeframe_minutes % 60 == 0:
            tf = TimeFrame(amount=timeframe_minutes // 60, unit=TimeFrameUnit.Hour)
        else:
            tf = TimeFrame(amount=timeframe_minutes, unit=TimeFrameUnit.Minute)

        req = CryptoBarsRequest(symbol_or_symbols=symbol, timeframe=tf, start=start, end=end)
        df = self.data.get_crypto_bars(req).df
        if df.empty:
            return df
        if isinstance(df.index, pd.MultiIndex):
            df = df.xs(symbol, level=0)
        return df

    # ----- orders -----

    def market_buy(self, symbol: str, notional_usd: float) -> dict:
        """Buy a USD-denominated amount. Alpaca supports fractional crypto."""
        req = MarketOrderRequest(
            symbol=symbol,
            notional=round(notional_usd, 2),
            side=OrderSide.BUY,
            time_in_force=TimeInForce.GTC,
        )
        o = self.trading.submit_order(req)
        return {"id": str(o.id), "symbol": symbol, "side": "buy",
                "notional": notional_usd, "status": o.status.value}

    def market_sell(self, symbol: str, qty: float) -> dict:
        req = MarketOrderRequest(
            symbol=symbol,
            qty=qty,
            side=OrderSide.SELL,
            time_in_force=TimeInForce.GTC,
        )
        o = self.trading.submit_order(req)
        return {"id": str(o.id), "symbol": symbol, "side": "sell",
                "qty": qty, "status": o.status.value}

    def close_position(self, symbol: str) -> Optional[dict]:
        pos = self.position(symbol)
        if pos is None:
            return None
        return self.market_sell(symbol, pos["qty"])

    def close_all(self) -> list:
        """Emergency flatten across the trading universe."""
        results = []
        for symbol in ("BTC/USD", "ETH/USD", "LTC/USD", "BCH/USD", "SOL/USD"):
            r = self.close_position(symbol)
            if r:
                results.append(r)
        return results
