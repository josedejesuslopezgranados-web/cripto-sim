"""Cuenta de práctica (Binance Spot Testnet) contra un servidor FALSO: las pruebas nunca contactan al exchange."""
import json
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from app import state as ST
from app.live import BinanceTestnetTrader, LiveError, sign
from app.server import create_app
from tests.conftest import force_entry, make_core, poll

SECRET = "secreto-de-prueba"


class FakeTestnet:
    def __init__(self):
        self.calls = []
        self.orders = {}
        self.btc = 0.0
        self.fail_next_order = None  # 'timeout' | 'reject'

    def __call__(self, req: httpx.Request):
        u = urlparse(str(req.url))
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/api/v3/time":
            return httpx.Response(200, json={"serverTime": 1})
        if u.path == "/api/v3/exchangeInfo":
            return httpx.Response(200, json={"symbols": [{"symbol": q.get("symbol"), "status": "TRADING", "baseAsset": "BTC",
                                                          "baseAssetPrecision": 8, "filters": [
                                                              {"filterType": "LOT_SIZE", "stepSize": "0.00001000"},
                                                              {"filterType": "NOTIONAL", "minNotional": "5.00000000"}]}]})
        if u.path == "/api/v3/ticker/price":
            return httpx.Response(200, json={"symbol": q.get("symbol"), "price": "60000"})
        raw = u.query.rsplit("&signature=", 1)
        assert req.headers.get("X-MBX-APIKEY") == "clave-de-prueba"
        assert raw[1] == sign(SECRET, raw[0]), "firma incorrecta"
        self.calls.append((req.method, u.path, q))
        if u.path == "/api/v3/account":
            return httpx.Response(200, json={"canTrade": True, "canWithdraw": True, "canDeposit": True,
                                             "balances": [{"asset": "USDT", "free": "100", "locked": "0"},
                                                          {"asset": "BTC", "free": str(self.btc), "locked": "0"}],
                                             "permissions": ["SPOT"]})
        if u.path == "/api/v3/order/test":
            return httpx.Response(200, json={})
        if u.path == "/api/v3/order" and req.method == "POST":
            if self.fail_next_order == "timeout":
                self.fail_next_order = None
                raise httpx.ReadTimeout("simulado")
            if self.fail_next_order == "reject":
                self.fail_next_order = None
                return httpx.Response(400, json={"code": -2010, "msg": "Account has insufficient balance"})
            cid = q["newClientOrderId"]
            if q["side"] == "BUY":
                qty = float(q["quoteOrderQty"]) / 60000
                self.btc += qty * 0.999  # comisión cobrada en BTC
                self.orders[cid] = {"status": "FILLED", "executedQty": str(qty), "cummulativeQuoteQty": q["quoteOrderQty"]}
            else:
                qty = float(q["quantity"])
                assert qty <= self.btc + 1e-12, "vendió más de lo que tiene"
                self.btc -= qty
                self.orders[cid] = {"status": "FILLED", "executedQty": str(qty), "cummulativeQuoteQty": str(qty * 60000)}
            return httpx.Response(200, json={"orderId": 123, "symbol": q["symbol"]})
        if u.path == "/api/v3/order" and req.method == "GET":
            if getattr(self, "lag", 0) > 0:  # el testnet tarda en registrar la orden
                self.lag -= 1
                return httpx.Response(400, json={"code": -2013, "msg": "Order does not exist."})
            o = self.orders.get(q["origClientOrderId"])
            if not o:
                return httpx.Response(400, json={"code": -2013, "msg": "Order does not exist."})
            return httpx.Response(200, json=o)
        return httpx.Response(404)


def live_env(tmp_path, overrides=None):
    core, clock, fake = make_core(tmp_path, overrides=overrides)
    srv = FakeTestnet()
    core.live._factory = lambda k, s, venue=None: BinanceTestnetTrader(k, s, transport=httpx.MockTransport(srv))
    core.live.clock = clock
    return core, clock, fake, srv


def write_keys(core):
    (core.data_dir / "binance_testnet_claves.env").write_text(
        f"BINANCE_TESTNET_API_KEY=clave-de-prueba\nBINANCE_TESTNET_API_SECRET={SECRET}\n")


def started(core, clock):
    core.collector.poll_once(); core.engine.start("prueba"); poll(core, clock, 1)


def test_binance_signature_matches_official_example():
    q = "symbol=LTCBTC&side=BUY&type=LIMIT&timeInForce=GTC&quantity=1&price=0.1&recvWindow=5000&timestamp=1499827319559"
    secret = "NhqPtmdSJYdKjVHjA7PZj4Mge3R5YNiP1e3UZjInClVN65XAbvqqM6A7H5fATj0j"  # ejemplo público de la documentación de Binance
    assert sign(secret, q) == "c8db56825ae71d6d79447849e617115f4a920fa2acdcab2b053c4b2838bd6b71"


def test_off_by_default_and_template_keys_ignored(tmp_path):
    core, clock, fake, srv = live_env(tmp_path)
    assert core.live.mode() == "off"
    assert (core.data_dir / "binance_testnet_claves.env").exists() and not core.live.keys_configured()
    with pytest.raises(LiveError, match="claves"):
        core.live.set_mode("demo", "prueba")
    started(core, clock)
    force_entry(core, "spot", "BTCUSDT")
    assert srv.calls == []  # nada se envió al exchange


def test_only_practice_modes_exist(tmp_path):
    core, clock, fake, srv = live_env(tmp_path)
    write_keys(core)
    with pytest.raises(LiveError, match="Modo inválido"):
        core.live.set_mode("real", "prueba")
    assert not core.live.real_money()
    assert core.live.set_mode("demo", "prueba")["modo"] == "demo"


def test_ensayo_validates_without_executing(tmp_path):
    core, clock, fake, srv = live_env(tmp_path)
    write_keys(core)
    core.live.set_mode("ensayo", "prueba")
    started(core, clock)
    pid = force_entry(core, "spot", "BTCUSDT")
    assert [c[1] for c in srv.calls if c[0] == "POST"] == ["/api/v3/order/test"]
    core.engine.close_position(pid, "cierre_manual", "prueba")
    assert all(c[1] != "/api/v3/order" or c[0] == "GET" for c in srv.calls)
    assert [r["status"] for r in core.db.query("SELECT status FROM live_orders ORDER BY id")] == ["ensayo_ok", "ensayo_ok"]


def test_demo_buy_then_sell_only_what_bot_bought(tmp_path):
    core, clock, fake, srv = live_env(tmp_path)
    write_keys(core)
    core.live.set_mode("demo", "prueba")
    started(core, clock)
    pid = force_entry(core, "spot", "BTCUSDT")
    buy = core.db.one("SELECT * FROM live_orders WHERE side='BUY'")
    assert buy["status"] == "ejecutada" and buy["quote_filled"] == pytest.approx(10.0) and buy["venue"] == "binance_testnet"
    post = [c for c in srv.calls if c[0] == "POST" and c[1] == "/api/v3/order"][0][2]
    assert post["type"] == "MARKET" and post["quoteOrderQty"] == "10"
    core.engine.close_position(pid, "cierre_manual", "prueba")
    sell = core.db.one("SELECT * FROM live_orders WHERE side='SELL'")
    assert sell["status"] == "ejecutada" and sell["qty"] <= buy["executed_qty"] * 0.999 + 1e-12
    assert abs(sell["qty"] * 1e5 - round(sell["qty"] * 1e5)) < 1e-6  # respeta stepSize 0.00001
    assert core.live.committed() == pytest.approx(0.0)
    s = core.live.summary()
    assert s["operaciones_cerradas"] == 1 and not s["dinero_real"]


def test_limits_and_symbols(tmp_path):
    core, clock, fake, srv = live_env(tmp_path, overrides={"risk": {"max_positions_per_symbol": 5}})
    write_keys(core)
    core.live.set_mode("demo", "prueba")
    started(core, clock)
    core.cfg.set("live.demo_max_open_usdt", 15)
    bt = core.db.scalar("SELECT MAX(open_time) FROM candles WHERE market='spot'")
    force_entry(core, "spot", "BTCUSDT", bar_time=bt)
    force_entry(core, "spot", "BTCUSDT", bar_time=bt + 1)
    core.cfg.set("live.demo_symbols", "ETHUSDT")
    force_entry(core, "spot", "BTCUSDT", bar_time=bt + 2)
    rows = core.db.query("SELECT status, detail FROM live_orders ORDER BY id")
    assert [r["status"] for r in rows] == ["ejecutada", "descartada", "descartada"]
    assert "tope" in rows[1]["detail"] and "permitidos" in rows[2]["detail"]
    assert core.live.committed() <= 15


def test_timeout_is_confirmed_or_pauses(tmp_path):
    core, clock, fake, srv = live_env(tmp_path, overrides={"risk": {"max_positions_per_symbol": 5}})
    write_keys(core)
    core.live.set_mode("demo", "prueba")
    started(core, clock)
    srv.fail_next_order = "timeout"  # el exchange no responde y la orden NO quedó registrada
    force_entry(core, "spot", "BTCUSDT")
    assert core.db.one("SELECT status FROM live_orders")["status"] == "desconocido"
    assert core.live.mode() == "pausado"
    assert any("desconocido" in e["message"] for e in ST.blocking_errors(core.db))
    bt = core.db.scalar("SELECT MAX(open_time) FROM candles WHERE market='spot'")
    force_entry(core, "spot", "BTCUSDT", bar_time=bt + 5)  # bloqueado: error sin resolver
    assert core.db.scalar("SELECT COUNT(*) FROM live_orders") == 1


def test_rejection_pauses_and_simulation_continues(tmp_path):
    core, clock, fake, srv = live_env(tmp_path)
    write_keys(core)
    core.live.set_mode("demo", "prueba")
    started(core, clock)
    srv.fail_next_order = "reject"
    pid = force_entry(core, "spot", "BTCUSDT")
    assert pid  # la simulación abrió su posición igualmente
    assert core.live.mode() == "pausado"


def test_api_never_exposes_keys(tmp_path):
    core, clock, fake, srv = live_env(tmp_path)
    write_keys(core)
    c = TestClient(create_app(core), base_url="http://127.0.0.1:8765")
    tok = c.post("/api/login", json={"password": "test-password-1"}, headers={"Origin": "http://127.0.0.1:8765"}).json()["csrf"]
    h = {"Origin": "http://127.0.0.1:8765", "X-CSRF-Token": tok}
    assert c.post("/api/live/mode", json={"modo": "real"}, headers=h).status_code == 400
    assert c.post("/api/live/mode", json={"modo": "ensayo"}, headers=h).status_code == 200
    texts = [c.get(p).text for p in ("/api/live", "/api/status", "/api/settings", "/api/audit", "/api/live/stats", "/api/report")]
    texts.append(c.post("/api/live/check", headers=h).text)
    assert not any(SECRET in t or "clave-de-prueba" in t for t in texts)
    assert repr(core.live.trader()) == "BinanceTestnetTrader(claves=ocultas)"


def test_exchange_balance_and_stats(tmp_path):
    core, clock, fake, srv = live_env(tmp_path)
    write_keys(core)
    core.live.set_mode("demo", "prueba")
    snap = core.live.snapshot_balance(force=True)
    assert snap["usdt"] == 100 and snap["total_usdt"] == 100
    started(core, clock)
    pid = force_entry(core, "spot", "BTCUSDT")
    core.engine.close_position(pid, "cierre_manual", "prueba")
    clock.advance(400_000)
    core.live.snapshot_balance(force=True)
    st = core.live.stats()
    assert st["total"]["operaciones"] == 1 and "BTCUSDT" in st["por_simbolo"]
    assert st["saldo_inicial"]["total_usdt"] == 100 and len(st["curva"]) == 2
    assert st["salidas_por_motivo"] == {"cierre_manual": 1}


def test_auto_activate_demo_respects_manual_off(tmp_path):
    core, clock, fake, srv = live_env(tmp_path)
    core.cfg.set("live.auto_activate_demo", True)
    core.collector.poll_once()
    assert core.live.mode() == "off"  # sin claves no hace nada
    write_keys(core)
    clock.advance(61_000); core.collector.poll_once()
    assert core.live.mode() == "demo"
    core.live.set_mode("off", "usuario")
    clock.advance(61_000); core.collector.poll_once()
    assert core.live.mode() == "off"  # el apagado manual prevalece


def test_neural_fallback_to_rules_when_model_missing(tmp_path):
    core, clock, fake = make_core(tmp_path)
    core.cfg.set("strategy.policy_spot", "neural")
    core.cfg.set("strategy.neural_fallback_rules", True)
    pol, why = core.engine.policy_for("spot", "BTCUSDT")
    assert pol is not None and pol.name == "rules" and "respaldo" in pol.label and why is None


def test_research_runs(tmp_path):
    from app.research import approved_symbols, run
    core, clock, fake = make_core(tmp_path, days=40)
    core.jobs.run_now(core.jobs.submit("history", {"days": 30}))
    out = run(core.db, core.cfg, apply_params=True)
    assert len(out["rejilla"]) == 6 and len(out["periodos"]) == 4
    assert approved_symbols(core.db) == out["aprobados"]
    for sym, d in out["por_simbolo"].items():
        if d["aprobado"]:
            assert d["neto_confirmacion"] > 0 and d["ops_confirmacion"] >= 5


def test_testnet_lag_does_not_pause_and_resume_after_brake(tmp_path, monkeypatch):
    import app.live as L
    monkeypatch.setattr(L.time, "sleep", lambda s: None)
    core, clock, fake, srv = live_env(tmp_path)
    write_keys(core)
    core.live.set_mode("demo", "prueba")
    started(core, clock)
    srv.lag = 1  # la primera consulta de la orden responde -2013
    force_entry(core, "spot", "BTCUSDT")
    assert core.db.one("SELECT status FROM live_orders")["status"] == "ejecutada" and core.live.mode() == "demo"
    core.live.pause("prueba de freno")
    core.cfg.set("live.auto_activate_demo", True)
    core.cfg.base["live"]["reanudar_tras_freno"] = True
    assert core.live.maybe_auto_activate() == "demo"
    core.live.pause("segundo freno")
    clock.advance(61_000)
    assert core.live.maybe_auto_activate() is None and core.live.mode() == "pausado"  # solo una vez por arranque


def test_reconcile_sends_pending_sells_and_confirms_unknown(tmp_path):
    core, clock, fake, srv = live_env(tmp_path)
    write_keys(core)
    core.live.set_mode("demo", "prueba")
    started(core, clock)
    pid = force_entry(core, "spot", "BTCUSDT")
    core.live.pause("freno de prueba")
    core.engine.close_position(pid, "cierre_manual", "prueba")
    assert core.db.one("SELECT status FROM live_orders WHERE side='SELL'")["status"] == "pendiente_manual"
    assert core.live.reconcile(force=True)["ventas_enviadas"] == 0  # en pausa no se toca nada
    core.live.set_mode("demo", "prueba")
    # una orden que quedó 'desconocido' pero sí se ejecutó en el exchange
    srv.orders["cs-desconocida"] = {"status": "FILLED", "executedQty": "0.0001", "cummulativeQuoteQty": "6"}
    core.db.execute("INSERT INTO live_orders(sim_client_id,client_id,created_at,mode,symbol,side,status,venue) VALUES(?,?,?,?,?,?,?,?)",
                    ("x", "cs-desconocida", 1, "demo", "BTCUSDT", "BUY", "desconocido", "binance_testnet"))
    out = core.live.reconcile(force=True)
    assert out["ventas_enviadas"] == 1 and out["confirmadas"] == 1
    sell = core.db.one("SELECT * FROM live_orders WHERE side='SELL'")
    assert sell["status"] == "ejecutada" and sell["qty"] > 0
    assert core.db.one("SELECT status FROM live_orders WHERE client_id='cs-desconocida'")["status"] == "ejecutada"
    assert srv.btc >= -1e-12  # nunca vendió más de lo que tenía


def test_real_endpoint_is_rejected():
    for real in ("https://api.binance.com", "https://api1.binance.com/", "https://api.mexc.com", "http://testnet.binance.vision.evil.com"):
        with pytest.raises(LiveError, match="Endpoint rechazado"):
            BinanceTestnetTrader("k", "s", base=real)
    assert BinanceTestnetTrader("k", "s").base == "https://testnet.binance.vision"
