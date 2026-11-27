"""Entrenamiento por lotes, versiones reproducibles y comparación con el modelo vigente.

Separación cronológica con embargo:
  entrenamiento: t + H*iv <  t1          (la etiqueta termina antes de empezar validación)
  validación:    t >= t1 y t + H*iv < t2  (early stopping y calibración Platt)
  prueba:        t >= t2                  (reservada: solo se mira al final; no ajusta nada)
El estandarizador se ajusta SOLO con entrenamiento. Los calibradores SOLO con validación.

Criterios de promoción (todos obligatorios, ninguno automático):
  C1  muestras de prueba >= promotion_min_test_samples
  C2  log-loss de prueba del candidato mejora a la tasa base al menos promotion_min_logloss_improvement
  C3  si hay modelo vigente: mismo evento (horizonte, umbral, intervalo, versión de variables) y su
      periodo de ajuste termina antes de la prueba del candidato (si se solapa, no hay evidencia)
  C4  si hay modelo vigente: log-loss del candidato <= log-loss del vigente * (1 - mejora mínima)
  C5  la red no es peor que la referencia logística en prueba (si no, no aporta sobre lo simple)
El resultado de trading simulado en prueba se informa, pero no basta: precisión no es rentabilidad.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import numpy as np

from . import backtest as BT
from . import features as F
from .nn import MLP, MODEL_LABELS, NeuralModel, fit_platt, metric_block, _sig
from .strategy import NeuralPolicy, RulesPolicy
from .util import dumps, interval_ms, now_ms


class TrainingError(Exception):
    pass


def scope_symbols(cfg, scope: str) -> tuple[str, list[str]]:
    """scope = 'spot' | 'futures' | 'spot:BTCUSDT' | 'futures:BTC_USDT'."""
    market, _, sym = scope.partition(":")
    if market not in ("spot", "futures"):
        raise TrainingError(f"Ámbito inválido: {scope}")
    syms = [sym] if sym else list(cfg.get(f"collector.{market}_symbols"))
    return market, syms


def load_arrays(db, market: str, symbols: list[str], interval: str, end_ms: int | None = None) -> dict:
    out = {}
    for s in symbols:
        q = "SELECT open_time,open,high,low,close,volume,trades,taker_buy,source FROM candles WHERE market=? AND symbol=? AND interval=?"
        p = [market, s, interval]
        if end_ms:
            q += " AND open_time<=?"
            p.append(end_ms)
        rows = db.query(q + " ORDER BY open_time", p)
        if rows:
            a = F.rows_to_arrays(rows)
            a["source"] = np.array([r["source"] for r in rows])
            out[s] = a
    return out


def build_dataset(arrs: dict, iv: int, horizon: int, thr: float) -> dict:
    Xs, Yu, Yd, T, S = [], [], [], [], []
    for sym, a in arrs.items():
        X, valid = F.compute(a, iv)
        yu, yd, ok = F.labels(a, iv, horizon, thr)
        m = valid & ok
        Xs.append(X[m]); Yu.append(yu[m]); Yd.append(yd[m])
        T.append(a["open_time"][m]); S.extend([sym] * int(m.sum()))
    if not Xs or sum(len(x) for x in Xs) == 0:
        return {"X": np.zeros((0, len(F.FEATURE_NAMES))), "Y": np.zeros((0, 2)), "t": np.zeros(0, np.int64), "sym": np.array([])}
    X = np.vstack(Xs)
    Y = np.column_stack([np.concatenate(Yu), np.concatenate(Yd)])
    t = np.concatenate(T)
    order = np.argsort(t, kind="mergesort")
    return {"X": X[order], "Y": Y[order], "t": t[order], "sym": np.array(S)[order]}


def chrono_split(t: np.ndarray, iv: int, horizon: int, train_frac: float, val_frac: float):
    ut = np.unique(t)
    if len(ut) < 10:
        raise TrainingError("Muy pocos instantes distintos para separar cronológicamente")
    t1 = int(ut[int(len(ut) * train_frac)])
    t2 = int(ut[int(len(ut) * (train_frac + val_frac))])
    emb = horizon * iv
    tr = t + emb < t1
    va = (t >= t1) & (t + emb < t2)
    te = t >= t2
    return tr, va, te, t1, t2


def data_hash(arrs: dict) -> str:
    h = hashlib.sha256()
    for s in sorted(arrs):
        a = arrs[s]
        h.update(s.encode())
        h.update(np.asarray(a["open_time"], np.int64).tobytes())
        h.update(np.asarray(a["close"], float).round(10).tobytes())
    return h.hexdigest()[:16]


def _fit_model(sizes, Xtr, Ytr, Xva, Yva, mc, progress=None, seed=None, dropout=0.0, label="red"):
    seed = int(mc["seed"]) if seed is None else seed
    mlp = MLP(sizes, seed=seed)
    info = mlp.fit(Xtr, Ytr, Xva, Yva, epochs=int(mc["epochs"]), lr=float(mc["lr"]), l2=float(mc["l2"]),
                   batch=int(mc["batch_size"]), patience=int(mc["patience"]), seed=seed,
                   progress=progress, dropout=dropout, label=label)
    zva = mlp.forward(Xva)
    platt = [fit_platt(zva[:, j], Yva[:, j]) for j in range(2)]
    return mlp, platt, info


def _sk_available() -> bool:
    try:
        import sklearn  # noqa: F401
        return True
    except Exception:
        return False


def _train_zoo(Z, Y, tr, va, mc, meta, mean, std, progress=None) -> tuple[dict, dict]:
    """Entrena cada modelo del zoológico con ENTRENAMIENTO y calibra con VALIDACIÓN.
    Devuelve ({nombre: NeuralModel}, {nombre: info})."""
    import time as _t
    wanted = list(mc.get("zoo") or ["logistica", "red_profunda", "bosque_aleatorio", "gradient_boosting"])
    if "logistica" not in wanted:
        wanted.insert(0, "logistica")  # siempre hay referencia simple
    if "red_profunda" not in wanted:
        wanted.append("red_profunda")  # siempre hay una red para la vista 3D
    seed = int(mc["seed"])
    models, info = {}, {}
    f = Z.shape[1]
    t0 = _t.time()
    if progress:
        progress("entrenando regresión logística")
    lin, lplatt, linfo = _fit_model([f, 2], Z[tr], Y[tr], Z[va], Y[va], mc, label="logística")
    models["logistica"] = NeuralModel([lin], mean, std, lplatt, dict(meta), kind="logistica")
    info["logistica"] = {"segundos": round(_t.time() - t0, 2), "mejor_epoca": linfo["mejor_epoca"],
                         "historial": linfo["historial"][-80:], "parametros": lin.n_params()}
    t0 = _t.time()
    sizes = [f, *[int(h) for h in mc["hidden"]], 2]
    nets, hists = [], []
    k_ens = max(1, int(mc.get("ensemble", 3)))
    for k in range(k_ens):
        if progress:
            progress(f"entrenando red profunda {k + 1}/{k_ens} ({'-'.join(map(str, sizes))})")
        net, _, ninfo = _fit_model(sizes, Z[tr], Y[tr], Z[va], Y[va], mc, progress, seed=seed + 101 * k,
                                   dropout=float(mc.get("dropout", 0.1)), label=f"red {k + 1}/{k_ens}")
        nets.append(net)
        hists.append(ninfo)
    zva = np.mean([n.forward(Z[va]) for n in nets], axis=0)
    eplatt = [fit_platt(zva[:, j], Y[va][:, j]) for j in range(2)]
    z0 = nets[0].forward(Z[va])
    viz = (nets[0], [fit_platt(z0[:, j], Y[va][:, j]) for j in range(2)])
    models["red_profunda"] = NeuralModel(nets, mean, std, eplatt, dict(meta), viz=viz, kind="red_profunda")
    info["red_profunda"] = {"segundos": round(_t.time() - t0, 2), "redes": k_ens, "capas": sizes,
                            "dropout": float(mc.get("dropout", 0.1)), "parametros": sum(n.n_params() for n in nets),
                            "mejor_epoca": [h["mejor_epoca"] for h in hists], "historial": hists[0]["historial"][-80:]}
    if _sk_available():
        from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
        builders = {
            "bosque_aleatorio": lambda: RandomForestClassifier(n_estimators=int(mc.get("rf_trees", 150)), max_depth=8,
                                                               min_samples_leaf=40, max_features="sqrt", n_jobs=-1,
                                                               random_state=seed),
            "gradient_boosting": lambda: HistGradientBoostingClassifier(max_iter=int(mc.get("gb_iter", 200)), learning_rate=0.05,
                                                                        max_leaf_nodes=15, min_samples_leaf=80,
                                                                        l2_regularization=1.0, early_stopping=False,
                                                                        random_state=seed),
        }
        for name in ("bosque_aleatorio", "gradient_boosting"):
            if name not in wanted:
                continue
            if progress:
                progress(f"entrenando {MODEL_LABELS[name].lower()}")
            t0 = _t.time()
            ests = []
            for j in range(2):
                e = builders[name]()
                e.fit(Z[tr], Y[tr][:, j].astype(int))
                if "n_jobs" in e.get_params():
                    e.set_params(n_jobs=1)  # predecir pocas filas en paralelo es más lento
                ests.append(e)
            zl = np.column_stack([np.log(np.clip(e.predict_proba(Z[va])[:, 1], 1e-4, 1 - 1e-4) /
                                         (1 - np.clip(e.predict_proba(Z[va])[:, 1], 1e-4, 1 - 1e-4))) for e in ests])
            pl = [fit_platt(zl[:, j], Y[va][:, j]) for j in range(2)]
            models[name] = NeuralModel([], mean, std, pl, dict(meta), sk=ests, viz=viz, kind=name)
            info[name] = {"segundos": round(_t.time() - t0, 2)}
    else:
        for name in ("bosque_aleatorio", "gradient_boosting"):
            if name in wanted:
                info[name] = {"omitido": "scikit-learn no está instalado (pip install scikit-learn)"}
    return models, info


def _eval(model: NeuralModel, X, Y) -> dict:
    P = model.predict_proba(X)
    return {"sube": metric_block(Y[:, 0], P[:, 0]), "baja": metric_block(Y[:, 1], P[:, 1]),
            "log_loss_medio": float(np.mean([metric_block(Y[:, j], P[:, j])["log_loss"] for j in range(2)]))}


def _eval_base(rate, Y) -> dict:
    out = {}
    for j, k in enumerate(["sube", "baja"]):
        p = np.full(len(Y), np.clip(rate[j], 1e-4, 1 - 1e-4))
        out[k] = metric_block(Y[:, j], p)
    out["log_loss_medio"] = float(np.mean([out["sube"]["log_loss"], out["baja"]["log_loss"]]))
    return out


def permutation_importance(model: NeuralModel, X, Y, seed=0) -> list[dict]:
    """Importancia por permutación en VALIDACIÓN: cuánto empeora el log-loss al barajar cada variable."""
    rng = np.random.default_rng(seed)
    base = _eval(model, X, Y)["log_loss_medio"]
    out = []
    for j, name in enumerate(F.FEATURE_NAMES):
        Xp = X.copy()
        Xp[:, j] = Xp[rng.permutation(len(Xp)), j]
        out.append({"variable": name, "aumento_log_loss": float(_eval(model, Xp, Y)["log_loss_medio"] - base),
                    "familia": next((k for k, v in F.FAMILIES.items() if name in v), "otra")})
    out.sort(key=lambda d: -d["aumento_log_loss"])
    return out


def train_candidate(db, cfg, scope: str, models_dir: Path, job_id: int | None = None, progress=None) -> dict:
    mc = cfg.section("model")
    interval = cfg.get("collector.interval")
    iv = interval_ms(interval)
    H, thr = int(mc["horizon_bars"]), float(mc["event_threshold"])
    market, symbols = scope_symbols(cfg, scope)
    arrs = load_arrays(db, market, symbols, interval)
    if not arrs:
        raise TrainingError(f"No hay velas guardadas para {scope} en {interval}. Descarga históricos o recopila datos primero.")
    ds = build_dataset(arrs, iv, H, thr)
    if len(ds["t"]) == 0:
        raise TrainingError("No hay filas válidas (ventanas completas y etiquetas sin huecos)")
    tr, va, te, t1, t2 = chrono_split(ds["t"], iv, H, float(mc["train_frac"]), float(mc["val_frac"]))
    n_tr, n_va, n_te = int(tr.sum()), int(va.sum()), int(te.sum())
    if n_tr < int(mc["min_train_samples"]):
        raise TrainingError(f"Datos insuficientes: {n_tr} filas de entrenamiento (< {mc['min_train_samples']}). "
                            f"Sigue recopilando o descarga más días de histórico.")
    if n_va < 100 or n_te < 100:
        raise TrainingError(f"Validación ({n_va}) o prueba ({n_te}) con menos de 100 filas")
    X, Y = ds["X"], ds["Y"]
    mean = X[tr].mean(0)
    std = X[tr].std(0) + 1e-9
    Z = np.clip((X - mean) / std, -6, 6)
    fit_end = int(ds["t"][va].max() + H * iv) if n_va else t2
    meta = {"scope": scope, "market": market, "symbols": symbols, "interval": interval,
            "horizon_bars": H, "event_threshold": thr, "feature_names": F.FEATURE_NAMES,
            "feature_version": F.FEATURE_VERSION, "hidden": list(mc["hidden"]), "seed": int(mc["seed"]),
            "train_cfg": {k: mc.get(k) for k in ("epochs", "lr", "l2", "batch_size", "patience", "train_frac", "val_frac",
                                                 "ensemble", "dropout")}}
    zoo, zinfo = _train_zoo(Z, Y, tr, va, mc, meta, mean, std, progress)
    base_rate = Y[tr].mean(0)
    linm = zoo["logistica"]
    # Selección del modelo SOLO con validación (la prueba no participa en ninguna elección)
    val_ll = {k: _eval(m, X[va], Y[va])["log_loss_medio"] for k, m in zoo.items()}
    chosen = min(val_ll, key=val_ll.get)
    model = zoo[chosen]
    meta["arquitectura_elegida"] = chosen
    meta["seleccion_validacion"] = val_ll
    # Umbrales de la política ajustados en VALIDACIÓN con simulación con costos, para cada modelo
    comparison = {}
    for k, m in zoo.items():
        if progress:
            progress(f"ajustando umbrales y simulando: {MODEL_LABELS[k]}")
        m.meta = {**meta, "arquitectura_elegida": k}
        pol = tune_thresholds(db, cfg, market, arrs, m, t1, t2, iv)
        m.meta["politica"] = pol
        comparison[k] = {"nombre": MODEL_LABELS[k], "elegido": k == chosen, **zinfo.get(k, {}),
                         "validacion": _eval(m, X[va], Y[va]), "prueba": _eval(m, X[te], Y[te]),
                         "politica": {kk: pol.get(kk) for kk in ("p_enter", "p_margin", "neto_validacion", "ops_validacion", "origen")}}
        comparison[k].pop("historial", None)
        tp = trading_eval(db, cfg, market, arrs, m, t2, int(ds["t"][te].max()) + iv, iv, include_rules=False)
        comparison[k]["trading_prueba"] = tp.get("neuronal") if tp.get("disponible") else None
    for k in zinfo:
        if k not in zoo:
            comparison[k] = {"nombre": MODEL_LABELS.get(k, k), "elegido": False, **zinfo[k]}
    meta["politica"] = model.meta["politica"]
    model.meta = meta
    if progress:
        progress("calculando importancia de variables")
    importance = permutation_importance(model, X[va], Y[va], seed=int(mc["seed"]))
    fam = {}
    for d in importance:
        fam[d["familia"]] = fam.get(d["familia"], 0.0) + max(d["aumento_log_loss"], 0.0)
    metrics = {
        "validacion": {"modelo": _eval(model, X[va], Y[va]), "logistica": _eval(linm, X[va], Y[va]),
                       "tasa_base": _eval_base(base_rate, Y[va])},
        "prueba": {"modelo": _eval(model, X[te], Y[te]), "logistica": _eval(linm, X[te], Y[te]),
                   "tasa_base": _eval_base(base_rate, Y[te])},
        "entrenamiento": {"mejor_epoca": zinfo["red_profunda"]["mejor_epoca"],
                          "historial": zinfo["red_profunda"].get("historial", []),
                          "historial_logistica": zinfo["logistica"].get("historial", []),
                          "tasa_base": base_rate.tolist()},
        "muestras": {"entrenamiento": n_tr, "validacion": n_va, "prueba": n_te},
        "calibracion_platt": model.platt,
        "arquitectura_elegida": chosen,
        "modelo_descripcion": model.describe(),
        "seleccion_validacion": meta["seleccion_validacion"],
        "politica_ajustada": meta["politica"],
        "comparacion_modelos": comparison,
        "importancia_variables": importance,
        "importancia_familias": dict(sorted(fam.items(), key=lambda kv: -kv[1])),
        "red_multicapa_prueba": comparison["red_profunda"]["prueba"],
    }
    sources = {}
    for a in arrs.values():
        for s in a["source"]:
            sources[s] = sources.get(s, 0) + 1
    data_info = {"symbols": symbols, "interval": interval, "hash": data_hash(arrs),
                 "velas_por_origen": sources, "desde": int(min(a["open_time"][0] for a in arrs.values())),
                 "hasta": int(max(a["open_time"][-1] for a in arrs.values())),
                 "corte_entrenamiento": t1, "corte_prueba": t2, "embargo_velas": H}
    # evaluación de trading en el periodo de prueba (retrospectiva)
    if progress:
        progress("simulando periodo de prueba")
    metrics["trading_prueba"] = trading_eval(db, cfg, market, arrs, model, t2, int(ds["t"][te].max()) + iv, iv)
    with db.transaction():
        cur = db.execute(
            "INSERT INTO models(scope,created_at,status,config,data_info,metrics,path,train_end,test_start,test_end,feature_version,notes,job_id) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (scope, now_ms(), "candidate", dumps(meta), dumps(data_info), dumps(metrics), "", fit_end, t2,
             int(ds["t"][te].max()), F.FEATURE_VERSION, "", job_id))
        mid = cur.lastrowid
        path = models_dir / f"modelo_{mid}"
        model.meta["version"] = mid
        model.version = mid
        model.save(path)
        db.execute("UPDATE models SET path=? WHERE id=?", (str(path), mid))
    return {"model_id": mid, "muestras": metrics["muestras"],
            "log_loss_prueba": metrics["prueba"]["modelo"]["log_loss_medio"],
            "log_loss_base_prueba": metrics["prueba"]["tasa_base"]["log_loss_medio"]}


THRESH_GRID = [(pe, pm) for pe in (0.30, 0.35, 0.40, 0.45, 0.50, 0.55) for pm in (0.0, 0.05, 0.10, 0.20)]


def tune_thresholds(db, cfg, market, arrs, model, start, end, iv, min_trades=10) -> dict:
    """Elige p_enter/p_margin con el mejor resultado NETO simulado en validación (con costos).
    No usa el periodo de prueba. Si ninguna combinación gana, se informa así."""
    from .instruments import instruments_for
    insts = instruments_for(db, market, list(arrs))
    sub = {s: arrs[s] for s in insts}
    default = {"p_enter": float(cfg.get("model.p_enter")), "p_margin": float(cfg.get("model.p_margin")),
               "origen": "configuración (sin reglas de instrumento para ajustar)"}
    if not sub:
        return default
    cap = float(cfg.get("capital.initial_usdt")) * float(cfg.get(f"capital.{market}_allocation"))
    pre = BT.precompute_features(sub, iv)
    strat = {**cfg.section("strategy"), "max_hold_bars": model.horizon}
    grid = []
    for pe, pm in THRESH_GRID:
        pol = NeuralPolicy(model, cfg.section("strategy"), {**cfg.section("model"), "p_enter": pe, "p_margin": pm, "_grid": True})
        r = BT.run(sub, insts, market, pol, cfg.section("execution"), cfg.section("risk"), strat, cap, start, end, iv,
                   precomputed=pre)["summary"]
        grid.append({"p_enter": pe, "p_margin": pm, "neto": r["resultado_neto_usdt"], "ops": r["operaciones"]})
    ok = [g for g in grid if g["ops"] >= min_trades]
    if not ok:
        return {**default, "origen": f"configuración: ninguna combinación hizo ≥{min_trades} operaciones en validación",
                "rejilla": grid}
    best = max(ok, key=lambda g: g["neto"])
    return {"p_enter": best["p_enter"], "p_margin": best["p_margin"], "neto_validacion": best["neto"],
            "ops_validacion": best["ops"], "origen": "ajustado en validación",
            "nota": ("ganó en validación" if best["neto"] > 0 else
                     "la mejor combinación PERDIÓ en validación: es la que menos pierde, no una que gane"),
            "rejilla": grid}


def trading_eval(db, cfg, market, arrs, model, start, end, iv, include_rules=True) -> dict:
    from .instruments import instruments_for
    insts = instruments_for(db, market, list(arrs))
    if len(insts) < len(arrs):
        return {"disponible": False, "motivo": "faltan reglas de instrumento (conecta a Binance una vez)"}
    sub = {s: arrs[s] for s in insts}
    cap = float(cfg.get("capital.initial_usdt")) * float(cfg.get(f"capital.{market}_allocation"))
    pol = NeuralPolicy(model, cfg.section("strategy"), cfg.section("model"))
    pre = BT.precompute_features(sub, iv)
    nn_res = BT.run(sub, insts, market, pol, cfg.section("execution"), cfg.section("risk"),
                    {**cfg.section("strategy"), "max_hold_bars": model.horizon}, cap, start, end, iv, precomputed=pre)
    out = {"disponible": True, "aviso": "Retrospectivo, con costos supuestos. Precisión predictiva no implica rentabilidad.",
           "neuronal": nn_res["summary"], "supuestos": nn_res["assumptions"]}
    if include_rules:
        rules = RulesPolicy(cfg.section("strategy"))
        out["reglas"] = BT.run(sub, insts, market, rules, cfg.section("execution"), cfg.section("risk"),
                               cfg.section("strategy"), cap, start, end, iv)["summary"]
    return out


# ------------------------------------------------------------------- registro
def get_model_row(db, mid: int) -> dict | None:
    r = db.one("SELECT * FROM models WHERE id=?", (mid,))
    if r:
        for k in ("config", "data_info", "metrics"):
            r[k] = json.loads(r[k]) if r[k] else {}
    return r


def active_model_row(db, scope: str) -> dict | None:
    r = db.one("SELECT id FROM models WHERE scope=? AND status='active' ORDER BY id DESC LIMIT 1", (scope,))
    return get_model_row(db, r["id"]) if r else None


def load_model(row: dict) -> NeuralModel:
    return NeuralModel.load(Path(row["path"]), version=row["id"])


def evaluate_promotion(db, cfg, cand_id: int) -> dict:
    cand = get_model_row(db, cand_id)
    if not cand:
        raise TrainingError("Modelo no encontrado")
    mc = cfg.section("model")
    imp = float(mc["promotion_min_logloss_improvement"])
    met = cand["metrics"]
    crit = []
    n_te = met["muestras"]["prueba"]
    crit.append({"id": "C1", "ok": n_te >= int(mc["promotion_min_test_samples"]),
                 "texto": f"Muestras de prueba {n_te} ≥ {mc['promotion_min_test_samples']}"})
    ll_c = met["prueba"]["modelo"]["log_loss_medio"]
    ll_b = met["prueba"]["tasa_base"]["log_loss_medio"]
    crit.append({"id": "C2", "ok": ll_c <= ll_b * (1 - imp),
                 "texto": f"Log-loss prueba {ll_c:.5f} vs tasa base {ll_b:.5f} (mejora mínima {imp*100:.2f}%)"})
    ll_l = met["prueba"]["logistica"]["log_loss_medio"]
    crit.append({"id": "C5", "ok": ll_c <= ll_l,
                 "texto": f"Log-loss prueba de la red {ll_c:.5f} vs referencia logística {ll_l:.5f} (la red debe igualarla o mejorarla)"})
    act = active_model_row(db, cand["scope"])
    comparison = None
    if act and act["id"] != cand_id:
        same_event = (act["config"].get("horizon_bars") == cand["config"]["horizon_bars"]
                      and act["config"].get("event_threshold") == cand["config"]["event_threshold"]
                      and act["config"].get("interval") == cand["config"]["interval"]
                      and act["feature_version"] == cand["feature_version"])
        no_overlap = act["train_end"] <= cand["test_start"]
        ok3 = same_event and no_overlap
        txt = "Mismo evento y sin solapamiento con el ajuste del vigente"
        if not same_event:
            txt = "El vigente estima otro evento (horizonte/umbral/intervalo/variables): no son comparables"
        elif not no_overlap:
            txt = "La prueba del candidato se solapa con datos usados para ajustar el vigente: no hay evidencia válida"
        crit.append({"id": "C3", "ok": ok3, "texto": txt})
        if ok3:
            market, symbols = scope_symbols(cfg, cand["scope"])
            iv = interval_ms(cand["config"]["interval"])
            arrs = load_arrays(db, market, cand["config"]["symbols"], cand["config"]["interval"])
            ds = build_dataset(arrs, iv, cand["config"]["horizon_bars"], cand["config"]["event_threshold"])
            m = (ds["t"] >= cand["test_start"]) & (ds["t"] <= cand["test_end"])
            am = load_model(act)
            ll_a = _eval(am, ds["X"][m], ds["Y"][m])["log_loss_medio"]
            cm = load_model(cand)
            ll_c2 = _eval(cm, ds["X"][m], ds["Y"][m])["log_loss_medio"]
            comparison = {"vigente_id": act["id"], "log_loss_vigente": ll_a, "log_loss_candidato": ll_c2, "n": int(m.sum())}
            crit.append({"id": "C4", "ok": ll_c2 <= ll_a * (1 - imp),
                         "texto": f"Candidato {ll_c2:.5f} vs vigente v{act['id']} {ll_a:.5f} en la misma prueba"})
    ok = all(c["ok"] for c in crit)
    tp = met.get("trading_prueba", {})
    return {"candidato": cand_id, "ambito": cand["scope"], "promovible": ok, "criterios": crit,
            "comparacion": comparison,
            "conclusion": ("Cumple todos los criterios definidos." if ok else
                           "No hay evidencia suficiente para considerarlo mejor: " +
                           "; ".join(c["texto"] for c in crit if not c["ok"])),
            "trading_prueba_informativo": tp,
            "nota": "La promoción es manual. El resultado de trading simulado es informativo: precisión no es rentabilidad."}


def promote(db, cfg, cand_id: int, actor: str) -> dict:
    ev = evaluate_promotion(db, cfg, cand_id)
    if not ev["promovible"]:
        raise TrainingError(ev["conclusion"])
    _activate(db, cand_id, actor, "promocion")
    return ev


def activate_version(db, mid: int, actor: str) -> None:
    """Volver a una versión anterior (o activar una ya evaluada). Exige versión de variables compatible."""
    row = get_model_row(db, mid)
    if not row:
        raise TrainingError("Modelo no encontrado")
    if row["feature_version"] != F.FEATURE_VERSION:
        raise TrainingError("Versión de variables incompatible con el código actual")
    if row["status"] not in ("retired", "candidate", "active"):
        raise TrainingError(f"Estado {row['status']} no activable")
    if row["status"] == "candidate":
        raise TrainingError("Un candidato solo se activa por promoción (criterios). Para volver atrás usa una versión retirada.")
    _activate(db, mid, actor, "reactivacion")


def _activate(db, mid, actor, why):
    row = db.one("SELECT scope FROM models WHERE id=?", (mid,))
    with db.transaction():
        db.execute("UPDATE models SET status='retired' WHERE scope=? AND status='active'", (row["scope"],))
        db.execute("UPDATE models SET status='active' WHERE id=?", (mid,))
        db.execute("INSERT INTO audit(ts,actor,action,detail) VALUES(?,?,?,?)",
                   (now_ms(), actor, f"modelo_{why}", dumps({"model_id": mid, "scope": row["scope"]})))


def reject(db, mid: int, actor: str):
    db.execute("UPDATE models SET status='rejected' WHERE id=? AND status='candidate'", (mid,))
    db.execute("INSERT INTO audit(ts,actor,action,detail) VALUES(?,?,?,?)", (now_ms(), actor, "modelo_descartado", dumps({"model_id": mid})))
