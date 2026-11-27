"""Cliente FALSO de exchange, SOLO PARA PRUEBAS AUTOMÁTICAS. Genera precios sintéticos deterministas.
La aplicación nunca lo usa por sí misma y, si se usa, se identifica como datos sintéticos."""
from __future__ import annotations

import math

import numpy as np

from app.market_data import DataError
from app.util import interval_ms

SPOT_INST = {"market": "spot", "tradable": True, "status_raw": "1", "qty_decimals": 6, "min_qty": 0.000001,
             "qty_step": 1e-6, "min_notional": 1.0, "max_notional": 100000, "price_decimals": 2,
             "taker_fee": 0.0005, "contract_size": 1.0}
FUT_INST = {"market": "futures", "tradable": True, "status_raw": 0, "contract_size": 0.0001, "min_qty": 1,
            "max_qty": 400000, "qty_step": 1, "qty_decimals": 0, "price_step": 0.1, "price_decimals": 1,
            "taker_fee": 0.0002, "maint_margin_rate": 0.004, "max_leverage": 200, "min_leverage": 1,
            "min_notional": 0.0}


class FakeExchange:
    source_label = "DATOS SINTÉTICOS DE PRUEBA (no es Binance)"
    is_synthetic = True

    def __init__(self, clock, interval="5m", base_price=60000.0, seed=7, start_ms=None, vol=0.002):
        self.clock = clock
        self.iv = interval_ms(interval)
        self.interval = interval
        self.base = base_price
        self.rng = np.random.default_rng(seed)
        self.vol = vol
        self.t0 = (start_ms if start_ms is not None else clock() - 30 * 86_400_000)
        self.t0 -= self.t0 % self.iv
        self.closes: list[float] = []
        self.down = False            # simula desconexión
        self.missing: set[int] = set()  # velas que el exchange no devuelve (huecos)
        self.override_quote: dict | None = None
        self.calls = 0
        self.funding_next = None

    def _ensure(self, n):
        while len(self.closes) < n:
            prev = self.closes[-1] if self.closes else self.base
            k = len(self.closes)
            drift = 0.0008 * math.sin(k / 40.0)  # regímenes suaves para que haya algo que aprender
            self.closes.append(prev * math.exp(drift + self.vol * self.rng.standard_normal()))

    def _bar(self, i):
        self._ensure(i + 2)
        c = self.closes[i]
        o = self.closes[i - 1] if i > 0 else self.base
        r = np.random.default_rng(1_000_003 + i)  # determinista por vela
        h = max(o, c) * (1 + abs(r.standard_normal()) * 0.0005)
        l = min(o, c) * (1 - abs(r.standard_normal()) * 0.0005)
        return {"open_time": self.t0 + i * self.iv, "open": o, "high": h, "low": l, "close": c, "volume": 10 + (i % 17),
                "trades": 100 + (i % 23) * 3, "taker_buy": (10 + (i % 17)) * (0.5 + 0.3 * math.tanh((c - o) / o * 500))}

    def _check(self):
        self.calls += 1
        if self.down:
            raise DataError("Conexión fallida (simulada en prueba)")

    def ping(self, market):
        self._check()
        return self.clock()

    def instrument(self, market, symbol):
        self._check()
        return {**(SPOT_INST if market == "spot" else FUT_INST), "symbol": symbol}

    def candles(self, market, symbol, interval, start_ms, end_ms):
        self._check()
        i0 = max(0, (start_ms - self.t0) // self.iv)
        i1 = (min(end_ms, self.clock()) - self.t0) // self.iv
        out = []
        for i in range(int(i0), int(i1) + 1):
            b = self._bar(i)
            if b["open_time"] in self.missing:
                continue
            if start_ms <= b["open_time"] <= end_ms:
                out.append(b)
        return out[: self.max_rows(market)]

    def current_price(self):
        i = (self.clock() - self.t0) // self.iv
        self._ensure(int(i) + 2)
        return self.closes[int(i)]

    def quote(self, market, symbol):
        self._check()
        if self.override_quote:
            return dict(self.override_quote)
        p = self.current_price()
        return {"bid": p * 0.9999, "ask": p * 1.0001, "last": p, "mark": p if market == "futures" else None,
                "market_ts": self.clock() if market == "futures" else None, "funding_rate": 0.0001 if market == "futures" else None,
                "next_funding_ts": None}

    def funding(self, symbol):
        self._check()
        return {"funding_rate": 0.0001, "next_funding_ts": self.funding_next, "collect_cycle_h": 8, "market_ts": self.clock()}

    def max_rows(self, market):
        return 500 if market == "spot" else 2000


class Clock:
    def __init__(self, t):
        self.t = int(t)

    def __call__(self):
        return self.t

    def advance(self, ms):
        self.t += int(ms)
