"""Indicadores probados contra referencias: tabla publicada de RSI de Wilder (StockCharts) y pandas."""
import numpy as np
import pandas as pd
import pytest

from app.agent import metrics as MT
from app.agent import strategy as SG
from app.agent import ta

# Ejemplo clásico del RSI de Wilder (StockCharts, "Relative Strength Index", hoja de cálculo de ejemplo)
CLOSES = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42, 45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28, 46.00, 46.03, 46.41,
          46.22, 45.64, 46.21, 46.25, 45.71, 46.45, 45.78, 45.35, 44.03, 44.18, 44.22, 44.57, 43.42, 42.66, 43.13]
RSI_REF = [70.53, 66.32, 66.55, 69.41, 66.36, 57.97, 62.93, 63.26, 56.06, 62.38, 54.71, 50.42, 39.99, 41.46, 41.87, 45.46, 37.30, 33.08, 37.77]


def test_rsi_wilder_matches_published_table():
    r = ta.rsi_wilder(CLOSES)
    assert np.isnan(r[:14]).all()
    # la tabla publicada redondea las medias a 2 decimales: la diferencia máxima esperada es < 0.1 puntos
    assert r[14:] == pytest.approx(RSI_REF, abs=0.1)


def series(n=400, seed=2):
    rng = np.random.default_rng(seed)
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.02, n)))
    h, lo = c * (1 + rng.uniform(0, 0.02, n)), c * (1 - rng.uniform(0, 0.02, n))
    v = rng.uniform(100, 1000, n)
    return c, h, lo, v


def test_macd_bollinger_vwap_atr_match_pandas():
    c, h, lo, v = series()
    s = pd.Series(c)
    m, sig, hist = ta.macd(c)
    pm = s.ewm(span=12, adjust=False).mean() - s.ewm(span=26, adjust=False).mean()
    assert m[-100:] == pytest.approx(pm.values[-100:], rel=1e-6, abs=1e-6)  # la siembra distinta se olvida
    mid, up, low = ta.bollinger(c)
    assert up[19:] == pytest.approx((s.rolling(20).mean() + 2 * s.rolling(20).std(ddof=0)).values[19:], rel=1e-9)
    tp = pd.Series((h + lo + c) / 3)
    vw = (tp * v).rolling(20).sum() / pd.Series(v).rolling(20).sum()
    assert ta.vwap(h, lo, c, v)[19:] == pytest.approx(vw.values[19:], rel=1e-9)
    tr = pd.concat([pd.Series(h - lo), (pd.Series(h) - s.shift()).abs(), (pd.Series(lo) - s.shift()).abs()], axis=1).max(axis=1)
    atr_pd = tr.ewm(alpha=1 / 14, adjust=False).mean()
    assert ta.atr_wilder(h, lo, c)[-100:] == pytest.approx(atr_pd.values[-100:], rel=1e-6)


def test_indicators_use_only_past():
    c, h, lo, v = series()
    a = ta.rsi_wilder(c)[200]
    c2 = c.copy()
    c2[201:] *= 3
    assert ta.rsi_wilder(c2)[200] == a


def test_metrics_wilson_kelly_breakeven():
    lo, hi = MT.wilson(55, 100)
    assert lo == pytest.approx(0.4524, abs=1e-3) and hi == pytest.approx(0.6431, abs=1e-3)
    assert MT.kelly(0.6, 1.5) == pytest.approx(0.6 - 0.4 / 1.5)
    assert MT.breakeven_winrate(1.5) == pytest.approx(0.4)
    m = MT.trade_metrics([{"pnl": 10, "ret": 0.1}, {"pnl": -5, "ret": -0.05}, {"pnl": 20, "ret": 0.2}], [100, 110, 105, 125], 100)
    assert m["profit_factor"] == pytest.approx(6.0) and m["win_rate"] == pytest.approx(2 / 3) and m["max_drawdown_pct"] < 0


def test_plan_has_sl_tp_size_before_entry_and_costs():
    p = SG.Params()
    plan = SG.plan_entry(100.0, 2.0, 50000, 50000, 5000, None, p)
    assert plan["ok"] and plan["sl"] < plan["precio_entrada"] < plan["tp"]
    assert plan["rr_neto"] < plan["rr_bruto"] and plan["rr_neto"] >= 1
    assert plan["riesgo_usdt"] <= 50000 * p.riesgo_base + 1e-6 and plan["notional"] <= 5000 + 1e-6
    # con historia suficiente y acierto alto, Kelly fraccional sube el riesgo sin pasar del tope
    plan2 = SG.plan_entry(100.0, 2.0, 50000, 50000, 1e9, {"n": 200, "ganadoras": 130}, p)
    assert p.riesgo_base < plan2["riesgo_frac"] <= p.riesgo_max and "Kelly" in plan2["tamano"]["metodo"]
    # costos altísimos: RR neto < 1, no se opera
    assert not SG.plan_entry(100.0, 0.05, 50000, 50000, 5000, None, p)["ok"]


def test_exit_priority_and_backtest_costs():
    p = SG.Params()
    pos = {"sl": 95.0, "tp": 110.0}
    assert SG.check_exit(pos, 100, 111, 94, 100, True, 1, p)[0] == "stop loss"  # SL y TP en la misma vela: SL
    assert SG.check_exit(pos, 93, 99, 90, 95, False, 1, p) == ("stop (apertura bajo el SL)", 93)
    assert SG.check_exit(pos, 100, 112, 99, 105, False, 1, p) == ("take profit", 110.0)
    assert SG.check_exit(pos, 100, 105, 99, 101, True, 1, p)[0] == "señal contraria"
    assert SG.check_exit(pos, 100, 105, 99, 101, False, 10, p)[0] == "tiempo máximo"
    c, h, lo, v = series(300)
    velas = [{"fecha": f"d{i}", "open": c[i - 1] if i else c[0], "high": h[i], "low": lo[i], "close": c[i], "volume": v[i]} for i in range(300)]
    P = ta.panel(velas)
    prob = np.full(300, 0.6)
    bt = SG.backtest(P, prob, 210, 299, p)
    assert bt["metricas"]["operaciones"] > 0 and bt["metricas"]["costos_totales"] > 0
    assert all(t["motivo"] for t in bt["operaciones"])
    nocost = SG.backtest(P, prob, 210, 299, SG.Params(comision=0, medio_spread=0, deslizamiento=0))
    assert nocost["curva"][-1] > bt["curva"][-1]  # los costos siempre restan
