import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("CRIPTOSIM_PASSWORD", "test-password-1")

from app.config import DEFAULTS, deep_merge  # noqa: E402
from app.core import AppCore  # noqa: E402
from tests.fakes import Clock, FakeExchange  # noqa: E402

T0 = 1_780_000_000_000 - (1_780_000_000_000 % 300_000)  # instante fijo para pruebas reproducibles


def make_core(tmp_path, overrides=None, clock=None, fake=None, days=3):
    clock = clock or Clock(T0)
    base = deep_merge(DEFAULTS, {"app": {"data_dir": str(tmp_path)},
                                 "collector": {"spot_symbols": ["BTCUSDT"], "futures_symbols": ["BTCUSDT"]},
                                 "model": {"ensemble": 2, "rf_trees": 40, "gb_iter": 60}})  # más rápido en pruebas
    base = deep_merge(base, overrides or {})
    fake = fake or FakeExchange(clock, start_ms=clock() - days * 86_400_000)
    core = AppCore(base, client=fake, start_threads=False)
    core.engine.clock = clock
    core.collector.clock = clock
    core.jobs.clock = clock
    return core, clock, fake


@pytest.fixture
def env(tmp_path):
    core, clock, fake = make_core(tmp_path)
    yield core, clock, fake
    core.db.close()


def poll(core, clock, n=1, step_ms=60_000):
    for _ in range(n):
        clock.advance(step_ms)
        core.collector.poll_once()


def last_bar(core, market, symbol):
    return core.db.scalar("SELECT MAX(open_time) FROM candles WHERE market=? AND symbol=?", (market, symbol))


def force_entry(core, market, symbol, side="long", stop_pct=0.01, target_pct=0.02, bar_time=None):
    """Abre una posición simulada por el camino normal (try_entry) con una señal construida."""
    from app.strategy import Signal
    q = core.engine.quotes[(market, symbol)]
    mid = (q["bid"] + q["ask"]) / 2
    sig = Signal(direction=side, strength=1.0, entry=True, stop_dist=mid * stop_pct, target_dist=mid * target_pct,
                 policy="rules", details={"prueba": True})
    bt = bar_time if bar_time is not None else last_bar(core, market, symbol)
    return core.engine.try_entry(market, symbol, bt, sig, {"prueba": True})
