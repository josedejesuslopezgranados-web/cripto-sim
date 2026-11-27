"""Protección del dashboard y controles por HTTP."""
import pytest
from fastapi.testclient import TestClient

from app import state as ST
from app.server import create_app
from tests.conftest import force_entry, make_core, poll

ORIGIN = "http://127.0.0.1:8765"


@pytest.fixture
def client(tmp_path):
    core, clock, fake = make_core(tmp_path)
    c = TestClient(create_app(core), base_url=ORIGIN)
    yield c, core, clock
    core.db.close()


def login(c):
    r = c.post("/api/login", json={"password": "test-password-1"}, headers={"Origin": ORIGIN})
    assert r.status_code == 200
    return {"Origin": ORIGIN, "X-CSRF-Token": r.json()["csrf"]}


def test_requires_session_and_valid_host(client):
    c, core, _ = client
    assert c.get("/api/status").status_code == 401
    assert c.get("/api/session", headers={"Host": "attacker.example"}).status_code == 400
    assert c.post("/api/login", json={"password": "mala"}, headers={"Origin": ORIGIN}).status_code == 401


def test_csrf_and_origin_enforced(client):
    c, core, _ = client
    h = login(c)
    assert c.get("/api/status").status_code == 200
    assert c.post("/api/trading/start", headers={"Origin": ORIGIN}).status_code == 403  # sin CSRF
    assert c.post("/api/trading/start", headers={**h, "Origin": "http://evil.example"}).status_code == 403
    assert c.post("/api/login", json={"password": "x"}, headers={"Origin": "http://evil.example"}).status_code == 403
    r = c.post("/api/trading/start", headers=h)
    assert r.status_code == 200 and r.json()["estado"] == "active"


def test_security_headers_and_no_secrets(client):
    c, core, _ = client
    login(c)
    r = c.get("/api/status")
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-frame-options"] == "DENY"
    assert "test-password-1" not in r.text
    assert (core.data_dir / "auth.json").read_text().find("test-password-1") == -1  # solo hash


def test_login_rate_limited(client):
    c, core, _ = client
    for _ in range(5):
        c.post("/api/login", json={"password": "mala"}, headers={"Origin": ORIGIN})
    assert c.post("/api/login", json={"password": "test-password-1"}, headers={"Origin": ORIGIN}).status_code == 429


def test_distinct_controls_via_api(client):
    c, core, clock = client
    h = login(c)
    core.collector.poll_once()
    c.post("/api/trading/start", headers=h)
    poll(core, clock, 1)
    force_entry(core, "spot", "BTCUSDT")
    assert c.post("/api/trading/pause", headers=h).json()["estado"] == "entries_paused"
    assert core.db.scalar("SELECT COUNT(*) FROM positions WHERE status='open'") == 1  # pausar no cierra
    assert c.post("/api/trading/stop", headers=h).json()["estado"] == "stopped"
    assert core.db.scalar("SELECT COUNT(*) FROM positions WHERE status='open'") == 1  # detener no cierra
    assert c.post("/api/positions/close-all", json={"confirmacion": "no"}, headers=h).status_code == 400
    r = c.post("/api/positions/close-all", json={"confirmacion": "CERRAR"}, headers=h)
    assert len(r.json()["cerradas"]) == 1
    assert ST.trading_state(core.db) == "stopped"  # cerrar no cambia el estado
    assert c.post("/api/capital/reset", json={"confirmacion": "x", "inicial": 100, "asignacion_spot": 0.5}, headers=h).status_code == 400
    assert c.post("/api/capital/reset", json={"confirmacion": "REINICIAR", "inicial": 100, "asignacion_spot": 0.5}, headers=h).status_code == 200
    assert c.post("/api/automation", json={"autostart": True}, headers=h).status_code == 400
    assert c.post("/api/automation", json={"autostart": True, "confirmacion": "AUTORIZO"}, headers=h).status_code == 200
    assert ST.get(core.db, "autostart") == "1"


def test_settings_validation(client):
    c, core, _ = client
    h = login(c)
    r = c.post("/api/settings", json={"risk.leverage": 1000, "risk.entry_budget_usdt": 12,
                                      "collector.futures_symbols": "BTC_USDT", "app.host": "0.0.0.0"}, headers=h).json()
    assert r["cambiados"] == {"risk.entry_budget_usdt": 12.0}
    assert set(r["errores"]) == {"risk.leverage", "collector.futures_symbols", "app.host"}


def test_views_respond(client):
    c, core, clock = client
    login(c)
    core.collector.poll_once()
    for p in ["/api/status", "/api/market?market=spot&symbol=BTCUSDT", "/api/signals", "/api/decisions", "/api/orders",
              "/api/fills", "/api/positions?status=open", "/api/positions?status=closed", "/api/ledger", "/api/equity",
              "/api/predictions", "/api/models", "/api/jobs", "/api/backtests", "/api/data-quality", "/api/errors",
              "/api/audit", "/api/settings", "/api/report", "/api/live/stats", "/api/export/exchange_ordenes.csv",
              "/api/export/simulacion_posiciones.csv", "/api/export/decisiones.csv", "/"]:
        assert c.get(p).status_code == 200, p


def test_health_is_public_and_minimal(client):
    c, core, _ = client
    r = c.get("/api/health")
    assert r.status_code == 200 and r.json()["ok"] is True
    assert set(r.json()) <= {"ok", "simulacion", "recopilacion", "ultimo_ciclo", "cuenta_modo", "cuenta_claves",
                             "modelos_activos", "trabajos_en_curso"}
    assert c.get("/api/report").status_code == 401  # el reporte sí requiere sesión
    assert c.get("/api/export/decisiones.csv").status_code == 401
