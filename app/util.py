from __future__ import annotations

import json
import math
import time
from decimal import ROUND_DOWN, Decimal

INTERVAL_SECONDS = {"1m": 60, "5m": 300, "15m": 900, "30m": 1800, "60m": 3600}
# Nombres de intervalo según la convención interna (Binance usa 1h para 60m).
SPOT_INTERVAL = {"1m": "1m", "5m": "5m", "15m": "15m", "30m": "30m", "60m": "60m"}
FUTURES_INTERVAL = {"1m": "Min1", "5m": "Min5", "15m": "Min15", "30m": "Min30", "60m": "Min60"}

MARKETS = ("spot", "futures")


def now_ms() -> int:
    return int(time.time() * 1000)


def interval_ms(interval: str) -> int:
    return INTERVAL_SECONDS[interval] * 1000


def floor_step(value: float, step: float) -> float:
    """Redondea hacia abajo a un múltiplo de step usando Decimal para evitar errores binarios."""
    if step <= 0:
        return value
    d = Decimal(str(value))
    s = Decimal(str(step))
    return float((d / s).to_integral_value(rounding=ROUND_DOWN) * s)


def floor_decimals(value: float, decimals: int) -> float:
    q = Decimal(1).scaleb(-int(decimals))
    return float(Decimal(str(value)).quantize(q, rounding=ROUND_DOWN))


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=_default)


def _default(o):
    if hasattr(o, "item"):
        return o.item()
    if isinstance(o, float) and (math.isnan(o) or math.isinf(o)):
        return None
    return str(o)


def safe_float(x, default=None):
    try:
        if x is None or x == "":
            return default
        v = float(x)
        return v if math.isfinite(v) else default
    except (TypeError, ValueError):
        return default
