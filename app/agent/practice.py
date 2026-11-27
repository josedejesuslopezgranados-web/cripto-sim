"""Práctica de Deep Learning para Finanzas (protocolo del profesor, capítulos 7 a 11), ejecutada en el proyecto.

Activo de un par cripto con datos DIARIOS (≥ 1,500 observaciones válidas), objetivo y_t = P_{t+1}/P_t − 1,
20 rezagos, partición 70/15/15 por fecha objetivo, escaladores ajustados solo con TR, selección con VA y una
sola evaluación en TE. Todo en CPU local (numpy): el alumno decidió no usar Google Colab, así que NO hay
evidencia de GPU T4 y ese apartado de la rúbrica queda pendiente (se declara en el resultado).

Salidas en data/practica/<SIMBOLO>_<fecha>/: experimentos.csv, predicciones_TE.csv, prediccion_futura.csv,
simulacion.csv, datos_originales.csv, datos_procesados.csv, bitacora.csv, resultados.json, y el modelo
aprobado exportado con su contrato y escalador a data/agente_modelos/<SIMBOLO>/ para que lo use el agente.
"""
from __future__ import annotations

import csv
import hashlib
import json
import platform
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from . import model as M
from .data import DAY_MS, AgentDataError, audit_daily, day_str
from .lstm import LSTMReg, check_shape

SEEDS = [42, 7, 2024]
MLP_CONFIGS = [([32, 16], 1e-3), ([64, 32], 1e-3), ([32, 16], 3e-4)]  # solo cambian neuronas o tasa de aprendizaje
LSTM_CONFIGS = [(16, 1e-3), (32, 1e-3), (16, 3e-4)]
CAPITAL, COST = 100_000.0, 0.001  # reglas de simulación de la práctica (sección 9)
PRACTICE_VERSION = 2  # sube cuando cambia el procedimiento: el agente repite la práctica automáticamente


class Practice:
    def __init__(self, velas: list[dict], auditoria: dict, symbol: str, source: str, out_root: Path, progress=None, quick: bool = False):
        self.v, self.aud, self.sym, self.src = velas, auditoria, symbol, source
        self.out = Path(out_root) / f"{symbol}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"
        self.out.mkdir(parents=True, exist_ok=True)
        self.prog = progress or (lambda m: None)
        self.quick = quick  # solo pruebas automáticas: menos épocas
        self.exps: list[dict] = []
        self.log: list[dict] = []
        self.R: dict = {}

    # ------------------------------------------------------------ utilidades
    def bit(self, etapa, error, causa, accion, verificacion):
        self.log.append({"fecha": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), "etapa": etapa, "error": error, "causa": causa,
                         "accion_correctiva": accion, "verificacion": verificacion})

    def exp(self, cap, modelo, version, config, semilla, t0, mtr, mva, extra=None):
        self.exps.append({"id": len(self.exps) + 1, "capitulo": cap, "modelo": modelo, "variables": version, "configuracion": config, "semilla": semilla,
                          "dispositivo": self.device, "segundos": round(time.time() - t0, 3),
                          "mae_tr": mtr["mae"] if mtr else None, "rmse_tr": mtr["rmse"] if mtr else None,
                          "mae_va": mva["mae"] if mva else None, "rmse_va": mva["rmse"] if mva else None,
                          "dir_va": mva.get("precision_direccional") if mva else None, **(extra or {})})

    @staticmethod
    def write_csv(path: Path, rows: list[dict]):
        with open(path, "w", newline="", encoding="utf-8") as fh:
            if not rows:
                fh.write("")
                return
            keys = list(dict.fromkeys(k for r in rows for k in r))
            w = csv.DictWriter(fh, fieldnames=keys)
            w.writeheader()
            w.writerows(rows)

    def seq_scaler(self, S, rows):
        flat = S[rows].reshape(-1, S.shape[2])
        return flat.mean(0), flat.std(0) + 1e-12

    def fit_net(self, kind, cfg, fb, tr, va, seed, version):
        """Entrena una red con su escalador ajustado SOLO con las filas tr. Devuelve (modelo, predictor, info)."""
        ep = 40 if self.quick else 400
        ys = float(np.std(fb["y"][tr])) or 1.0
        if kind == "mlp":
            sc = M.Scaler().fit(fb["X"][tr])
            hid, lr = cfg
            m = M.RegMLP([fb["X"].shape[1], *hid, 1], seed=seed)
            info = m.fit(sc.transform(fb["X"][tr]), fb["y"][tr], sc.transform(fb["X"][va]), fb["y"][va], epochs=ep, lr=lr, seed=seed, y_scale=ys, patience=25)
            pred = lambda rows: m.predict(sc.transform(fb["X"][rows]))
            info.update({"capas": [fb["X"].shape[1], *hid, 1], "parametros": m.n_params(), "optimizador": "Adam", "tasa_aprendizaje": lr, "lote": 64,
                         "epocas_max": ep, "perdida": "MSE", "activacion": "ReLU", "escalador": sc})
            return m, pred, info
        units, lr = cfg
        mean, std = self.seq_scaler(fb["S"], tr)
        f = lambda rows: (fb["S"][rows] - mean) / std
        check_shape(f(tr), M.WINDOW, fb["S"].shape[2])
        m = LSTMReg(fb["S"].shape[2], units, seed=seed)
        info = m.fit(f(tr), fb["y"][tr], f(va), fb["y"][va], epochs=ep, lr=lr, seed=seed, y_scale=ys, patience=20)
        pred = lambda rows: m.predict(f(rows))
        info.update({"capas": f"LSTM({units}) → Densa(1)", "forma_entrada": f"(ejemplos, {M.WINDOW}, {fb['S'].shape[2]})", "parametros": m.n_params(),
                     "optimizador": "Adam", "tasa_aprendizaje": lr, "lote": 64, "epocas_max": ep, "perdida": "MSE", "escalador_seq": (mean, std)})
        return m, pred, info

    # ------------------------------------------------------------ ejecución completa
    def run(self) -> dict:
        t_start = time.time()
        self.device = f"CPU local ({platform.processor() or platform.machine()}) · numpy {np.__version__} · Python {sys.version.split()[0]}"
        R = self.R
        R["t4"] = {"utilizada": False, "puntaje_rubrica": "0/10 (máximo posible 90/100)",
                   "nota": "El alumno decidió no usar Google Colab: los modelos profundos se entrenaron en la CPU local. No hay evidencia de NVIDIA T4."}
        R["dispositivo"] = self.device
        R["semillas"] = SEEDS
        # ---------------------------------------------------- datos y auditoría
        self.prog("auditoría de datos")
        if len(self.v) < 1500:
            raise M.ModelError(f"Hay {len(self.v)} observaciones válidas y el protocolo exige al menos 1,500 (descarga más días o elige otro activo)")
        self.write_csv(self.out / "datos_originales.csv", [{k: x[k] for k in ("fecha", "open", "high", "low", "close", "volume")} for x in self.v])
        c = np.array([x["close"] for x in self.v])
        r = c[1:] / c[:-1] - 1
        z = (r - r.mean()) / r.std()
        R["ficha"] = {"activo": self.sym, "mercado": "criptomonedas (par spot)", "moneda_base": self.sym[:-4], "moneda_cotizada": self.sym[-4:],
                      "plataforma": self.aud["fuente"], "zona_horaria": self.aud["zona_horaria"], "calendario": "continuo (7 días)",
                      "frecuencia": "diaria", "periodo": [self.aud["desde"], self.aud["hasta"]], "descarga_utc": self.aud["descargado_utc"],
                      "ajustes": self.aud["ajustes"], "observaciones": len(self.v)}
        R["auditoria"] = {**self.aud, "extremos_abs_z_gt_5": [{"fecha": self.v[i + 1]["fecha"], "rendimiento": float(r[i])} for i in np.where(np.abs(z) > 5)[0]][:30],
                          "volumen_inventado": False, "relleno_de_dias": False}
        # ---------------------------------------------------- capítulo 7
        self.prog("capítulo 7: objetivo, partición y referencias")
        fbA = M.build_features(self.v, with_indicators=False)
        fbB = M.build_features(self.v, with_indicators=True)
        common = fbB["valid_x"] & fbB["valid_y"] & fbA["valid_x"]
        fbA["valid_x"], fbB["valid_x"] = common.copy(), common.copy()  # mismo periodo evaluable para ambas versiones
        sp = M.split_by_target(fbB)
        I = sp["idx"]
        TR, VA, TE = I["TR"], I["VA"], I["TE"]
        R["particion"] = sp["info"]
        i0 = int(VA[0])
        R["control_aprendizaje"] = {"fechas_entrada": [fbA["fechas"][i0 - 20], fbA["fechas"][i0]], "fecha_emision": fbA["fechas"][i0],
                                    "fecha_objetivo": fbA["fechas"][i0 + 1],
                                    "explicacion": "Las 20 entradas son rendimientos que terminan en la fecha de emisión (cierre conocido en t); "
                                                   "el objetivo usa el cierre de t+1, que todavía no existe al predecir."}
        self.write_csv(self.out / "datos_procesados.csv", [{"fecha_emision": fbB["fechas"][i], "fecha_objetivo": fbB["fechas"][i + 1], "conjunto": k,
                                                             **{n: float(fbB["X"][i, j]) for j, n in enumerate(fbB["names"])}, "objetivo": float(fbB["y"][i])}
                                                            for k, rows in I.items() for i in rows])
        yTR, yVA = fbA["y"][TR], fbA["y"][VA]
        t0 = time.time()
        self.exp(7, "cero", "rezagos", "rendimiento = 0", "-", t0, M.metrics(yTR, np.zeros_like(yTR)), M.metrics(yVA, np.zeros_like(yVA)))
        scA = M.Scaler().fit(fbA["X"][TR])
        lin = M.LinearModel().fit(scA.transform(fbA["X"][TR]), yTR)
        self.exp(7, "lineal", "rezagos", "MCO, 20 rezagos", "-", t0, M.metrics(yTR, lin.predict(scA.transform(fbA["X"][TR]))), M.metrics(yVA, lin.predict(scA.transform(fbA["X"][VA]))))
        vol20 = fbB["vol"]
        R["cap7"] = {"referencias": self.exps[:2], "series": {"fechas": fbA["fechas"][::5], "precio": c[::5].tolist(), "vol20": [None if not np.isfinite(x) else float(x) for x in vol20[::5]]},
                     "hipotesis": "La distancia del cierre respecto de su SMA de 20 días aporta información para pronosticar el rendimiento del día siguiente "
                                  "(se verifica en el capítulo 11 comparando MAE y RMSE de VA con y sin el indicador).",
                     "pregunta": "¿Qué tendría que mejorar el modelo profundo frente a pronosticar cero? Reducir el RMSE de VA del pronóstico cero de forma consistente."}
        # ---------------------------------------------------- capítulo 8
        self.prog("capítulo 8: MLP y LSTM (3 configuraciones cada una)")
        best = {}
        for kind, cfgs in (("mlp", MLP_CONFIGS), ("lstm", LSTM_CONFIGS)):
            res = []
            for cfg in cfgs:
                t0 = time.time()
                m, pred, info = self.fit_net(kind, cfg, fbA, TR, VA, SEEDS[0], "rezagos")
                mtr, mva = M.metrics(yTR, pred(TR)), M.metrics(yVA, pred(VA))
                cname = f"{'-'.join(map(str, cfg[0]))} lr={cfg[1]}" if kind == "mlp" else f"{cfg[0]} unidades lr={cfg[1]}"
                self.exp(8, kind, "rezagos", cname, SEEDS[0], t0, mtr, mva, {"parametros": info["parametros"], "mejor_epoca": info["mejor_epoca"]})
                res.append({"cfg": cfg, "nombre": cname, "va": mva["rmse"], "tr": mtr["rmse"], "curva": info["historial"], "info": {k: v for k, v in info.items() if k not in ("historial", "escalador", "escalador_seq")}})
                self.prog(f"capítulo 8: {kind} {cname} RMSE VA {mva['rmse']:.5f}")
            b = min(res, key=lambda x: x["va"])
            seeds = []
            for s in SEEDS:
                t0 = time.time()
                m, pred, info = self.fit_net(kind, b["cfg"], fbA, TR, VA, s, "rezagos")
                mva = M.metrics(yVA, pred(VA))
                seeds.append(mva["rmse"])
                if s != SEEDS[0]:
                    self.exp(8, kind, "rezagos", b["nombre"] + " (repetición)", s, t0, M.metrics(yTR, pred(TR)), mva)
            best[kind] = {"config": b["cfg"], "nombre": b["nombre"], "rmse_va_semillas": seeds, "media": float(np.mean(seeds)), "desv": float(np.std(seeds, ddof=1)),
                          "configuraciones": [{k: v for k, v in x.items() if k != "cfg"} for x in res]}
        lin_va = self.exps[1]["rmse_va"]
        R["cap8"] = {"mejores": best, "lineal_rmse_va": lin_va, "cero_rmse_va": self.exps[0]["rmse_va"],
                     "sobreajuste": {k: ("la pérdida de TR siguió bajando mientras la de VA dejó de mejorar: la parada temprana restauró la mejor época"
                                         if min(x["tr"] for x in v["configuraciones"]) < min(x["va"] for x in v["configuraciones"]) else "sin señales claras de sobreajuste")
                                     for k, v in best.items()}}
        # ---------------------------------------------------- capítulo 9
        self.prog("capítulo 9: ventanas expansivas y umbrales")
        blocks = np.array_split(TR, 4)
        windows = []
        net_kind = min(best, key=lambda k: best[k]["media"])
        for k in range(1, 4):
            tr_k, ev_k = np.concatenate(blocks[:k]), blocks[k]
            sc_k = M.Scaler().fit(fbA["X"][tr_k])  # transformaciones reajustadas solo con ese entrenamiento
            lin_k = M.LinearModel().fit(sc_k.transform(fbA["X"][tr_k]), fbA["y"][tr_k])
            inner = tr_k[: int(len(tr_k) * 0.85)], tr_k[int(len(tr_k) * 0.85):]
            _, pred_k, _ = self.fit_net(net_kind, best[net_kind]["config"], fbA, inner[0], inner[1], SEEDS[0], "rezagos")
            y_ev = fbA["y"][ev_k]
            windows.append({"ventana": k, "entrena": [fbA["fechas"][tr_k[0] + 1], fbA["fechas"][tr_k[-1] + 1]], "evalua": [fbA["fechas"][ev_k[0] + 1], fbA["fechas"][ev_k[-1] + 1]],
                            "cero": M.metrics(y_ev, np.zeros_like(y_ev)), "lineal": M.metrics(y_ev, lin_k.predict(sc_k.transform(fbA["X"][ev_k]))),
                            net_kind: M.metrics(y_ev, pred_k(ev_k))})
        R["cap9"] = {"ventanas_expansivas": windows, "red_evaluada": net_kind,
                     "diferenciacion_fraccionaria": "Busca volver estacionaria una serie (p. ej. el precio) conservando parte de su memoria con un orden de "
                                                    "diferenciación no entero. Aquí las entradas ya son rendimientos (diferencia de orden 1 del logaritmo, "
                                                    "aproximadamente), que son casi estacionarios; aplicarla al precio sería una ampliación opcional y no se implementó."}
        # ---------------------------------------------------- capítulo 11 (indicadores) y selección final con VA
        self.prog("capítulo 11: indicadores y filtro técnico")
        cands = {}
        for version, fb in (("rezagos", fbA), ("rezagos+indicadores", fbB)):
            sc = M.Scaler().fit(fb["X"][TR])
            lm = M.LinearModel().fit(sc.transform(fb["X"][TR]), fb["y"][TR])
            cands[("lineal", version)] = {"pred": (lambda rows, lm=lm, sc=sc, fb=fb: lm.predict(sc.transform(fb["X"][rows]))), "obj": lm, "sc": sc, "fb": fb}
            for kind in ("mlp", "lstm"):
                t0 = time.time()
                m, pred, info = self.fit_net(kind, best[kind]["config"], fb, TR, VA, SEEDS[0], version)
                cands[(kind, version)] = {"pred": pred, "obj": m, "info": info, "fb": fb}
                if version != "rezagos":
                    self.exp(11, kind, version, best[kind]["nombre"], SEEDS[0], t0, M.metrics(fb["y"][TR], pred(TR)), M.metrics(fb["y"][VA], pred(VA)))
            if version != "rezagos":
                self.exp(11, "lineal", version, "MCO", "-", time.time(), M.metrics(fb["y"][TR], cands[("lineal", version)]["pred"](TR)), M.metrics(fb["y"][VA], cands[("lineal", version)]["pred"](VA)))
        cands[("cero", "rezagos")] = {"pred": lambda rows: np.zeros(len(rows)), "obj": None, "fb": fbA}
        va_tab = []
        for (kind, version), cd in cands.items():
            p = cd["pred"](VA)
            mm = M.metrics(fbA["y"][VA], p)
            near_const = float(np.std(p)) < 0.05 * float(np.std(fbA["y"][VA])) and kind != "cero"
            va_tab.append({"modelo": kind, "variables": version, "mae_va": mm["mae"], "rmse_va": mm["rmse"], "dir_va": mm["precision_direccional"], "casi_constante": near_const})
        R["cap11"] = {"comparacion_variables": va_tab}
        corr = np.corrcoef(fbB["X"][TR].T)
        names = fbB["names"]
        R["cap11"]["redundancia"] = sorted([{"a": names[i], "b": names[j], "corr": float(corr[i, j])} for i in range(len(names)) for j in range(i + 1, len(names))
                                            if abs(corr[i, j]) > 0.5], key=lambda d: -abs(d["corr"]))[:10]
        R["cap11"]["indicadores"] = [
            {"nombre": "dist_sma20", "representa": "separación del cierre respecto de su promedio de 20 días", "ventana": 20, "formula": "cierre_t / SMA20_t − 1",
             "primera_fecha_valida": fbB["fechas"][int(np.where(np.isfinite(fbB["dist"]))[0][0])]},
            {"nombre": "vol20", "representa": "variabilidad reciente", "ventana": 20, "formula": "desviación estándar muestral (ddof=1) de los últimos 20 rendimientos diarios, sin anualizar",
             "primera_fecha_valida": fbB["fechas"][int(np.where(np.isfinite(fbB["vol"]))[0][0])]}]
        # El pronóstico cero es la REFERENCIA del capítulo 7: nunca supera un umbral positivo, así que no genera
        # señales. La selección final con VA se hace entre los modelos que sí pueden operar (lineal, MLP, LSTM) y
        # la comparación contra el pronóstico cero se informa en la respuesta a la pregunta de investigación.
        sel = min([d for d in va_tab if d["modelo"] != "cero"], key=lambda d: d["rmse_va"])
        best_overall = min(va_tab, key=lambda d: d["rmse_va"])
        R["cap11"]["mejor_en_va_incluyendo_cero"] = best_overall
        key = (sel["modelo"], sel["variables"])
        chosen = cands[key]
        f_va = chosen["pred"](VA)
        # C: estrategia solo con el pronóstico · D: la misma con filtro SMA20 — umbral δ elegido en VA para cada una
        strat = {}
        for name, filt in (("C_solo_pronostico", False), ("D_con_filtro_sma20", True)):
            tabla = []
            for d in M.DELTAS:
                s = M.simulate(fbB, VA, f_va, d, CAPITAL, COST, use_filter=filt)
                tabla.append({"delta": d, "rendimiento_neto_pct": s["rendimiento_neto_pct"], "max_drawdown_pct": s["max_drawdown_pct"], "operaciones": s["operaciones"]})
            b = max(tabla, key=lambda x: (round(x["rendimiento_neto_pct"], 9), x["max_drawdown_pct"]))
            strat[name] = {"filtro": filt, "delta": b["delta"], "tabla": tabla, "va": b}
        rule = max(strat, key=lambda k: (round(strat[k]["va"]["rendimiento_neto_pct"], 9), strat[k]["va"]["max_drawdown_pct"]))
        R["cap11"]["estrategias_va"] = strat
        frozen = {"modelo": sel["modelo"], "variables": sel["variables"], "regla": rule, "delta": strat[rule]["delta"], "filtro_sma20": strat[rule]["filtro"],
                  "config": best.get(sel["modelo"], {}).get("nombre", "MCO" if sel["modelo"] == "lineal" else "-")}
        frozen["hash"] = hashlib.sha256(json.dumps(frozen, sort_keys=True).encode()).hexdigest()[:12]
        R["configuracion_congelada"] = frozen
        self.bit("selección", "—", "configuración elegida solo con VA", f"congelada antes de abrir TE (hash {frozen['hash']})", "TE no intervino en ninguna decisión")
        # ---------------------------------------------------- controles antes de TE
        fbF = chosen["fb"]
        allp = chosen["pred"](np.concatenate([TR, VA, TE]))
        assert np.all(np.isfinite(allp)), "predicciones no finitas"
        assert fbF["fechas"][TR[-1] + 1] < fbF["fechas"][VA[0] + 1] < fbF["fechas"][TE[0] + 1]
        R["controles_antes_de_TE"] = {"datos_y_predicciones_finitas": True, "fechas_y_objetivos_alineados": True, "transformaciones_con_TR": True,
                                      "configuracion_congelada": frozen["hash"], "evidencia_T4": False}
        # ---------------------------------------------------- TE (una sola vez)
        self.prog("evaluación final en TE (una sola vez)")
        f_te = chosen["pred"](TE)
        y_te = fbF["y"][TE]
        finals = {"cero": np.zeros(len(TE)), "lineal": cands[("lineal", sel["variables"])]["pred"](TE)}
        finals[f"{sel['modelo']} ({sel['variables']}) — elegido"] = f_te
        R["metricas_finales"] = {name: {"TR": M.metrics(fbF["y"][TR], (np.zeros(len(TR)) if name == "cero" else (cands[("lineal", sel["variables"])]["pred"](TR) if name == "lineal" else chosen["pred"](TR)))),
                                        "VA": M.metrics(fbF["y"][VA], (np.zeros(len(VA)) if name == "cero" else (cands[("lineal", sel["variables"])]["pred"](VA) if name == "lineal" else f_va))),
                                        "TE": M.metrics(y_te, p)} for name, p in finals.items()}
        R["metricas_finales"]["comprar y mantener"] = "no aplica (no tiene MAE ni RMSE)"
        sim = M.simulate(fbB, TE, f_te, frozen["delta"], CAPITAL, COST, use_filter=frozen["filtro_sma20"])
        bh = M.buy_and_hold(fbB, TE, CAPITAL, COST)
        strip = lambda s: {k: v for k, v in s.items() if k not in ("filas", "operaciones_detalle", "curva")}
        R["simulacion_TE"] = {"estrategia": strip(sim), "comprar_y_mantener": strip(bh), "efectivo": {"rendimiento_neto_pct": 0.0, "max_drawdown_pct": 0.0, "operaciones": 0},
                              "curvas": {"estrategia": sim["curva"], "comprar_y_mantener": bh["curva"], "fechas": [r_["fecha"] for r_ in sim["filas"]]},
                              "supuestos": "capital 100,000 USDT; 100 % o 0 %; sin corto ni apalancamiento; señal al cierre de t, ejecución a la apertura de t+1; "
                                           "0.10 % por compra y por venta; patrimonio al cierre; liquidación final al último cierre con costo"}
        self.write_csv(self.out / "simulacion.csv", [{"fecha": x["fecha"], "precio_ejecucion": x["precio_ejecucion"], "senal": x["senal"], "posicion": x["posicion"],
                                                      "efectivo": x["efectivo"], "costos": x["costos_acumulados"], "patrimonio": x["patrimonio"]} for x in sim["filas"]])
        sig_te = [bool(f_te[k] > frozen["delta"] and (fbB["close"][i] > fbB["sma20"][i] if frozen["filtro_sma20"] else True)) for k, i in enumerate(TE)]
        self.write_csv(self.out / "predicciones_TE.csv", [{"fecha_emision": fbF["fechas"][i], "fecha_objetivo": fbF["fechas"][i + 1], "real": float(y_te[k]),
                                                           "estimado": float(f_te[k]), "error": float(f_te[k] - y_te[k]), "senal": "comprar" if sig_te[k] else "efectivo"}
                                                          for k, i in enumerate(TE)])
        # ---------------------------------------------------- pronóstico futuro
        last = len(self.v) - 1
        if fbF["valid_x"][last] or (np.all(np.isfinite(fbF["X"][last])) and np.all(np.isfinite(fbF["S"][last]))):
            fut = float(chosen["pred"](np.array([last]))[0])
            fsig = fut > frozen["delta"] and (fbB["close"][last] > fbB["sma20"][last] if frozen["filtro_sma20"] else True)
            R["pronostico_futuro"] = {"fecha_corte": fbF["fechas"][last], "proximo_periodo": day_str(self.v[last]["open_time"] + DAY_MS),
                                      "rendimiento_estimado": fut, "senal": "comprar" if fsig else "efectivo", "real": None}
        else:
            R["pronostico_futuro"] = {"error": "la última vela no tiene ventana completa"}
        self.write_csv(self.out / "prediccion_futura.csv", [{**{k: v for k, v in R["pronostico_futuro"].items() if k != "real"}, "real": ""}])
        # ---------------------------------------------------- capítulo 10: entorno del agente y transición manual
        k = 0
        i = int(TE[k])
        cash, pos = CAPITAL, 0.0
        fc = float(f_te[k])
        act = "comprar" if sig_te[k] else "mantener en efectivo"
        px = fbB["open"][i + 1]
        if sig_te[k]:
            fee = cash * COST / (1 + COST)
            pos, cash = (cash - fee) / px, 0.0
        new_eq = cash + pos * fbB["close"][i + 1]
        R["cap10"] = {"estado": {"rendimientos_recientes": [float(x) for x in fbA["X"][i][:5]], "pronostico": fc, "volatilidad20": float(fbB["vol"][i]), "efectivo": CAPITAL, "posicion": 0.0},
                      "acciones": ["comprar (si está en efectivo)", "mantener (posición o efectivo)", "vender una posición existente"],
                      "restricciones": "sin apalancamiento, sin posiciones negativas, sin compras mayores al efectivo disponible",
                      "recompensa": "cambio del patrimonio después de costos, calculado al cierre del día de ejecución (t+1)",
                      "transicion_manual": {"fecha_emision": fbB["fechas"][i], "accion": act, "ejecucion": f"apertura de {fbB['fechas'][i + 1]} a {px:.2f}",
                                            "recompensa": float(new_eq - CAPITAL), "nuevo_estado": {"efectivo": float(cash), "posicion": float(pos), "patrimonio": float(new_eq)}},
                      "conceptos": {"pronostico": "estimación del rendimiento de t+1", "senal": "instrucción derivada de una regla (pronóstico > δ y filtro)",
                                    "politica_aprendida": "regla que asigna acciones a estados aprendida maximizando recompensas (p. ej. DQN); aquí aún no se entrena",
                                    "exploracion": "probar acciones no óptimas (ε-greedy) para descubrir mejores", "memoria": "repetición de experiencias (s, a, r, s') para entrenar sin correlación",
                                    "red_objetivo": "copia retrasada de la red Q que estabiliza el objetivo; DDQN separa selección y evaluación de la acción",
                                    "riesgo_del_simulador": "el agente podría explotar un error (p. ej. ejecutar al cierre ya conocido); se evita ejecutando en t+1 y cobrando costos"}}
        # ---------------------------------------------------- cuatro fallos provocados (copias pequeñas)
        self.prog("fallos provocados")
        small = [[x["open_time"], x["open"], x["high"], x["low"], x["close"], x["volume"]] for x in self.v[:40]]
        fallos = []
        try:
            audit_daily(self.sym, [], self.v[-1]["open_time"] + 2 * 86_400_000, self.src)
        except AgentDataError as e:
            fallos.append({"fallo": "conjunto vacío", "mensaje": str(e), "respuesta": "flujo detenido antes de construir ventanas"})
        d = audit_daily(self.sym, small + [small[5]], self.v[-1]["open_time"] + 2 * 86_400_000, self.src)
        fallos.append({"fallo": "fecha duplicada", "mensaje": f"{d['auditoria']['duplicadas_eliminadas']} fila(s) duplicada(s)", "respuesta": "se conserva la primera aparición; índice único y orden verificados"})
        bad = [list(x) for x in small]
        bad[7][4] = "-1"
        d = audit_daily(self.sym, bad, self.v[-1]["open_time"] + 2 * 86_400_000, self.src)
        fallos.append({"fallo": "valor no válido", "mensaje": f"fechas descartadas: {d['auditoria']['invalidas_descartadas']}", "respuesta": "se descarta la fila sin usar información futura; no se rellena"})
        try:
            check_shape(fbB["S"][TR][:, :10, :], M.WINDOW, fbB["S"].shape[2])
        except M.ModelError as e:
            fallos.append({"fallo": "dimensiones incorrectas", "mensaje": str(e), "respuesta": "entrenamiento detenido antes de empezar"})
        for f_ in fallos:
            self.bit("pruebas controladas", f_["fallo"], f_["mensaje"], f_["respuesta"], "datos originales intactos (se usaron copias pequeñas)")
        R["fallos_provocados"] = fallos
        # ---------------------------------------------------- exportar el modelo aprobado para el agente
        R["exportacion"] = self.export(sel, chosen, frozen)
        # ---------------------------------------------------- archivos
        self.write_csv(self.out / "experimentos.csv", self.exps)
        self.write_csv(self.out / "bitacora.csv", self.log)
        R["experimentos"] = self.exps
        R["bitacora"] = self.log
        R["respuesta_pregunta"] = self.answer(R)
        R["segundos"] = round(time.time() - t_start, 1)
        R["carpeta"] = str(self.out)
        (self.out / "resultados.json").write_text(json.dumps(R, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
        with zipfile.ZipFile(self.out.with_suffix(".zip"), "w", zipfile.ZIP_DEFLATED) as zf:
            for f in self.out.iterdir():
                zf.write(f, f.name)
        R["zip"] = str(self.out.with_suffix(".zip"))
        return R

    def export(self, sel, chosen, frozen) -> dict:
        d = M.models_dir(Path(self.out).parent.parent, self.sym)
        d.mkdir(parents=True, exist_ok=True)
        ci = sel["variables"] != "rezagos"
        kind, obj = sel["modelo"], chosen["obj"]
        arrays, contract = {}, {"version_contrato": M.CONTRACT_VERSION, "simbolo": self.sym, "frecuencia": "1d", "ventana": M.WINDOW, "con_indicadores": ci,
                                 "variables": chosen["fb"]["names"], "umbral": frozen["delta"], "filtro_sma20": frozen["filtro_sma20"], "pesos": "pesos.npz",
                                 "dispositivo": self.device, "version_modelo": f"practica-{frozen['hash']}", "configuracion": frozen,
                                 "escala_objetivo": 1.0, "origen": "práctica cap. 7–11 ejecutada en el proyecto (CPU local)",
                                 "version_practica": PRACTICE_VERSION}
        if kind == "lstm":
            mean, std = chosen["info"]["escalador_seq"]
            arrays.update({"lstm_k": obj.K, "lstm_rk": obj.R, "lstm_b": obj.b, "d0_W": obj.Wd, "d0_b": obj.bd})
            contract.update({"tipo": "lstm", "lstm": {"kernel": "lstm_k", "recurrent": "lstm_rk", "bias": "lstm_b"},
                             "densas": [{"W": "d0_W", "b": "d0_b", "activacion": "linear"}], "escalador_secuencia": {"media": mean.tolist(), "desv": std.tolist()}})
        else:
            sc = chosen.get("sc") or chosen.get("info", {}).get("escalador") or M.Scaler().fit(chosen["fb"]["X"][np.where(chosen["fb"]["valid_x"])[0]])
            n_in = chosen["fb"]["X"].shape[1]
            if kind == "mlp":
                dens = []
                for k_, (W, b) in enumerate(zip(obj.W, obj.b)):
                    arrays[f"d{k_}_W"], arrays[f"d{k_}_b"] = W, b
                    dens.append({"W": f"d{k_}_W", "b": f"d{k_}_b", "activacion": "relu" if k_ < len(obj.W) - 1 else "linear"})
            elif kind == "lineal":
                arrays["d0_W"], arrays["d0_b"] = obj.w[:-1].reshape(-1, 1), obj.w[-1:].copy()
                dens = [{"W": "d0_W", "b": "d0_b", "activacion": "linear"}]
            else:  # cero
                arrays["d0_W"], arrays["d0_b"] = np.zeros((n_in, 1)), np.zeros(1)
                dens = [{"W": "d0_W", "b": "d0_b", "activacion": "linear"}]
            contract.update({"tipo": kind, "densas": dens, "escalador": {"media": sc.mean.tolist(), "desv": sc.std.tolist()}})
        np.savez(d / "pesos.npz", **arrays)
        (d / "contrato.json").write_text(json.dumps(contract, ensure_ascii=False, indent=1), encoding="utf-8")
        # verificación: el modelo exportado reproduce las predicciones
        c2, em = M.load_exported(Path(self.out).parent.parent, self.sym)
        rows = np.where(chosen["fb"]["valid_x"])[0][-50:]
        full = M.build_features(self.v, with_indicators=True)
        diff = float(np.max(np.abs(M.predict_rows(em, None, full, rows, c2) - chosen["pred"](rows))))
        if not diff < 1e-6:
            raise M.ModelError(f"El modelo exportado no reproduce las predicciones (diferencia {diff})")
        for f in ("contrato.json", "pesos.npz"):
            (self.out / f).write_bytes((d / f).read_bytes())
        self.bit("exportación", "—", "modelo aprobado guardado con contrato y escalador", f"{d}", f"predicciones reproducidas (diferencia máx. {diff:.2e})")
        return {"carpeta": str(d), "tipo": kind, "con_indicadores": ci, "diferencia_max": diff}

    @staticmethod
    def answer(R) -> dict:
        fm = R["metricas_finales"]
        name = next(k for k in fm if k.endswith("elegido"))
        te, lin, zero = fm[name]["TE"], fm["lineal"]["TE"], fm["cero"]["TE"]
        sim, bh = R["simulacion_TE"]["estrategia"], R["simulacion_TE"]["comprar_y_mantener"]
        deep = R["configuracion_congelada"]["modelo"] in ("mlp", "lstm")
        return {"modelo_elegido": name, "es_profundo": deep,
                "reduce_error_vs_lineal": te["rmse"] < lin["rmse"], "reduce_error_vs_cero": te["rmse"] < zero["rmse"],
                "rentabilidad_neta_TE_pct": sim["rendimiento_neto_pct"], "comprar_y_mantener_TE_pct": bh["rendimiento_neto_pct"],
                "supera_20_pct": sim["rendimiento_neto_pct"] >= 20,
                "supera_a_cero_en_va": R["cap11"]["mejor_en_va_incluyendo_cero"]["modelo"] != "cero",
                "conclusion": (f"En TE el modelo elegido ({name}) tuvo RMSE {te['rmse']:.5f} frente a {lin['rmse']:.5f} de la regresión lineal y "
                               f"{zero['rmse']:.5f} del pronóstico cero. La estrategia rindió {sim['rendimiento_neto_pct']:.2f} % neto después de costos "
                               f"(comprar y mantener: {bh['rendimiento_neto_pct']:.2f} %). "
                               + ("" if R["cap11"]["mejor_en_va_incluyendo_cero"]["modelo"] != "cero" else
                                  "En VA ningún modelo redujo el error del pronóstico cero (resultado habitual con rendimientos diarios); se eligió el mejor modelo que sí genera señales. ")
                               + ("El modelo profundo redujo el error frente a la regresión lineal." if deep and te["rmse"] < lin["rmse"] else
                                  "El modelo profundo NO superó a la regresión lineal en este activo y periodo." if deep else
                                  "La selección con VA no eligió un modelo profundo: no aportó sobre la referencia sencilla.")
                               + ("" if sim["rendimiento_neto_pct"] >= 20 else " No se alcanzó el +20 % de rentabilidad; se informa el resultado real sin ajustarlo con TE."))}
