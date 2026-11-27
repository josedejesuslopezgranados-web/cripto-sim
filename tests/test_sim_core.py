"""Presupuesto, apalancamiento, mínimos/precisión, ejecuciones con deslizamiento y huecos."""
import pytest

from app import sim_core as S
from tests.fakes import FUT_INST, SPOT_INST

SPOT = {**SPOT_INST, "symbol": "BTCUSDT"}
FUT = {**FUT_INST, "symbol": "BTCUSDT"}


def test_spot_budget_includes_entry_fee():
    r = S.size_entry(SPOT, "long", 60000.0, 10.0, 1, 0.0005, 1000)
    assert r.ok
    assert r.notional + r.fee <= 10.0 + 1e-12
    assert r.budget_used == pytest.approx(r.notional + r.fee)
    assert r.qty == pytest.approx(round(r.qty, 6))  # respeta 6 decimales
    assert 10.0 - r.budget_used < 60000.0 * 1e-6 * 1.001  # no deja más de un incremento sin usar


def test_spot_min_qty_rejects_with_reason():
    inst = {**SPOT, "min_qty": 0.001}
    r = S.size_entry(inst, "long", 60000.0, 10.0, 1, 0.0005, 1000)
    assert not r.ok and "cantidad mínima" in r.reasons[0]


def test_spot_min_notional_rejects():
    inst = {**SPOT, "min_notional": 20.0}
    r = S.size_entry(inst, "long", 60000.0, 10.0, 1, 0.0005, 1000)
    assert not r.ok and "mínimo de Binance" in r.reasons[0]


def test_spot_no_short():
    assert not S.size_entry(SPOT, "short", 100, 10, 1, 0.001, 1000).ok


def test_futures_leverage_reduces_margin_not_notional():
    r1 = S.size_entry(FUT, "long", 60000.0, 10.0, 1, 0.0002, 1000)
    r10 = S.size_entry(FUT, "long", 60000.0, 10.0, 10, 0.0002, 1000)
    assert r1.ok and r10.ok
    assert r1.notional == pytest.approx(r10.notional)          # el nominal NO se multiplica
    assert r10.margin == pytest.approx(r1.notional / 10)       # solo baja el margen
    assert r1.notional + r1.fee <= 10.0
    assert r1.qty == 1 and r1.notional == pytest.approx(6.0)    # 1 contrato de 0.0001 BTC


def test_futures_contract_too_big_rejected():
    inst = {**FUT, "contract_size": 0.01}  # 600 USDT por contrato
    r = S.size_entry(inst, "long", 60000.0, 10.0, 20, 0.0002, 1000)
    assert not r.ok and "contrato" in r.reasons[0]


def test_futures_leverage_above_max_rejected():
    r = S.size_entry({**FUT, "max_leverage": 5}, "long", 60000.0, 10.0, 10, 0.0002, 1000)
    assert not r.ok and "máximo" in r.reasons[0]


def test_insufficient_cash_rejected():
    r = S.size_entry(SPOT, "long", 60000.0, 10.0, 1, 0.0005, 3.0)
    assert not r.ok and any("insuficiente" in x for x in r.reasons)


def test_not_tradable_rejected():
    assert not S.size_entry({**SPOT, "tradable": False}, "long", 1, 10, 1, 0, 100).ok


def test_entry_exit_fills_apply_spread_and_slippage():
    px, sp, sl = S.entry_fill("long", 99.0, 101.0, 10)
    assert px == pytest.approx(101.0 * 1.001) and sp == pytest.approx(1.0) and sl > 0
    px2, _, _ = S.exit_fill("long", 99.0, 101.0, 10)
    assert px2 == pytest.approx(99.0 * 0.999)


def _pos(**kw):
    base = {"market": "futures", "side": "long", "qty": 1, "contract_size": 1.0, "entry_price": 100.0,
            "entry_fee": 0.01, "notional": 100.0, "margin": 20.0, "stop_price": 98.0, "target_price": 104.0,
            "liq_price": 81.0, "max_hold_until": None, "funding_paid": 0.0}
    base.update(kw)
    return base


def test_stop_gap_executes_worse_than_stop():
    ex = S.check_exit_quote(_pos(), bid=95.0, ask=95.1, mark=95.0, now=0)
    assert ex == ("stop_con_hueco", 95.0)  # referencia = precio observado, no el stop


def test_bar_stop_first_when_both_hit_and_gap_at_open():
    p = _pos()
    assert S.check_exit_bar(p, 101, 105, 97, 103)[0] == "stop"
    assert S.check_exit_bar(p, 96, 99, 95, 98) == ("stop_con_hueco", 96)
    assert S.check_exit_bar(p, 105, 106, 104.5, 105)[0] == "objetivo"


def test_liquidation_precedes_and_loss_capped_at_margin():
    p = _pos(stop_price=None)
    assert S.check_exit_quote(p, 80, 80.1, 80.5, 0)[0] == "liquidacion"
    assert S.price_pnl(p, 50.0) == pytest.approx(-20.0)  # margen aislado


def test_liquidation_price_formula():
    assert S.liquidation_price("long", 100, 5, 0.004) == pytest.approx(100 * (1 - 0.2 + 0.004))
    assert S.liquidation_price("short", 100, 5, 0.004) == pytest.approx(100 * (1 + 0.2 - 0.004))


def test_price_move_vs_money_vs_margin():
    p = _pos(margin=20.0)  # 5x
    m = S.outcome_metrics(p, 99.0, 0.01)
    assert m["price_move_pct"] == pytest.approx(-1.0)
    assert m["pnl_price_usdt"] == pytest.approx(-1.0)
    assert m["pnl_net_usdt"] == pytest.approx(-1.02)
    assert m["pnl_on_margin_pct"] == pytest.approx(-1.02 / 20 * 100)  # ≈ -5.1 % sobre margen


def test_short_pnl_sign():
    p = _pos(side="short")
    assert S.price_pnl(p, 90.0) == pytest.approx(10.0)
