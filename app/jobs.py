"""Trabajos en segundo plano (descarga de históricos, entrenamiento, simulación histórica).
Se ejecutan uno a la vez en su propio hilo, así la recopilación continúa mientras se investiga."""
from __future__ import annotations

import json
import queue
import threading
import traceback

from . import backtest as BT
from . import state as ST
from .instruments import instruments_for, save_instrument
from .market_data import DataError, closed_only
from .strategy import NeuralPolicy, RulesPolicy
from .training import (TrainingError, active_model_row, get_model_row, load_arrays, load_model,
                       train_candidate)
from .util import dumps, interval_ms, now_ms


class JobRunner:
    def __init__(self, db, cfg, client, models_dir, start_thread: bool = True):
        self.db, self.cfg, self.client, self.models_dir = db, cfg, client, models_dir
        self.q: queue.Queue = queue.Queue()
        self.clock = now_ms
        if start_thread:
            self._t = threading.Thread(target=self._loop, name="jobs", daemon=True)
            self._t.start()
        # trabajos interrumpidos por un reinicio quedan marcados, no se repiten solos
        db.execute("UPDATE jobs SET status='interrumpido', error='La aplicación se reinició durante el trabajo' "
                   "WHERE status IN ('en_cola','ejecutando')")

    def submit(self, kind: str, params: dict) -> int:
        if kind not in ("history", "train", "backtest", "research"):
            raise ValueError("Tipo de trabajo desconocido")
        cur = self.db.execute("INSERT INTO jobs(kind,created_at,status,params) VALUES(?,?,?,?)",
                              (kind, now_ms(), "en_cola", dumps(params)))
        self.q.put(cur.lastrowid)
        return cur.lastrowid

    def run_now(self, job_id: int):
        """Ejecución síncrona (pruebas)."""
        self._run(job_id)

    def _loop(self):
        while True:
            jid = self.q.get()
            try:
                self._run(jid)
            except Exception:
                pass

    def _progress(self, jid):
        def f(msg):
            self.db.execute("UPDATE jobs SET progress=? WHERE id=?", (str(msg)[:300], jid))
        return f

    def _run(self, jid: int):
        job = self.db.one("SELECT * FROM jobs WHERE id=?", (jid,))
        if not job or job["status"] not in ("en_cola",):
            return
        params = json.loads(job["params"] or "{}")
        self.db.execute("UPDATE jobs SET status='ejecutando', started_at=? WHERE id=?", (now_ms(), jid))
        try:
            fn = {"history": self.history, "train": self.train, "backtest": self.backtest,
                  "research": self.research}[job["kind"]]
            res = fn(params, self._progress(jid), jid)
            self.db.execute("UPDATE jobs SET status='terminado', finished_at=?, result=? WHERE id=?", (now_ms(), dumps(res), jid))
        except (TrainingError, DataError, ValueError) as e:
            self.db.execute("UPDATE jobs SET status='fallido', finished_at=?, error=? WHERE id=?", (now_ms(), str(e), jid))
        except Exception as e:
            self.db.execute("UPDATE jobs SET status='fallido', finished_at=?, error=? WHERE id=?",
                            (now_ms(), f"{e!r}\n{traceback.format_exc()[-1500:]}", jid))
            ST.record_error(self.db, f"job:{jid}", "trabajos", f"Trabajo {jid} falló: {e!r}")

    # ------------------------------------------------------------ históricos
    def history(self, p, progress, jid):
        """Descarga velas pasadas marcadas 'historical'. Reutiliza lo que ya está en disco."""
        interval = self.cfg.get("collector.interval")
        iv = interval_ms(interval)
        days = int(p.get("days") or self.cfg.get("collector.history_days"))
        markets = p.get("markets") or ["spot", "futures"]
        now = self.clock()
        start_all = now - days * 86_400_000
        start_all -= start_all % iv
        report = {}
        for market in markets:
            for sym in self.cfg.get(f"collector.{market}_symbols"):
                save_instrument(self.db, self.client.instrument(market, sym))
                maxr = self.client.max_rows(market)
                inserted = reused = 0
                cursor = start_all
                while cursor + iv <= now:
                    end = min(now, cursor + (maxr - 1) * iv)
                    expected = (end - cursor) // iv + 1
                    have = self.db.scalar("SELECT COUNT(*) FROM candles WHERE market=? AND symbol=? AND interval=? AND open_time BETWEEN ? AND ?",
                                          (market, sym, interval, cursor, end))
                    if have >= expected:
                        reused += have
                    else:
                        rows = closed_only(self.client.candles(market, sym, interval, cursor, end), interval, now)
                        rec = self.clock()
                        for c in rows:
                            if not (cursor <= c["open_time"] <= end):
                                continue
                            cur = self.db.execute(
                                "INSERT OR IGNORE INTO candles(market,symbol,interval,open_time,open,high,low,close,volume,source,received_at,trades,taker_buy) "
                                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                                (market, sym, interval, c["open_time"], c["open"], c["high"], c["low"], c["close"], c["volume"], "historical", rec,
                                 c.get("trades"), c.get("taker_buy")))
                            inserted += cur.rowcount
                        reused += have
                    progress(f"{market} {sym}: {inserted} nuevas, {reused} reutilizadas")
                    cursor = end + iv
                report[f"{market}:{sym}"] = {"nuevas": inserted, "ya_en_disco": reused}
        return {"intervalo": interval, "dias": days, "simbolos": report}

    # ------------------------------------------------------------ investigador automático
    def research(self, p, progress, jid):
        from .research import run
        return run(self.db, self.cfg, apply_params=bool(p.get("aplicar", True)), progress=progress)

    # ------------------------------------------------------------ entrenamiento
    def train(self, p, progress, jid):
        scope = p.get("scope") or "futures"
        res = train_candidate(self.db, self.cfg, scope, self.models_dir, job_id=jid, progress=progress)
        if self.cfg.get("model.auto_promote"):
            from .training import evaluate_promotion, promote
            ev = evaluate_promotion(self.db, self.cfg, res["model_id"])
            res["promocion_automatica"] = {"promovido": ev["promovible"], "conclusion": ev["conclusion"]}
            if ev["promovible"]:
                promote(self.db, self.cfg, res["model_id"], "promocion_automatica")
        return res

    # ------------------------------------------------------------ simulación histórica
    def backtest(self, p, progress, jid):
        market = p.get("market", "spot")
        interval = self.cfg.get("collector.interval")
        iv = interval_ms(interval)
        symbols = p.get("symbols") or list(self.cfg.get(f"collector.{market}_symbols"))
        arrs = load_arrays(self.db, market, symbols, interval)
        insts = instruments_for(self.db, market, list(arrs))
        missing = [s for s in arrs if s not in insts]
        if missing:
            raise ValueError(f"Faltan reglas de instrumento para {missing}; conecta a Binance o descarga históricos")
        if not arrs:
            raise ValueError("No hay velas en disco para esos símbolos")
        start = int(p.get("start") or min(int(a["open_time"][0]) for a in arrs.values()))
        end = int(p.get("end") or max(int(a["open_time"][-1]) for a in arrs.values()))
        policy_name = p.get("policy", "rules")
        model_id = None
        strat = dict(self.cfg.section("strategy"))
        pre = None
        if policy_name == "neural":
            mid = p.get("model_id")
            row = get_model_row(self.db, int(mid)) if mid else active_model_row(self.db, market)
            if not row:
                raise ValueError("No hay modelo para simular. Entrena y selecciona una versión.")
            if start < row["train_end"]:
                raise ValueError(f"El periodo empieza antes del fin de los datos usados para ajustar el modelo v{row['id']} "
                                 f"({row['train_end']}). Elige un inicio posterior para no evaluar con datos vistos.")
            model = load_model(row)
            policy = NeuralPolicy(model, strat, self.cfg.section("model"))
            strat["max_hold_bars"] = model.horizon
            pre = BT.precompute_features(arrs, iv)
            model_id = row["id"]
        else:
            policy = RulesPolicy(strat)
        cap = float(p.get("capital") or self.cfg.get("capital.initial_usdt") * self.cfg.get(f"capital.{market}_allocation"))
        res = BT.run(arrs, insts, market, policy, self.cfg.section("execution"), self.cfg.section("risk"), strat,
                     cap, start, end, iv, precomputed=pre, progress=progress)
        curve = res["equity_curve"]
        step = max(1, len(curve) // 600)
        cur = self.db.execute(
            "INSERT INTO backtests(job_id,created_at,policy,model_version,market,symbols,start,end,assumptions,summary,trades,equity_curve) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (jid, now_ms(), policy_name, model_id, market, dumps(list(arrs)), start, end, dumps(res["assumptions"]),
             dumps(res["summary"]), dumps(res["trades"][-500:]), dumps(curve[::step])))
        return {"backtest_id": cur.lastrowid, **res["summary"]}
