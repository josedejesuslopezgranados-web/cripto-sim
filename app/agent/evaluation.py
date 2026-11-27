"""Evaluación completa para la rúbrica (criterios 2, 3 y 5) con datos reales guardados en la base.

A) Modelos y calibración (criterio 3): objetivo = ¿el cierre de mañana supera al de hoy? (dirección).
   - Walk-forward expansivo de 4 pliegues de 120 días con EMBARGO de 5 días entre entrenamiento y prueba; la
     escala se ajusta dentro de cada pliegue. La prueba final (los últimos 249 días, el mismo periodo TE de la
     práctica) no se usa para elegir nada.
   - ML clásico: regresión logística e HistGradientBoosting. DL: LSTM (numpy) cuyo pronóstico se convierte en
     probabilidad con calibración de Platt ajustada en la validación interna del pliegue.
   - Métricas: Brier, Brier de la climatología (siempre la frecuencia base), log-loss, acierto, AUC y tiempo.
   - Curva de calibración (predicho vs real) y elección del umbral para operar a partir de esa curva.
B) Del modelo al PnL (criterios 2 y 5): backtest con las MISMAS reglas de la cuenta Paper (strategy.py) en el
   periodo TE, con el equipo de agentes y el modelo aprobado; comisiones, spread, deslizamiento y Kelly.
   Líneas base: comprar y mantener, entradas al azar (500 simulaciones, mismo número de operaciones) y cruce
   de medias SMA20/SMA50 con las mismas salidas. Prueba de suerte: p-valor frente al azar.
"""
from __future__ import annotations

import json
import math
import time
from pathlib import Path

import numpy as np

from . import agents as AG
from . import metrics as MT
from . import model as M
from . import strategy as SG
from . import ta
from .lstm import LSTMReg

EMBARGO = 5
FOLD = 120
N_FOLDS = 4
HOLDOUT = 249


def load_velas(db, source: str, symbol: str) -> list[dict]:
    rows = db.query("SELECT fecha, open_time, open, high, low, close, volume FROM agent_candles WHERE source=? AND symbol=? ORDER BY fecha", (source, symbol))
    return [dict(r) for r in rows]


def features(velas: list[dict]):
    fb = M.build_features(velas)
    P = ta.panel(velas)
    c = P["close"]
    with np.errstate(divide="ignore", invalid="ignore"):
        extra = np.column_stack([P["rsi"] / 100, P["macd_hist"] / c, (c - P["bb_inf"]) / (P["bb_sup"] - P["bb_inf"]), P["atr"] / c,
                                 c / P["sma50"] - 1, c / P["sma200"] - 1, c / P["vwap"] - 1])
    X = np.column_stack([fb["X"], extra])
    y = (fb["y"] > 0).astype(float)
    ok = fb["valid_x"] & fb["valid_y"] & np.all(np.isfinite(X), axis=1)
    return fb, P, X, y, ok


def _auc(p, y):
    pos, neg = p[y == 1], p[y == 0]
    if not len(pos) or not len(neg):
        return None
    order = np.argsort(np.concatenate([pos, neg]))
    ranks = np.empty(len(order))
    ranks[order] = np.arange(1, len(order) + 1)
    return float((ranks[: len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def scores(p, y):
    p = np.clip(p, 1e-6, 1 - 1e-6)
    base = y.mean()
    return {"n": int(len(y)), "brier": float(np.mean((p - y) ** 2)), "brier_climatologia": float(np.mean((base - y) ** 2)),
            "logloss": float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))), "acierto": float(np.mean((p >= 0.5) == (y == 1))), "auc": _auc(p, y)}


def reliability(p, y, bins=10):
    edges = np.linspace(0, 1, bins + 1)
    out = []
    for a, b in zip(edges[:-1], edges[1:]):
        m = (p >= a) & (p < b if b < 1 else p <= b)
        if m.sum():
            out.append({"desde": float(a), "hasta": float(b), "n": int(m.sum()), "predicho": float(p[m].mean()), "real": float(y[m].mean())})
    return out


def choose_threshold(p, y, need=0.53, min_n=30):
    """Umbral = el menor corte donde la frecuencia REAL de subida entre las señales p ≥ corte alcanza 'need'."""
    for t in np.arange(0.50, 0.76, 0.01):
        m = p >= t
        if m.sum() >= min_n and y[m].mean() >= need:
            return float(round(t, 2)), {"corte": float(t), "senales": int(m.sum()), "frecuencia_real": float(y[m].mean())}
    return 0.55, {"corte": 0.55, "senales": int((p >= 0.55).sum()), "frecuencia_real": float(y[p >= 0.55].mean()) if (p >= 0.55).any() else None,
                  "nota": "ningún corte alcanzó la frecuencia pedida: se usa 0.55"}


def _std(Xtr, *Xs):
    mu, sd = Xtr.mean(0), Xtr.std(0)
    sd[sd == 0] = 1
    return [(X - mu) / sd for X in (Xtr, *Xs)]


def fit_predict(kind: str, fb, X, y, tr, te, seed=7):
    """Entrena en tr (con validación interna = último 15 %) y devuelve probabilidades calibradas para te."""
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    cut = int(len(tr) * 0.85)
    itr, iva = tr[:cut], tr[cut:]
    t0 = time.time()
    if kind == "logistica":
        a, b, c = _std(X[itr], X[iva], X[te])
        m = LogisticRegression(C=0.5, max_iter=500).fit(a, y[itr])
        zv, zt = m.decision_function(b), m.decision_function(c)
    elif kind == "hgb":
        m = HistGradientBoostingClassifier(max_depth=3, max_iter=150, learning_rate=0.05, l2_regularization=1.0, random_state=seed).fit(X[itr], y[itr])
        pv, pt = (np.clip(m.predict_proba(Z)[:, 1], 1e-4, 1 - 1e-4) for Z in (X[iva], X[te]))
        zv, zt = np.log(pv / (1 - pv)), np.log(pt / (1 - pt))
    else:  # lstm
        S = fb["S"]
        mu, sd = S[itr].reshape(-1, S.shape[2]).mean(0), S[itr].reshape(-1, S.shape[2]).std(0)
        sd[sd == 0] = 1
        Sn = (S - mu) / sd
        r = fb["y"]
        net = LSTMReg(S.shape[2], 12, seed)
        net.fit(Sn[itr], r[itr], Sn[iva], r[iva], epochs=40, patience=6, lr=2e-3, y_scale=float(np.std(r[itr])) or 1.0, seed=seed)
        s = float(np.std(r[itr])) or 1.0
        zv, zt = net.predict(Sn[iva]) / s, net.predict(Sn[te]) / s
    cal = AG.fit_platt(zv, y[iva])
    pt = 1 / (1 + np.exp(-(cal["a"] * zt + cal["b"])))
    return pt, time.time() - t0


def walk_forward(velas, kinds=("logistica", "hgb", "lstm")) -> dict:
    fb, P, X, y, ok = features(velas)
    idx = np.where(ok)[0]
    dev, hold = idx[:-HOLDOUT], idx[-HOLDOUT:]
    folds, preds = [], {k: ([], []) for k in kinds}
    for f in range(N_FOLDS):
        te = dev[len(dev) - (N_FOLDS - f) * FOLD: len(dev) - (N_FOLDS - f - 1) * FOLD]
        tr = dev[dev <= te[0] - 1 - EMBARGO]
        row = {"pliegue": f + 1, "entrena": [fb["fechas"][tr[0]], fb["fechas"][tr[-1]]], "embargo_dias": EMBARGO,
               "prueba": [fb["fechas"][te[0]], fb["fechas"][te[-1]]], "modelos": {}}
        for k in kinds:
            p, secs = fit_predict(k, fb, X, y, tr, te)
            preds[k][0].append(p)
            preds[k][1].append(y[te])
            row["modelos"][k] = {**scores(p, y[te]), "segundos": round(secs, 2)}
        folds.append(row)
    summary = {k: scores(np.concatenate(preds[k][0]), np.concatenate(preds[k][1])) for k in kinds}
    for k in kinds:
        summary[k]["segundos_medios"] = float(np.mean([r["modelos"][k]["segundos"] for r in folds]))
    best = min(kinds, key=lambda k: summary[k]["brier"])
    tr = dev[dev <= hold[0] - 1 - EMBARGO]
    ph, _ = fit_predict(best, fb, X, y, tr, hold)
    return {"pliegues": folds, "resumen_desarrollo": summary, "elegido": best, "pred_desarrollo": {k: np.concatenate(preds[k][0]).tolist() for k in kinds},
            "y_desarrollo": np.concatenate(preds[kinds[0]][1]).tolist(), "prueba_final": {**scores(ph, y[hold]), "desde": fb["fechas"][hold[0]], "hasta": fb["fechas"][hold[-1]]},
            "pred_final": ph.tolist(), "y_final": y[hold].tolist()}


# ---------------------------------------------------------------- B) del modelo al PnL
def market_series(db, source, symbols):
    closes = {}
    for s in symbols:
        for r in db.query("SELECT fecha, close FROM agent_candles WHERE source=? AND symbol=? ORDER BY fecha", (source, s)):
            closes.setdefault(s, {})[r["fecha"]] = r["close"]
    return closes


def sentiment_at(closes: dict, fecha_list: list[str], k: int) -> dict:
    """Régimen de BTC y amplitud calculados con cierres hasta la fecha k (sin miedo/codicia histórico)."""
    hist = fecha_list[max(0, k - 260): k + 1]
    ctx = {}
    b = np.array([closes.get("BTCUSDT", {}).get(d, np.nan) for d in hist], float)
    b = b[np.isfinite(b)]
    if len(b) >= 200:
        s200, s50 = b[-200:].mean(), b[-50:].mean()
        ctx["regimen_btc"] = "alcista" if b[-1] > s200 and s50 > s200 else "bajista" if b[-1] < s200 and s50 < s200 else "lateral"
    up = n = 0
    for s, ser in closes.items():
        c = np.array([ser.get(d, np.nan) for d in hist[-20:]], float)
        if np.isfinite(c).all() and len(c) == 20:
            n += 1
            up += c[-1] > c.mean()
    if n:
        ctx["amplitud_sobre_sma20"] = up / n
    return ctx


def agent_probabilities(symbol, velas, data_dir: Path, closes, weights=None, calib=None):
    """Probabilidad combinada del equipo de agentes en cada vela (como en vivo, sin LLM)."""
    fb = M.build_features(velas)
    P = ta.panel(velas)
    exp = M.load_exported(data_dir, symbol)
    if not exp:
        raise M.ModelError(f"{symbol} sin modelo aprobado")
    contract, em = exp
    rows = np.where(fb["valid_x"])[0]
    fc = np.full(len(velas), np.nan)
    fc[rows] = M.predict_rows(em, None, fb, rows, contract)
    return fb, P, fc, contract


_PREP: dict = {}


def prepare(db, data_dir: Path, symbol: str, source: str, symbols: list[str], sigma: float) -> dict:
    """Pronósticos, votos de los agentes y particiones de un activo (se calcula una vez y se reutiliza)."""
    key = (symbol, source)
    if key in _PREP:
        return _PREP[key]
    velas = load_velas(db, source, symbol)
    fb, P, fc, contract = agent_probabilities(symbol, velas, data_dir, None)
    closes = market_series(db, source, symbols)
    fechas = fb["fechas"]
    part = M.split_by_target(fb)["idx"]
    va, te = part["VA"], part["TE"]
    yv = (fb["y"][va] > 0).astype(float)
    calib = AG.fit_platt(fc[va] / sigma, yv)  # Platt del agente cuantitativo con VA (el modelo no vio VA al entrenar)
    votes_all = {}

    def votes(i):
        if i not in votes_all:
            votes_all[i] = {"tecnico": AG.technical(P, i), "cuantitativo": AG.quantitative(fc[i] if np.isfinite(fc[i]) else None, sigma, calib),
                            "sentimiento": AG.sentiment(sentiment_at(closes, fechas, i))}
        return votes_all[i]
    for i in list(va) + list(te):
        votes(i)
    pv = np.array([AG.coordinate(votes(i), AG.DEFAULT_WEIGHTS, False, 0.5, 0.5)["p"] for i in va])
    thr, thr_info = choose_threshold(pv, yv, need=0.52, min_n=40)
    _PREP[key] = {"velas": velas, "fb": fb, "P": P, "fc": fc, "va": va, "te": te, "yv": yv, "calib": calib, "votes": votes, "thr": thr, "thr_info": thr_info,
                  "fechas": fechas}
    return _PREP[key]


def va_result(prep: dict, p: SG.Params) -> dict:
    thr = prep["thr"]
    pp = SG.Params(**{**p.dict(), "umbral_compra": thr, "umbral_venta": min(0.5, thr - 0.08)})
    prob = np.full(len(prep["velas"]), 0.5)
    for i in prep["va"]:
        prob[i] = AG.coordinate(prep["votes"](i), AG.DEFAULT_WEIGHTS, False, thr, thr)["p"]
    return SG.backtest(prep["P"], prob, int(prep["va"][0]), int(prep["va"][-1]), pp, evidence=lambda i: {a: prep["votes"](i)[a]["p"] for a in AG.AGENTS})


def select_params(preps: list[dict]) -> tuple[SG.Params, list[dict]]:
    """Elige SL, TP y tiempo máximo SOLO con VA (todas las criptos juntas) por expectativa en múltiplos de R."""
    grid = []
    for sl in (1.5, 2.0, 3.0):
        for tp in (2.0, 3.0, 4.5):
            for md in (5, 10, 20):
                p = SG.Params(atr_sl=sl, atr_tp=tp, max_dias=md)
                trades = [t for pr in preps for t in va_result(pr, p)["operaciones"]]
                m = MT.trade_metrics(trades)
                grid.append({"atr_sl": sl, "atr_tp": tp, "max_dias": md, "operaciones": m["operaciones"], "expectativa_r": m["expectativa_r"],
                             "profit_factor": m["profit_factor"], "win_rate": m["win_rate"]})
    ok = [g for g in grid if g["operaciones"] >= 30 and g["expectativa_r"] is not None]
    best = max(ok or grid, key=lambda g: g["expectativa_r"] or -9)
    return SG.Params(atr_sl=best["atr_sl"], atr_tp=best["atr_tp"], max_dias=best["max_dias"]), grid


def agent_backtest(db, data_dir: Path, symbol: str, source: str, symbols: list[str], p: SG.Params, sigma: float, rng_seed=11, n_random=500) -> dict:
    pr = prepare(db, data_dir, symbol, source, symbols, sigma)
    velas, fb, P, va, te, yv, calib, votes, fechas = pr["velas"], pr["fb"], pr["P"], pr["va"], pr["te"], pr["yv"], pr["calib"], pr["votes"], pr["fechas"]
    thr, thr_info = pr["thr"], pr["thr_info"]
    # umbral: elegido con la curva de calibración del voto combinado en VA (ver prepare)
    pp = SG.Params(**{**p.dict(), "umbral_compra": thr, "umbral_venta": min(0.5, thr - 0.08)})
    # pesos: se aprenden en línea durante VA (operaciones simuladas) y se congelan para TE
    wstate = {"acierto": {a: 0.5 for a in AG.AGENTS}, "pesos": dict(AG.DEFAULT_WEIGHTS), "operaciones": 0}
    prob_va = np.full(len(velas), 0.5)
    for i in va:
        prob_va[i] = AG.coordinate(votes(i), wstate["pesos"], False, thr, thr)["p"]
    bva = SG.backtest(P, prob_va, int(va[0]), int(va[-1]), pp, evidence=lambda i: {a: votes(i)[a]["p"] for a in AG.AGENTS})
    for t in bva["operaciones"]:
        wstate = AG.update_weights(wstate, t["evidencia"] or {}, t["pnl"])
    w = wstate["pesos"]
    prob = np.full(len(velas), 0.5)
    for i in te:
        prob[i] = AG.coordinate(votes(i), w, False, thr, thr)["p"]
    s, e = int(te[0]), int(te[-1])
    hist = {"n": bva["metricas"]["operaciones"], "ganadoras": bva["metricas"]["ganadoras"]}
    bt = SG.backtest(P, prob, s, e, pp, hist=hist, evidence=lambda i: {a: votes(i)[a]["p"] for a in AG.AGENTS})
    bh = SG.buy_and_hold(P, s, e, pp)
    # cruce de medias con las mismas salidas
    cross = np.where(P["sma20"] > P["sma50"], 0.99, 0.0)
    sma_bt = SG.backtest(P, cross, s, e, SG.Params(**{**pp.dict(), "umbral_compra": 0.5, "umbral_venta": 0.5}))
    # azar: mismas reglas, entradas aleatorias con la misma frecuencia de señales
    rng = np.random.default_rng(rng_seed)
    freq = max(1e-3, float(np.mean(prob[s:e + 1] >= thr)))
    rand = []
    for _ in range(n_random):
        rp = np.where(rng.random(len(velas)) < freq, 0.99, 0.5)
        rand.append(SG.backtest(P, rp, s, e, SG.Params(**{**pp.dict(), "umbral_compra": 0.9, "umbral_venta": 0.0}))["metricas"].get("rendimiento_neto_pct", 0.0))
    rand = np.array(rand)
    r_model = bt["metricas"].get("rendimiento_neto_pct", 0.0)
    return {"simbolo": symbol, "periodo": [fechas[s], fechas[e]], "umbral": thr, "umbral_info": thr_info, "calibracion_cuantitativo": calib, "sigma": sigma,
            "pesos": w, "pesos_estado": wstate, "parametros": pp.dict(), "agente": {k: v for k, v in bt.items() if k != "curva"}, "curva_agente": bt["curva"],
            "comprar_y_mantener": bh["metricas"], "curva_bh": bh["curva"], "cruce_medias": sma_bt["metricas"],
            "azar": {"media": float(rand.mean()), "p95": float(np.percentile(rand, 95)), "p_valor": float((rand >= r_model).mean()), "simulaciones": n_random,
                     "valores": rand.tolist()},
            "agentes_TE": {a: scores(np.array([votes(i)[a]["p"] for i in te]), (fb["y"][te] > 0).astype(float)) for a in AG.AGENTS} |
                          {"combinado": scores(np.array([prob[i] for i in te]), (fb["y"][te] > 0).astype(float))},
            "validacion_VA": bva["metricas"],
            "sesgo": "la estrategia, el umbral y los pesos se fijaron con VA; TE se evaluó una vez"}


def run_all(db, data_dir: Path, source: str, symbols: list[str], out_dir: Path, practice_sigma: dict[str, float], progress=None) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    preps = [prepare(db, data_dir, s, source, symbols, practice_sigma.get(s) or 0.03) for s in symbols]
    p, grid = select_params(preps)
    res = {"fecha": time.strftime("%Y-%m-%d %H:%M"), "activos": {}, "parametros": p.dict(), "embargo_dias": EMBARGO, "seleccion_VA": grid}
    pooled = {"dev": {}, "y_dev": [], "final": [], "y_final": []}
    for k, s in enumerate(symbols):
        if progress:
            progress(f"{s} ({k + 1}/{len(symbols)})")
        velas = load_velas(db, source, s)
        wf = walk_forward(velas)
        ab = agent_backtest(db, data_dir, s, source, symbols, p, practice_sigma.get(s) or 0.03)
        for m_, v in wf["pred_desarrollo"].items():
            pooled["dev"].setdefault(m_, []).extend(v)
        pooled["y_dev"].extend(wf["y_desarrollo"])
        pooled["final"].extend(wf["pred_final"])
        pooled["y_final"].extend(wf["y_final"])
        res["activos"][s] = {"walk_forward": {k_: v for k_, v in wf.items() if not k_.startswith(("pred_", "y_"))}, "backtest": ab}
        d = M.models_dir(data_dir, s)
        if d.exists():
            (d / "agentes.json").write_text(json.dumps({"calibracion": ab["calibracion_cuantitativo"], "sigma": ab["sigma"], "umbral_compra": ab["umbral"],
                                                         "umbral_venta": ab["parametros"]["umbral_venta"], "pesos": ab["pesos"], "pesos_estado": ab["pesos_estado"],
                                                         "origen": "evaluation.py (VA)", "fecha": res["fecha"]}, ensure_ascii=False, indent=1), encoding="utf-8")
    yd = np.array(pooled["y_dev"])
    res["global"] = {"modelos": {m_: scores(np.array(v), yd) for m_, v in pooled["dev"].items()},
                     "curva_calibracion": {m_: reliability(np.array(v), yd) for m_, v in pooled["dev"].items()},
                     "prueba_final": scores(np.array(pooled["final"]), np.array(pooled["y_final"])),
                     "curva_final": reliability(np.array(pooled["final"]), np.array(pooled["y_final"]))}
    R = np.array([a["backtest"]["agente"]["metricas"].get("rendimiento_neto_pct", 0.0) for a in res["activos"].values()])
    RB = np.array([a["backtest"]["comprar_y_mantener"]["rendimiento_neto_pct"] for a in res["activos"].values()])
    RS = np.array([a["backtest"]["cruce_medias"].get("rendimiento_neto_pct", 0.0) for a in res["activos"].values()])
    RR = np.array([a["backtest"]["azar"]["valores"] for a in res["activos"].values()])  # activos × simulaciones
    pooled_rand = RR.mean(axis=0)
    trades = [t for a in res["activos"].values() for t in a["backtest"]["agente"]["operaciones"]]
    res["global"]["cartera"] = {"agente_medio_pct": float(R.mean()), "comprar_y_mantener_medio_pct": float(RB.mean()), "cruce_medias_medio_pct": float(RS.mean()),
                                "azar_medio_pct": float(pooled_rand.mean()), "azar_p95_pct": float(np.percentile(pooled_rand, 95)),
                                "p_valor_vs_azar": float((pooled_rand >= R.mean()).mean()),
                                "supera_bh": int((R > RB).sum()), "supera_cruce": int((R > RS).sum()), "activos": len(R),
                                "metricas_operaciones": MT.trade_metrics(trades)}
    (out_dir / "evaluacion.json").write_text(json.dumps(res, ensure_ascii=False, indent=1, default=float), encoding="utf-8")
    return res
