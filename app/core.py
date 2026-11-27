"""Ensambla base de datos, configuración, cliente de datos de Binance, motor, recopilador, trabajos y autenticación."""
from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from . import portfolio as PF
from . import state as ST
from .auth import Auth
from .collector import Collector
from .config import Config, load_file_config
from .db import Database
from .engine import Engine
from .jobs import JobRunner
from .binance import BinancePublicClient
from .training import active_model_row
from .util import now_ms

SIM_BANNER = "SIMULACIÓN — capital virtual. Las órdenes reales solo van a la cuenta de práctica (Binance Spot Testnet)."


class AppCore:
    def __init__(self, base_cfg: dict | None = None, client=None, data_dir: str | Path | None = None,
                 start_threads: bool = True):
        base = base_cfg or load_file_config()
        if data_dir is not None:
            base["app"]["data_dir"] = str(data_dir)
        probe = Config(base)
        self.data_dir = probe.data_dir()
        self.models_dir = self.data_dir / "modelos"
        self.models_dir.mkdir(parents=True, exist_ok=True)
        self.db = Database(self.data_dir / "criptosim.db")
        self.cfg = Config(base, self.db)
        b = base["binance"]
        self.client = client or BinancePublicClient(b["spot_base_url"], b["futures_base_url"], float(b["timeout_s"]))
        self.engine = Engine(self.db, self.cfg)
        self.collector = Collector(self.db, self.cfg, self.client, self.engine)
        self.jobs = JobRunner(self.db, self.cfg, self.client, self.models_dir, start_thread=start_threads)
        self.auth = Auth(self.data_dir, float(base["app"]["session_hours"]))
        from .live import LiveBridge
        self.live = LiveBridge(self.db, self.cfg, self.data_dir)
        self.engine.live = self.live
        from .agent.runner import Agent
        self.agent = Agent(self.db, self.cfg, self.data_dir)
        # LiveBridge crea las plantillas de claves (PEGA_AQUI...) de cada exchange
        self.started_at = now_ms()
        self._migrate_to_binance()
        self._restore_after_restart()
        if start_threads:
            if ST.get(self.db, "collector") == "running":
                self.collector.start("reinicio")
            threading.Thread(target=self._scheduler, name="scheduler", daemon=True).start()
            self.agent.start_thread()

    def _migrate_to_binance(self):
        """Una sola vez: la fuente de datos pasa de MEXC a Binance. Los datos de MEXC se archivan (no se
        mezclan), las posiciones simuladas abiertas se cierran a su último precio conocido (marcadas como
        cierre por migración), los modelos entrenados con MEXC se retiran y se programa descarga y entrenamiento."""
        if self.db.scalar("SELECT value FROM meta WHERE key='data_source'"):
            return
        had_data = self.db.scalar("SELECT COUNT(*) FROM candles") > 0
        if had_data:
            now = now_ms()
            for p in self.db.query("SELECT * FROM positions WHERE status='open'"):
                q = self.db.one("SELECT bid, ask FROM quotes WHERE market=? AND symbol=? ORDER BY id DESC LIMIT 1", (p["market"], p["symbol"]))
                px = (q["bid"] + q["ask"]) / 2 if q else p["entry_price"]
                try:
                    self.engine.close_position(p["id"], "migracion_a_binance", "sistema", ref_price=px, reconstructed=True,
                                               bar={"open_time": now})
                except Exception as e:
                    ST.record_error(self.db, "migracion", "sistema", f"No se pudo cerrar la posición {p['id']}: {e!r}")
            with self.db.transaction():
                self.db.execute("CREATE TABLE IF NOT EXISTS candles_mexc_archivo AS SELECT * FROM candles WHERE 0")
                self.db.execute("INSERT INTO candles_mexc_archivo SELECT * FROM candles")
                self.db.execute("DELETE FROM candles")
                self.db.execute("UPDATE models SET status='retired', notes='entrenado con datos de MEXC (fuente anterior)' "
                                "WHERE status IN ('active','candidate')")
                self.db.execute("DELETE FROM control WHERE key='research_result'")
        # Ajustes guardados desde el dashboard con el formato de MEXC (BTC_USDT) → formato Binance (BTCUSDT)
        for row in self.db.query("SELECT key, value FROM settings"):
            k, raw = row["key"], row["value"] or ""
            if k == "live.venue" and "binance_testnet" not in raw:
                self.db.execute("DELETE FROM settings WHERE key=?", (k,))
                self.cfg._overrides.pop(k, None)
            elif "_USDT" in raw:
                try:
                    v = json.loads(raw)
                    v = [s.replace("_", "") for s in v] if isinstance(v, list) else str(v).replace("_", "")
                    self.cfg.set(k, v)
                except Exception:
                    self.db.execute("DELETE FROM settings WHERE key=?", (k,))
                    self.cfg._overrides.pop(k, None)
        self.db.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('data_source','binance')")
        ST.audit(self.db, "sistema", "migracion_fuente_binance", {"habia_datos_mexc": had_data})
        if had_data or self.db.scalar("SELECT COUNT(*) FROM candles") == 0:
            self.jobs.submit("history", {"days": int(self.cfg.get("collector.history_days")), "origen": "migracion"})
            for m in ("spot", "futures"):
                self.jobs.submit("train", {"scope": m, "origen": "migracion"})

    def _restore_after_restart(self):
        """Tras reiniciar: una pausa/detención manual se conserva. Si la simulación estaba activa sin
        autorización de inicio automático, se reanuda solo la gestión de salidas (entradas en pausa)."""
        st = ST.trading_state(self.db)
        if st == "active" and ST.get(self.db, "autostart", "0") != "1":
            ST.set_(self.db, "trading", "entries_paused", "reinicio")
            ST.audit(self.db, "reinicio", "entradas_pausadas_tras_reinicio",
                     {"motivo": "sin autorización de inicio automático; salidas gestionadas"})
        ST.audit(self.db, "sistema", "aplicacion_iniciada", {"estado_simulacion": ST.trading_state(self.db),
                                                             "pausa_manual": ST.get(self.db, "manual_hold", "0")})

    def _scheduler(self):
        """Entrenamiento por lotes opcional (model.auto_train_hours > 0). Nunca promueve modelos."""
        while True:
            time.sleep(600)
            try:
                rh = int(self.cfg.get("live.research_hours") or 0)
                if rh > 0:
                    last = self.db.scalar("SELECT MAX(created_at) FROM jobs WHERE kind='research'")
                    if not last or now_ms() - last > rh * 3_600_000:
                        self.jobs.submit("research", {"origen": "programado"})
            except Exception as e:
                ST.record_error(self.db, "scheduler:research", "trabajos", f"Programador: {e!r}")
            try:
                h = int(self.cfg.get("model.auto_train_hours") or 0)
                if h <= 0:
                    continue
                for market in ("spot", "futures"):
                    last = self.db.scalar("SELECT MAX(created_at) FROM jobs WHERE kind='train' AND params LIKE ?", (f'%"{market}"%',))
                    if not last or now_ms() - last > h * 3_600_000:
                        self.jobs.submit("train", {"scope": market, "origen": "programado"})
            except Exception as e:
                ST.record_error(self.db, "scheduler", "trabajos", f"Programador: {e!r}")

    # ------------------------------------------------------------ estado
    def status(self) -> dict:
        db = self.db
        policies = {}
        for market in ("spot", "futures"):
            name = self.cfg.get(f"strategy.policy_{market}")
            scope = self.engine.scope_for(market, (self.cfg.get(f"collector.{market}_symbols") or [""])[0])
            act = active_model_row(db, scope) if self.cfg.get("model.scope") == "market_type" else None
            pol, why = self.engine.policy_for(market, (self.cfg.get(f"collector.{market}_symbols") or [""])[0])
            policies[market] = {"seleccionada": name, "decide": getattr(pol, "label", None) if pol else None,
                                "preparada": pol is not None, "motivo": why,
                                "modelo_activo": act["id"] if act else None}
        blockers = {}
        for market in ("spot", "futures"):
            g = self.engine.global_blockers(market)
            per = {s: self.engine.symbol_blockers(market, s) for s in self.cfg.get(f"collector.{market}_symbols")}
            if not policies[market]["preparada"]:
                g = g + [policies[market]["motivo"]]
            blockers[market] = {"generales": g, "por_simbolo": per}
        return {
            "banner": SIM_BANNER, "modo": "SIMULACIÓN", "ahora": now_ms(), "iniciado": self.started_at,
            "recopilacion": self.collector.snapshot(),
            "simulacion": {"estado": ST.trading_state(db), "pausa_manual": ST.get(db, "manual_hold", "0") == "1",
                           "inicio_automatico_autorizado": ST.get(db, "autostart", "0") == "1"},
            "capital": PF.summary(db, self.engine.quotes),
            "politicas": policies, "bloqueos": blockers,
            "errores_abiertos": db.scalar("SELECT COUNT(*) FROM errors WHERE resolved=0"),
            "errores_bloqueantes": len(ST.blocking_errors(db)),
            "cuenta_real": {"modo": self.live.mode(), "claves_configuradas": self.live.keys_configured(),
                            "exchange": self.live.venue(), "dinero_real": self.live.real_money()},
            "trabajos_activos": db.query("SELECT id,kind,status,progress FROM jobs WHERE status IN ('en_cola','ejecutando')"),
        }

    def shutdown(self):
        if self.collector.running():
            self.collector._stop.set()
        try:
            self.engine.snapshot()
        except Exception:
            pass


def parse_rows(rows: list[dict], fields=("details", "reasons", "context", "detail", "params", "result",
                                         "summary", "assumptions", "trades", "equity_curve", "metrics",
                                         "config", "data_info", "features", "symbols")) -> list[dict]:
    for r in rows:
        for f in fields:
            if f in r and isinstance(r[f], str):
                try:
                    r[f] = json.loads(r[f])
                except Exception:
                    pass
    return rows
