"""Conexión con la cuenta de PRÁCTICA de Binance Spot Testnet (https://testnet.binance.vision).

Las órdenes se ejecutan de verdad en la red de prueba de Binance con dinero de práctica; no hay dinero
real, depósitos, retiros ni recargas.

Modos (control 'live_mode'):
  off      no se envía nada al exchange (por defecto)
  ensayo   cada orden se valida con POST /api/v3/order/test: el exchange la revisa pero NO la ejecuta
  demo     órdenes de mercado en la cuenta de práctica
  pausado  se activó un freno automático (error, estado desconocido de una orden): nada se envía
           hasta que el usuario lo revise.

Las claves se leen de data/binance_testnet_claves.env (o variables de entorno) que el usuario crea en su
computadora. Nunca se muestran, se registran ni se envían al navegador.
La cuenta conectada refleja las entradas/salidas SPOT de la simulación, con topes propios.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import threading
import time
from pathlib import Path
from urllib.parse import urlencode

import httpx

from . import state as ST
from .util import dumps, floor_decimals, now_ms, safe_float

MODES = ("off", "ensayo", "demo", "pausado")  # no existe modo de dinero real


class LiveError(Exception):
    pass


class LiveUnknown(LiveError):
    """No se sabe si el exchange recibió la orden (corte de red/timeout)."""


PRACTICE_HOSTS = {"testnet.binance.vision"}


def sign(secret: str, query: str) -> str:
    """HMAC SHA256 del texto de parámetros con el secreto (documentación oficial de Binance spot)."""
    return hmac.new(secret.encode(), query.encode(), hashlib.sha256).hexdigest()


def load_keys(data_dir: Path, venue: str = "binance_testnet") -> tuple[str, str] | None:
    v = VENUES[venue]
    k, s = os.environ.get(v["clave"]), os.environ.get(v["secreto"])
    f = Path(data_dir) / v["archivo"]
    if (not k or not s) and f.exists():
        vals = {}
        for line in f.read_text(encoding="utf-8-sig").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                a, b = line.split("=", 1)
                vals[a.strip().upper()] = b.strip().strip('"').strip("'")
        k = k or vals.get(v["clave"])
        s = s or vals.get(v["secreto"])
    if k and s and "PEGA_AQUI" not in k and "PEGA_AQUI" not in s:
        return k, s
    return None


class SpotTrader:
    """Endpoints privados de spot usados: account, order/test, order (POST/GET), con firma HMAC SHA256
    del texto de parámetros (formato de la API spot de Binance)."""
    key_header = "X-MBX-APIKEY"
    exchange = "Binance"

    def __init__(self, key: str, secret: str, base: str = "https://testnet.binance.vision", timeout: float = 10.0,
                 transport: httpx.BaseTransport | None = None, clock=now_ms):
        self._key, self._secret = key, secret
        self.base = base.rstrip("/")
        host = self.base.split("://", 1)[-1].split("/", 1)[0].lower()
        if host not in PRACTICE_HOSTS:  # bloqueo del endpoint REAL: solo la red de prueba
            raise LiveError(f"Endpoint rechazado: {host} no es la cuenta de PRÁCTICA. Solo se permite {', '.join(sorted(PRACTICE_HOSTS))}")
        self.http = httpx.Client(timeout=timeout, transport=transport,
                                 headers={"User-Agent": "cripto-sim/1.0", self.key_header: key,
                                          "Content-Type": "application/json"})
        self.clock = clock
        self.offset_ms = 0
        self._rules: dict[str, dict] = {}

    def __repr__(self):  # evita que la clave aparezca en registros
        return f"{type(self).__name__}(claves=ocultas)"

    def symbol_rules(self, symbol: str) -> dict:
        """Paso de cantidad, nominal mínimo y moneda base según exchangeInfo del propio exchange."""
        if symbol in self._rules:
            return self._rules[symbol]
        r = self.http.get(f"{self.base}/api/v3/exchangeInfo", params={"symbol": symbol})
        info = next((x for x in r.json().get("symbols", []) if x.get("symbol") == symbol), None)
        if not info:
            raise LiveError(f"{self.exchange}: el símbolo {symbol} no existe en este exchange")
        step, min_notional, decimals = None, 1.0, int(info.get("baseAssetPrecision") or 8)
        for f in info.get("filters", []):
            if f.get("filterType") == "LOT_SIZE":
                step = safe_float(f.get("stepSize"))
            if f.get("filterType") in ("NOTIONAL", "MIN_NOTIONAL"):
                min_notional = safe_float(f.get("minNotional"), min_notional)
        if step:
            decimals = max(0, len(f"{step:.10f}".rstrip("0").split(".")[1]) if "." in f"{step:.10f}".rstrip("0") else 0)
        out = {"base_asset": info.get("baseAsset"), "qty_decimals": decimals, "min_notional": min_notional,
               "tradable": str(info.get("status")) in ("1", "TRADING", "ENABLED")}
        self._rules[symbol] = out
        return out

    def _signed(self, method: str, path: str, params: dict) -> dict:
        p = {k: v for k, v in params.items() if v is not None}
        p["recvWindow"] = 10000
        p["timestamp"] = self.clock() + self.offset_ms
        q = urlencode(p)
        url = f"{self.base}{path}?{q}&signature={sign(self._secret, q)}"
        try:
            r = self.http.request(method, url)
        except (httpx.TimeoutException, httpx.NetworkError) as e:
            raise LiveUnknown(f"Sin respuesta del exchange en {path}: {type(e).__name__}") from e
        except httpx.HTTPError as e:
            raise LiveError(f"Error de conexión en {path}: {type(e).__name__}") from e
        try:
            body = r.json()
        except ValueError:
            body = {"msg": r.text[:200]}
        if r.status_code >= 400:
            raise LiveError(f"Binance Testnet rechazó {path} (HTTP {r.status_code}): {body.get('msg') or body}")
        return body

    def price(self, symbol: str) -> float | None:
        r = self.http.get(f"{self.base}/api/v3/ticker/price", params={"symbol": symbol})
        try:
            return safe_float(r.json().get("price"))
        except Exception:
            return None

    def sync_time(self):
        r = self.http.get(f"{self.base}/api/v3/time")
        self.offset_ms = int(r.json()["serverTime"]) - self.clock()

    def account(self) -> dict:
        return self._signed("GET", "/api/v3/account", {})

    def test_order(self, **params) -> dict:
        return self._signed("POST", "/api/v3/order/test", params)

    def new_order(self, **params) -> dict:
        return self._signed("POST", "/api/v3/order", params)

    def query_order(self, symbol: str, client_id: str) -> dict:
        return self._signed("GET", "/api/v3/order", {"symbol": symbol, "origClientOrderId": client_id})


class BinanceTestnetTrader(SpotTrader):
    """Binance Spot Testnet: dinero de PRÁCTICA, mismas reglas de API que Binance spot.
    Base https://testnet.binance.vision · cabecera X-MBX-APIKEY (documentación oficial)."""
    key_header = "X-MBX-APIKEY"
    exchange = "Binance Spot Testnet"

    def __init__(self, key, secret, base: str = "https://testnet.binance.vision", **kw):
        super().__init__(key, secret, base, **kw)


VENUES = {
    "binance_testnet": {"nombre": "Binance Spot Testnet (dinero de práctica)", "dinero_real": False,
                        "archivo": "binance_testnet_claves.env", "clave": "BINANCE_TESTNET_API_KEY",
                        "secreto": "BINANCE_TESTNET_API_SECRET"},
}


def _fmt(x: float, decimals: int = 8) -> str:
    s = f"{x:.{decimals}f}".rstrip("0").rstrip(".")
    return s or "0"


class LiveBridge:
    """Refleja las decisiones SPOT de la simulación en la cuenta de práctica de Binance Spot Testnet."""

    def __init__(self, db, cfg, data_dir: Path, trader_factory=None, clock=now_ms):
        self.db, self.cfg, self.data_dir = db, cfg, Path(data_dir)
        self.clock = clock
        self.lock = threading.RLock()
        self._trader = None
        self._trader_venue = None
        self._factory = trader_factory
        db.execute("""CREATE TABLE IF NOT EXISTS live_orders(
            id INTEGER PRIMARY KEY, sim_client_id TEXT UNIQUE, client_id TEXT, created_at INTEGER,
            mode TEXT, symbol TEXT, side TEXT, quote_qty REAL, qty REAL, status TEXT, order_id TEXT,
            executed_qty REAL, quote_filled REAL, position_id INTEGER, detail TEXT)""")
        db.execute("""CREATE TABLE IF NOT EXISTS live_balance(
            ts INTEGER, venue TEXT, usdt REAL, total_usdt REAL, holdings TEXT, PRIMARY KEY(ts, venue))""")
        self._last_balance = 0
        cols = {r["name"] for r in db.query("PRAGMA table_info(live_orders)")}
        if "venue" not in cols:
            db.execute("ALTER TABLE live_orders ADD COLUMN venue TEXT DEFAULT 'binance_testnet'")
        if ST.get(db, "live_mode") is None:
            ST.set_(db, "live_mode", "off", "inicio")
        for v in VENUES.values():
            f = self.data_dir / v["archivo"]
            if not f.exists():
                f.write_text(f"# Claves de API para {v['nombre']}. Ver docs/CUENTA_REAL.md\n"
                             "# Este archivo se queda en tu computadora: no lo compartas.\n"
                             f"{v['clave']}=PEGA_AQUI_TU_API_KEY\n{v['secreto']}=PEGA_AQUI_TU_SECRET_KEY\n",
                             encoding="utf-8")

    # ------------------------------------------------------------ estado
    def venue(self) -> str:
        v = self.cfg.get("live.venue") or "binance_testnet"
        return v if v in VENUES else "binance_testnet"

    def real_money(self) -> bool:
        return VENUES[self.venue()]["dinero_real"]

    def mode(self) -> str:
        return ST.get(self.db, "live_mode", "off")

    def keys_configured(self) -> bool:
        return load_keys(self.data_dir, self.venue()) is not None

    def trader(self):
        v = self.venue()
        if self._trader is None or self._trader_venue != v:
            keys = load_keys(self.data_dir, v)
            if not keys:
                raise LiveError(f"No hay claves configuradas en data/{VENUES[v]['archivo']}")
            self._trader = self._factory(*keys, venue=v) if self._factory else BinanceTestnetTrader(*keys)
            self._trader_venue = v
            try:
                self._trader.sync_time()
            except Exception:
                pass
        return self._trader

    def check_account(self) -> dict:
        """Verifica permisos de la clave y saldo USDT. No devuelve nada secreto."""
        a = self.trader().account()
        bal = {b["asset"]: safe_float(b.get("free"), 0.0) for b in a.get("balances", [])}
        res = {"exchange": VENUES[self.venue()]["nombre"], "puede_operar": bool(a.get("canTrade")),
               "puede_retirar": bool(a.get("canWithdraw")), "usdt_libre": bal.get("USDT", 0.0),
               "saldos": {k: v for k, v in bal.items() if v > 0 and k in ("USDT", "BTC", "ETH", "SOL", "BNB")},
               "permisos": a.get("permissions"), "verificado": self.clock()}
        ST.set_(self.db, "live_account_check", json.dumps(res), "sistema")
        return res

    def set_mode(self, mode: str, actor: str, confirmation: str | None = None) -> dict:
        allowed = ("off", "ensayo", "demo")
        if mode not in allowed:
            raise LiveError(f"Modo inválido para {VENUES[self.venue()]['nombre']}: usa {', '.join(allowed)}")
        if mode != "off":
            if not self.keys_configured():
                raise LiveError(f"Primero pon tus claves en data/{VENUES[self.venue()]['archivo']} (ver docs/CUENTA_REAL.md)")
            chk = self.check_account()
            if not chk["puede_operar"]:
                raise LiveError("La clave no tiene permiso de trading spot")
        ST.set_(self.db, "live_mode", mode, actor)
        if actor != "activacion_automatica":
            ST.set_(self.db, "live_manual_off", "1" if mode == "off" else "0", actor)
        ST.audit(self.db, actor, "cuenta_modo", {"modo": mode, "exchange": self.venue()})
        return {"modo": mode, "exchange": self.venue()}

    def maybe_auto_activate(self) -> str | None:
        """Con live.auto_activate_demo y claves de PRÁCTICA, activa el modo demo. Nunca si el usuario lo apagó a mano o si hay un freno automático (pausado)."""
        if not self.cfg.get("live.auto_activate_demo"):
            return None
        if ST.get(self.db, "live_manual_off", "0") == "1":
            return None
        mode = self.mode()
        if mode == "pausado":
            # Freno automático: solo se reanuda si la configuración lo permite y no hay órdenes con estado
            # desconocido (errores bloqueantes) pendientes de revisión.
            if not self.cfg.get("live.reanudar_tras_freno") or getattr(self, "_resumed_once", False):
                return None
            if any(e["component"] == "cuenta_real" for e in ST.blocking_errors(self.db)):
                return None
            self._resumed_once = True  # una sola vez por arranque: si vuelve a frenar, queda en pausa
        elif mode != "off":
            return None
        now = self.clock()
        if now - getattr(self, "_last_auto_try", 0) < 60_000:
            return None
        self._last_auto_try = now
        if not self.keys_configured():
            return None
        try:
            self.set_mode("demo", "activacion_automatica")
            self.snapshot_balance(force=True)
            return "demo"
        except LiveError as e:
            ST.record_error(self.db, "live:auto", "cuenta_real", f"No se pudo activar la cuenta de práctica: {e}")
            return None

    def pause(self, reason: str):
        ST.set_(self.db, "live_mode", "pausado", "freno_automatico")
        ST.record_error(self.db, "live:pausa", "cuenta_real", f"Cuenta conectada en pausa: {reason}", blocking=False)
        ST.audit(self.db, "freno_automatico", "cuenta_pausada", {"motivo": reason})

    # ------------------------------------------------------------ límites
    def limits(self) -> dict:
        return {"monto_por_orden": float(self.cfg.get("live.order_usdt")),
                "tope_diario": float(self.cfg.get("live.demo_max_daily_usdt")),
                "tope_comprometido": float(self.cfg.get("live.demo_max_open_usdt")),
                "simbolos": list(self.cfg.get("live.demo_symbols")),
                "requiere_aprobacion": False}

    def _counted_modes(self):
        return ("demo",)

    def committed(self) -> float:
        m = self._counted_modes()[0]
        return self.db.scalar("SELECT COALESCE(SUM(quote_filled),0) FROM live_orders lo WHERE side='BUY' AND status='ejecutada' "
                              "AND mode=? AND NOT EXISTS (SELECT 1 FROM live_orders s WHERE s.position_id=lo.position_id AND s.side='SELL' AND s.status IN ('ejecutada','polvo'))", (m,))

    def spent_today(self) -> float:
        now = self.clock()
        return self.db.scalar("SELECT COALESCE(SUM(quote_filled),0) FROM live_orders WHERE side='BUY' AND status='ejecutada' AND mode=? AND created_at>=?",
                              (self._counted_modes()[0], now - now % 86_400_000))

    def gate(self, symbol: str, amount: float) -> list[str]:
        r = []
        lim = self.limits()
        if symbol not in lim["simbolos"]:
            r.append(f"{symbol} no está en la lista de símbolos permitidos para la cuenta conectada")
        if lim["requiere_aprobacion"]:
            from .research import approved_symbols
            if symbol not in approved_symbols(self.db):
                r.append(f"{symbol} no está aprobado por el investigador automático (sin evidencia de ganancia neta fuera de muestra)")
        if self.spent_today() + amount > lim["tope_diario"] + 1e-9:
            r.append(f"Se superaría el tope diario de compras ({lim['tope_diario']} USDT)")
        if self.committed() + amount > lim["tope_comprometido"] + 1e-9:
            r.append(f"Se superaría el tope de capital comprometido ({lim['tope_comprometido']} USDT)")
        return r

    def _record(self, **kw):
        kw.setdefault("venue", self.venue())
        cols = ",".join(kw)
        self.db.execute(f"INSERT OR REPLACE INTO live_orders({cols}) VALUES({','.join('?' * len(kw))})", tuple(kw.values()))

    def _rules(self, symbol: str) -> dict:
        return self.trader().symbol_rules(symbol)

    # ------------------------------------------------------------ espejo de la simulación
    def on_sim_entry(self, pos: dict, sim_client_id: str):
        mode = self.mode()
        if pos["market"] != "spot" or pos["side"] != "long" or mode not in ("ensayo", "demo"):
            return None
        with self.lock:
            if self.db.scalar("SELECT 1 FROM live_orders WHERE sim_client_id=?", (sim_client_id,)):
                return None  # idempotente tras reinicio
            amount = float(self.cfg.get("live.order_usdt"))
            cid = "cs" + hashlib.sha1(sim_client_id.encode()).hexdigest()[:22]
            base = dict(sim_client_id=sim_client_id, client_id=cid, created_at=self.clock(), mode=mode,
                        symbol=pos["symbol"], side="BUY", quote_qty=amount, qty=None, position_id=pos["id"])
            reasons = self.gate(pos["symbol"], amount if mode == "demo" else 0.0)
            if reasons:
                self._record(**base, status="descartada", detail=dumps(reasons))
                return None
            params = dict(symbol=pos["symbol"], side="BUY", type="MARKET", quoteOrderQty=_fmt(amount, 2), newClientOrderId=cid)
            return self._send(base, params, mode)

    def on_sim_exit(self, pos: dict, reason: str):
        if pos["market"] != "spot":
            return None
        with self.lock:
            buy = self.db.one("SELECT * FROM live_orders WHERE position_id=? AND side='BUY' AND status IN ('ejecutada','ensayo_ok')", (pos["id"],))
            if not buy:
                return None
            sim_cid = f"pos:{pos['id']}:salida"
            if self.db.scalar("SELECT 1 FROM live_orders WHERE sim_client_id=?", (sim_cid,)):
                return None
            mode = buy["mode"]
            executes = mode == "demo"
            if executes and self.mode() != "demo":
                self._record(sim_client_id=sim_cid, client_id=None, created_at=self.clock(), mode=mode, symbol=pos["symbol"],
                             side="SELL", quote_qty=None, qty=None, position_id=pos["id"], status="pendiente_manual",
                             venue=buy.get("venue") or self.venue(),
                             detail=dumps(["La cuenta conectada está apagada o en pausa: vende manualmente en el exchange si lo deseas"]))
                return None
            qty = buy["executed_qty"] or 0.0
            try:
                rules = self._rules(pos["symbol"])
                if executes:
                    acct = self.trader().account()
                    free = next((safe_float(b.get("free"), 0) for b in acct.get("balances", []) if b["asset"] == rules["base_asset"]), 0.0)
                    qty = min(qty, free)  # nunca vende más de lo que compró el bot
                else:
                    qty = qty or pos["qty"]
            except LiveError as e:
                self._record(sim_client_id=sim_cid, client_id=None, created_at=self.clock(), mode=mode, symbol=pos["symbol"],
                             side="SELL", quote_qty=None, qty=qty, position_id=pos["id"], status="error", detail=dumps([str(e)]))
                if executes:
                    self.pause(f"no se pudo consultar el saldo para vender: {e}")
                return None
            qty = floor_decimals(qty, rules["qty_decimals"])
            cid = "cs" + hashlib.sha1(sim_cid.encode()).hexdigest()[:22]
            base = dict(sim_client_id=sim_cid, client_id=cid, created_at=self.clock(), mode=mode, symbol=pos["symbol"],
                        side="SELL", quote_qty=None, qty=qty, position_id=pos["id"])
            if qty <= 0 or qty * (pos.get("exit_price") or pos["entry_price"]) < rules["min_notional"]:
                self._record(**base, status="polvo", detail=dumps([f"Cantidad {qty} menor al mínimo del exchange: queda en la cuenta"]))
                return None
            params = dict(symbol=pos["symbol"], side="SELL", type="MARKET", quantity=_fmt(qty, rules["qty_decimals"]), newClientOrderId=cid)
            return self._send(base, params, mode)

    def _send(self, base: dict, params: dict, mode: str):
        try:
            if mode == "ensayo":
                self.trader().test_order(**params)
                self._record(**base, status="ensayo_ok", executed_qty=base.get("qty"), detail=dumps(["Validada por el exchange sin ejecutar (/order/test)"]))
                return "ensayo_ok"
            r = self.trader().new_order(**params)
            oid = str(r.get("orderId"))
            # La respuesta de una orden de mercado ya trae lo ejecutado; solo se consulta si no lo trae.
            q = {"status": r.get("status"), "executed": safe_float(r.get("executedQty"), 0.0), "quote": safe_float(r.get("cummulativeQuoteQty"), 0.0)}
            q["filled"] = q["executed"] > 0
            if not q["filled"]:
                try:
                    q = self._confirm(params["symbol"], params["newClientOrderId"])
                except LiveError as e:  # la orden SÍ se envió y fue aceptada: no es un rechazo
                    self._record(**base, status="desconocido", order_id=oid, detail=dumps([f"Aceptada (orderId {oid}) pero sin confirmación: {e}"]))
                    ST.record_error(self.db, f"live:{params['newClientOrderId']}", "cuenta_real",
                                    f"Orden {params['side']} {params['symbol']} aceptada sin confirmación. Revísala en el exchange.", blocking=True)
                    self.pause("orden aceptada sin confirmación")
                    return "desconocido"
            self._record(**base, status="ejecutada" if q["filled"] else q["status"], order_id=oid,
                         executed_qty=q["executed"], quote_filled=q["quote"], detail=dumps(q))
            return "ejecutada"
        except LiveUnknown as e:
            try:
                q = self._confirm(params["symbol"], params["newClientOrderId"])
                self._record(**base, status="ejecutada" if q["filled"] else q["status"], executed_qty=q["executed"],
                             quote_filled=q["quote"], detail=dumps({"tras_corte": True, **q}))
                return "ejecutada"
            except LiveError:
                self._record(**base, status="desconocido", detail=dumps([str(e)]))
                ST.record_error(self.db, f"live:{params['newClientOrderId']}", "cuenta_real",
                                f"Estado desconocido de una orden {params['side']} {params['symbol']}. Revísala en el exchange.", blocking=True)
                self.pause("orden con estado desconocido")
                return "desconocido"
        except LiveError as e:
            self._record(**base, status="error", detail=dumps([str(e)]))
            ST.record_error(self.db, f"live:error:{params['symbol']}", "cuenta_real", str(e))
            if mode == "demo":
                self.pause(str(e)[:200])
            return "error"

    def _confirm(self, symbol, cid, tries=3) -> dict:
        last = None
        for k in range(tries):
            try:
                o = self.trader().query_order(symbol, cid)
            except LiveError as e:  # el testnet puede tardar en registrar la orden (-2013 "Order does not exist")
                if "does not exist" in str(e) and k < tries - 1:
                    time.sleep(1.0 + k)
                    continue
                raise
            last = {"status": o.get("status"), "executed": safe_float(o.get("executedQty"), 0.0),
                    "quote": safe_float(o.get("cummulativeQuoteQty"), 0.0)}
            if last["status"] in ("FILLED", "PARTIALLY_CANCELED", "CANCELED", "EXPIRED") or last["executed"] > 0:
                last["filled"] = last["executed"] > 0
                return last
            time.sleep(0.5)
        last["filled"] = (last or {}).get("executed", 0) > 0
        return last

    # ------------------------------------------------------------ conciliación
    def reconcile(self, force: bool = False) -> dict:
        """Cierra el círculo con el exchange de PRÁCTICA (solo en modo demo, cada 5 min como máximo):
        - órdenes 'desconocido' con su id de cliente: se consulta su estado real y se registra;
        - ventas 'pendiente_manual' (la cuenta estaba en pausa al salir la simulación) de compras ejecutadas:
          se envían ahora, por la cantidad comprada y nunca más que el saldo libre."""
        out = {"consultadas": 0, "confirmadas": 0, "ventas_enviadas": 0, "errores": []}
        if self.mode() != "demo" or self.real_money():
            return out
        if not force and self.clock() - getattr(self, "_last_reconcile", 0) < 300_000:
            return out
        self._last_reconcile = self.clock()
        with self.lock:
            for o in self.db.query("SELECT * FROM live_orders WHERE status='desconocido' AND mode='demo' AND client_id IS NOT NULL"):
                out["consultadas"] += 1
                try:
                    q = self._confirm(o["symbol"], o["client_id"], tries=1)
                except LiveError as e:
                    if "does not exist" in str(e):
                        self.db.execute("UPDATE live_orders SET status='no_ejecutada', detail=? WHERE id=?",
                                        (dumps(["El exchange confirma que la orden no existe (conciliación)"]), o["id"]))
                        ST.auto_resolve(self.db, f"live:{o['client_id']}")
                    else:
                        out["errores"].append(str(e)[:160])
                    continue
                self.db.execute("UPDATE live_orders SET status=?, executed_qty=?, quote_filled=?, detail=? WHERE id=?",
                                ("ejecutada" if q["filled"] else q["status"], q["executed"], q["quote"], dumps({"conciliada": True, **q}), o["id"]))
                ST.auto_resolve(self.db, f"live:{o['client_id']}")
                out["confirmadas"] += 1
        for o in self.db.query("SELECT * FROM live_orders WHERE status='pendiente_manual' AND side='SELL' AND mode='demo'"):
            buy = self.db.one("SELECT * FROM live_orders WHERE position_id=? AND side='BUY' AND status='ejecutada'", (o["position_id"],))
            if not buy:
                continue
            try:
                px = self.trader().price(o["symbol"]) or (buy["quote_filled"] or 0) / max(buy["executed_qty"] or 1e-12, 1e-12)
            except LiveError as e:
                out["errores"].append(str(e)[:160])
                continue
            with self.lock:
                self.db.execute("DELETE FROM live_orders WHERE id=?", (o["id"],))
            r = self.on_sim_exit({"id": o["position_id"], "symbol": o["symbol"], "market": "spot", "entry_price": px, "exit_price": px}, "conciliación")
            out["ventas_enviadas"] += r == "ejecutada"
        if out["confirmadas"] or out["ventas_enviadas"]:
            ST.audit(self.db, "conciliacion", "cuenta_practica", out)
        return out

    # ------------------------------------------------------------ saldo y estadísticas
    def snapshot_balance(self, force: bool = False) -> dict | None:
        """Guarda el saldo del exchange valuado en USDT con precios del propio exchange (cada 5 min)."""
        if not force and (self.mode() not in ("demo", "ensayo") or self.clock() - self._last_balance < 300_000):
            return None
        if not self.keys_configured():
            return None
        self._last_balance = self.clock()
        try:
            t = self.trader()
            a = t.account()
            hold, total, usdt = {}, 0.0, 0.0
            watch = set(s[:-4] for s in self.limits()["simbolos"] if s.endswith("USDT"))
            for b in a.get("balances", []):
                qty = safe_float(b.get("free"), 0) + safe_float(b.get("locked"), 0)
                if qty <= 0:
                    continue
                if b["asset"] == "USDT":
                    usdt = qty
                    total += qty
                elif b["asset"] in watch:
                    px = t.price(b["asset"] + "USDT")
                    val = qty * px if px else 0.0
                    hold[b["asset"]] = {"cantidad": qty, "precio": px, "valor_usdt": val}
                    total += val
            self.db.execute("INSERT OR REPLACE INTO live_balance(ts,venue,usdt,total_usdt,holdings) VALUES(?,?,?,?,?)",
                            (self.clock(), self.venue(), usdt, total, dumps(hold)))
            if ST.get(self.db, f"live_initial_balance:{self.venue()}") is None:
                ST.set_(self.db, f"live_initial_balance:{self.venue()}", json.dumps({"ts": self.clock(), "total_usdt": total}), "sistema")
            return {"usdt": usdt, "total_usdt": total, "monedas": hold}
        except Exception as e:
            ST.record_error(self.db, "live:saldo", "cuenta_real", f"No se pudo leer el saldo del exchange: {e}")
            return None

    def stats(self) -> dict:
        m = self._counted_modes()[0]
        rows = self.db.query(
            "SELECT b.symbol, b.quote_filled AS compra, s.quote_filled AS venta, b.created_at AS t0, s.created_at AS t1, p.exit_reason "
            "FROM live_orders b JOIN live_orders s ON s.position_id=b.position_id AND s.side='SELL' AND s.status='ejecutada' "
            "LEFT JOIN positions p ON p.id=b.position_id "
            "WHERE b.side='BUY' AND b.status='ejecutada' AND b.mode=? AND COALESCE(b.venue,'binance_testnet')=?", (m, self.venue()))
        per, reasons = {}, {}
        for r in rows:
            pnl = r["venta"] - r["compra"]
            d = per.setdefault(r["symbol"], {"operaciones": 0, "ganadoras": 0, "resultado_usdt": 0.0, "invertido_usdt": 0.0,
                                             "mejor": None, "peor": None, "duracion_media_min": 0.0})
            d["operaciones"] += 1
            d["ganadoras"] += pnl > 0
            d["resultado_usdt"] += pnl
            d["invertido_usdt"] += r["compra"]
            d["mejor"] = pnl if d["mejor"] is None else max(d["mejor"], pnl)
            d["peor"] = pnl if d["peor"] is None else min(d["peor"], pnl)
            d["duracion_media_min"] += (r["t1"] - r["t0"]) / 60000
            reasons[r["exit_reason"] or "?"] = reasons.get(r["exit_reason"] or "?", 0) + 1
        for d in per.values():
            d["aciertos_pct"] = d["ganadoras"] / d["operaciones"] * 100
            d["rendimiento_pct"] = d["resultado_usdt"] / d["invertido_usdt"] * 100 if d["invertido_usdt"] else None
            d["duracion_media_min"] /= d["operaciones"]
        curve = self.db.query("SELECT ts, usdt, total_usdt FROM live_balance WHERE venue=? ORDER BY ts", (self.venue(),))
        init = ST.get(self.db, f"live_initial_balance:{self.venue()}")
        init = json.loads(init) if init else None
        last = curve[-1] if curve else None
        hold = self.db.one("SELECT holdings FROM live_balance WHERE venue=? ORDER BY ts DESC LIMIT 1", (self.venue(),))
        tot = sum(d["resultado_usdt"] for d in per.values())
        n = sum(d["operaciones"] for d in per.values())
        return {"exchange": VENUES[self.venue()]["nombre"], "por_simbolo": per, "salidas_por_motivo": reasons,
                "total": {"operaciones": n, "ganadoras": sum(d["ganadoras"] for d in per.values()), "resultado_usdt": tot,
                          "aciertos_pct": (sum(d["ganadoras"] for d in per.values()) / n * 100) if n else None},
                "saldo_inicial": init, "saldo_actual": last,
                "cambio_usdt": (last["total_usdt"] - init["total_usdt"]) if (last and init) else None,
                "cambio_pct": ((last["total_usdt"] / init["total_usdt"] - 1) * 100) if (last and init and init["total_usdt"]) else None,
                "monedas": json.loads(hold["holdings"]) if hold else {}, "curva": curve[-2000:],
                "nota": "Saldo valuado con precios del propio exchange. Incluye todo el saldo de la cuenta, no solo lo que operó el bot."}

    def summary(self) -> dict:
        chk = ST.get(self.db, "live_account_check")
        m = self._counted_modes()[0]
        rows = self.db.query("SELECT * FROM live_orders ORDER BY id DESC LIMIT 200")
        bought = self.db.scalar("SELECT COALESCE(SUM(quote_filled),0) FROM live_orders WHERE side='BUY' AND status='ejecutada' AND mode=?", (m,))
        sold = self.db.scalar("SELECT COALESCE(SUM(quote_filled),0) FROM live_orders WHERE side='SELL' AND status='ejecutada' AND mode=?", (m,))
        closed = self.db.query(
            "SELECT b.position_id, b.symbol, b.quote_filled AS compra, s.quote_filled AS venta, b.created_at AS t0, s.created_at AS t1 "
            "FROM live_orders b JOIN live_orders s ON s.position_id=b.position_id AND s.side='SELL' AND s.status='ejecutada' "
            "WHERE b.side='BUY' AND b.status='ejecutada' AND b.mode=? ORDER BY s.created_at DESC", (m,))
        res = [c["venta"] - c["compra"] for c in closed]
        v = VENUES[self.venue()]
        return {"exchange": self.venue(), "exchange_nombre": v["nombre"], "dinero_real": v["dinero_real"],
                "archivo_claves": f"data/{v['archivo']}", "modo": self.mode(),
                "claves_configuradas": self.keys_configured(), "limites": self.limits(),
                "comprometido": self.committed(), "comprado_hoy": self.spent_today(),
                "total_comprado": bought, "total_vendido": sold,
                "operaciones_cerradas": len(closed), "resultado_cerradas_usdt": sum(res) if res else 0.0,
                "ganadoras": sum(1 for x in res if x > 0), "cerradas": closed[:100],
                "ultima_verificacion": json.loads(chk) if chk else None, "ordenes": rows,
                "aviso": ("Cuenta de PRÁCTICA (Binance Spot Testnet): las órdenes son reales en la red de prueba, el dinero no. "
                          "Sus precios son los de la red de prueba, que pueden diferir del mercado real.")}
