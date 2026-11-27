"""Utilidades comunes de datos de mercado."""
from __future__ import annotations

from .util import interval_ms


class DataError(Exception):
    """Error al obtener datos de mercado (conexión, límite de solicitudes, respuesta inválida)."""


def closed_only(candles: list[dict], interval: str, server_now_ms: int) -> list[dict]:
    """Descarta la vela en curso: solo se guardan velas cerradas (evita datos que aún cambian)."""
    iv = interval_ms(interval)
    return [c for c in candles if c["open_time"] + iv <= server_now_ms]
