"""Recopilación continua de datos públicos de Binance (sondeo REST).

- Solo se guardan velas CERRADAS. Duplicados ignorados por clave primaria.
- Origen: 'live' si llegó poco después de cerrar; 'backfill' si llegó tarde (tras desconexión);
  'historical' si se descargó a propósito (incluido el calentamiento inicial).
- Huecos: se registran como evento; nunca se rellenan con datos inventados.
- Errores de conexión: se agrupan, se reintentan y se resuelven solos al recuperar la conexión.
"""
from __future__ import annotations

import threading
import time

from . import state as ST
from .instruments import get_instrument, save_instrument
from .market_data import DataError, closed_only
from .util import interval_ms, now_ms

WARMUP_BARS = 300


class Collector:
    def __init__(self, db, cfg, client, engine):
        self.db, self.cfg, self.client, self.engine = db, cfg, client, engine
        self.status: dict[tuple, dict] = {}
        self.clock = now_ms
        self.clock_offset_ms = 0
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._funding_at: dict[str, int] = {}
        self.connected_once = False
        self.cycle = 0
        self.last_cycle_at = None
        self.duplicates_ignored = 0

    # ------------------------------------------------------------ control
    def symbols(self):
        return ([("spot", s) for s in self.cfg.get("collector.spot_symbols")] +
                [("futures", s) for s in self.cfg.get("collector.futures_symbols")])

    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, actor="usuario"):
        if self.running():
            return
        ST.set_(self.db, "collector", "running", actor)
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="collector", daemon=True)
        self._thread.start()

    def stop(self, actor="usuario"):
        ST.set_(self.db, "collector", "stopped", actor)
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=15)
        self._thread = None

    def _loop(self):
        while not self._stop.is_set():
            t0 = time.monotonic()
            try:
                self.poll_once()
            except Exception as e:  # nunca matar el hilo: registrar y seguir
                ST.record_error(self.db, "collector:loop", "recopilacion", f"Fallo inesperado del ciclo: {e!r}")
            wait = max(1.0, float(self.cfg.get("collector.poll_seconds")) - (time.monotonic() - t0))
            self._stop.wait(wait)

    # ------------------------------------------------------------ ciclo
    def server_now(self) -> int:
        return self.clock() + self.clock_offset_ms

    def sync_clock(self):
        try:
            t_local = self.clock()
            srv = self.client.ping("spot")
            self.clock_offset_ms = int(srv - t_local)
            ST.auto_resolve(self.db, "conn:ping")
        except Exception as e:
            ST.record_error(self.db, "conn:ping", "conexion", f"No se pudo consultar la hora de Binance: {e}")

    def poll_once(self):
        if self.cycle == 0:
            self.sync_clock()
        self.cycle += 1
        any_ok = False
        for market, symbol in self.symbols():
            st = self.status.setdefault((market, symbol), {"fallos_seguidos": 0, "ultimo_ok": None,
                                                           "ultimo_error": None, "caducado": False})
            ok = self._poll_symbol(market, symbol, st)
            any_ok = any_ok or ok
        self.last_cycle_at = self.clock()
        live = getattr(self.engine, "live", None)
        if live is not None:
            try:
                live.maybe_auto_activate()
            except Exception as e:
                ST.record_error(self.db, "live:auto", "cuenta_real", f"Activación automática: {e!r}")
        if any_ok and not self.connected_once:
            self.connected_once = True
            self.engine.maybe_autostart()

    def _ensure_instrument(self, market, symbol):
        inst = get_instrument(self.db, market, symbol)
        if inst and self.clock() - inst.get("fetched_at", 0) < 6 * 3600 * 1000:
            return inst
        inst = self.client.instrument(market, symbol)
        save_instrument(self.db, inst)
        return inst

    def _poll_symbol(self, market, symbol, st) -> bool:
        key = f"conn:{market}:{symbol}"
        try:
            self._ensure_instrument(market, symbol)
            q = self.client.quote(market, symbol)
            if market == "futures":
                last_f = self._funding_at.get(symbol, 0)
                if self.clock() - last_f > 300_000:
                    f = self.client.funding(symbol)
                    self._funding_at[symbol] = self.clock()
                    q["funding_rate"] = f.get("funding_rate", q.get("funding_rate"))
                    q["next_funding_ts"] = f.get("next_funding_ts")
            rec = self.clock()
            q["received_at"] = rec
            self.db.execute("INSERT INTO quotes(market,symbol,market_ts,received_at,bid,ask,last,mark,funding_rate,next_funding_ts) "
                            "VALUES(?,?,?,?,?,?,?,?,?,?)",
                            (market, symbol, q.get("market_ts"), rec, q["bid"], q["ask"], q.get("last"), q.get("mark"),
                             q.get("funding_rate"), q.get("next_funding_ts")))
            new_bars = self._fetch_candles(market, symbol)
        except DataError as e:
            st["fallos_seguidos"] += 1
            st["ultimo_error"] = str(e)
            ST.record_error(self.db, key, "conexion", f"{market} {symbol}: {e}")
            self._check_stale(market, symbol, st)
            return False
        st["fallos_seguidos"] = 0
        st["ultimo_ok"] = self.clock()
        st["ultimo_error"] = None  # el historial completo queda en la tabla de errores
        if st.get("caducado"):
            ST.data_event(self.db, market, symbol, "recuperado", {"mensaje": "datos al día de nuevo"})
            st["caducado"] = False
        ST.auto_resolve(self.db, key)
        # la cotización se entrega al motor DESPUÉS de procesar velas (orden temporal correcto)
        for bar, source in new_bars:
            self.engine.on_bar(market, symbol, bar["open_time"], source)
        self.engine.on_quote(market, symbol, q)
        return True

    def _check_stale(self, market, symbol, st):
        last = st.get("ultimo_ok")
        lim = int(self.cfg.get("collector.stale_seconds")) * 1000
        if (last is None or self.clock() - last > lim) and not st.get("caducado"):
            st["caducado"] = True
            ST.data_event(self.db, market, symbol, "caducado",
                          {"mensaje": f"sin datos válidos desde hace más de {lim//1000} s", "ultimo_ok": last})

    def _fetch_candles(self, market, symbol) -> list[tuple[dict, str]]:
        interval = self.cfg.get("collector.interval")
        iv = interval_ms(interval)
        srv_now = self.server_now()
        last = self.db.scalar("SELECT MAX(open_time) FROM candles WHERE market=? AND symbol=? AND interval=?",
                              (market, symbol, interval))
        if last is None:
            start = srv_now - WARMUP_BARS * iv
            warmup = True
        else:
            start = last + iv
            warmup = False
        if start + iv > srv_now:
            return []
        fetched = []
        cursor = start
        maxr = self.client.max_rows(market)
        while cursor + iv <= srv_now:
            end = min(srv_now, cursor + (maxr - 1) * iv)
            chunk = closed_only(self.client.candles(market, symbol, interval, cursor, end), interval, srv_now)
            chunk = [c for c in chunk if c["open_time"] >= cursor]
            fetched.extend(chunk)
            if not chunk:
                break
            nxt = max(c["open_time"] for c in chunk) + iv
            if nxt <= cursor:
                break
            cursor = nxt
        rec = self.clock()
        tol = 2 * int(self.cfg.get("collector.poll_seconds")) * 1000 + 60_000
        out = []
        seen = set()
        for c in sorted(fetched, key=lambda x: x["open_time"]):
            if c["open_time"] in seen:
                continue
            seen.add(c["open_time"])
            close_t = c["open_time"] + iv
            if warmup:
                src = "historical"
            else:
                src = "live" if rec - close_t <= tol else "backfill"
            cur = self.db.execute(
                "INSERT OR IGNORE INTO candles(market,symbol,interval,open_time,open,high,low,close,volume,source,received_at,trades,taker_buy) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (market, symbol, interval, c["open_time"], c["open"], c["high"], c["low"], c["close"], c["volume"], src, rec,
                 c.get("trades"), c.get("taker_buy")))
            if cur.rowcount == 0:
                self.duplicates_ignored += 1
                continue
            out.append((c, src))
        # huecos: velas esperadas que Binance no devolvió
        if out:
            expected_from = start if not warmup else out[0][0]["open_time"]
            times = [c["open_time"] for c, _ in out]
            prev = expected_from - iv if not warmup else times[0] - iv
            for t in times:
                if t - prev > iv:
                    ST.data_event(self.db, market, symbol, "hueco",
                                  {"desde": prev + iv, "hasta": t - iv, "velas_faltantes": (t - prev) // iv - 1,
                                   "nota": "no se rellena; las ventanas que lo cruzan quedan inválidas"})
                prev = t
        backfill = [c for c, s in out if s == "backfill"]
        if backfill:
            ST.data_event(self.db, market, symbol, "recuperacion",
                          {"velas": len(backfill), "desde": backfill[0]["open_time"], "hasta": backfill[-1]["open_time"],
                           "nota": "velas recibidas tarde tras desconexión; no se usan para nuevas entradas"})
            self.engine.reconstruct_gap(market, symbol, backfill)
        return [(c, s) for c, s in out if s == "live"]

    def snapshot(self) -> dict:
        stale_ms = int(self.cfg.get("collector.stale_seconds")) * 1000
        out = []
        for (m, s), st in self.status.items():
            last = st.get("ultimo_ok")
            age = None if last is None else self.clock() - last
            out.append({"mercado": m, "simbolo": s, "ultimo_ok": last, "edad_s": None if age is None else age / 1000,
                        "conectado": age is not None and age <= stale_ms, "fallos_seguidos": st["fallos_seguidos"],
                        "ultimo_error": st.get("ultimo_error"), "caducado": age is None or age > stale_ms})
        return {"en_marcha": self.running(), "ciclos": self.cycle, "ultimo_ciclo": self.last_cycle_at,
                "fuente": getattr(self.client, "source_label", "?"), "sintetica": getattr(self.client, "is_synthetic", False),
                "desfase_reloj_ms": self.clock_offset_ms, "duplicados_ignorados": self.duplicates_ignored,
                "simbolos": out}
