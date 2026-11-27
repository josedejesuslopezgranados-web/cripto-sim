"""Velas DIARIAS públicas para el agente (MEXC por defecto, Binance opcional) con auditoría.

MEXC spot v3   GET https://api.mexc.com/api/v3/klines?symbol=BTCUSDT&interval=1d (máx. 500 filas por consulta)
               GET /api/v3/exchangeInfo?symbol=…  ·  GET /api/v3/ticker/bookTicker  ·  GET /api/v3/time
Binance spot   GET https://api.binance.com/api/v3/klines?interval=1d (máx. 1000)  · exchangeInfo · bookTicker · time

Solo datos públicos: este módulo no tiene ninguna función que envíe órdenes.
La fecha de cada vela es la fecha UTC de su apertura (calendario continuo de cripto, 7 días a la semana).
Una vela se considera cerrada solo si apertura + 1 día <= hora del servidor del exchange.
"""
from __future__ import annotations

import math
import time
from datetime import datetime, timezone

import httpx

from ..util import safe_float

DAY_MS = 86_400_000
SOURCES = {
    "mexc": {"nombre": "MEXC (datos públicos)", "base": "https://api.mexc.com", "max_rows": 500, "zona": "UTC"},
    "binance": {"nombre": "Binance (datos públicos)", "base": "https://api.binance.com", "max_rows": 1000, "zona": "UTC"},
}


class AgentDataError(Exception):
    """Fallo de datos: el ciclo se detiene y se informa fuente, activo y causa."""


class RateLimited(AgentDataError):
    pass


def day_str(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime("%Y-%m-%d")


class DailySource:
    def __init__(self, source: str = "mexc", transport: httpx.BaseTransport | None = None, timeout: float = 12.0,
                 retries: int = 3, backoff: float = 1.0, sleep=time.sleep):
        if source not in SOURCES:
            raise AgentDataError(f"Fuente desconocida: {source}. Usa una de {', '.join(SOURCES)}")
        self.source, self.cfg = source, SOURCES[source]
        self.http = httpx.Client(timeout=timeout, transport=transport, headers={"User-Agent": "cripto-sim-agente/1.0 (public data)"})
        self.retries, self.backoff, self.sleep = retries, backoff, sleep
        self.calls = 0

    def _get(self, path: str, params: dict | None = None):
        """Reintentos limitados con espera creciente (1 s, 2 s, 4 s…). Al agotarlos, error explícito."""
        last = None
        for k in range(self.retries):
            self.calls += 1
            try:
                r = self.http.get(self.cfg["base"] + path, params=params)
                if r.status_code in (418, 429):
                    last = RateLimited(f"{self.cfg['nombre']}: límite de solicitudes (HTTP {r.status_code}) en {path}")
                elif r.status_code >= 400:
                    raise AgentDataError(f"{self.cfg['nombre']}: HTTP {r.status_code} en {path}: {r.text[:160]}")
                else:
                    return r.json()
            except httpx.HTTPError as e:
                last = AgentDataError(f"{self.cfg['nombre']} sin respuesta en {path}: {type(e).__name__}")
            except ValueError as e:
                raise AgentDataError(f"{self.cfg['nombre']}: respuesta no JSON en {path}") from e
            if k < self.retries - 1:
                self.sleep(self.backoff * (2 ** k))
        raise last or AgentDataError("Error desconocido")

    def server_time(self) -> int:
        return int(self._get("/api/v3/time")["serverTime"])

    def rules(self, symbol: str) -> dict:
        body = self._get("/api/v3/exchangeInfo", {"symbol": symbol})
        s = next((x for x in (body.get("symbols") or []) if x.get("symbol") == symbol), None)
        if not s:
            raise AgentDataError(f"{self.cfg['nombre']}: el par {symbol} no existe")
        if self.source == "binance":
            f = {x.get("filterType"): x for x in s.get("filters", [])}
            lot = f.get("LOT_SIZE") or {}
            nt = f.get("NOTIONAL") or f.get("MIN_NOTIONAL") or {}
            step = safe_float(lot.get("stepSize"), 1e-8)
            return {"symbol": symbol, "base": s.get("baseAsset"), "quote": s.get("quoteAsset"), "operable": s.get("status") == "TRADING",
                    "qty_step": step, "min_qty": safe_float(lot.get("minQty"), step),
                    "min_notional": safe_float(nt.get("minNotional"), 5.0), "price_tick": safe_float((f.get("PRICE_FILTER") or {}).get("tickSize"))}
        prec = int(s.get("baseAssetPrecision") or 8)
        return {"symbol": symbol, "base": s.get("baseAsset"), "quote": s.get("quoteAsset"), "operable": str(s.get("status")) in ("1", "ENABLED", "TRADING"),
                "qty_step": 10 ** (-prec), "min_qty": safe_float(s.get("baseSizePrecision"), 10 ** (-prec)) or 10 ** (-prec),
                "min_notional": safe_float(s.get("quoteAmountPrecisionMarket"), safe_float(s.get("quoteAmountPrecision"), 1.0)),
                "price_tick": 10 ** (-int(s.get("quotePrecision") or 8))}

    def price(self, symbol: str) -> dict:
        b = self._get("/api/v3/ticker/bookTicker", {"symbol": symbol})
        bid, ask = safe_float(b.get("bidPrice")), safe_float(b.get("askPrice"))
        if not bid or not ask or bid <= 0 or ask <= 0:
            raise AgentDataError(f"{self.cfg['nombre']}: {symbol} sin bid/ask válidos")
        return {"bid": bid, "ask": ask, "mid": (bid + ask) / 2}

    def daily(self, symbol: str, days: int, now_ms: int | None = None) -> dict:
        """Velas diarias CERRADAS, más recientes al final. Devuelve {'velas', 'auditoria'}."""
        srv = now_ms or self.server_time()
        end = srv - (srv % DAY_MS) - 1  # fin del último día cerrado
        start = end - days * DAY_MS
        rows, cur, guard = [], start, 0
        while cur < end and guard < 40:
            guard += 1
            part = self._get("/api/v3/klines", {"symbol": symbol, "interval": "1d", "startTime": int(cur), "endTime": int(end),
                                                "limit": self.cfg["max_rows"]})
            if not isinstance(part, list):
                raise AgentDataError(f"{self.cfg['nombre']}: respuesta inesperada de klines para {symbol}")
            if not part:
                break
            rows.extend(part)
            last_open = int(part[-1][0])
            if last_open + DAY_MS > end or len(part) < 2:
                break
            cur = last_open + DAY_MS
        return audit_daily(symbol, rows, srv, self.source)

    def close(self):
        self.http.close()


def audit_daily(symbol: str, raw_rows: list, server_ms: int, source: str) -> dict:
    """Ordena, elimina duplicados (regla: se conserva la primera aparición), descarta velas abiertas y
    precios no positivos o no finitos. No rellena días faltantes ni inventa volumen: los informa."""
    if not raw_rows:
        raise AgentDataError(f"{SOURCES.get(source, {}).get('nombre', source)}: sin velas para {symbol} (conjunto vacío)")
    seen, out, dup, bad, opened = set(), [], 0, [], 0
    for r in sorted(raw_rows, key=lambda x: int(x[0])):
        t = int(r[0])
        if t in seen:
            dup += 1
            continue
        seen.add(t)
        if t + DAY_MS > server_ms:
            opened += 1
            continue
        vals = [safe_float(v) for v in r[1:6]]
        if any(v is None or not math.isfinite(v) for v in vals) or min(vals[:4]) <= 0 or vals[4] < 0:
            bad.append(day_str(t))
            continue
        o, hi, lo, c, v = vals
        out.append({"fecha": day_str(t), "open_time": t, "open": o, "high": hi, "low": lo, "close": c, "volume": v})
    if not out:
        raise AgentDataError(f"{symbol}: ninguna vela válida tras la auditoría")
    gaps = []
    for a, b in zip(out[:-1], out[1:]):
        d = (b["open_time"] - a["open_time"]) // DAY_MS
        if d > 1:
            gaps.append({"despues_de": a["fecha"], "dias_faltantes": int(d - 1)})
    last = out[-1]
    return {"velas": out, "auditoria": {
        "fuente": SOURCES.get(source, {}).get("nombre", source), "simbolo": symbol, "zona_horaria": "UTC (apertura de la vela)",
        "frecuencia": "1 día, calendario continuo", "filas_recibidas": len(raw_rows), "filas_validas": len(out),
        "duplicadas_eliminadas": dup, "invalidas_descartadas": bad, "velas_abiertas_descartadas": opened,
        "dias_faltantes": gaps, "desde": out[0]["fecha"], "hasta": last["fecha"],
        "antiguedad_horas": round((server_ms - (last["open_time"] + DAY_MS)) / 3_600_000, 2), "descargado_utc": day_str(server_ms),
        "ajustes": "ninguno (criptomoneda: sin dividendos ni particiones)"}}
