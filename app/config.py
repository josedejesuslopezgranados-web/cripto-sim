"""Configuración: valores por defecto <- config.toml <- ajustes guardados desde el dashboard.

Solo las claves de EDITABLE pueden cambiarse desde el dashboard; el resto requiere editar
config.toml y reiniciar. Ningún valor de aquí es un secreto: la aplicación no guarda claves aquí (las claves de la cuenta de práctica van en data/binance_testnet_claves.env).
"""
from __future__ import annotations

import copy
import json
import os
import tomllib
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent

DEFAULTS: dict[str, dict[str, Any]] = {
    "app": {
        "host": "127.0.0.1",
        "port": 8765,
        "data_dir": "data",
        "allowed_origins": [],
        "session_hours": 12,
    },
    "binance": {
        "spot_base_url": "https://api.binance.com",
        "futures_base_url": "https://fapi.binance.com",
        "timeout_s": 10.0,
    },
    "collector": {
        "spot_symbols": ["BTCUSDT", "ETHUSDT", "SOLUSDT"],
        "futures_symbols": ["BTCUSDT", "ETHUSDT", "SOLUSDT"],
        "interval": "5m",
        "poll_seconds": 15,
        "stale_seconds": 90,
        "history_days": 30,
    },
    "capital": {
        "initial_usdt": 1000.0,
        "spot_allocation": 0.5,
        "futures_allocation": 0.5,
    },
    "risk": {
        "entry_budget_usdt": 10.0,
        "leverage": 3.0,
        "max_open_positions": 6,
        "max_positions_per_symbol": 1,
        "max_exposure_usdt": 200.0,
        "risk_per_trade_pct": 1.0,
        "daily_loss_limit_enabled": False,
        "daily_loss_limit_usdt": 30.0,
    },
    "execution": {
        "slippage_bps": 5.0,
        "fallback_spread_bps": 4.0,
        "spot_fee_rate_fallback": 0.001,
        "futures_fee_rate_fallback": 0.0005,
        "max_spread_bps": 30.0,
        "backtest_funding_bps_per_8h": 1.0,
    },
    "strategy": {
        "policy_spot": "rules",
        "policy_futures": "rules",
        "ma_fast": 12,
        "ma_slow": 48,
        "atr_period": 14,
        "stop_atr": 1.5,
        "target_atr": 2.5,
        "max_hold_bars": 24,
        "exit_on_signal_change": True,
        "neural_fallback_rules": False,
    },
    "model": {
        "scope": "market_type",
        "horizon_bars": 12,
        "event_threshold": 0.004,
        "hidden": [64, 32, 16],
        "ensemble": 3,
        "dropout": 0.1,
        "zoo": ["logistica", "red_profunda", "bosque_aleatorio", "gradient_boosting"],
        "rf_trees": 150,
        "gb_iter": 200,
        "epochs": 150,
        "lr": 0.003,
        "l2": 0.0001,
        "batch_size": 256,
        "patience": 15,
        "seed": 42,
        "train_frac": 0.70,
        "val_frac": 0.15,
        "min_train_samples": 1500,
        "promotion_min_logloss_improvement": 0.005,
        "promotion_min_test_samples": 400,
        "p_enter": 0.55,
        "p_margin": 0.10,
        "auto_train_hours": 0,
        "auto_promote": False,
    },
    "automation": {
        "autostart_on_connect": False,
    },
    "live": {
        "venue": "binance_testnet",
        "demo_max_daily_usdt": 1000.0,
        "demo_max_open_usdt": 200.0,
        "demo_symbols": ["BTCUSDT", "ETHUSDT", "SOLUSDT"],
        "order_usdt": 10.0,
        "auto_activate_demo": False,
        "reanudar_tras_freno": False,     # True: al arrancar reanuda una pausa automática si no hay órdenes con estado desconocido
        "research_hours": 6,
    },
    # Agente de IA (proyecto final). Los límites de riesgo solo se cambian aquí o en config.toml: ni el
    # dashboard ni el LLM pueden modificarlos.
    "agent": {
        "fuente": "mexc",                 # mexc (protocolo) | binance
        "simbolos": ["BTCUSDT", "ETHUSDT", "BNBUSDT", "XRPUSDT", "ADAUSDT", "SOLUSDT", "DOGEUSDT", "TRXUSDT",
                     "LTCUSDT", "LINKUSDT", "DOTUSDT", "AVAXUSDT", "XLMUSDT", "BCHUSDT", "ATOMUSDT"],  # 15 activos
        "capital": 50000.0,               # unidades de la moneda cotizada (USDT)
        "costo": 0.0,                     # 0.0 % por compra o venta (protocolo, sección 15)
        "deslizamiento_bps": 5.0,         # supuesto documentado: 0.05 % en contra al ejecutar
        "exposicion_max": 0.95,           # fracción máxima del patrimonio invertida
        "perdida_diaria_max_pct": 3.0,    # bloquea nuevas compras si el patrimonio cae este % en el día
        "antiguedad_max_horas": 30.0,     # antigüedad máxima de la última vela diaria cerrada
        "minutos_entre_revisiones": 15,
        "max_fallos_seguidos": 3,         # al llegar, el agente se pausa solo
        "dias_historia": 1700,
        "usar_llm": True,
        "llm_obligatorio": True,          # True: sin Ollama no se opera; False: decide el modelo y queda registrado
        "autoarranque": False,            # True: el agente se inicia solo al arrancar (salvo detención manual)
        "practica_automatica": False,     # True: al arrancar ejecuta la práctica de los activos sin modelo aprobado
        "replay_automatico": False,       # True: al terminar la práctica ejecuta la comparación histórica de cada activo
        "replay_llm_simbolos": ["BTCUSDT"],  # activos cuyo replay incluye al LLM (cada día es una consulta a Ollama)
        "descargar_modelo_llm": True,     # si Ollama está instalado y falta el modelo, lo descarga (ollama pull)
        "llm_model": "llama3.2:3b",
        # si la descarga del modelo principal falla, se prueban estos (espejos de Hugging Face, también locales)
        "llm_modelos_alternativos": ["hf.co/bartowski/Llama-3.2-3B-Instruct-GGUF:Q4_K_M", "qwen2.5:3b",
                                     "hf.co/Qwen/Qwen2.5-3B-Instruct-GGUF:Q4_K_M", "llama3.2:1b"],
        "max_posiciones": 6,              # posiciones abiertas a la vez como máximo
        "racha_perdidas_max": 3,          # pérdidas seguidas que bloquean nuevas entradas hasta rearmar
        "drawdown_max_pct": 10.0,         # caída desde el máximo del patrimonio que activa el kill switch
        "llm_timeout_s": 60,              # tiempo máximo de la revisión del LLM; si vence: abstención o respaldo
        "dimensionado": "volatilidad",    # volatilidad: más peso a los activos menos volátiles · igual: reparto igual
        "contexto_mercado": True,         # el LLM recibe régimen de BTC, amplitud, miedo/codicia e historial del modelo
        "ollama_url": "http://127.0.0.1:11434",
    },
}

# Claves editables desde el dashboard -> (tipo, mínimo, máximo) o lista de opciones.
EDITABLE: dict[str, Any] = {
    "collector.spot_symbols": "symbols",
    "collector.futures_symbols": "symbols",
    "collector.interval": ["1m", "5m", "15m", "30m", "60m"],
    "collector.poll_seconds": (int, 5, 300),
    "collector.stale_seconds": (int, 20, 3600),
    "collector.history_days": (int, 1, 365),
    "risk.entry_budget_usdt": (float, 1.0, 100000.0),
    "risk.leverage": (float, 1.0, 125.0),
    "risk.max_open_positions": (int, 1, 100),
    "risk.max_positions_per_symbol": (int, 1, 10),
    "risk.max_exposure_usdt": (float, 1.0, 1e9),
    "risk.risk_per_trade_pct": (float, 0.01, 100.0),
    "risk.daily_loss_limit_enabled": bool,
    "risk.daily_loss_limit_usdt": (float, 0.0, 1e9),
    "execution.slippage_bps": (float, 0.0, 500.0),
    "execution.fallback_spread_bps": (float, 0.0, 500.0),
    "execution.max_spread_bps": (float, 0.0, 1000.0),
    "execution.backtest_funding_bps_per_8h": (float, -100.0, 100.0),
    "strategy.policy_spot": ["rules", "neural"],
    "strategy.policy_futures": ["rules", "neural"],
    "strategy.ma_fast": (int, 2, 500),
    "strategy.ma_slow": (int, 3, 1000),
    "strategy.stop_atr": (float, 0.1, 20.0),
    "strategy.target_atr": (float, 0.1, 50.0),
    "strategy.max_hold_bars": (int, 1, 10000),
    "strategy.exit_on_signal_change": bool,
    "model.horizon_bars": (int, 1, 500),
    "model.event_threshold": (float, 0.0001, 0.5),
    "model.epochs": (int, 5, 5000),
    "model.p_enter": (float, 0.5, 0.99),
    "model.p_margin": (float, 0.0, 0.9),
    "model.scope": ["market_type", "symbol"],
    "model.auto_train_hours": (int, 0, 720),
    "model.auto_promote": bool,
    "live.venue": ["binance_testnet"],
    "live.auto_activate_demo": bool,
    "strategy.neural_fallback_rules": bool,
    "live.demo_max_daily_usdt": (float, 1.0, 1e7),
    "live.demo_max_open_usdt": (float, 1.0, 1e7),
    "live.demo_symbols": "symbols",
    "live.order_usdt": (float, 1.0, 1000.0),
    "live.research_hours": (int, 0, 168),
    "agent.fuente": ["mexc", "binance"],
    "agent.simbolos": "symbols",
    "agent.usar_llm": bool,
    "agent.llm_model": "text",
    "agent.minutos_entre_revisiones": (int, 5, 1440),
}


def deep_merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (extra or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = deep_merge(out[k], v)
        else:
            out[k] = copy.deepcopy(v)
    return out


def load_file_config(path: Path | None = None) -> dict:
    path = path or Path(os.environ.get("CRIPTOSIM_CONFIG", ROOT / "config.toml"))
    cfg = copy.deepcopy(DEFAULTS)
    if path.exists():
        with open(path, "rb") as fh:
            cfg = deep_merge(cfg, tomllib.load(fh))
    return cfg


def validate_setting(key: str, value: Any) -> Any:
    """Valida y normaliza un valor editable. Lanza ValueError con explicación."""
    if key not in EDITABLE:
        raise ValueError(f"'{key}' no se puede editar desde el dashboard")
    rule = EDITABLE[key]
    if rule == "symbols":
        if isinstance(value, str):
            value = [s.strip() for s in value.split(",")]
        vals = [str(s).strip().upper() for s in value if str(s).strip()]
        if not vals or len(vals) > 30:
            raise ValueError("Indica entre 1 y 30 símbolos")
        for s in vals:
            if not s.replace("_", "").isalnum():
                raise ValueError(f"Símbolo inválido: {s}")
        if any("_" in s for s in vals):
            raise ValueError("Los símbolos de Binance no llevan guion bajo, p. ej. BTCUSDT")
        return vals
    if rule == "text":
        v = str(value).strip()
        if not v or len(v) > 80 or any(ch in v for ch in " /\\\"'`;$"):
            raise ValueError(f"{key}: texto inválido")
        return v
    if rule is bool:
        if isinstance(value, str):
            return value.lower() in ("1", "true", "si", "sí", "on")
        return bool(value)
    if isinstance(rule, list):
        if value not in rule:
            raise ValueError(f"Valor no permitido para {key}: {value}. Opciones: {rule}")
        return value
    typ, lo, hi = rule
    try:
        v = typ(value)
    except (TypeError, ValueError):
        raise ValueError(f"{key} debe ser numérico")
    if not (lo <= v <= hi):
        raise ValueError(f"{key} debe estar entre {lo} y {hi}")
    return v


class Config:
    """Configuración efectiva. Los ajustes del dashboard se guardan en la tabla settings."""

    def __init__(self, base: dict, db=None):
        self.base = base
        self.db = db
        self._overrides: dict[str, Any] = {}
        if db is not None:
            for row in db.query("SELECT key, value FROM settings"):
                try:
                    self._overrides[row["key"]] = json.loads(row["value"])
                except Exception:
                    pass

    def get(self, dotted: str, default: Any = None) -> Any:
        if dotted in self._overrides:
            return self._overrides[dotted]
        sect, _, key = dotted.partition(".")
        return self.base.get(sect, {}).get(key, default)

    def section(self, name: str) -> dict:
        out = dict(self.base.get(name, {}))
        for k, v in self._overrides.items():
            s, _, kk = k.partition(".")
            if s == name:
                out[kk] = v
        return out

    def set(self, dotted: str, value: Any) -> Any:
        v = validate_setting(dotted, value)
        if dotted == "strategy.ma_fast" and v >= self.get("strategy.ma_slow"):
            raise ValueError("ma_fast debe ser menor que ma_slow")
        if dotted == "strategy.ma_slow" and v <= self.get("strategy.ma_fast"):
            raise ValueError("ma_slow debe ser mayor que ma_fast")
        self._overrides[dotted] = v
        if self.db is not None:
            from .util import now_ms
            self.db.execute(
                "INSERT INTO settings(key,value,updated_at) VALUES(?,?,?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at",
                (dotted, json.dumps(v), now_ms()),
            )
        return v

    def editable_snapshot(self) -> dict:
        return {k: self.get(k) for k in EDITABLE}

    def data_dir(self) -> Path:
        d = Path(self.base["app"]["data_dir"])
        if not d.is_absolute():
            d = ROOT / d
        d.mkdir(parents=True, exist_ok=True)
        return d
