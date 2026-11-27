"""Reglas de cada instrumento (mínimos, incrementos, precisión, comisión) obtenidas de Binance y
guardadas en disco para reutilizarlas. Nunca se inventan: si faltan, no se opera ese símbolo."""
from __future__ import annotations

import json

from .util import dumps, now_ms


def save_instrument(db, inst: dict):
    db.execute("INSERT INTO instruments(market,symbol,data,fetched_at) VALUES(?,?,?,?) "
               "ON CONFLICT(market,symbol) DO UPDATE SET data=excluded.data, fetched_at=excluded.fetched_at",
               (inst["market"], inst["symbol"], dumps(inst), now_ms()))


def get_instrument(db, market: str, symbol: str) -> dict | None:
    r = db.one("SELECT data, fetched_at FROM instruments WHERE market=? AND symbol=?", (market, symbol))
    if not r:
        return None
    d = json.loads(r["data"])
    d["fetched_at"] = r["fetched_at"]
    return d


def instruments_for(db, market: str, symbols: list[str]) -> dict[str, dict]:
    out = {}
    for s in symbols:
        i = get_instrument(db, market, s)
        if i:
            out[s] = i
    return out
