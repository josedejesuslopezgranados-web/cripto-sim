"""Contabilidad, controles, bloqueos, desconexiones, datos caducados, duplicados y recuperación."""
import json

import pytest

from app import portfolio as PF
from app import state as ST
from app.core import AppCore
from tests.conftest import force_entry, last_bar, make_core, poll


def started(env):
    core, clock, fake = env
    core.collector.poll_once()
    core.engine.start("prueba")
    poll(core, clock, 1)
    return core, clock, fake


def test_capital_split_not_duplicated(env):
    core, _, _ = env
    s = PF.summary(core.db, {})
    assert s["cuentas"]["spot"]["inicial"] + s["cuentas"]["futures"]["inicial"] == pytest.approx(1000.0)
    assert s["total"]["patrimonio"] == pytest.approx(1000.0)


def test_entry_and_exit_accounting_consistent(env):
    core, clock, fake = started(env)
    pid_s = force_entry(core, "spot", "BTCUSDT")
    pid_f = force_entry(core, "futures", "BTCUSDT", side="short")
    assert pid_s and pid_f
    pos_f = core.db.one("SELECT * FROM positions WHERE id=?", (pid_f,))
    assert pos_f["notional"] + pos_f["entry_fee"] <= 10.0
    assert pos_f["margin"] == pytest.approx(pos_f["notional"] / 3)
    assert PF.consistency(core.db) == []
    core.engine.close_all("prueba")
    assert PF.consistency(core.db) == []
    s = PF.summary(core.db, core.engine.quotes)
    realized = core.db.scalar("SELECT SUM(realized_pnl) FROM positions")
    assert s["total"]["patrimonio"] == pytest.approx(1000.0 + realized)
    assert realized < 0  # spread + comisiones + deslizamiento sin movimiento de precio


def test_no_duplicate_order_for_same_bar(env):
    core, clock, _ = started(env)
    bt = last_bar(core, "spot", "BTCUSDT")
    core.cfg.set("risk.max_positions_per_symbol", 3)
    assert force_entry(core, "spot", "BTCUSDT", bar_time=bt)
    assert force_entry(core, "spot", "BTCUSDT", bar_time=bt) is None
    assert core.db.scalar("SELECT COUNT(*) FROM orders WHERE intent='entrada'") == 1
    d = core.db.one("SELECT * FROM decisions WHERE action='duplicado_ignorado'")
    assert d is None or "Ya existe" in d["reasons"]  # la decisión duplicada se ignora por clave única


def test_pause_blocks_entries_but_manages_exits(env):
    core, clock, fake = started(env)
    pid = force_entry(core, "spot", "BTCUSDT", stop_pct=0.001)
    core.engine.pause_entries("prueba")
    assert force_entry(core, "spot", "BTCUSDT", bar_time=last_bar(core, "spot", "BTCUSDT") + 1) is None
    d = core.db.query("SELECT reasons FROM decisions WHERE action='descartar' ORDER BY id DESC LIMIT 1")[0]
    assert "pausadas" in d["reasons"]
    p = core.db.one("SELECT stop_price FROM positions WHERE id=?", (pid,))
    core.engine.on_quote("spot", "BTCUSDT", {"bid": p["stop_price"] * 0.99, "ask": p["stop_price"] * 0.991, "last": p["stop_price"]})
    row = core.db.one("SELECT status, exit_reason, exit_price, stop_price FROM positions WHERE id=?", (pid,))
    assert row["status"] == "closed" and row["exit_reason"] == "stop_con_hueco"
    assert row["exit_price"] < row["stop_price"]  # el stop no garantiza la pérdida máxima
    assert ST.trading_state(core.db) == "entries_paused"


def test_stop_management_keeps_positions_but_liquidation_still_simulated(env):
    core, clock, fake = started(env)
    pid_s = force_entry(core, "spot", "BTCUSDT", stop_pct=0.001)
    pid_f = force_entry(core, "futures", "BTCUSDT", stop_pct=0.001)
    core.engine.stop_management("prueba")
    s = core.db.one("SELECT stop_price FROM positions WHERE id=?", (pid_s,))
    core.engine.on_quote("spot", "BTCUSDT", {"bid": s["stop_price"] * 0.98, "ask": s["stop_price"] * 0.981, "last": 1})
    assert core.db.scalar("SELECT status FROM positions WHERE id=?", (pid_s,)) == "open"
    f = core.db.one("SELECT liq_price FROM positions WHERE id=?", (pid_f,))
    core.engine.on_quote("futures", "BTCUSDT", {"bid": f["liq_price"] * 0.99, "ask": f["liq_price"] * 0.991,
                                                 "last": f["liq_price"] * 0.99, "mark": f["liq_price"] * 0.99})
    assert core.db.one("SELECT status, exit_reason FROM positions WHERE id=?", (pid_f,)) == {"status": "closed", "exit_reason": "liquidacion"}
    assert PF.consistency(core.db) == []


def test_close_all_does_not_change_state_or_capital(env):
    core, clock, _ = started(env)
    force_entry(core, "spot", "BTCUSDT")
    epoch = core.db.scalar("SELECT epoch FROM accounts WHERE name='spot'")
    core.engine.close_all("prueba")
    assert ST.trading_state(core.db) == "active"
    assert core.db.scalar("SELECT epoch FROM accounts WHERE name='spot'") == epoch
    assert core.db.scalar("SELECT initial FROM accounts WHERE name='spot'") == pytest.approx(500)


def test_reset_capital_requires_stopped_and_flat(env):
    core, clock, _ = started(env)
    force_entry(core, "spot", "BTCUSDT")
    with pytest.raises(ValueError):
        core.engine.reset_capital("prueba", 2000, 0.3)
    core.engine.close_all("prueba")
    with pytest.raises(ValueError):
        core.engine.reset_capital("prueba", 2000, 0.3)
    core.engine.stop_management("prueba")
    core.engine.reset_capital("prueba", 2000, 0.3)
    s = PF.summary(core.db, {})
    assert s["cuentas"]["spot"]["inicial"] == pytest.approx(600) and s["cuentas"]["futures"]["inicial"] == pytest.approx(1400)
    assert PF.consistency(core.db) == []


def test_stale_data_blocks_entries(env):
    core, clock, fake = started(env)
    fake.down = True
    poll(core, clock, 3, step_ms=60_000)  # > stale_seconds (90 s)
    assert force_entry(core, "spot", "BTCUSDT") is None
    reasons = core.db.query("SELECT reasons FROM decisions ORDER BY id DESC LIMIT 1")[0]["reasons"]
    assert "caducados" in reasons
    ev = core.db.query("SELECT kind FROM data_events WHERE kind='caducado'")
    assert ev
    assert core.db.scalar("SELECT COUNT(*) FROM errors WHERE resolved=0 AND component='conexion'") >= 1
    fake.down = False
    poll(core, clock, 1)
    assert core.db.scalar("SELECT COUNT(*) FROM errors WHERE resolved=0 AND component='conexion'") == 0


def test_blocking_error_and_accounting_inconsistency_block_entries(env):
    core, clock, _ = started(env)
    eid = ST.record_error(core.db, "x", "prueba", "fallo grave", blocking=True)
    assert force_entry(core, "spot", "BTCUSDT") is None
    ST.resolve(core.db, eid, "prueba")
    core.db.execute("UPDATE accounts SET cash=cash+5 WHERE name='spot'")  # manipulación contable
    assert any("incoherente" in r for r in core.engine.global_blockers())
    assert force_entry(core, "spot", "BTCUSDT") is None


def test_daily_loss_limit_optional(env):
    core, clock, _ = started(env)
    core.db.execute("INSERT INTO positions(market,symbol,side,qty,status,realized_pnl,exit_ts,epoch,margin) VALUES('spot','X','long',0,'closed',-50,?,1,0)", (clock(),))
    assert not any("pérdida diaria" in r for r in core.engine.global_blockers())
    core.cfg.set("risk.daily_loss_limit_enabled", True)
    assert any("pérdida diaria" in r for r in core.engine.global_blockers())


def test_exposure_and_position_limits(env):
    core, clock, _ = started(env)
    core.cfg.set("risk.max_exposure_usdt", 15)
    assert force_entry(core, "spot", "BTCUSDT")
    assert force_entry(core, "futures", "BTCUSDT") is None
    assert "exposición" in core.db.query("SELECT reasons FROM decisions ORDER BY id DESC LIMIT 1")[0]["reasons"]


def test_gap_detected_not_filled_and_blocks_rule_signal(tmp_path):
    core, clock, fake = make_core(tmp_path)
    core.collector.poll_once()
    core.engine.start("prueba")
    iv = 300_000
    nxt = last_bar(core, "spot", "BTCUSDT") + iv
    fake.missing.add(nxt)  # el exchange no devuelve esta vela
    poll(core, clock, 12, step_ms=60_000)
    assert core.db.scalar("SELECT COUNT(*) FROM candles WHERE market='spot' AND open_time=?", (nxt,)) == 0
    gaps = core.db.query("SELECT detail FROM data_events WHERE kind='hueco' AND market='spot'")
    assert gaps and json.loads(gaps[0]["detail"])["velas_faltantes"] == 1
    d = core.db.query("SELECT reasons FROM decisions WHERE market='spot' ORDER BY id DESC LIMIT 1")[0]["reasons"]
    assert "hueco" in d


def test_disconnection_backfill_marked_and_reconstructed_exit(tmp_path):
    core, clock, fake = make_core(tmp_path)
    core.collector.poll_once()
    core.engine.start("prueba")
    poll(core, clock, 1)
    pid = force_entry(core, "spot", "BTCUSDT", stop_pct=0.0005, target_pct=0.0005)
    fake.down = True
    poll(core, clock, 40, step_ms=60_000)  # 40 min sin datos
    fake.down = False
    n_orders_before = core.db.scalar("SELECT COUNT(*) FROM orders WHERE intent='entrada'")
    poll(core, clock, 1)
    assert core.db.scalar("SELECT COUNT(*) FROM candles WHERE source='backfill'") > 0
    assert core.db.query("SELECT kind FROM data_events WHERE kind='recuperacion'")
    p = core.db.one("SELECT status, reconstructed_exit FROM positions WHERE id=?", (pid,))
    assert p["status"] == "closed" and p["reconstructed_exit"] == 1
    f = core.db.one("SELECT reconstructed, note FROM fills WHERE order_id=(SELECT id FROM orders WHERE client_id=?)", (f"pos:{pid}:salida",))
    assert f["reconstructed"] == 1 and "RECONSTRUCCIÓN SIMULADA" in f["note"]
    # no se abren posiciones con velas recuperadas
    assert core.db.scalar("SELECT COUNT(*) FROM orders WHERE intent='entrada'") == n_orders_before
    assert PF.consistency(core.db) == []


def test_duplicate_candles_ignored_and_history_does_not_overwrite_live(env):
    core, clock, fake = started(env)
    poll(core, clock, 10)
    live = core.db.scalar("SELECT COUNT(*) FROM candles WHERE source='live'")
    assert live > 0
    core.jobs.clock = clock
    core.jobs.run_now(core.jobs.submit("history", {"days": 2}))
    assert core.db.scalar("SELECT COUNT(*) FROM candles WHERE source='live'") == live
    n = core.db.scalar("SELECT COUNT(*) FROM candles")
    core.jobs.run_now(core.jobs.submit("history", {"days": 2}))
    assert core.db.scalar("SELECT COUNT(*) FROM candles") == n
    res = json.loads(core.db.one("SELECT result FROM jobs ORDER BY id DESC LIMIT 1")["result"])
    assert all(v["nuevas"] == 0 for v in res["simbolos"].values())


def test_autostart_requires_authorization_and_manual_hold_prevails(tmp_path):
    core, clock, fake = make_core(tmp_path)
    core.collector.poll_once()
    assert ST.trading_state(core.db) == "stopped"  # sin autorización no arranca
    ST.set_(core.db, "autostart", "1", "usuario")
    core.engine.pause_entries("usuario")
    core.engine.stop_management("usuario")
    assert core.engine.maybe_autostart() == "manual_hold"
    assert ST.trading_state(core.db) == "stopped"
    ST.set_(core.db, "manual_hold", "0", "usuario")
    assert core.engine.maybe_autostart() == "started"


def test_restart_recovers_state_without_duplicates(tmp_path):
    core, clock, fake = make_core(tmp_path)
    core.collector.poll_once()
    core.engine.start("prueba")
    poll(core, clock, 1)
    pid = force_entry(core, "spot", "BTCUSDT")
    bt = core.db.scalar("SELECT entry_bar_time FROM positions WHERE id=?", (pid,))
    core.engine.pause_entries("prueba")  # pausa manual antes de reiniciar
    core.db.close()
    core2 = AppCore(core.cfg.base, client=fake, start_threads=False)
    core2.engine.clock = clock
    core2.collector.clock = clock
    assert ST.trading_state(core2.db) == "entries_paused" and ST.get(core2.db, "manual_hold") == "1"
    assert core2.db.scalar("SELECT COUNT(*) FROM positions WHERE status='open'") == 1
    poll(core2, clock, 1)
    core2.engine.start("prueba")
    from app.strategy import Signal
    sig = Signal("long", 1, True, 10, 20, "rules")
    assert core2.engine.try_entry("spot", "BTCUSDT", bt, sig, {}) is None  # misma vela: no se duplica
    assert core2.db.scalar("SELECT COUNT(*) FROM orders WHERE intent='entrada'") == 1
    assert PF.consistency(core2.db) == []


def test_restart_active_without_autostart_pauses_entries(tmp_path):
    core, clock, fake = make_core(tmp_path)
    core.engine.start("prueba")
    core.db.close()
    core2 = AppCore(core.cfg.base, client=fake, start_threads=False)
    assert ST.trading_state(core2.db) == "entries_paused"


def test_funding_charged_once(env):
    core, clock, fake = started(env)
    pid = force_entry(core, "futures", "BTCUSDT")
    settle = clock() + 30_000
    q = dict(core.engine.quotes[("futures", "BTCUSDT")])
    core.engine.on_quote("futures", "BTCUSDT", {**q, "funding_rate": 0.001, "next_funding_ts": settle, "received_at": clock()})
    clock.advance(60_000)
    for _ in range(3):
        core.engine.on_quote("futures", "BTCUSDT", {**q, "funding_rate": 0.0005, "next_funding_ts": settle + 8 * 3600_000, "received_at": clock()})
    p = core.db.one("SELECT funding_paid, notional FROM positions WHERE id=?", (pid,))
    assert p["funding_paid"] == pytest.approx(p["notional"] * 0.001, rel=0.05)
    assert core.db.scalar("SELECT COUNT(*) FROM ledger WHERE kind='funding'") == 1
    assert PF.consistency(core.db) == []
