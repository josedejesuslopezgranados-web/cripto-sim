"""Investigador automático: estudia estrategias y activos con validación por periodos (walk-forward).

Procedimiento (por mercado spot):
1. Divide el histórico disponible en K periodos consecutivos.
2. Selección: con los periodos 1..K-1 prueba una rejilla pequeña de parámetros de la estrategia de
   reglas y elige la combinación con mayor mediana de resultado NETO (comisiones, spread y
   deslizamiento incluidos).
3. Confirmación: evalúa esa combinación en el último periodo, que NO se usó para elegir.
4. Aprueba un símbolo para la cuenta real solo si en confirmación ganó en neto con un mínimo de
   operaciones Y ganó en la mayoría de los periodos de selección. Si nada cumple, no aprueba nada:
   la cuenta real no invierte (no operar es la decisión correcta cuando no hay evidencia).

No garantiza ganancias: un resultado pasado positivo puede no repetirse.
"""
from __future__ import annotations

import itertools
import json

import numpy as np

from . import backtest as BT
from . import state as ST
from .instruments import instruments_for
from .strategy import RulesPolicy
from .training import load_arrays
from .util import dumps, interval_ms, now_ms

GRID_MA = [(12, 48), (8, 32), (20, 80)]
GRID_EXITS = [(1.5, 2.5), (2.0, 4.0)]
FOLDS = 4
MIN_TRADES_CONFIRM = 5


def approved_symbols(db) -> list[str]:
    r = ST.get(db, "research_result")
    if not r:
        return []
    try:
        return list(json.loads(r).get("aprobados", []))
    except Exception:
        return []


def run(db, cfg, apply_params: bool = True, progress=None, market: str = "spot") -> dict:
    interval = cfg.get("collector.interval")
    iv = interval_ms(interval)
    symbols = list(cfg.get(f"collector.{market}_symbols"))
    arrs = load_arrays(db, market, symbols, interval)
    insts = instruments_for(db, market, list(arrs))
    arrs = {s: a for s, a in arrs.items() if s in insts and len(a["open_time"]) > 500}
    if not arrs:
        raise ValueError("No hay suficientes velas con reglas de instrumento para investigar (descarga históricos)")
    t0 = max(int(a["open_time"][0]) for a in arrs.values())
    t1 = min(int(a["open_time"][-1]) for a in arrs.values())
    edges = np.linspace(t0, t1, FOLDS + 1).astype(np.int64)
    folds = [(int(edges[i]), int(edges[i + 1])) for i in range(FOLDS)]
    base_strat = cfg.section("strategy")
    cap = float(cfg.get("capital.initial_usdt")) * float(cfg.get(f"capital.{market}_allocation"))
    results = {}
    combos = list(itertools.product(GRID_MA, GRID_EXITS))
    for n, ((f, s), (st, tg)) in enumerate(combos):
        if progress:
            progress(f"combinación {n + 1}/{len(combos)}")
        strat = {**base_strat, "ma_fast": f, "ma_slow": s, "stop_atr": st, "target_atr": tg}
        pol = RulesPolicy(strat)
        per = []
        for a, b in folds:
            fold = {}
            for sym, arr in arrs.items():
                r = BT.run({sym: arr}, insts, market, pol, cfg.section("execution"), cfg.section("risk"), strat,
                           cap / len(arrs), a, b, iv)["summary"]
                fold[sym] = {"neto": r["resultado_neto_usdt"], "ops": r["operaciones"]}
            per.append(fold)
        results[(f, s, st, tg)] = per

    def total(fold):
        return sum(v["neto"] for v in fold.values())

    sel_score = {k: float(np.median([total(fd) for fd in v[:-1]])) for k, v in results.items()}
    best = max(sel_score, key=sel_score.get)
    per = results[best]
    confirm = per[-1]
    approved, detail = [], {}
    for sym in arrs:
        sel_pos = sum(1 for fd in per[:-1] if fd[sym]["neto"] > 0)
        ok = (confirm[sym]["neto"] > 0 and confirm[sym]["ops"] >= MIN_TRADES_CONFIRM and sel_pos > (FOLDS - 1) / 2)
        detail[sym] = {"neto_confirmacion": confirm[sym]["neto"], "ops_confirmacion": confirm[sym]["ops"],
                       "periodos_seleccion_ganadores": f"{sel_pos}/{FOLDS - 1}", "aprobado": ok}
        if ok:
            approved.append(sym)
    params = {"ma_fast": best[0], "ma_slow": best[1], "stop_atr": best[2], "target_atr": best[3]}
    applied = False
    if apply_params and total(confirm) > 0:
        # ma_fast < ma_slow se valida en cada cambio: aplicar en el orden que siempre lo respeta
        if params["ma_fast"] < cfg.get("strategy.ma_slow"):
            cfg.set("strategy.ma_fast", params["ma_fast"])
            cfg.set("strategy.ma_slow", params["ma_slow"])
        else:
            cfg.set("strategy.ma_slow", params["ma_slow"])
            cfg.set("strategy.ma_fast", params["ma_fast"])
        cfg.set("strategy.stop_atr", params["stop_atr"])
        cfg.set("strategy.target_atr", params["target_atr"])
        applied = True
    out = {"ts": now_ms(), "mercado": market, "periodos": [{"desde": a, "hasta": b} for a, b in folds],
           "mejor_combinacion": params, "puntaje_seleccion_mediana_usdt": sel_score[best],
           "neto_confirmacion_total_usdt": total(confirm),
           "rejilla": [{"params": dict(zip(("ma_fast", "ma_slow", "stop_atr", "target_atr"), k)),
                        "mediana_seleccion": sel_score[k], "confirmacion": total(v[-1])} for k, v in results.items()],
           "por_simbolo": detail, "aprobados": approved, "parametros_aplicados": applied,
           "conclusion": (f"Aprobados para la cuenta real: {', '.join(approved)}." if approved else
                          "Ningún activo mostró ganancia neta fuera de muestra: la cuenta real NO invertirá hasta la próxima investigación."),
           "aviso": "Evaluación retrospectiva con costos supuestos. No garantiza ganancias futuras."}
    ST.set_(db, "research_result", dumps(out), "investigador")
    ST.audit(db, "investigador", "investigacion_completada", {"aprobados": approved, "params": params, "aplicados": applied})
    return out
