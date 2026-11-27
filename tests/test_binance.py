"""Cliente de datos públicos de Binance contra respuestas FALSAS con la forma de la documentación oficial."""
import json

import httpx
import pytest

from app.binance import BinancePublicClient
from app.market_data import DataError
from tests.conftest import make_core

KLINE = [1700000000000, "37000.10", "37100.00", "36950.00", "37050.50", "12.5", 1700000299999, "463000.0", 812, "7.25",
         "268000.0", "0"]


def handler(req: httpx.Request):
    p, q = req.url.path, dict(req.url.params)
    if p.endswith("/time"):
        return httpx.Response(200, json={"serverTime": 1700000400000})
    if p == "/api/v3/exchangeInfo":
        return httpx.Response(200, json={"symbols": [{"symbol": "BTCUSDT", "status": "TRADING", "baseAsset": "BTC", "filters": [
            {"filterType": "PRICE_FILTER", "tickSize": "0.01000000"},
            {"filterType": "LOT_SIZE", "minQty": "0.00001000", "stepSize": "0.00001000"},
            {"filterType": "NOTIONAL", "minNotional": "5.00000000"}]}]})
    if p == "/fapi/v1/exchangeInfo":
        return httpx.Response(200, json={"symbols": [
            {"symbol": "ETHUSDT", "status": "TRADING", "contractType": "PERPETUAL", "baseAsset": "ETH", "filters": []},
            {"symbol": "BTCUSDT", "status": "TRADING", "contractType": "PERPETUAL", "baseAsset": "BTC", "pricePrecision": 2,
             "maintMarginPercent": "2.5000", "filters": [
                 {"filterType": "PRICE_FILTER", "tickSize": "0.10"},
                 {"filterType": "LOT_SIZE", "minQty": "0.001", "stepSize": "0.001", "maxQty": "1000"},
                 {"filterType": "MARKET_LOT_SIZE", "minQty": "0.001", "stepSize": "0.001", "maxQty": "120"},
                 {"filterType": "MIN_NOTIONAL", "notional": "100"}]}]})
    if p.endswith("/klines"):
        assert q["interval"] in ("1m", "5m", "1h")
        return httpx.Response(200, json=[KLINE])
    if p.endswith("/bookTicker"):
        return httpx.Response(200, json={"symbol": q["symbol"], "bidPrice": "37050.00", "bidQty": "1.2", "askPrice": "37050.20",
                                         "askQty": "0.8", "time": 1700000400001})
    if p == "/fapi/v1/premiumIndex":
        return httpx.Response(200, json={"symbol": q["symbol"], "markPrice": "37049.9", "lastFundingRate": "0.00010000",
                                         "nextFundingTime": 1700006400000, "time": 1700000400002})
    if p == "/api/v3/blocked":
        return httpx.Response(451)
    return httpx.Response(404)


@pytest.fixture
def cli():
    c = BinancePublicClient(transport=httpx.MockTransport(handler))
    c.min_spacing = 0
    yield c
    c.close()


def test_spot_instrument_and_candles(cli):
    assert cli.ping("spot") == 1700000400000
    inst = cli.instrument("spot", "BTCUSDT")
    assert inst["qty_step"] == pytest.approx(1e-5) and inst["qty_decimals"] == 5 and inst["min_notional"] == 5 and inst["tradable"]
    c = cli.candles("spot", "BTCUSDT", "5m", 0, 1)[0]
    assert c["open_time"] == KLINE[0] and c["close"] == 37050.5 and c["trades"] == 812 and c["taker_buy"] == 7.25
    assert cli.candles("spot", "BTCUSDT", "60m", 0, 1)  # 60m → 1h


def test_futures_instrument_quote_and_funding(cli):
    inst = cli.instrument("futures", "BTCUSDT")
    assert inst["contract_size"] == 1 and inst["min_qty"] == 0.001 and inst["max_qty"] == 120
    assert inst["min_notional"] == 100 and inst["maint_margin_rate"] == pytest.approx(0.025) and inst["tradable"]
    q = cli.quote("futures", "BTCUSDT")
    assert q["bid"] < q["ask"] and q["mark"] == 37049.9 and q["funding_rate"] == pytest.approx(1e-4)
    assert cli.funding("BTCUSDT")["next_funding_ts"] == 1700006400000
    assert cli.max_rows("spot") == 1000 and cli.max_rows("futures") == 1500


def test_errors_become_data_errors(cli):
    with pytest.raises(DataError, match="no encontrado"):
        cli.instrument("futures", "SOLUSDT")
    with pytest.raises(DataError, match="451"):
        cli._get("spot", "/api/v3/blocked")


def test_migration_from_mexc_archives_data_and_fixes_settings(tmp_path):
    core, clock, fake = make_core(tmp_path)
    core.collector.poll_once()
    assert core.db.scalar("SELECT COUNT(*) FROM candles") > 0
    core.db.execute("DELETE FROM meta WHERE key='data_source'")
    core.db.execute("INSERT OR REPLACE INTO settings(key,value,updated_at) VALUES('collector.spot_symbols', ?, 1)",
                    (json.dumps(["BTC_USDT", "ETH_USDT"]),))
    core.db.execute("INSERT OR REPLACE INTO settings(key,value,updated_at) VALUES('live.venue', '\"mexc\"', 1)")
    n = core.db.scalar("SELECT COUNT(*) FROM candles")
    core.db.close()
    from app.config import DEFAULTS, deep_merge
    from app.core import AppCore
    base = deep_merge(DEFAULTS, {"app": {"data_dir": str(tmp_path)}})
    core2 = AppCore(base, client=fake, start_threads=False)
    assert core2.db.scalar("SELECT value FROM meta WHERE key='data_source'") == "binance"
    assert core2.db.scalar("SELECT COUNT(*) FROM candles") == 0
    assert core2.db.scalar("SELECT COUNT(*) FROM candles_mexc_archivo") == n
    assert core2.cfg.get("collector.spot_symbols") == ["BTCUSDT", "ETHUSDT"]
    assert core2.live.venue() == "binance_testnet"
    kinds = [r["kind"] for r in core2.db.query("SELECT kind FROM jobs ORDER BY id")]
    assert kinds.count("history") >= 1 and kinds.count("train") >= 2
    # segunda vez: no se repite
    core2.db.close()
    core3 = AppCore(base, client=fake, start_threads=False)
    assert core3.db.scalar("SELECT COUNT(*) FROM candles_mexc_archivo") == n
    core3.db.close()
