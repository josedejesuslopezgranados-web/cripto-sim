"""Información ampliada del agente: indicadores sin futuro, pesos por volatilidad, miedo/codicia y modelos alternativos."""
import json

import httpx
import numpy as np

from app.agent import context as CX
from app.agent.llm import Gateway


def velas(n=400, seed=1):
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.03, n)))
    return [{"fecha": f"d{k}", "open": c[k], "high": c[k] * 1.01, "low": c[k] * 0.99, "close": c[k], "volume": 1000 + k} for k in range(n)]


def test_extended_uses_only_past():
    v = velas()
    a = CX.extended(v, 300)
    v2 = [dict(x) for x in v]
    for x in v2[301:]:
        x["close"] *= 5  # cambiar el futuro no cambia lo calculado en la vela 300
    assert CX.extended(v2, 300) == a
    assert a["tendencia_larga"] in ("alcista", "bajista") and 0 <= a["percentil_volatilidad_1a"] <= 1
    assert a["volumen_relativo_20d"] > 0 and a["atr14_pct"] > 0


class FakeDB:
    def __init__(self, series):
        self.series = series

    def query(self, sql, args):
        _, sym, lim = args
        c = self.series.get(sym, [])
        return [{"close": x} for x in c[::-1][:lim]]


def test_vol_weights_favor_calm_assets_and_sum_one():
    rng = np.random.default_rng(3)
    calm = list(100 * np.exp(np.cumsum(rng.normal(0, 0.01, 60))))
    wild = list(100 * np.exp(np.cumsum(rng.normal(0, 0.06, 60))))
    w = CX.vol_weights(FakeDB({"A": calm, "B": wild, "C": calm}), "mexc", ["A", "B", "C"])
    assert abs(sum(w.values()) - 1) < 1e-9 and w["A"] > w["B"]
    assert max(w.values()) <= 2 / 3 + 1e-9
    assert CX.vol_weights(FakeDB({}), "mexc", ["A", "B"]) == {"A": 0.5, "B": 0.5}


def test_market_context_and_fear_greed():
    rng = np.random.default_rng(5)
    up = list(100 * np.exp(np.cumsum(rng.normal(0.004, 0.01, 260))))
    m = CX.market(FakeDB({"BTCUSDT": up, "ETHUSDT": up}), "mexc", ["BTCUSDT", "ETHUSDT"], {"valor": 70})
    assert m["regimen_btc"] == "alcista" and m["amplitud_sobre_sma200"] == 1.0 and m["miedo_codicia"]["valor"] == 70
    t = [0]
    fg = CX.FearGreed(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"data": [{"value": "23", "value_classification": "Extreme Fear"}]})),
                      clock=lambda: t[0])
    assert fg.get() == {"valor": 23, "clasificacion": "Extreme Fear", "fuente": "alternative.me"}
    bad = CX.FearGreed(transport=httpx.MockTransport(lambda r: httpx.Response(500)), clock=lambda: 0)
    assert bad.get() is None


def test_llm_uses_alternative_model_when_main_download_fails(tmp_path):
    pulled = []

    def oll(req):
        if req.url.path == "/api/pull":
            m = json.loads(req.content)["model"]
            pulled.append(m)
            return httpx.Response(500, text="dial tcp: i/o timeout") if m == "llama3.2:3b" else httpx.Response(200, json={"status": "success"})
        if req.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.40.18"})
        if req.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": pulled[-1]}] if len(pulled) > 1 else []})
        return httpx.Response(404)

    g = Gateway(tmp_path, transport=httpx.MockTransport(oll), clock=lambda: 0)
    assert g.status()["modelo_instalado"] is False
    out = g.pull_model()
    assert out["modelo"] == pulled[1] != "llama3.2:3b"
    st = g.status()
    assert st["modelo_instalado"] and st["alternativo"] and st["modelo"] == pulled[1]
    assert st["intentos_descarga"][0]["ok"] is False and st["intentos_descarga"][1]["ok"] is True
