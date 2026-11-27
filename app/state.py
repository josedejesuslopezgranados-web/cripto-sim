"""Estado persistente de controles, errores y auditoría.

Controles:
  collector        'running' | 'stopped'
  trading          'active' (entra y gestiona) | 'entries_paused' (solo gestiona salidas) |
                   'stopped' (no entra ni gestiona; las posiciones quedan abiertas sin gestión)
  manual_hold      '1' si el usuario pausó o detuvo manualmente: prevalece sobre el inicio automático
  autostart        '1' solo si el usuario lo autorizó explícitamente desde el dashboard
"""
from __future__ import annotations

import json

from .util import dumps, now_ms

TRADING_STATES = ("active", "entries_paused", "stopped")


def get(db, key: str, default=None):
    r = db.one("SELECT value FROM control WHERE key=?", (key,))
    return r["value"] if r else default


def set_(db, key: str, value: str, actor: str = "sistema"):
    db.execute("INSERT INTO control(key,value,updated_at,actor) VALUES(?,?,?,?) "
               "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at, actor=excluded.actor",
               (key, value, now_ms(), actor))


def audit(db, actor: str, action: str, detail=None):
    db.execute("INSERT INTO audit(ts,actor,action,detail) VALUES(?,?,?,?)", (now_ms(), actor, action, dumps(detail or {})))


def trading_state(db) -> str:
    return get(db, "trading", "stopped")


# ---------------------------------------------------------------- errores
def record_error(db, key: str, component: str, message: str, blocking: bool = False, severity: str = "error"):
    """Agrupa errores repetidos por clave; los bloqueantes impiden nuevas entradas hasta resolverse."""
    now = now_ms()
    r = db.one("SELECT id FROM errors WHERE key=? AND resolved=0", (key,))
    if r:
        db.execute("UPDATE errors SET last_ts=?, count=count+1, message=?, blocking=MAX(blocking,?) WHERE id=?",
                   (now, message[:1000], int(blocking), r["id"]))
        return r["id"]
    cur = db.execute("INSERT INTO errors(key,first_ts,last_ts,component,severity,message,blocking) VALUES(?,?,?,?,?,?,?)",
                     (key, now, now, component, severity, message[:1000], int(blocking)))
    return cur.lastrowid


def auto_resolve(db, key: str, resolution: str = "recuperado automáticamente"):
    db.execute("UPDATE errors SET resolved=1, resolved_at=?, resolution=? WHERE key=? AND resolved=0 AND blocking=0",
               (now_ms(), resolution, key))


def resolve(db, err_id: int, actor: str, note: str = "resuelto por el usuario"):
    db.execute("UPDATE errors SET resolved=1, resolved_at=?, resolution=? WHERE id=?", (now_ms(), note, err_id))
    audit(db, actor, "error_resuelto", {"id": err_id, "nota": note})


def blocking_errors(db) -> list[dict]:
    return db.query("SELECT * FROM errors WHERE resolved=0 AND blocking=1 ORDER BY last_ts DESC")


def data_event(db, market, symbol, kind, detail):
    db.execute("INSERT INTO data_events(ts,market,symbol,kind,detail) VALUES(?,?,?,?,?)",
               (now_ms(), market, symbol, kind, dumps(detail) if not isinstance(detail, str) else detail))


def parse(v):
    try:
        return json.loads(v)
    except Exception:
        return v
