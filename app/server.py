"""API HTTP y archivos del dashboard. Todo detrás de sesión; acciones con CSRF y origen válido."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from fastapi import Body, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import state as ST
from .auth import allowed_hosts
from .core import AppCore, parse_rows
from .features import FEATURE_NAMES
from .market_data import DataError
from .training import (TrainingError, activate_version, evaluate_promotion, get_model_row, load_model,
                       promote, reject)
from .util import interval_ms, now_ms

STATIC = Path(__file__).parent / "static"
PUBLIC = {"/api/login", "/api/session", "/api/health", "/", "/favicon.ico", "/agente", "/agente/"}


def create_app(core: AppCore) -> FastAPI:
    app = FastAPI(title="Cripto-Sim · API del agente de trading (SIMULACIÓN)", version="5.1.0", docs_url=None, redoc_url=None,
                  openapi_url="/api/openapi.json",  # protegido por sesión como el resto de /api
                  description="API REST + WebSocket del sistema Cripto-Sim. Todas las rutas /api requieren sesión (cookie HttpOnly) "
                              "y las de escritura, el encabezado CSRF. Las órdenes solo van a la cuenta Paper o a Binance Spot Testnet.")
    cfg = core.cfg
    hosts, origins = allowed_hosts(cfg.base["app"]["host"], int(cfg.base["app"]["port"]),
                                   cfg.base["app"].get("allowed_origins", []))
    app.state.hosts, app.state.origins = hosts, origins

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = request.headers.get("host", "")
        if host not in app.state.hosts:
            return JSONResponse({"detail": f"Host no permitido: {host}"}, status_code=400)
        path = request.url.path
        keyed = False
        if path.startswith("/api/agente"):
            presented = request.headers.get("x-api-key")
            if presented is not None or path == "/api/agente/llm/consulta":
                from .agent.llm import AuthError
                try:
                    core.agent.gw.check_key(presented)
                    keyed = True
                except AuthError as e:
                    core.agent.log("api", "clave incorrecta", f"{e} en {request.method} {path}", "acceso rechazado (401)", "sin efecto")
                    ST.audit(core.db, "api", "agente_clave_rechazada", {"ruta": path})
                    return JSONResponse({"detail": str(e)}, status_code=401)
        if request.method not in ("GET", "HEAD", "OPTIONS") and not keyed:
            origin = request.headers.get("origin") or ""
            if not origin:
                ref = request.headers.get("referer", "")
                origin = "/".join(ref.split("/")[:3]) if ref else ""
            if origin not in app.state.origins:
                return JSONResponse({"detail": "Origen no permitido"}, status_code=403)
        if path.startswith("/api/") and path not in PUBLIC and not keyed:
            sess = core.auth.session(request.cookies.get("cs_session"))
            if not sess:
                return JSONResponse({"detail": "Sesión requerida"}, status_code=401)
            if request.method not in ("GET", "HEAD", "OPTIONS"):
                if request.headers.get("x-csrf-token") != sess["csrf"]:
                    return JSONResponse({"detail": "Token CSRF inválido"}, status_code=403)
        resp: Response = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["Content-Security-Policy"] = ("default-src 'self'; img-src 'self' data:; style-src 'self'; "
                                                   "script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        return resp

    def actor(request: Request) -> str:
        return "usuario"

    def bad(msg, code=400):
        raise HTTPException(status_code=code, detail=msg)

    # ------------------------------------------------------------ sesión
    @app.post("/api/login")
    def login(body: dict = Body(...)):
        try:
            s = core.auth.login(str(body.get("password", "")))
        except PermissionError as e:
            bad(str(e), 429)
        if not s:
            bad("Contraseña incorrecta", 401)
        r = JSONResponse({"ok": True, "csrf": s["csrf"]})
        r.set_cookie("cs_session", s["sid"], httponly=True, samesite="strict", secure=False,
                     max_age=int(core.auth.session_s), path="/")
        return r

    @app.get("/api/session")
    def session(request: Request):
        s = core.auth.session(request.cookies.get("cs_session"))
        return {"autenticado": bool(s), "csrf": s["csrf"] if s else None}

    @app.post("/api/logout")
    def logout(request: Request):
        core.auth.logout(request.cookies.get("cs_session"))
        r = JSONResponse({"ok": True})
        r.delete_cookie("cs_session", path="/")
        return r

    @app.post("/api/password")
    def change_password(body: dict = Body(...)):
        if not core.auth.login(str(body.get("actual", ""))):
            bad("La contraseña actual no es correcta", 401)
        try:
            core.auth.set_password(str(body.get("nueva", "")))
        except ValueError as e:
            bad(str(e))
        return {"ok": True, "mensaje": "Contraseña cambiada. Vuelve a iniciar sesión."}

    # ------------------------------------------------------------ estado y controles
    @app.get("/api/status")
    def status():
        return core.status()

    @app.post("/api/collector/{action}")
    def collector(action: str, request: Request):
        if action == "start":
            core.collector.start(actor(request))
        elif action == "stop":
            core.collector.stop(actor(request))
        else:
            bad("Acción desconocida")
        ST.audit(core.db, actor(request), f"recopilacion_{action}")
        return {"ok": True, "en_marcha": core.collector.running()}

    @app.post("/api/connect/test")
    def connect_test():
        out = {}
        for market in ("spot", "futures"):
            sym = (cfg.get(f"collector.{market}_symbols") or [None])[0]
            try:
                t = core.client.ping(market)
                q = core.client.quote(market, sym)
                inst = core.client.instrument(market, sym)
                out[market] = {"ok": True, "hora_servidor": t, "simbolo": sym, "bid": q["bid"], "ask": q["ask"],
                               "operable": inst.get("tradable"), "fuente": core.client.source_label}
            except DataError as e:
                out[market] = {"ok": False, "error": str(e)}
        return out

    @app.post("/api/trading/{action}")
    def trading(action: str, request: Request):
        a = actor(request)
        if action == "start":
            core.engine.start(a)
        elif action == "pause":
            core.engine.pause_entries(a)
        elif action == "stop":
            core.engine.stop_management(a)
        else:
            bad("Acción desconocida")
        return {"ok": True, "estado": ST.trading_state(core.db)}

    @app.post("/api/automation")
    def automation(request: Request, body: dict = Body(...)):
        enable = bool(body.get("autostart"))
        if enable and body.get("confirmacion") != "AUTORIZO":
            bad("Para autorizar el inicio automático escribe AUTORIZO")
        ST.set_(core.db, "autostart", "1" if enable else "0", actor(request))
        ST.audit(core.db, actor(request), "inicio_automatico_" + ("autorizado" if enable else "revocado"))
        return {"ok": True, "autorizado": enable,
                "nota": "Una pausa o detención manual sigue prevaleciendo sobre el inicio automático."}

    @app.post("/api/positions/{pid}/close")
    def close_pos(pid: int, request: Request, body: dict = Body(default={})):
        if body.get("confirmar") is not True:
            bad("Confirma el cierre (confirmar: true)")
        try:
            return core.engine.close_position(pid, "cierre_manual", actor(request))
        except ValueError as e:
            bad(str(e))

    @app.post("/api/positions/close-all")
    def close_all(request: Request, body: dict = Body(...)):
        if body.get("confirmacion") != "CERRAR":
            bad("Para cerrar todas las posiciones simuladas escribe CERRAR")
        m = body.get("market")
        if m not in (None, "spot", "futures"):
            bad("Mercado inválido")
        return core.engine.close_all(actor(request), m)

    @app.post("/api/capital/reset")
    def reset_capital(request: Request, body: dict = Body(...)):
        if body.get("confirmacion") != "REINICIAR":
            bad("Para reiniciar el capital virtual escribe REINICIAR")
        try:
            core.engine.reset_capital(actor(request), float(body.get("inicial")), float(body.get("asignacion_spot")))
        except (ValueError, TypeError) as e:
            bad(str(e))
        return {"ok": True}

    @app.get("/api/settings")
    def get_settings():
        return {"editables": cfg.editable_snapshot(), "solo_archivo": {
            "app.host": cfg.base["app"]["host"], "app.port": cfg.base["app"]["port"],
            "app.allowed_origins": cfg.base["app"].get("allowed_origins", []),
            "binance.spot_base_url": cfg.base["binance"]["spot_base_url"],
            "binance.futures_base_url": cfg.base["binance"]["futures_base_url"],
            "capital.initial_usdt": cfg.get("capital.initial_usdt")}}

    @app.post("/api/settings")
    def set_settings(request: Request, body: dict = Body(...)):
        changed, errors = {}, {}
        for k, v in (body or {}).items():
            if k == "collector.interval" and core.collector.running():
                errors[k] = "Detén la recopilación antes de cambiar el intervalo"
                continue
            try:
                changed[k] = cfg.set(k, v)
            except ValueError as e:
                errors[k] = str(e)
        if changed:
            ST.audit(core.db, actor(request), "ajustes", changed)
        return {"cambiados": changed, "errores": errors}

    # ------------------------------------------------------------ mercado
    @app.get("/api/market")
    def market(market: str, symbol: str, n: int = 200):
        interval = cfg.get("collector.interval")
        rows = core.db.query("SELECT * FROM candles WHERE market=? AND symbol=? AND interval=? ORDER BY open_time DESC LIMIT ?",
                             (market, symbol, interval, min(max(n, 10), 1000)))
        rows.reverse()
        q = core.engine.quotes.get((market, symbol))
        last_q = core.db.one("SELECT * FROM quotes WHERE market=? AND symbol=? ORDER BY id DESC LIMIT 1", (market, symbol))
        sig = core.db.one("SELECT * FROM signals WHERE market=? AND symbol=? ORDER BY bar_time DESC LIMIT 1", (market, symbol))
        return {"intervalo": interval, "velas": rows, "cotizacion_memoria": q, "ultima_cotizacion_disco": last_q,
                "ultima_senal": parse_rows([sig])[0] if sig else None,
                "instrumento": core.db.one("SELECT data FROM instruments WHERE market=? AND symbol=?", (market, symbol))}

    @app.get("/api/tickers")
    def tickers(market: str = "spot"):
        """Precio actual, variación 24 h y mini-serie (últimas 24 h) por símbolo, desde las velas guardadas."""
        interval = cfg.get("collector.interval")
        iv = interval_ms(interval)
        n = max(2, 86_400_000 // iv)
        out = []
        for sym in cfg.get(f"collector.{market}_symbols"):
            rows = core.db.query("SELECT open_time, close, volume FROM candles WHERE market=? AND symbol=? AND interval=? "
                                 "ORDER BY open_time DESC LIMIT ?", (market, sym, interval, n + 1))
            rows.reverse()
            q = core.engine.quotes.get((market, sym))
            last = ((q["bid"] + q["ask"]) / 2) if q else (rows[-1]["close"] if rows else None)
            first = rows[0]["close"] if rows else None
            step = max(1, len(rows) // 72)
            out.append({"simbolo": sym, "precio": last, "cambio_24h_pct": (last / first - 1) * 100 if (last and first) else None,
                        "volumen_24h": sum(r["volume"] for r in rows[1:]) if rows else None,
                        "serie": [r["close"] for r in rows[::step]], "desde": rows[0]["open_time"] if rows else None})
        return out

    def _list(table, order="id DESC", where="", params=(), limit=200):
        q = f"SELECT * FROM {table}"
        if where:
            q += " WHERE " + where
        return parse_rows(core.db.query(f"{q} ORDER BY {order} LIMIT ?", (*params, min(limit, 2000))))

    @app.get("/api/signals")
    def signals(limit: int = 200):
        return _list("signals", "bar_time DESC", limit=limit)

    @app.get("/api/decisions")
    def decisions(limit: int = 200, action: str | None = None):
        if action:
            return _list("decisions", "id DESC", "action=?", (action,), limit)
        return _list("decisions", "id DESC", limit=limit)

    @app.get("/api/orders")
    def orders(limit: int = 200):
        return _list("orders", limit=limit)

    @app.get("/api/fills")
    def fills(limit: int = 200):
        return parse_rows(core.db.query(
            "SELECT f.*, o.market, o.symbol, o.side, o.intent, o.reason FROM fills f JOIN orders o ON o.id=f.order_id "
            "ORDER BY f.id DESC LIMIT ?", (min(limit, 2000),)))

    @app.get("/api/positions")
    def positions(status: str = "open", limit: int = 200):
        from . import sim_core as S
        rows = _list("positions", "id DESC", "status=?", (status,), limit)
        for p in rows:
            q = core.engine.quotes.get((p["market"], p["symbol"]))
            if status == "open" and q:
                px = q["bid"] if p["side"] == "long" else q["ask"]
                p["metricas"] = S.outcome_metrics(p, px, 0.0)
                p["metricas"]["nota"] = "No realizado; excluye comisión de salida"
                p["precio_actual"] = px
            elif status == "closed":
                p["metricas"] = S.outcome_metrics(p, p["exit_price"], p["exit_fee"] or 0)
        return rows

    @app.get("/api/ledger")
    def ledger(limit: int = 300):
        return _list("ledger", limit=limit)

    @app.get("/api/equity")
    def equity(limit: int = 2000):
        return core.db.query("SELECT * FROM equity ORDER BY ts DESC LIMIT ?", (min(limit, 10000),))[::-1]

    @app.get("/api/predictions")
    def predictions(limit: int = 200):
        rows = _list("predictions", "bar_time DESC", limit=limit)
        res = core.db.query("SELECT model_version, COUNT(*) n, AVG(p_up) pu, AVG(outcome_up) yu, AVG(p_down) pd, AVG(outcome_down) yd "
                            "FROM predictions WHERE outcome_up>=0 GROUP BY model_version")
        return {"registradas_en_vivo": rows, "resumen_resueltas": res,
                "nota": "Solo predicciones generadas en vivo; las de simulaciones históricas no se guardan aquí."}

    # ------------------------------------------------------------ modelos
    @app.get("/api/models")
    def models():
        rows = parse_rows(core.db.query("SELECT id,scope,created_at,status,config,data_info,metrics,train_end,test_start,test_end,feature_version,job_id FROM models ORDER BY id DESC"))
        for r in rows:
            m = r.get("metrics") or {}
            if isinstance(m, dict) and "entrenamiento" in m:
                m["entrenamiento"].pop("historial", None)
        return rows

    @app.get("/api/models/{mid}")
    def model_detail(mid: int):
        r = get_model_row(core.db, mid)
        if not r:
            bad("No existe", 404)
        return r

    @app.get("/api/models/{mid}/evaluation")
    def model_eval(mid: int):
        try:
            return evaluate_promotion(core.db, cfg, mid)
        except TrainingError as e:
            bad(str(e))

    @app.post("/api/models/{mid}/{action}")
    def model_action(mid: int, action: str, request: Request):
        try:
            if action == "promote":
                return promote(core.db, cfg, mid, actor(request))
            if action == "activate":
                activate_version(core.db, mid, actor(request))
                return {"ok": True}
            if action == "reject":
                reject(core.db, mid, actor(request))
                return {"ok": True}
        except TrainingError as e:
            bad(str(e))
        bad("Acción desconocida")

    @app.get("/api/nn/{mid}")
    def nn_view(mid: int, prediction_id: int | None = None, symbol: str | None = None, frames: int = 24, pelicula: bool = False):
        """Estructura, pesos y activaciones REALES. Si hay predicciones en vivo se usa la indicada o la
        última; además se calculan las activaciones de las últimas velas cerradas guardadas (película)."""
        from . import features as F
        r = get_model_row(core.db, mid)
        if not r:
            bad("No existe", 404)
        model = load_model(r)
        if model.mlp is None:
            bad("Este modelo no tiene una red para dibujar")
        if pelicula:
            pred = None
        elif prediction_id:
            pred = core.db.one("SELECT * FROM predictions WHERE id=? AND model_version=?", (prediction_id, mid))
        else:
            pred = core.db.one("SELECT * FROM predictions WHERE model_version=? ORDER BY bar_time DESC LIMIT 1", (mid,))
        acts = model.activations(json.loads(pred["features"])) if pred else None
        film, film_symbol = [], None
        symbols = r["config"].get("symbols") or []
        if r["feature_version"] == F.FEATURE_VERSION and symbols:
            film_symbol = symbol if symbol in symbols else symbols[0]
            arr = core.engine.load_bars(r["config"]["market"], film_symbol)
            if len(arr["close"]) > F.LOOKBACK:
                X, valid = F.compute(arr, interval_ms(r["config"]["interval"]))
                idx = np.where(valid)[0][-max(1, min(int(frames), 60)):]
                for i in idx:
                    a = model.activations(X[i])
                    film.append({"bar_time": int(arr["open_time"][i]), "cierre": float(arr["close"][i]),
                                 "capas": [[round(v, 4) for v in layer] for layer in a["capas"]],
                                 "p_modelo": a["probabilidades_modelo"], "p_red": a["probabilidades_calibradas"]})
        if acts is None and film:
            last = film[-1]
            acts = {"capas": last["capas"], "probabilidades_calibradas": last["p_red"],
                    "probabilidades_modelo": last["p_modelo"], "modelo_que_decide": model.kind}
        weights = [{"forma": list(w.shape), "w": w.round(4).tolist()} for w in model.mlp.W]
        met = r["metrics"] or {}
        return {"modelo": mid, "capas": model.mlp.sizes, "entradas": r["config"].get("feature_names") or FEATURE_NAMES,
                "familias": F.FAMILIES, "salidas": ["p_sube", "p_baja"], "pesos": weights,
                "descripcion": model.describe(), "red_dibujada": (acts or {}).get("red_dibujada") or
                ("la misma red que decide" if model.kind in ("logistica", "red_profunda") else "red profunda de referencia"),
                "importancia": met.get("importancia_variables"), "importancia_familias": met.get("importancia_familias"),
                "prediccion": parse_rows([pred])[0] if pred else None, "activaciones": acts,
                "pelicula": film, "pelicula_simbolo": film_symbol,
                "nota": ("Activaciones reales de la última predicción registrada en vivo." if pred else
                         "Activaciones reales calculadas con la última vela cerrada guardada (aún sin predicciones en vivo)."
                         if film else "Sin velas suficientes: se muestran solo estructura y pesos reales.")}

    # ------------------------------------------------------------ trabajos
    @app.post("/api/jobs/{kind}")
    def submit_job(kind: str, request: Request, body: dict = Body(default={})):
        try:
            jid = core.jobs.submit(kind, body or {})
        except ValueError as e:
            bad(str(e))
        ST.audit(core.db, actor(request), f"trabajo_{kind}", body)
        return {"job_id": jid}

    @app.get("/api/jobs")
    def jobs(limit: int = 50):
        return _list("jobs", limit=limit)

    @app.get("/api/backtests")
    def backtests(limit: int = 50):
        return parse_rows(core.db.query("SELECT id,job_id,created_at,policy,model_version,market,symbols,start,end,summary FROM backtests ORDER BY id DESC LIMIT ?", (limit,)))

    @app.get("/api/backtests/{bid}")
    def backtest_detail(bid: int):
        r = core.db.one("SELECT * FROM backtests WHERE id=?", (bid,))
        if not r:
            bad("No existe", 404)
        return parse_rows([r])[0]

    # ------------------------------------------------------------ datos y errores
    @app.get("/api/data-quality")
    def data_quality():
        interval = cfg.get("collector.interval")
        iv = interval_ms(interval)
        per = core.db.query(
            "SELECT market, symbol, source, COUNT(*) n, MIN(open_time) desde, MAX(open_time) hasta, MAX(received_at) recibido "
            "FROM candles WHERE interval=? GROUP BY market, symbol, source ORDER BY market, symbol, source", (interval,))
        gaps = core.db.query("SELECT market, symbol, COUNT(*) n FROM data_events WHERE kind='hueco' GROUP BY market, symbol")
        events = parse_rows(core.db.query("SELECT * FROM data_events ORDER BY id DESC LIMIT 200"))
        return {"intervalo": interval, "intervalo_ms": iv, "velas_por_origen": per, "huecos": gaps, "eventos": events,
                "recopilacion": core.collector.snapshot()}

    @app.get("/api/errors")
    def errors(include_resolved: bool = False):
        if include_resolved:
            return core.db.query("SELECT * FROM errors ORDER BY last_ts DESC LIMIT 300")
        return core.db.query("SELECT * FROM errors WHERE resolved=0 ORDER BY last_ts DESC")

    @app.post("/api/errors/{eid}/resolve")
    def resolve_error(eid: int, request: Request, body: dict = Body(default={})):
        ST.resolve(core.db, eid, actor(request), str(body.get("nota") or "resuelto por el usuario")[:300])
        return {"ok": True}

    @app.get("/api/audit")
    def audit(limit: int = 200):
        return _list("audit", limit=limit)

    # ------------------------------------------------------------ cuenta de práctica (Binance Spot Testnet)
    @app.get("/api/live")
    def live_summary():
        out = core.live.summary()
        from .research import approved_symbols
        out["aprobados_investigador"] = approved_symbols(core.db)
        return out

    @app.post("/api/live/mode")
    def live_mode(request: Request, body: dict = Body(...)):
        from .live import LiveError
        try:
            return core.live.set_mode(str(body.get("modo")), actor(request), body.get("confirmacion"))
        except LiveError as e:
            bad(str(e))

    @app.get("/api/health")
    def health():
        """Estado mínimo sin datos sensibles (para comprobar que el servidor funciona)."""
        st = ST.trading_state(core.db)
        return {"ok": True, "simulacion": st, "recopilacion": core.collector.running(),
                "ultimo_ciclo": core.collector.last_cycle_at, "cuenta_modo": core.live.mode(),
                "cuenta_claves": core.live.keys_configured(),
                "modelos_activos": core.db.scalar("SELECT COUNT(*) FROM models WHERE status='active'"),
                "trabajos_en_curso": core.db.scalar("SELECT COUNT(*) FROM jobs WHERE status IN ('en_cola','ejecutando')")}

    @app.get("/api/export/{kind}.csv")
    def export_csv(kind: str):
        import csv
        import io
        queries = {
            "exchange_ordenes": "SELECT id, datetime(created_at/1000,'unixepoch') AS fecha_utc, venue AS exchange, mode AS modo, symbol AS simbolo, side AS lado, quote_qty AS usdt_pedido, quote_filled AS usdt_ejecutado, executed_qty AS cantidad, status AS estado, order_id, position_id AS posicion FROM live_orders ORDER BY id",
            "exchange_saldo": "SELECT datetime(ts/1000,'unixepoch') AS fecha_utc, venue AS exchange, usdt AS usdt_libre, total_usdt AS saldo_total_usdt FROM live_balance ORDER BY ts",
            "simulacion_posiciones": "SELECT id, market AS mercado, symbol AS simbolo, side AS lado, policy AS politica, model_version AS modelo, datetime(entry_ts/1000,'unixepoch') AS entrada_utc, entry_price AS precio_entrada, datetime(exit_ts/1000,'unixepoch') AS salida_utc, exit_price AS precio_salida, exit_reason AS motivo, notional AS nominal, margin AS margen, entry_fee+COALESCE(exit_fee,0) AS comisiones, funding_paid AS funding, realized_pnl AS resultado_neto, status AS estado FROM positions ORDER BY id",
            "decisiones": "SELECT datetime(bar_time/1000,'unixepoch') AS vela_utc, market AS mercado, symbol AS simbolo, policy AS politica, kind AS tipo, action AS accion, reasons AS motivos FROM decisions ORDER BY id",
            "predicciones": "SELECT datetime(bar_time/1000,'unixepoch') AS vela_utc, market AS mercado, symbol AS simbolo, model_version AS modelo, p_up AS p_sube, p_down AS p_baja, outcome_up AS real_sube, outcome_down AS real_baja FROM predictions ORDER BY id",
        }
        if kind not in queries:
            bad("Exportación desconocida", 404)
        rows = core.db.query(queries[kind])
        buf = io.StringIO()
        w = csv.writer(buf)
        if rows:
            w.writerow(rows[0].keys())
            for r in rows:
                w.writerow(r.values())
        return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="criptosim_{kind}.csv"'})

    @app.get("/api/report")
    def report():
        from .research import approved_symbols
        models = core.db.query("SELECT id, scope, status, metrics, config, created_at FROM models ORDER BY id DESC")
        act = []
        for m in models:
            if m["status"] == "active":
                met = json.loads(m["metrics"] or "{}"); cfgm = json.loads(m["config"] or "{}")
                comp = {k: {kk: vv for kk, vv in v.items() if kk not in ("historial",)}
                        for k, v in (met.get("comparacion_modelos") or {}).items()}
                act.append({"id": m["id"], "ambito": m["scope"], "arquitectura": cfgm.get("arquitectura_elegida", "red_multicapa"),
                            "politica": cfgm.get("politica"), "prueba": met.get("prueba"), "muestras": met.get("muestras"),
                            "trading_prueba": met.get("trading_prueba"), "descripcion": met.get("modelo_descripcion"),
                            "comparacion": comp, "importancia": (met.get("importancia_variables") or [])[:12],
                            "importancia_familias": met.get("importancia_familias"),
                            "variables": len(cfgm.get("feature_names") or [])})
        sim_closed = core.db.query("SELECT market, COUNT(*) n, SUM(realized_pnl>0) g, SUM(realized_pnl) r FROM positions WHERE status='closed' GROUP BY market")
        bts = parse_rows(core.db.query("SELECT id, policy, market, model_version, start, end, summary FROM backtests ORDER BY id DESC LIMIT 5"))
        r = ST.get(core.db, "research_result")
        return {"generado": now_ms(), "estado": core.status(), "exchange": core.live.stats(), "cuenta": {
                    k: v for k, v in core.live.summary().items() if k not in ("ordenes", "cerradas")},
                "modelos_activos": act, "modelos_totales": len(models), "simulacion_cerradas": sim_closed,
                "simulaciones_historicas": bts, "investigador": json.loads(r) if r else None,
                "aprobados": approved_symbols(core.db),
                "velas": core.db.query("SELECT market, source, COUNT(*) n FROM candles GROUP BY market, source")}

    @app.post("/api/live/conciliar")
    def live_reconcile(request: Request):
        from .live import LiveError
        try:
            out = core.live.reconcile(force=True)
        except LiveError as e:
            bad(str(e))
        ST.audit(core.db, actor(request), "conciliar_cuenta_practica", out)
        return out

    @app.get("/api/live/stats")
    def live_stats():
        return core.live.stats()

    @app.post("/api/live/check")
    def live_check():
        from .live import LiveError
        try:
            core.live.snapshot_balance(force=True)
            return core.live.check_account()
        except LiveError as e:
            bad(str(e))

    @app.get("/api/research")
    def research_result():
        r = ST.get(core.db, "research_result")
        return json.loads(r) if r else {"conclusion": "Aún no se ha ejecutado el investigador automático."}

    # ------------------------------------------------------------ agente de IA (proyecto final)
    from .agent.runner import AgentError
    from .agent.data import AgentDataError
    from .agent.model import ModelError
    from .agent.llm import LLMError, AuthError as _AuthError, validate_proposal

    def _agent_call(fn):
        try:
            return fn()
        except (AgentError, AgentDataError, ModelError, LLMError) as e:
            bad(str(e))

    @app.get("/api/agente")
    def agent_summary():
        return core.agent.summary()

    @app.get("/api/agente/llm")
    def agent_llm_status():
        return core.agent.gw.status()

    @app.post("/api/agente/llm/descargar")
    def agent_llm_pull(request: Request):
        core.agent._pull_retry_at = 0
        core.agent.ensure_llm_model()
        ST.audit(core.db, actor(request), "agente_llm_descarga", {"modelo": core.agent.gw.configured})
        return {"ok": True, "mensaje": "Descarga del modelo iniciada en el Ollama local (si falta). Puede tardar varios minutos."}

    @app.post("/api/agente/rearmar")
    def agent_rearm(request: Request, body: dict = Body(...)):
        return _agent_call(lambda: core.agent.rearm(actor(request), str(body.get("confirmacion", ""))))

    @app.get("/api/agente/auditoria")
    def agent_audit(limite: int = 200):
        rows = core.db.query("SELECT * FROM agent_audit ORDER BY id DESC LIMIT ?", (max(1, min(int(limite), 5000)),))
        return {"verificacion": core.agent.audit_verify(), "registros": rows}

    @app.get("/api/agente/evaluacion")
    def agent_eval_get():
        f = core.data_dir / "agente_evaluacion.json"
        if not f.exists():
            return {"estado": getattr(core.agent, "_eval", {"estado": "sin ejecutar"}), "resultado": None}
        import json as _j
        return {"estado": getattr(core.agent, "_eval", {"estado": "terminado"}), "resultado": _j.loads(f.read_text(encoding="utf-8"))}

    @app.post("/api/agente/evaluacion")
    def agent_eval_run(request: Request):
        ST.audit(core.db, actor(request), "agente_evaluacion", {})
        return _agent_call(lambda: core.agent.evaluate_async())

    @app.get("/api/agente/velas/{simbolo}")
    def agent_candles(simbolo: str, dias: int = 180):
        from .agent import ta as TA
        sym = simbolo.upper().replace("/", "")
        if not sym.isalnum():
            bad("Símbolo inválido")
        rows = core.db.query("SELECT fecha, open, high, low, close, volume FROM agent_candles WHERE source=? AND symbol=? ORDER BY fecha DESC LIMIT ?",
                             (cfg.get("agent.fuente"), sym, max(30, min(int(dias), 1000)) + 200))[::-1]
        if not rows:
            bad(f"Sin velas guardadas de {sym}: ejecuta un ciclo o un análisis primero", 404)
        P = TA.panel(rows)
        k = max(0, len(rows) - max(30, min(int(dias), 1000)))
        fl = lambda a, i: (round(float(a[i]), 10) if np.isfinite(a[i]) else None)
        return {"simbolo": sym, "fuente": cfg.get("agent.fuente"), "velas": [
            {"fecha": rows[i]["fecha"], "o": rows[i]["open"], "h": rows[i]["high"], "l": rows[i]["low"], "c": rows[i]["close"], "v": rows[i]["volume"],
             "sma20": fl(P["sma20"], i), "sma50": fl(P["sma50"], i), "bb_sup": fl(P["bb_sup"], i), "bb_inf": fl(P["bb_inf"], i), "vwap": fl(P["vwap"], i),
             "rsi": fl(P["rsi"], i)} for i in range(k, len(rows))], "solo_cerradas": True}

    @app.websocket("/ws/agente")
    async def agent_ws(ws: WebSocket):
        """Tiempo real: empuja el resumen del agente cada 5 s. El cliente se reconecta solo y, si no puede, sondea por REST."""
        import asyncio
        origin = ws.headers.get("origin")
        if (origin and origin not in app.state.origins) or not core.auth.session(ws.cookies.get("cs_session")):
            await ws.close(code=4401)
            return
        await ws.accept()
        last = None
        try:
            while True:
                s = await asyncio.to_thread(core.agent.summary)
                txt = json.dumps({"tipo": "resumen", "datos": s}, default=str)
                if txt != last:
                    await ws.send_text(txt)
                    last = txt
                else:
                    await ws.send_text('{"tipo":"latido"}')
                await asyncio.sleep(5)
        except (WebSocketDisconnect, RuntimeError):
            return

    @app.get("/api/agente/universo")
    def agent_universe():
        """Universo de activos: precio, rendimientos, volatilidad, RSI, tendencia, correlación con BTC y estado del modelo."""
        return core.agent.universe()

    @app.get("/api/agente/cartera")
    def agent_portfolio():
        return core.agent.portfolio()

    @app.post("/api/agente/cartera")
    def agent_portfolio_change(request: Request, body: dict = Body(...)):
        out = _agent_call(lambda: core.agent.portfolio_change(str(body.get("accion", "")), str(body.get("simbolo", "")), actor(request)))
        ST.audit(core.db, actor(request), "agente_cartera", {"accion": body.get("accion"), "simbolo": out.get("simbolo")})
        return out

    @app.post("/api/agente/estado")
    def agent_state(request: Request, body: dict = Body(...)):
        s = str(body.get("estado", ""))
        _agent_call(lambda: core.agent.set_state(s, "api" if request.headers.get("x-api-key") else "usuario", "manual"))
        return core.agent.summary()

    @app.post("/api/agente/ciclo")
    def agent_cycle(request: Request, body: dict = Body(default={})):
        syms = [body["simbolo"]] if body.get("simbolo") else list(cfg.get("agent.simbolos"))
        return {"resultados": [_agent_call(lambda s=s: core.agent.cycle(s, body.get("fuente"), actor="manual")) for s in syms]}

    @app.post("/api/agente/liquidar")
    def agent_liquidate(body: dict = Body(...)):
        if body.get("confirmacion") != "LIQUIDAR":
            bad("Escribe LIQUIDAR para confirmar la venta Paper de todas las posiciones del agente")
        return _agent_call(lambda: core.agent.liquidate("usuario"))

    @app.post("/api/agente/analizar")
    def agent_analyze(body: dict = Body(...)):
        return _agent_call(lambda: core.agent.analyze(str(body.get("simbolo", "")), body.get("fuente"), bool(body.get("llm", True))))

    @app.get("/api/agente/analisis")
    def agent_reports(kind: str = "analisis", limit: int = 20):
        rows = core.db.query("SELECT id, kind, symbol, source, created_at FROM agent_reports WHERE kind=? ORDER BY id DESC LIMIT ?", (kind, min(limit, 100)))
        return rows

    @app.get("/api/agente/analisis/{rid}")
    def agent_report(rid: int):
        r = core.db.one("SELECT * FROM agent_reports WHERE id=?", (rid,))
        if not r:
            bad("No existe", 404)
        return {**r, "data": json.loads(r["data"])}

    @app.post("/api/agente/replay")
    def agent_replay(body: dict = Body(default={})):
        return _agent_call(lambda: core.agent.replay_async(symbol=body.get("simbolo"), source=body.get("fuente"),
                                                           days=body.get("dias"), with_llm=bool(body.get("llm", True))))

    @app.post("/api/agente/practica")
    def agent_practice(body: dict = Body(default={})):
        syms = body.get("simbolos") or list(cfg.get("agent.simbolos"))
        if isinstance(syms, str):
            syms = [s.strip() for s in syms.split(",") if s.strip()]
        syms = [str(s).upper().replace("/", "") for s in syms][:30]
        if not all(s.isalnum() for s in syms):
            bad("Símbolo inválido")
        return _agent_call(lambda: core.agent.practice_async(syms, body.get("fuente")))

    @app.get("/api/agente/practica")
    def agent_practice_list():
        rows = core.db.query("SELECT id, symbol, source, created_at FROM agent_reports WHERE kind='practica' ORDER BY id DESC LIMIT 200")
        return {"estado": core.agent._practice, "informes": rows}

    PRACTICE_FILES = {"experimentos.csv", "predicciones_TE.csv", "prediccion_futura.csv", "simulacion.csv", "bitacora.csv",
                      "datos_originales.csv", "datos_procesados.csv", "resultados.json", "contrato.json", "pesos.npz"}

    @app.get("/api/agente/practica/{rid}/archivo/{name}")
    def agent_practice_file(rid: int, name: str):
        r = core.db.one("SELECT data FROM agent_reports WHERE id=? AND kind='practica'", (rid,))
        if not r:
            bad("No existe", 404)
        d = json.loads(r["data"])
        folder = Path(d["carpeta"])
        f = folder.with_suffix(".zip") if name == "entrega.zip" else folder / name
        if (name != "entrega.zip" and name not in PRACTICE_FILES) or not f.is_file():
            bad("Archivo no disponible", 404)
        return FileResponse(f, filename=f"{d['ficha']['activo']}_{name}")

    @app.get("/api/agente/mercado")
    def agent_market():
        return core.agent.market_compare()

    @app.get("/api/agente/pnl")
    def agent_pnl():
        out = core.agent.pnl_summary()
        try:
            out["binance_testnet"] = core.live.stats()
            sm = core.live.summary()
            out["binance_testnet"]["cerradas"] = sm.get("cerradas", [])
            out["binance_testnet"]["modo"] = sm.get("modo")
        except Exception as e:  # noqa: BLE001
            out["binance_testnet"] = {"error": str(e)}
        return out

    @app.post("/api/agente/llm/consulta")
    def agent_llm_query(request: Request, body: dict = Body(...)):
        """API PRIVADA del LLM: exige X-API-Key siempre (la valida la pasarela). Solo propone; no ejecuta nada."""
        sym, fecha = str(body.get("simbolo", "")).upper(), str(body.get("fecha_vela", ""))
        try:
            out = core.agent.gw.propose(request.headers.get("x-api-key"), {k: body.get(k) for k in body}, None)
        except _AuthError as e:
            bad(str(e), 401)
        except LLMError as e:
            bad(str(e), 503)
        prop, rej = validate_proposal(out["crudo"], sym, fecha, bool(body.get("hay_posicion")))
        return {"propuesta": prop, "rechazo": rej, "latencia_ms": out["latencia_ms"], "modelo": out["modelo"], "local": True}

    @app.get("/api/agente/exportar/{kind}.csv")
    def agent_export(kind: str):
        import csv
        import io
        q = {"ciclos": "SELECT id, fecha, symbol, source, status, pronostico, delta, filtro_sma, propuesta_modelo, propuesta_llm, rechazo, riesgo, accion_final, patrimonio, latencia_ms, created_at FROM agent_cycles WHERE run_id='live' ORDER BY id",
             "ordenes": "SELECT * FROM agent_orders WHERE run_id='live' ORDER BY id",
             "bitacora": "SELECT ts, etapa, error, causa, accion, verificacion FROM agent_log ORDER BY id",
             "patrimonio": "SELECT ts, fecha, equity, cash FROM agent_equity WHERE run_id='live' ORDER BY ts",
             "auditoria": "SELECT id, ts, tipo, ref, payload, prev_hash, hash FROM agent_audit ORDER BY id",
             "decisiones": "SELECT id, fecha, symbol, status, accion_final, decision FROM agent_cycles WHERE run_id='live' ORDER BY id",
             "pesos": "SELECT ts, simbolo, resultado, votos, pesos FROM agent_weights ORDER BY id"}.get(kind)
        if not q:
            bad("Exportación desconocida", 404)
        rows = core.db.query(q)
        buf = io.StringIO()
        if rows:
            w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
        return Response(buf.getvalue(), media_type="text/csv; charset=utf-8",
                        headers={"Content-Disposition": f'attachment; filename="agente_{kind}.csv"'})

    # ------------------------------------------------------------ estáticos
    @app.get("/favicon.ico")
    def favicon():
        return Response(status_code=204)

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    agent_ui = Path(__file__).parent / "agent_ui"  # build de la interfaz React + TypeScript (frontend/)

    @app.get("/agente")
    @app.get("/agente/")
    def agent_index():
        f = agent_ui / "index.html"
        if not f.exists():
            return Response("Interfaz del agente no compilada: ejecuta  npm run build  en frontend/", media_type="text/plain", status_code=503)
        return FileResponse(f)

    if agent_ui.exists():
        app.mount("/agente", StaticFiles(directory=agent_ui), name="agente")
    ES = {"summary": "resumen del agente", "reports": "lista de informes", "report": "informe por id", "cycle": "ejecutar un ciclo de decisión",
          "state": "cambiar estado (iniciar, pausar, detener)", "liquidate": "liquidar posiciones Paper", "rearm": "rearmar tras el kill switch",
          "analyze": "analizar cualquier activo", "llm": "LLM", "status": "estado", "pull": "descargar modelo", "query": "consulta autenticada",
          "portfolio": "cartera", "change": "agregar o quitar activo", "eval": "evaluación", "run": "ejecutar", "get": "consultar", "audit": "bitácora encadenada",
          "candles": "velas con indicadores", "universe": "universo", "practice": "práctica", "file": "archivo", "export": "exportar CSV", "live": "cuenta de práctica",
          "reconcile": "conciliar órdenes", "stats": "estadísticas", "market": "mercado MEXC vs Binance", "pnl": "PnL de todas las fuentes", "replay": "replay histórico",
          "tickers": "precios", "health": "salud del sistema", "login": "iniciar sesión", "logout": "cerrar sesión", "session": "sesión", "settings": "ajustes",
          "save": "guardar", "list": "listar", "start": "iniciar", "stop": "detener", "mode": "modo", "balance": "saldo", "orders": "órdenes", "async": "en segundo plano"}
    TAGS = [("/api/agente/llm", "LLM local"), ("/api/agente/cartera", "Cartera"), ("/api/agente/evaluacion", "Evaluación"),
            ("/api/agente/practica", "Práctica cap. 7–11"), ("/api/agente/auditoria", "Auditoría"), ("/api/agente/exportar", "Exportaciones"),
            ("/api/agente/universo", "Mercado"), ("/api/agente/mercado", "Mercado"), ("/api/agente/velas", "Mercado"), ("/api/agente/analiz", "Análisis"),
            ("/api/agente/replay", "Análisis"), ("/api/agente/pnl", "Operaciones y PnL"), ("/api/agente", "Agente"), ("/api/live", "Cuenta de práctica Binance"),
            ("/api/login", "Sesión"), ("/api/session", "Sesión"), ("/api/logout", "Sesión"), ("/api/health", "Sistema"), ("/ws", "Tiempo real"),
            ("/api/settings", "Configuración"), ("/api/export", "Exportaciones"), ("/api", "Bot intradía")]
    for r in app.routes:
        pth = getattr(r, "path", "")
        if hasattr(r, "tags") and not r.tags:
            r.tags = [next((t for pre, t in TAGS if pth.startswith(pre)), "Otros")]
            if getattr(r, "summary", None) is None and getattr(r, "endpoint", None) is not None:
                doc = (r.endpoint.__doc__ or "").strip().split("\n")[0]
                words = [ES.get(w, w) for w in r.endpoint.__name__.split("_") if w not in ("agent", "api")]
                r.summary = doc or (" ".join(words) or r.endpoint.__name__).capitalize()
    return app
