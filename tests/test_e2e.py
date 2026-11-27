"""Recorrido completo: datos -> variables -> predicción/señal -> decisión -> orden simulada ->
ejecución -> gestión de salida -> contabilidad -> recuperación tras reinicio."""
import json

from fastapi.testclient import TestClient

from app import portfolio as PF
from app import state as ST
from app.core import AppCore
from app.server import create_app
from app.training import promote
from tests.conftest import make_core, poll

ORIGIN = "http://127.0.0.1:8765"


def test_full_pipeline_and_restart(tmp_path):
    core, clock, fake = make_core(tmp_path, days=40)
    c = TestClient(create_app(core), base_url=ORIGIN)
    tok = c.post("/api/login", json={"password": "test-password-1"}, headers={"Origin": ORIGIN}).json()["csrf"]
    h = {"Origin": ORIGIN, "X-CSRF-Token": tok}
    # 1) históricos y entrenamiento por la API (cola), ejecutados aquí de forma síncrona
    for kind, body in (("history", {"days": 30}), ("train", {"scope": "futures"})):
        jid = c.post(f"/api/jobs/{kind}", json=body, headers=h).json()["job_id"]
        core.jobs.run_now(jid)
        assert c.get("/api/jobs").json()[0]["status"] == "terminado"
    mid = c.get("/api/models").json()[0]["id"]
    assert c.get(f"/api/models/{mid}/evaluation").json()["promovible"]
    assert c.post(f"/api/models/{mid}/promote", headers=h).status_code == 200
    c.post("/api/settings", json={"strategy.policy_futures": "neural"}, headers=h)
    st = c.get("/api/status").json()
    assert st["politicas"]["futures"]["decide"].startswith("Red neuronal") and st["politicas"]["spot"]["decide"].startswith("Estrategia de reglas")
    # 2) recopilación en vivo + simulación
    c.post("/api/trading/start", headers=h)
    core.collector.poll_once()
    poll(core, clock, 600)
    db = core.db
    assert db.scalar("SELECT COUNT(*) FROM signals WHERE policy='rules'") > 0
    assert db.scalar("SELECT COUNT(*) FROM predictions") > 0
    assert db.scalar("SELECT COUNT(*) FROM decisions WHERE action='entrar'") > 0
    assert db.scalar("SELECT COUNT(*) FROM orders") == db.scalar("SELECT COUNT(*) FROM fills")
    closed = db.query("SELECT * FROM positions WHERE status='closed'")
    assert closed and {p["exit_reason"] for p in closed} & {"stop", "stop_con_hueco", "objetivo", "tiempo", "cambio_de_senal"}
    assert PF.consistency(db) == []
    s = PF.summary(db, core.engine.quotes)
    realized = db.scalar("SELECT COALESCE(SUM(realized_pnl),0) FROM positions WHERE status='closed'")
    open_costs = db.scalar("SELECT COALESCE(SUM(entry_fee + funding_paid),0) FROM positions WHERE status='open'")
    # patrimonio = inicial + realizado + no realizado (precio) - comisiones de entrada y funding de lo abierto
    assert abs(s["total"]["patrimonio"] - (1000 + realized + s["total"]["no_realizado"] - open_costs)) < 1e-6
    n_orders, n_open = db.scalar("SELECT COUNT(*) FROM orders"), db.scalar("SELECT COUNT(*) FROM positions WHERE status='open'")
    # 3) reinicio
    c.post("/api/trading/pause", headers=h)
    db.close()
    core2 = AppCore(core.cfg.base, client=fake, start_threads=False)
    core2.engine.clock = clock
    core2.collector.clock = clock
    assert ST.trading_state(core2.db) == "entries_paused"
    assert core2.db.scalar("SELECT COUNT(*) FROM orders") == n_orders
    assert core2.db.scalar("SELECT COUNT(*) FROM positions WHERE status='open'") == n_open
    entries_before = core2.db.scalar("SELECT COUNT(*) FROM orders WHERE intent='entrada'")
    poll(core2, clock, 30)
    # en pausa tras reiniciar: ninguna entrada nueva, salidas sí gestionadas, contabilidad coherente
    assert core2.db.scalar("SELECT COUNT(*) FROM orders WHERE intent='entrada'") == entries_before
    assert PF.consistency(core2.db) == []
    paused = core2.db.query("SELECT reasons FROM decisions WHERE action='descartar' ORDER BY id DESC LIMIT 1")
    assert not paused or "pausadas" in paused[0]["reasons"] or "caducados" in paused[0]["reasons"]
