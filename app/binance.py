"""Cliente de datos PÚBLICOS de Binance (spot y futuros USDⓈ-M). No requiere claves.

Spot:    https://api.binance.com  · /api/v3/time, /api/v3/exchangeInfo, /api/v3/klines (máx 1000),
         /api/v3/ticker/bookTicker
Futuros: https://fapi.binance.com · /fapi/v1/time, /fapi/v1/exchangeInfo, /fapi/v1/klines (máx 1500),
         /fapi/v1/ticker/bookTicker, /fapi/v1/premiumIndex (precio de marca y funding)
Las velas de Binance incluyen número de operaciones y volumen comprador (taker buy), que se usan como
variables de flujo de órdenes. Este módulo no tiene funciones para enviar órdenes.
"""
from __future__ import annotations

import threading
import time

import httpx

from .market_data import DataError
from .util import interval_ms, safe_float

INTERVAL = {"1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m", "60m": "1h"}


class BinancePublicClient:
    source_label = "Binance (datos públicos reales)"
    is_synthetic = False

    def __init__(self, spot_base: str = "https://api.binance.com", futures_base: str = "https://fapi.binance.com",
                 timeout: float = 10.0, transport: httpx.BaseTransport | None = None):
        self.spot_base = spot_base.rstrip("/")
        self.fut_base = futures_base.rstrip("/")
        self.http = httpx.Client(timeout=timeout, transport=transport,
                                 headers={"User-Agent": "cripto-sim/2.0 (public market data only)"})
        self._lock = threading.Lock()
        self._last = 0.0
        self.min_spacing = 0.08
        self._info_cache: dict[str, dict] = {}

    def _get(self, market: str, path: str, params: dict | None = None):
        base = self.spot_base if market == "spot" else self.fut_base
        with self._lock:
            w = self.min_spacing - (time.monotonic() - self._last)
            if w > 0:
                time.sleep(w)
            self._last = time.monotonic()
        try:
            r = self.http.get(base + path, params=params)
        except httpx.HTTPError as e:
            raise DataError(f"Conexión fallida con {base}{path}: {type(e).__name__}: {e}") from e
        if r.status_code in (418, 429):
            raise DataError(f"Binance respondió {r.status_code} (límite de solicitudes). Se reintentará más tarde.")
        if r.status_code == 451:
            raise DataError("Binance bloquea esta región para ese servicio (HTTP 451)")
        if r.status_code >= 400:
            raise DataError(f"HTTP {r.status_code} en {path}: {r.text[:200]}")
        try:
            return r.json()
        except ValueError as e:
            raise DataError(f"Respuesta no JSON en {path}") from e

    def _p(self, market):
        return "/api/v3" if market == "spot" else "/fapi/v1"

    # --------------------------------------------------------------- interfaz común
    def ping(self, market: str) -> int:
        return int(self._get(market, self._p(market) + "/time")["serverTime"])

    def instrument(self, market: str, symbol: str) -> dict:
        body = self._get(market, self._p(market) + "/exchangeInfo", {"symbol": symbol} if market == "spot" else None)
        info = next((x for x in body.get("symbols", []) if x.get("symbol") == symbol), None)
        if not info:
            raise DataError(f"{market}: símbolo {symbol} no encontrado en exchangeInfo de Binance")
        f = {x.get("filterType"): x for x in info.get("filters", [])}
        lot = f.get("MARKET_LOT_SIZE") or f.get("LOT_SIZE") or {}
        if not safe_float(lot.get("stepSize")):
            lot = f.get("LOT_SIZE") or {}
        step = safe_float(lot.get("stepSize"), 1e-8) or 1e-8
        dec = 0
        s = f"{step:.10f}".rstrip("0")
        if "." in s:
            dec = len(s.split(".")[1])
        notional = f.get("NOTIONAL") or f.get("MIN_NOTIONAL") or {}
        min_notional = safe_float(notional.get("minNotional"), safe_float(notional.get("notional"), 5.0))
        price_f = f.get("PRICE_FILTER") or {}
        tradable = info.get("status") == "TRADING"
        if market == "spot":
            return {"market": "spot", "symbol": symbol, "base_asset": info.get("baseAsset"), "tradable": tradable,
                    "status_raw": info.get("status"), "qty_decimals": dec, "min_qty": safe_float(lot.get("minQty"), 0.0),
                    "qty_step": step, "min_notional": min_notional, "max_notional": None,
                    "price_step": safe_float(price_f.get("tickSize")), "price_decimals": 8, "taker_fee": None,
                    "contract_size": 1.0, "exchange": "binance"}
        return {"market": "futures", "symbol": symbol, "base_asset": info.get("baseAsset"),
                "tradable": tradable and info.get("contractType") == "PERPETUAL", "status_raw": info.get("status"),
                "contract_size": 1.0, "min_qty": safe_float(lot.get("minQty"), step), "max_qty": safe_float(lot.get("maxQty")),
                "qty_step": step, "qty_decimals": dec, "price_step": safe_float(price_f.get("tickSize")),
                "price_decimals": int(info.get("pricePrecision") or 2), "taker_fee": None,
                "maint_margin_rate": (safe_float(info.get("maintMarginPercent"), 0.4) or 0.4) / 100,
                "max_leverage": 20, "min_leverage": 1, "min_notional": min_notional, "exchange": "binance"}

    def candles(self, market: str, symbol: str, interval: str, start_ms: int, end_ms: int) -> list[dict]:
        rows = self._get(market, self._p(market) + "/klines", {
            "symbol": symbol, "interval": INTERVAL[interval], "startTime": int(start_ms), "endTime": int(end_ms),
            "limit": self.max_rows(market)})
        out = []
        for r in rows or []:
            out.append({"open_time": int(r[0]), "open": float(r[1]), "high": float(r[2]), "low": float(r[3]),
                        "close": float(r[4]), "volume": float(r[5]), "trades": float(r[8]), "taker_buy": float(r[9])})
        return out

    def quote(self, market: str, symbol: str) -> dict:
        b = self._get(market, self._p(market) + "/ticker/bookTicker", {"symbol": symbol})
        bid, ask = safe_float(b.get("bidPrice")), safe_float(b.get("askPrice"))
        if not bid or not ask:
            raise DataError(f"{market} {symbol}: bookTicker sin bid/ask")
        q = {"bid": bid, "ask": ask, "last": (bid + ask) / 2, "mark": None, "market_ts": b.get("time"),
             "funding_rate": None, "next_funding_ts": None,
             "bid_qty": safe_float(b.get("bidQty")), "ask_qty": safe_float(b.get("askQty"))}
        if market == "futures":
            p = self._get(market, "/fapi/v1/premiumIndex", {"symbol": symbol})
            q["mark"] = safe_float(p.get("markPrice"))
            q["funding_rate"] = safe_float(p.get("lastFundingRate"))
            q["next_funding_ts"] = p.get("nextFundingTime")
            q["market_ts"] = q["market_ts"] or p.get("time")
        return q

    def funding(self, symbol: str) -> dict:
        p = self._get("futures", "/fapi/v1/premiumIndex", {"symbol": symbol})
        return {"funding_rate": safe_float(p.get("lastFundingRate")), "next_funding_ts": p.get("nextFundingTime"),
                "collect_cycle_h": 8, "market_ts": p.get("time")}

    def max_rows(self, market: str) -> int:
        return 1000 if market == "spot" else 1500

    def close(self):
        self.http.close()
