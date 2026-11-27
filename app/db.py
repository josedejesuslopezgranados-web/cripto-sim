"""Persistencia en SQLite (un archivo en data/). Todas las fechas son milisegundos Unix UTC.

Convención de fechas:
  - *_time / market_ts: fecha del mercado (la que reporta Binance).
  - received_at / created_at: fecha local en que se recibió o se generó el registro.
Convención de origen de velas (candles.source):
  - 'historical': descargada a propósito para investigación.
  - 'live': recibida durante la observación, poco después de cerrar.
  - 'backfill': recuperada después de una desconexión (llegó tarde; no se operó en vivo con ella).
"""
from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT, updated_at INTEGER);
CREATE TABLE IF NOT EXISTS control(key TEXT PRIMARY KEY, value TEXT, updated_at INTEGER, actor TEXT);
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY, ts INTEGER, actor TEXT, action TEXT, detail TEXT);

CREATE TABLE IF NOT EXISTS instruments(
  market TEXT, symbol TEXT, data TEXT, fetched_at INTEGER, PRIMARY KEY(market, symbol));

CREATE TABLE IF NOT EXISTS candles(
  market TEXT, symbol TEXT, interval TEXT, open_time INTEGER,
  open REAL, high REAL, low REAL, close REAL, volume REAL,
  source TEXT NOT NULL, received_at INTEGER NOT NULL,
  PRIMARY KEY(market, symbol, interval, open_time));

CREATE TABLE IF NOT EXISTS quotes(
  id INTEGER PRIMARY KEY, market TEXT, symbol TEXT, market_ts INTEGER, received_at INTEGER,
  bid REAL, ask REAL, last REAL, mark REAL, funding_rate REAL, next_funding_ts INTEGER);
CREATE INDEX IF NOT EXISTS ix_quotes ON quotes(market, symbol, received_at);

CREATE TABLE IF NOT EXISTS data_events(
  id INTEGER PRIMARY KEY, ts INTEGER, market TEXT, symbol TEXT, kind TEXT, detail TEXT);
CREATE INDEX IF NOT EXISTS ix_events ON data_events(ts);

CREATE TABLE IF NOT EXISTS errors(
  id INTEGER PRIMARY KEY, key TEXT, first_ts INTEGER, last_ts INTEGER, component TEXT,
  severity TEXT, message TEXT, blocking INTEGER DEFAULT 0, count INTEGER DEFAULT 1,
  resolved INTEGER DEFAULT 0, resolved_at INTEGER, resolution TEXT);
CREATE INDEX IF NOT EXISTS ix_errors ON errors(resolved, key);

CREATE TABLE IF NOT EXISTS signals(
  id INTEGER PRIMARY KEY, created_at INTEGER, market TEXT, symbol TEXT, bar_time INTEGER,
  policy TEXT, model_version INTEGER, direction TEXT, strength REAL, details TEXT,
  UNIQUE(market, symbol, bar_time, policy));

CREATE TABLE IF NOT EXISTS predictions(
  id INTEGER PRIMARY KEY, created_at INTEGER, market TEXT, symbol TEXT, bar_time INTEGER,
  model_version INTEGER, horizon_bars INTEGER, threshold REAL, p_up REAL, p_down REAL,
  features TEXT, outcome_up INTEGER, outcome_down INTEGER, resolved_at INTEGER,
  UNIQUE(market, symbol, bar_time, model_version));

CREATE TABLE IF NOT EXISTS decisions(
  id INTEGER PRIMARY KEY, created_at INTEGER, market TEXT, symbol TEXT, bar_time INTEGER,
  policy TEXT, kind TEXT, action TEXT, reasons TEXT, context TEXT, reconstructed INTEGER DEFAULT 0,
  UNIQUE(market, symbol, bar_time, policy, kind));

CREATE TABLE IF NOT EXISTS orders(
  id INTEGER PRIMARY KEY, client_id TEXT UNIQUE, created_at INTEGER, market TEXT, symbol TEXT,
  side TEXT, intent TEXT, qty REAL, ref_price REAL, status TEXT, reason TEXT,
  position_id INTEGER, reconstructed INTEGER DEFAULT 0);

CREATE TABLE IF NOT EXISTS fills(
  id INTEGER PRIMARY KEY, order_id INTEGER UNIQUE, ts INTEGER, price REAL, qty REAL,
  notional REAL, fee REAL, slippage_cost REAL, spread_cost REAL, reconstructed INTEGER DEFAULT 0,
  note TEXT);

CREATE TABLE IF NOT EXISTS positions(
  id INTEGER PRIMARY KEY, market TEXT, symbol TEXT, side TEXT, qty REAL, contract_size REAL,
  entry_price REAL, entry_ts INTEGER, entry_bar_time INTEGER, entry_fee REAL, notional REAL,
  margin REAL, leverage REAL, stop_price REAL, target_price REAL, liq_price REAL,
  max_hold_until INTEGER, policy TEXT, model_version INTEGER, status TEXT,
  exit_price REAL, exit_ts INTEGER, exit_fee REAL, exit_reason TEXT,
  funding_paid REAL DEFAULT 0, last_funding_ts INTEGER, realized_pnl REAL,
  reconstructed_exit INTEGER DEFAULT 0, epoch INTEGER DEFAULT 1);
CREATE INDEX IF NOT EXISTS ix_pos ON positions(status, market, symbol);

CREATE TABLE IF NOT EXISTS accounts(
  name TEXT PRIMARY KEY, cash REAL, initial REAL, epoch INTEGER, updated_at INTEGER);

CREATE TABLE IF NOT EXISTS ledger(
  id INTEGER PRIMARY KEY, ts INTEGER, account TEXT, kind TEXT, amount REAL, ref TEXT,
  balance_after REAL, epoch INTEGER);

CREATE TABLE IF NOT EXISTS equity(
  ts INTEGER, account TEXT, cash REAL, margin_used REAL, unrealized REAL, equity REAL,
  PRIMARY KEY(ts, account));

CREATE TABLE IF NOT EXISTS models(
  id INTEGER PRIMARY KEY, scope TEXT, created_at INTEGER, status TEXT, config TEXT,
  data_info TEXT, metrics TEXT, path TEXT, train_end INTEGER, test_start INTEGER,
  test_end INTEGER, feature_version INTEGER, notes TEXT, job_id INTEGER);

CREATE TABLE IF NOT EXISTS jobs(
  id INTEGER PRIMARY KEY, kind TEXT, created_at INTEGER, started_at INTEGER,
  finished_at INTEGER, status TEXT, params TEXT, result TEXT, error TEXT, progress TEXT);

CREATE TABLE IF NOT EXISTS backtests(
  id INTEGER PRIMARY KEY, job_id INTEGER, created_at INTEGER, policy TEXT, model_version INTEGER,
  market TEXT, symbols TEXT, start INTEGER, end INTEGER, assumptions TEXT, summary TEXT,
  trades TEXT, equity_curve TEXT);
"""


class Database:
    """Conexión única protegida por un candado: simple y suficiente para una app local."""

    def __init__(self, path: Path | str):
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.conn = sqlite3.connect(self.path, check_same_thread=False, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        with self.lock:
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA synchronous=NORMAL")
            self.conn.execute("PRAGMA foreign_keys=ON")
            self.conn.executescript(SCHEMA)
            cols = {r[1] for r in self.conn.execute("PRAGMA table_info(candles)").fetchall()}
            for c in ("trades", "taker_buy"):
                if c not in cols:
                    self.conn.execute(f"ALTER TABLE candles ADD COLUMN {c} REAL")

    def execute(self, sql: str, params=()) -> sqlite3.Cursor:
        with self.lock:
            return self.conn.execute(sql, params)

    def executemany(self, sql: str, rows) -> int:
        with self.lock:
            cur = self.conn.executemany(sql, rows)
            return cur.rowcount

    def query(self, sql: str, params=()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, params).fetchall()]

    def one(self, sql: str, params=()) -> dict | None:
        with self.lock:
            r = self.conn.execute(sql, params).fetchone()
            return dict(r) if r else None

    def scalar(self, sql: str, params=()):
        with self.lock:
            r = self.conn.execute(sql, params).fetchone()
            return r[0] if r else None

    def transaction(self):
        return _Tx(self)

    def close(self):
        with self.lock:
            self.conn.close()


class _Tx:
    """Transacción atómica: o se registra todo (orden, ejecución, posición, libro) o nada."""

    def __init__(self, db: Database):
        self.db = db

    def __enter__(self):
        self.db.lock.acquire()
        self.db.conn.execute("BEGIN IMMEDIATE")
        return self.db

    def __exit__(self, exc_type, exc, tb):
        try:
            if exc_type is None:
                self.db.conn.execute("COMMIT")
            else:
                self.db.conn.execute("ROLLBACK")
        finally:
            self.db.lock.release()
        return False
