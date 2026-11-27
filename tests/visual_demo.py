"""SOLO PARA VERIFICACIÓN VISUAL. Levanta el dashboard con DATOS SINTÉTICOS (FakeExchange) en un
directorio temporal, para revisar la interfaz sin conexión a Binance. El dashboard muestra la etiqueta
'DATOS SINTÉTICOS DE PRUEBA'. Uso: python -m tests.visual_demo [puerto]"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("CRIPTOSIM_PASSWORD", "demo-visual-123")

from app.server import create_app  # noqa: E402
from app.training import promote  # noqa: E402
from tests.conftest import make_core  # noqa: E402


class DemoTestnet:
    """Servidor FALSO de la cuenta de práctica para la demo visual (precio = último cierre sintético)."""

    def __init__(self, fake):
        self.fake, self.usdt, self.hold, self.orders = fake, 10_000.0, {}, {}

    def price(self, sym):
        self.fake._ensure(1)
        base = {"BTCUSDT": 1.0, "ETHUSDT": 0.05, "SOLUSDT": 0.0025}.get(sym, 1.0)
        return self.fake.closes[-1] * base

    def __call__(self, req):
        import httpx
        from urllib.parse import parse_qs, urlparse
        u = urlparse(str(req.url)); q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/api/v3/time":
            return httpx.Response(200, json={"serverTime": 1})
        if u.path == "/api/v3/exchangeInfo":
            s = q.get("symbol")
            return httpx.Response(200, json={"symbols": [{"symbol": s, "status": "TRADING", "baseAsset": s[:-4], "filters": [
                {"filterType": "LOT_SIZE", "stepSize": "0.00001000"}, {"filterType": "NOTIONAL", "minNotional": "5"}]}]})
        if u.path == "/api/v3/ticker/price":
            return httpx.Response(200, json={"symbol": q.get("symbol"), "price": str(self.price(q.get("symbol")))})
        if u.path == "/api/v3/account":
            bal = [{"asset": "USDT", "free": str(self.usdt), "locked": "0"}] + [
                {"asset": a, "free": str(v), "locked": "0"} for a, v in self.hold.items()]
            return httpx.Response(200, json={"canTrade": True, "canWithdraw": False, "balances": bal, "permissions": ["SPOT"]})
        if u.path == "/api/v3/order/test":
            return httpx.Response(200, json={})
        if u.path == "/api/v3/order" and req.method == "POST":
            s, px = q["symbol"], self.price(q["symbol"]); a = s[:-4]
            if q["side"] == "BUY":
                quote = float(q["quoteOrderQty"]); qty = quote / px
                self.usdt -= quote; self.hold[a] = self.hold.get(a, 0) + qty * 0.999
            else:
                qty = float(q["quantity"]); quote = qty * px * 0.999
                self.usdt += quote; self.hold[a] = self.hold.get(a, 0) - qty
            self.orders[q["newClientOrderId"]] = {"status": "FILLED", "executedQty": str(qty), "cummulativeQuoteQty": str(quote)}
            return httpx.Response(200, json={"orderId": len(self.orders)})
        if u.path == "/api/v3/order":
            return httpx.Response(200, json=self.orders.get(q["origClientOrderId"], {"status": "NEW"}))
        return httpx.Response(404)


def build(port: int):
    d = Path(tempfile.mkdtemp(prefix="criptosim_demo_"))
    core, clock, fake = make_core(d, overrides={"app": {"port": port},
                                                "collector": {"spot_symbols": ["BTCUSDT", "ETHUSDT"],
                                                              "futures_symbols": ["BTCUSDT", "ETHUSDT"]}}, days=40)
    for kind, p in (("history", {"days": 30}), ("train", {"scope": "futures"})):
        core.jobs.run_now(core.jobs.submit(kind, p))
    promote(core.db, core.cfg, 1, "demo")
    core.cfg.set("strategy.policy_futures", "neural")
    # cuenta de práctica FALSA para ver las estadísticas del exchange en la interfaz
    import httpx
    from app.live import BinanceTestnetTrader
    srv = DemoTestnet(fake)
    core.live._factory = lambda k, s, venue=None: BinanceTestnetTrader(k, s, transport=httpx.MockTransport(srv))
    core.live.clock = clock
    (core.data_dir / "binance_testnet_claves.env").write_text("BINANCE_TESTNET_API_KEY=demo\nBINANCE_TESTNET_API_SECRET=demo\n")
    core.cfg.set("live.demo_symbols", ["BTCUSDT", "ETHUSDT"])
    core.live.set_mode("demo", "demo")
    core.live.snapshot_balance(force=True)
    core.engine.start("demo")
    for i in range(500):
        clock.advance(60_000)
        core.collector.poll_once()
        if i % 5 == 0:
            core.live.snapshot_balance(force=True)
    core.jobs.run_now(core.jobs.submit("backtest", {"market": "spot", "policy": "rules"}))
    core.jobs.run_now(core.jobs.submit("train", {"scope": "spot"}))
    # agente de IA con MEXC y Ollama FALSOS (solo para la demo visual)
    from app.agent.data import DailySource
    from app.agent.llm import Gateway
    from tests.test_agent import T_NOW, FakeMexcDaily, FakeOllama
    mexc, oll = FakeMexcDaily(), FakeOllama()
    ag = core.agent
    ag.clock = lambda: T_NOW
    ag.source_factory = lambda src: DailySource(src, transport=httpx.MockTransport(mexc), sleep=lambda s: None)
    ag.gw = Gateway(core.data_dir, transport=httpx.MockTransport(oll), clock=lambda: 0)
    core.cfg.set("agent.simbolos", ["BTCUSDT", "ETHUSDT"])
    ag.set_state("activo", "demo")
    ag.tick()
    ag.analyze("SOLUSDT")
    ag.replay("BTCUSDT")
    fake.down = True  # para mostrar errores/caducidad en la vista de datos
    clock.advance(30_000)
    core.collector.poll_once()
    fake.down = False
    clock.advance(15_000)
    core.collector.poll_once()
    return core


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8765
    core = build(port)
    uvicorn.run(create_app(core), host="127.0.0.1", port=port, log_level="warning")
