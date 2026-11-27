"""Contabilidad virtual. Un capital agregado dividido EXPLÍCITAMENTE en dos subcuentas (spot y
futuros); la suma de ambas es el capital total, sin duplicarlo. Cada movimiento de saldo queda en el
libro (ledger) y el saldo debe coincidir siempre con: inicial + suma del libro."""
from __future__ import annotations

from .util import now_ms

ACCOUNTS = ("spot", "futures")


def ensure_accounts(db, initial: float, spot_alloc: float, fut_alloc: float):
    if db.scalar("SELECT COUNT(*) FROM accounts") == 2:
        return False
    init_accounts(db, initial, spot_alloc, fut_alloc, epoch=1, actor="inicio")
    return True


def init_accounts(db, initial: float, spot_alloc: float, fut_alloc: float, epoch: int, actor: str):
    if spot_alloc < 0 or fut_alloc < 0 or abs(spot_alloc + fut_alloc - 1.0) > 1e-9:
        raise ValueError("Las asignaciones spot + futuros deben sumar 100%")
    if initial <= 0:
        raise ValueError("El capital virtual inicial debe ser positivo")
    now = now_ms()
    with db.transaction():
        for name, frac in (("spot", spot_alloc), ("futures", fut_alloc)):
            amt = round(initial * frac, 8)
            db.execute("INSERT INTO accounts(name,cash,initial,epoch,updated_at) VALUES(?,?,?,?,?) "
                       "ON CONFLICT(name) DO UPDATE SET cash=excluded.cash, initial=excluded.initial, epoch=excluded.epoch, updated_at=excluded.updated_at",
                       (name, amt, amt, epoch, now))
            db.execute("INSERT INTO ledger(ts,account,kind,amount,ref,balance_after,epoch) VALUES(?,?,?,?,?,?,?)",
                       (now, name, "capital_inicial", amt, actor, amt, epoch))


def account(db, name: str) -> dict:
    return db.one("SELECT * FROM accounts WHERE name=?", (name,))


def post(db, acct: str, kind: str, amount: float, ref: str, ts: int | None = None):
    """Asiento contable. Debe llamarse dentro de una transacción junto con la orden/ejecución."""
    a = db.one("SELECT cash, epoch FROM accounts WHERE name=?", (acct,))
    new = a["cash"] + amount
    db.execute("UPDATE accounts SET cash=?, updated_at=? WHERE name=?", (new, ts or now_ms(), acct))
    db.execute("INSERT INTO ledger(ts,account,kind,amount,ref,balance_after,epoch) VALUES(?,?,?,?,?,?,?)",
               (ts or now_ms(), acct, kind, amount, ref, new, a["epoch"]))
    return new


def consistency(db) -> list[str]:
    """Comprueba que el estado contable sea coherente. Devuelve problemas (vacío = coherente)."""
    probs = []
    for name in ACCOUNTS:
        a = account(db, name)
        if not a:
            probs.append(f"Falta la subcuenta {name}")
            continue
        total = db.scalar("SELECT COALESCE(SUM(amount),0) FROM ledger WHERE account=? AND epoch=?", (name, a["epoch"]))
        if abs(total - a["cash"]) > 1e-6:
            probs.append(f"{name}: saldo {a['cash']:.8f} ≠ suma del libro {total:.8f}")
        if a["cash"] < -1e-9:
            probs.append(f"{name}: saldo negativo {a['cash']:.8f}")
    locked = db.scalar("SELECT COALESCE(SUM(amount),0) FROM ledger l JOIN accounts a ON a.name=l.account AND a.epoch=l.epoch "
                       "WHERE l.account='futures' AND l.kind IN ('margen_bloqueado','margen_liberado')")
    open_margin = db.scalar("SELECT COALESCE(SUM(margin),0) FROM positions p JOIN accounts a ON a.name='futures' "
                            "WHERE p.market='futures' AND p.status='open' AND p.epoch=a.epoch")
    if abs(-locked - open_margin) > 1e-6:
        probs.append(f"futuros: margen bloqueado en libro {-locked:.6f} ≠ margen de posiciones abiertas {open_margin:.6f}")
    dup = db.scalar("SELECT COUNT(*) FROM (SELECT market,symbol FROM positions WHERE status='open' GROUP BY market,symbol,entry_bar_time,policy HAVING COUNT(*)>1)")
    if dup:
        probs.append(f"{dup} posiciones duplicadas para la misma vela de entrada")
    return probs


def summary(db, quotes: dict) -> dict:
    """quotes: {(market,symbol): {'bid','ask',...}} para valorar posiciones abiertas."""
    from . import sim_core as S
    out = {}
    for name in ACCOUNTS:
        a = account(db, name)
        if not a:
            continue
        pos = db.query("SELECT * FROM positions WHERE market=? AND status='open' AND epoch=?", (name, a["epoch"]))
        unreal, margin, value, expo = 0.0, 0.0, 0.0, 0.0
        unpriced = 0
        for p in pos:
            q = quotes.get((name, p["symbol"]))
            units = p["qty"] * (p["contract_size"] or 1)
            if q:
                u = S.unrealized(p, q["bid"], q["ask"])
                px = q["bid"] if p["side"] == "long" else q["ask"]
            else:
                u, px = 0.0, p["entry_price"]
                unpriced += 1
            expo += units * px
            unreal += u
            if name == "spot":
                value += units * px
            else:
                margin += p["margin"]
        realized = db.scalar("SELECT COALESCE(SUM(realized_pnl),0) FROM positions WHERE market=? AND status='closed' AND epoch=?", (name, a["epoch"]))
        equity = a["cash"] + (value if name == "spot" else margin + unreal)
        out[name] = {"inicial": a["initial"], "saldo_disponible": a["cash"], "margen_usado": margin,
                     "valor_posiciones_spot": value, "no_realizado": unreal, "realizado": realized,
                     "patrimonio": equity, "exposicion_nominal": expo, "posiciones_abiertas": len(pos),
                     "sin_precio": unpriced, "epoch": a["epoch"]}
    tot = {k: sum(out[a][k] for a in out) for k in ("inicial", "saldo_disponible", "margen_usado", "no_realizado",
                                                     "realizado", "patrimonio", "exposicion_nominal", "posiciones_abiertas")}
    return {"cuentas": out, "total": tot}


def daily_realized(db, market: str | None = None, now: int | None = None) -> float:
    """Resultado realizado desde las 00:00 UTC del día actual."""
    now = now or now_ms()
    day0 = now - now % 86_400_000
    q = "SELECT COALESCE(SUM(realized_pnl),0) FROM positions WHERE status='closed' AND exit_ts>=?"
    p = [day0]
    if market:
        q += " AND market=?"
        p.append(market)
    return db.scalar(q, p)
