"""Red neuronal: sin filtración temporal, separación cronológica, calibración, versiones y promoción."""
import json

import numpy as np
import pytest

from app import features as F
from app import state as ST
from app.training import (TrainingError, activate_version, build_dataset, chrono_split, evaluate_promotion,
                          get_model_row, load_arrays, load_model, promote, train_candidate)
from tests.conftest import make_core, poll

IV = 300_000


@pytest.fixture
def trained(tmp_path):
    core, clock, fake = make_core(tmp_path, days=40)
    core.jobs.run_now(core.jobs.submit("history", {"days": 30}))
    return core, clock, fake


def test_features_use_only_past(trained):
    core = trained[0]
    a = load_arrays(core.db, "spot", ["BTCUSDT"], "5m")["BTCUSDT"]
    X, v = F.compute(a, IV)
    b = {k: np.array(val, copy=True) for k, val in a.items() if k != "source"}
    k = 3000
    for col in ("open", "high", "low", "close", "volume"):
        b[col][k + 1:] *= 1.5  # alterar el futuro
    X2, v2 = F.compute(b, IV)
    assert np.allclose(X[: k + 1][v[: k + 1]], X2[: k + 1][v2[: k + 1]])


def test_gap_invalidates_windows():
    t = np.arange(200, dtype=np.int64) * IV
    t[120:] += IV  # hueco de una vela
    arr = {"open_time": t, **{c: np.linspace(100, 110, 200) for c in ("open", "high", "low", "close")}, "volume": np.ones(200)}
    _, v = F.compute(arr, IV)
    assert not v[120: 120 + F.LOOKBACK - 1].any() and v[119]


def test_chronological_split_with_embargo(trained):
    core = trained[0]
    arrs = load_arrays(core.db, "futures", ["BTCUSDT"], "5m")
    ds = build_dataset(arrs, IV, 12, 0.004)
    tr, va, te, t1, t2 = chrono_split(ds["t"], IV, 12, 0.7, 0.15)
    t = ds["t"]
    assert t[tr].max() + 12 * IV < t1 <= t[va].min()
    assert t[va].max() + 12 * IV < t2 <= t[te].min()
    assert not (tr & va).any() and not (va & te).any()


def test_training_metrics_scaler_and_reproducibility(trained):
    core = trained[0]
    r1 = train_candidate(core.db, core.cfg, "futures", core.models_dir)
    r2 = train_candidate(core.db, core.cfg, "futures", core.models_dir)
    assert r1["log_loss_prueba"] == pytest.approx(r2["log_loss_prueba"])  # misma semilla y datos
    row = get_model_row(core.db, r1["model_id"])
    assert row["status"] == "candidate"  # nunca sustituye al activo por sí mismo
    m = load_model(row)
    arrs = load_arrays(core.db, "futures", ["BTCUSDT"], "5m")
    ds = build_dataset(arrs, IV, 12, 0.004)
    tr, *_ = chrono_split(ds["t"], IV, 12, 0.7, 0.15)
    assert np.allclose(m.mean, ds["X"][tr].mean(0))  # estandarizador ajustado solo con entrenamiento
    met = row["metrics"]
    assert set(met["prueba"]) == {"modelo", "logistica", "tasa_base"}
    assert met["trading_prueba"]["disponible"] and met["trading_prueba"]["neuronal"]["retrospectiva"]
    assert row["data_info"]["hash"] and row["data_info"]["velas_por_origen"]["historical"] > 0


def test_insufficient_data_is_explained(tmp_path):
    core, clock, fake = make_core(tmp_path, days=2)
    core.collector.poll_once()
    with pytest.raises(TrainingError, match="insuficientes|No hay filas"):
        train_candidate(core.db, core.cfg, "spot", core.models_dir)


def test_promotion_criteria_rollback_and_no_silent_replacement(trained):
    core = trained[0]
    a = train_candidate(core.db, core.cfg, "futures", core.models_dir)["model_id"]
    ev = evaluate_promotion(core.db, core.cfg, a)
    assert {c["id"] for c in ev["criterios"]} == {"C1", "C2", "C5"}
    promote(core.db, core.cfg, a, "prueba")
    # candidato idéntico (mismos datos y semilla): comparación válida pero sin mejora -> sin evidencia
    b = train_candidate(core.db, core.cfg, "futures", core.models_dir)["model_id"]
    ev2 = evaluate_promotion(core.db, core.cfg, b)
    crit = {c["id"]: c for c in ev2["criterios"]}
    assert crit["C3"]["ok"] and not crit["C4"]["ok"]
    assert not ev2["promovible"] and "No hay evidencia suficiente" in ev2["conclusion"]
    with pytest.raises(TrainingError):
        promote(core.db, core.cfg, b, "prueba")
    with pytest.raises(TrainingError):
        activate_version(core.db, b, "prueba")  # un candidato no se activa sin pasar criterios
    assert get_model_row(core.db, a)["status"] == "active"
    # volver a una versión anterior
    core.db.execute("UPDATE models SET status='retired' WHERE id=?", (a,))
    core.db.execute("UPDATE models SET status='active' WHERE id=?", (b,))
    activate_version(core.db, a, "prueba")
    assert get_model_row(core.db, a)["status"] == "active" and get_model_row(core.db, b)["status"] == "retired"


def test_overlap_with_active_fit_gives_no_evidence(trained):
    core = trained[0]
    core.cfg.base["model"]["train_frac"], core.cfg.base["model"]["val_frac"] = 0.85, 0.10
    a = train_candidate(core.db, core.cfg, "futures", core.models_dir)["model_id"]
    promote(core.db, core.cfg, a, "prueba")
    core.cfg.base["model"]["train_frac"], core.cfg.base["model"]["val_frac"] = 0.70, 0.15
    b = train_candidate(core.db, core.cfg, "futures", core.models_dir)["model_id"]
    ev = evaluate_promotion(core.db, core.cfg, b)
    c3 = next(c for c in ev["criterios"] if c["id"] == "C3")
    assert not c3["ok"] and "no hay evidencia válida" in c3["texto"]
    assert not ev["promovible"]


def test_neural_policy_without_model_reports_not_ready(tmp_path):
    core, clock, fake = make_core(tmp_path)
    core.collector.poll_once()
    core.cfg.set("strategy.policy_futures", "neural")
    core.engine.start("prueba")
    poll(core, clock, 8)
    d = core.db.query("SELECT reasons FROM decisions WHERE market='futures' ORDER BY id DESC LIMIT 1")[0]["reasons"]
    assert "no está preparado" in d
    assert core.db.scalar("SELECT COUNT(*) FROM predictions") == 0  # sin probabilidades inventadas
    assert core.db.scalar("SELECT COUNT(*) FROM decisions WHERE market='spot'") > 0  # spot sigue con reglas


def test_live_predictions_logged_and_resolved(trained):
    core, clock, fake = trained
    mid = train_candidate(core.db, core.cfg, "futures", core.models_dir)["model_id"]
    promote(core.db, core.cfg, mid, "prueba")
    core.cfg.set("strategy.policy_futures", "neural")
    core.engine.start("prueba")
    core.collector.poll_once()
    poll(core, clock, 120)
    preds = core.db.query("SELECT * FROM predictions")
    assert preds and all(p["model_version"] == mid for p in preds)
    assert any(p["resolved_at"] for p in preds)
    # las predicciones solo se generan sobre velas recibidas en vivo
    live = {r["open_time"] for r in core.db.query("SELECT open_time FROM candles WHERE market='futures' AND source='live'")}
    assert {p["bar_time"] for p in preds} <= live
    # activaciones reales reproducibles a partir de las variables guardadas
    m = load_model(get_model_row(core.db, mid))
    p = preds[-1]
    acts = m.activations(json.loads(p["features"]))
    assert acts["probabilidades_modelo"][0] == pytest.approx(p["p_up"], abs=1e-9)
    assert len(acts["capas"]) == len(m.mlp.sizes) and acts["capas"][0] and len(acts["probabilidades_calibradas"]) == 2


def test_backtest_refuses_period_seen_by_model(trained):
    core = trained[0]
    mid = train_candidate(core.db, core.cfg, "futures", core.models_dir)["model_id"]
    jid = core.jobs.submit("backtest", {"market": "futures", "policy": "neural", "model_id": mid})
    core.jobs.run_now(jid)
    j = core.db.one("SELECT status, error FROM jobs WHERE id=?", (jid,))
    assert j["status"] == "fallido" and "datos vistos" in j["error"]
    row = get_model_row(core.db, mid)
    jid = core.jobs.submit("backtest", {"market": "futures", "policy": "neural", "model_id": mid, "start": row["test_start"]})
    core.jobs.run_now(jid)
    assert core.db.one("SELECT status FROM jobs WHERE id=?", (jid,))["status"] == "terminado"
    bt = core.db.one("SELECT summary, assumptions FROM backtests ORDER BY id DESC LIMIT 1")
    assert json.loads(bt["summary"])["retrospectiva"] is True
    assert "deslizamiento_bps" in json.loads(bt["assumptions"])


def test_not_promotable_if_logistic_reference_is_better(trained):
    core = trained[0]
    mid = train_candidate(core.db, core.cfg, "futures", core.models_dir)["model_id"]
    m = json.loads(core.db.one("SELECT metrics FROM models WHERE id=?", (mid,))["metrics"])
    m["prueba"]["logistica"]["log_loss_medio"] = m["prueba"]["modelo"]["log_loss_medio"] - 0.01
    core.db.execute("UPDATE models SET metrics=? WHERE id=?", (json.dumps(m), mid))
    ev = evaluate_promotion(core.db, core.cfg, mid)
    c5 = next(c for c in ev["criterios"] if c["id"] == "C5")
    assert not c5["ok"] and not ev["promovible"]


def test_architecture_and_thresholds_chosen_on_validation_only(trained):
    from app.strategy import NeuralPolicy
    core = trained[0]
    mid = train_candidate(core.db, core.cfg, "futures", core.models_dir)["model_id"]
    row = get_model_row(core.db, mid)
    sel = row["config"]["seleccion_validacion"]
    chosen = row["config"]["arquitectura_elegida"]
    assert chosen == min(sel, key=sel.get) and {"logistica", "red_profunda"} <= set(sel)
    comp = row["metrics"]["comparacion_modelos"]
    assert sum(1 for c in comp.values() if c.get("elegido")) == 1 and comp[chosen]["elegido"]
    imp = row["metrics"]["importancia_variables"]
    assert len(imp) == len(F.FEATURE_NAMES) and imp[0]["aumento_log_loss"] >= imp[-1]["aumento_log_loss"]
    pol = row["config"]["politica"]
    assert pol["origen"] in ("ajustado en validación",) or pol["origen"].startswith("configuración")
    if pol["origen"] == "ajustado en validación":
        best = max((g for g in pol["rejilla"] if g["ops"] >= 10), key=lambda g: g["neto"])
        assert (pol["p_enter"], pol["p_margin"]) == (best["p_enter"], best["p_margin"])
        m = load_model(row)
        np_ = NeuralPolicy(m, core.cfg.section("strategy"), core.cfg.section("model"))
        assert (np_.p_enter, np_.p_margin) == (pol["p_enter"], pol["p_margin"])


def test_auto_promote_only_when_criteria_pass(trained):
    core = trained[0]
    core.cfg.set("model.auto_promote", True)
    core.jobs.run_now(core.jobs.submit("train", {"scope": "futures"}))
    res = json.loads(core.db.one("SELECT result FROM jobs WHERE kind='train' ORDER BY id DESC LIMIT 1")["result"])
    ev = evaluate_promotion(core.db, core.cfg, res["model_id"]) if not res["promocion_automatica"]["promovido"] else None
    st = get_model_row(core.db, res["model_id"])["status"]
    assert (st == "active") == res["promocion_automatica"]["promovido"]
    if ev:
        assert not ev["promovible"]
    assert core.db.scalar("SELECT COUNT(*) FROM audit WHERE actor='promocion_automatica'") == (1 if st == "active" else 0)


def test_mlp_gradient_matches_numerical():
    from app.nn import MLP, _sig, log_loss
    rng = np.random.default_rng(0)
    X, Y = rng.normal(size=(20, 4)), (rng.random((20, 2)) > 0.5).astype(float)
    net = MLP([4, 5, 3, 2], seed=1)
    before = [w.copy() for w in net.W]
    net.fit(X, Y, X, Y, epochs=1, lr=1e-9, l2=0.0, batch=20, patience=5)  # un paso casi nulo: no cambia pesos
    assert all(np.allclose(a, b, atol=1e-6) for a, b in zip(before, net.W))
    # derivada numérica de la pérdida respecto a un peso de la primera capa vs. retropropagación manual
    def loss():
        p = _sig(net.forward(X))
        return np.mean([np.mean(-(Y[:, j] * np.log(p[:, j]) + (1 - Y[:, j]) * np.log(1 - p[:, j]))) for j in range(2)])
    eps, i, j = 1e-6, 1, 2
    net.W[0][i, j] += eps; lp = loss(); net.W[0][i, j] -= 2 * eps; lm = loss(); net.W[0][i, j] += eps
    num = (lp - lm) / (2 * eps)
    out, acts, _ = net.forward(X, keep=True)
    delta = (_sig(out) - Y) / (len(X) * 2)
    for k in range(len(net.W) - 1, 0, -1):
        delta = (delta @ net.W[k].T) * (1 - acts[k] ** 2)
    ana = (acts[0].T @ delta)[i, j]
    assert ana == pytest.approx(num, rel=1e-4, abs=1e-9)


def test_zoo_models_roundtrip_and_nn_view(trained):
    core = trained[0]
    mid = train_candidate(core.db, core.cfg, "futures", core.models_dir)["model_id"]
    row = get_model_row(core.db, mid)
    comp = row["metrics"]["comparacion_modelos"]
    assert {"logistica", "red_profunda", "bosque_aleatorio", "gradient_boosting"} <= set(comp)
    for k, c in comp.items():
        assert c["validacion"]["log_loss_medio"] > 0 and "politica" in c
    m1 = load_model(row)
    X = build_dataset(load_arrays(core.db, "futures", ["BTCUSDT"], "5m"), IV, 12, 0.004)["X"][-50:]
    m2 = load_model(get_model_row(core.db, mid))
    assert np.allclose(m1.predict_proba(X), m2.predict_proba(X))
    assert m1.describe()["tipo"] == row["config"]["arquitectura_elegida"]
    from fastapi.testclient import TestClient
    from app.server import create_app
    c = TestClient(create_app(core), base_url="http://127.0.0.1:8765")
    c.post("/api/login", json={"password": "test-password-1"}, headers={"Origin": "http://127.0.0.1:8765"})
    v = c.get(f"/api/nn/{mid}").json()
    assert v["pelicula"] and len(v["pelicula"][-1]["capas"]) == len(v["capas"])
    assert v["activaciones"]["capas"] and len(v["entradas"]) == v["capas"][0] == len(F.FEATURE_NAMES)
    assert v["importancia"] and v["descripcion"]["tipo"]
