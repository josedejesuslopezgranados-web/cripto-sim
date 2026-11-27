import { useEffect, useMemo, useRef, useState } from "react";
import { Badge, Card, Kpi, Signed, Table, isNum, num, pct } from "./ui";

type Candle = { fecha: string; o: number; h: number; l: number; c: number; v: number; sma20: number | null; sma50: number | null; bb_sup: number | null; bb_inf: number | null; vwap: number | null; rsi: number | null };
type Vote = { p: number; evidencia: string[] };
export type Decision = {
  version: number; votos: Record<string, Vote>;
  coordinador: { p: number; accion: string; pesos: Record<string, number>; acuerdos: string[]; conflictos: string[]; formula: string; umbral_compra: number; umbral_venta: number };
  plan: { precio_entrada: number; sl: number; tp: number; qty: number; rr_neto: number; acierto_equilibrio: number; riesgo_frac: number; riesgo_usdt: number; notional: number; ok: boolean; motivo: string; tamano?: { metodo: string } } | null;
  salida: { motivo: string; precio_ref: number; vela: string } | null; notas: string[];
  llm: { prompt_version: string; prompt_hash: string; revision: { decision: string; confianza: number; razon: string } | null; rechazo: string | null; consultado: boolean };
  riesgo: string[]; spread_medido: number | null; deslizamiento_supuesto: number;
};

async function get<T>(p: string): Promise<T> {
  const r = await fetch(p, { credentials: "same-origin" });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? `Error ${r.status}`);
  return r.json();
}

const AG_NAME: Record<string, string> = { tecnico: "Técnico", cuantitativo: "Cuantitativo (modelo)", sentimiento: "Sentimiento" };

/** Velas japonesas con SMA20/50, bandas de Bollinger, VWAP, volumen y RSI; líneas de SL/TP si hay posición. */
export function CandleChart({ symbol, sl, tp, entry }: { symbol: string; sl?: number; tp?: number; entry?: number }) {
  const [rows, setRows] = useState<Candle[] | null>(null);
  const [err, setErr] = useState("");
  const [hover, setHover] = useState<number | null>(null);
  const box = useRef<HTMLDivElement | null>(null);
  const [W, setW] = useState(900);
  useEffect(() => {
    setRows(null); setErr("");
    get<{ velas: Candle[] }>(`/api/agente/velas/${symbol}?dias=120`).then((d) => setRows(d.velas)).catch((e) => setErr((e as Error).message));
  }, [symbol]);
  useEffect(() => {
    const el = box.current; if (!el) return;
    const ro = new ResizeObserver(() => setW(Math.max(320, Math.round(el.clientWidth)))); ro.observe(el); return () => ro.disconnect();
  }, [rows]);
  const g = useMemo(() => {
    if (!rows || rows.length < 2) return null;
    const vals = rows.flatMap((r) => [r.h, r.l, r.bb_sup ?? r.h, r.bb_inf ?? r.l]).concat([sl, tp].filter(isNum) as number[]);
    let lo = Math.min(...vals), hi = Math.max(...vals); const sp = (hi - lo) * 0.04; lo -= sp; hi += sp;
    return { lo, hi, vmax: Math.max(...rows.map((r) => r.v || 0), 1) };
  }, [rows, sl, tp]);
  if (err) return <div className="callout bad">No se pudieron cargar las velas: {err}</div>;
  if (!rows) return <div className="skeleton">Cargando velas cerradas…</div>;
  if (!g) return <div className="empty">Sin velas suficientes</div>;
  const H = 300, HR = 70, pad = { l: 8, r: 70, t: 18 }, n = rows.length, cw = (W - pad.l - pad.r) / n;
  const X = (i: number) => pad.l + cw * (i + 0.5), Y = (v: number) => pad.t + (H - pad.t - 20) * (1 - (v - g.lo) / (g.hi - g.lo));
  const line = (k: keyof Candle) => rows.map((r, i) => (isNum(r[k] as number) ? `${X(i)},${Y(r[k] as number)}` : "")).filter(Boolean).join(" ");
  const RY = (v: number) => H + 10 + (HR - 16) * (1 - v / 100);
  const hv = hover !== null ? rows[hover] : rows[n - 1];
  return (
    <div ref={box} className="candles">
      <div className="legendrow">
        <span><b>{hv.fecha}</b></span><span>O {num(hv.o, 4)}</span><span>H {num(hv.h, 4)}</span><span>L {num(hv.l, 4)}</span><span>C {num(hv.c, 4)}</span>
        <span className="lg sma20">SMA20 {num(hv.sma20, 4)}</span><span className="lg sma50">SMA50 {num(hv.sma50, 4)}</span><span className="lg bb">Bollinger</span><span className="lg vwap">VWAP {num(hv.vwap, 4)}</span><span>RSI {num(hv.rsi, 1)}</span>
      </div>
      <svg className="chart" width={W} height={H + HR + 10} viewBox={`0 0 ${W} ${H + HR + 10}`} role="img" aria-label={`Velas diarias de ${symbol} con indicadores`}
        onMouseMove={(e) => { const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect(); const x = (e.clientX - r.left) / r.width * W; setHover(Math.max(0, Math.min(n - 1, Math.floor((x - pad.l) / cw)))); }}
        onMouseLeave={() => setHover(null)}>
        {[0, 1, 2, 3].map((k) => { const v = g.hi - (g.hi - g.lo) * k / 3; return <g key={k}><line x1={pad.l} x2={W - pad.r} y1={Y(v)} y2={Y(v)} className="grid" /><text x={W - pad.r + 6} y={Y(v) + 4} className="axis">{num(v, v < 10 ? 4 : 2)}</text></g>; })}
        <polygon className="bbfill" points={[...rows.map((r, i) => (isNum(r.bb_sup) ? `${X(i)},${Y(r.bb_sup)}` : "")).filter(Boolean), ...rows.map((r, i) => (isNum(r.bb_inf) ? `${X(i)},${Y(r.bb_inf)}` : "")).filter(Boolean).reverse()].join(" ")} />
        {rows.map((r, i) => { const up = r.c >= r.o; return (
          <g key={r.fecha} className={up ? "cup" : "cdown"}>
            <rect x={X(i) - cw * 0.35} y={H - 4 - 26 * (r.v / g.vmax)} width={cw * 0.7} height={26 * (r.v / g.vmax)} className="vol" />
            <line x1={X(i)} x2={X(i)} y1={Y(r.h)} y2={Y(r.l)} />
            <rect x={X(i) - cw * 0.35} y={Y(Math.max(r.o, r.c))} width={Math.max(1, cw * 0.7)} height={Math.max(1, Math.abs(Y(r.o) - Y(r.c)))} />
          </g>); })}
        <polyline points={line("sma20")} className="ind sma20" /><polyline points={line("sma50")} className="ind sma50" /><polyline points={line("vwap")} className="ind vwap" />
        {isNum(sl) && <g><line x1={pad.l} x2={W - pad.r} y1={Y(sl)} y2={Y(sl)} className="lvl sl" /><text x={W - pad.r + 6} y={Y(sl) + 4} className="axis neg">SL</text></g>}
        {isNum(tp) && <g><line x1={pad.l} x2={W - pad.r} y1={Y(tp)} y2={Y(tp)} className="lvl tp" /><text x={W - pad.r + 6} y={Y(tp) + 4} className="axis pos">TP</text></g>}
        {isNum(entry) && <line x1={pad.l} x2={W - pad.r} y1={Y(entry)} y2={Y(entry)} className="lvl en" />}
        <line x1={pad.l} x2={W - pad.r} y1={RY(70)} y2={RY(70)} className="grid" /><line x1={pad.l} x2={W - pad.r} y1={RY(30)} y2={RY(30)} className="grid" />
        <polyline points={rows.map((r, i) => (isNum(r.rsi) ? `${X(i)},${RY(r.rsi)}` : "")).filter(Boolean).join(" ")} className="ind rsi" />
        <text x={W - pad.r + 6} y={RY(70) + 4} className="axis">70</text><text x={W - pad.r + 6} y={RY(30) + 4} className="axis">30</text>
        {hover !== null && <line x1={X(hover)} x2={X(hover)} y1={pad.t} y2={H + HR} className="cross" />}
      </svg>
      <p className="faint">Solo velas diarias CERRADAS de {symbol} (la vela en curso nunca se usa para decidir) · RSI de Wilder · Bollinger 20, 2σ · VWAP de 20 días.</p>
    </div>
  );
}

/** Traza completa de una decisión: votos por agente, pesos, fórmula, acuerdos, conflictos, plan, revisión del LLM y riesgo. */
export function DecisionTrace({ d, symbol, fecha }: { d: Decision; symbol: string; fecha: string }) {
  const c = d.coordinador;
  return (
    <div className="stack tight">
      <div className="statline">
        <span>Probabilidad combinada <b>{pct(c.p * 100, 1)}</b></span><span>Umbral de compra <b>{pct(c.umbral_compra * 100, 0)}</b></span>
        <span>Umbral de venta <b>{pct(c.umbral_venta * 100, 0)}</b></span><span>Propuesta del coordinador <b>{c.accion}</b></span>
      </div>
      <div className="agents">
        {Object.entries(d.votos).map(([k, v]) => (
          <div key={k} className={`agent ${c.conflictos.includes(k) ? "conflict" : c.acuerdos.includes(k) ? "agree" : ""}`}>
            <div className="agent-h"><b>{AG_NAME[k] ?? k}</b><span className="muted">peso {pct((c.pesos[k] ?? 0) * 100, 0)}</span></div>
            <div className="pbar"><i ref={(el) => { if (el) el.style.width = `${v.p * 100}%`; }} /><span>{pct(v.p * 100, 1)} sube</span></div>
            <ul>{v.evidencia.map((e) => <li key={e}>{e}</li>)}</ul>
            <small>{c.conflictos.includes(k) ? "en conflicto con el resultado" : c.acuerdos.includes(k) ? "de acuerdo" : "neutral"}</small>
          </div>
        ))}
        <div className="agent risk">
          <div className="agent-h"><b>Riesgo (determinista)</b><span className="muted">veto vinculante</span></div>
          {d.riesgo.length ? <ul className="blockers">{d.riesgo.map((r) => <li key={r}>{r}</li>)}</ul> : <Badge tone="ok">sin vetos</Badge>}
          {d.notas.length > 0 && <ul>{d.notas.map((r) => <li key={r}>{r}</li>)}</ul>}
        </div>
      </div>
      <code className="formula">p = {c.formula}</code>
      {d.plan && (
        <div className="statline">
          <span>Entrada <b>{num(d.plan.precio_entrada, 6)}</b></span><span>SL <b className="neg">{num(d.plan.sl, 6)}</b></span><span>TP <b className="pos">{num(d.plan.tp, 6)}</b></span>
          <span>RR neto <b>{num(d.plan.rr_neto, 2)}</b></span><span>Acierto de equilibrio <b>{pct(d.plan.acierto_equilibrio * 100, 1)}</b></span>
          <span>Riesgo <b>{pct(d.plan.riesgo_frac * 100, 2)} · {num(d.plan.riesgo_usdt, 2)} USDT</b></span><span>Tamaño <b>{num(d.plan.qty, 6)} · {num(d.plan.notional, 2)} USDT</b></span>
          {d.plan.tamano && <span>Método <b>{d.plan.tamano.metodo}</b></span>}
        </div>
      )}
      {d.salida && <div className="callout">Salida: <b>{d.salida.motivo}</b> en la vela {d.salida.vela} a {num(d.salida.precio_ref, 6)}</div>}
      <div className="statline">
        <span>LLM revisor <b>{d.llm.consultado ? (d.llm.revision ? `${d.llm.revision.decision} · confianza ${num(d.llm.revision.confianza, 2)}` : d.llm.rechazo ? `respuesta inválida (veto): ${d.llm.rechazo}` : "sin respuesta → respaldo determinista") : "no consultado (sin propuesta de orden o stop)"}</b></span>
        <span>Prompt <b>{d.llm.prompt_version} · {d.llm.prompt_hash}</b></span>
        {isNum(d.spread_medido) && <span>Spread medido <b>{pct(d.spread_medido * 100, 3)}</b> vs supuesto <b>{pct(d.deslizamiento_supuesto * 100, 3)}</b></span>}
      </div>
      {d.llm.revision?.razon && <blockquote>“{d.llm.revision.razon}”</blockquote>}
      <p className="faint">{symbol} · vela {fecha} · reconstruible desde la bitácora encadenada (Exportar → decisiones / auditoría).</p>
    </div>
  );
}

type Eval = {
  fecha: string; parametros: Record<string, number>; embargo_dias: number;
  global: { modelos: Record<string, { brier: number; brier_climatologia: number; logloss: number; acierto: number; auc: number | null }>; prueba_final: { brier: number; brier_climatologia: number; acierto: number; auc: number | null; n: number };
    cartera: { agente_medio_pct: number; comprar_y_mantener_medio_pct: number; cruce_medias_medio_pct: number; azar_medio_pct: number; p_valor_vs_azar: number; supera_bh: number; supera_cruce: number; activos: number;
      metricas_operaciones: { operaciones: number; win_rate: number; win_rate_ic95: [number, number]; expectativa_r: number; profit_factor: number; rr_neto: number; acierto_equilibrio: number; costos_totales: number; pnl_total: number } } };
  activos: Record<string, { walk_forward: { elegido: string; resumen_desarrollo: Record<string, { brier: number; brier_climatologia: number; segundos_medios: number }> }; backtest: { umbral: number; agente: { metricas: Record<string, number | null> }; comprar_y_mantener: { rendimiento_neto_pct: number }; cruce_medias: { rendimiento_neto_pct?: number }; azar: { media: number; p_valor: number } } }>;
};

export function EvaluationView({ notify }: { notify: (m: string, bad?: boolean) => void }) {
  const [e, setE] = useState<{ estado: { estado: string; progreso?: string; error?: string }; resultado: Eval | null } | null>(null);
  const load = () => get<typeof e>("/api/agente/evaluacion").then(setE).catch((x) => notify((x as Error).message, true));
  useEffect(() => { load(); const t = window.setInterval(load, 8000); return () => window.clearInterval(t); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const run = async () => {
    try { const { api } = await import("./api"); await api.runEvaluation(); notify("Evaluación iniciada (≈1 minuto)"); load(); } catch (x) { notify((x as Error).message, true); }
  };
  if (!e) return <div className="skeleton">Cargando evaluación…</div>;
  const r = e.resultado;
  const g = r?.global;
  return (
    <div className="stack">
      <Card title="Evaluación de modelos y estrategia (walk-forward con embargo · prueba final nunca vista)" right={<button className="btn primary" disabled={e.estado.estado === "en curso"} onClick={run}>{e.estado.estado === "en curso" ? `Evaluando… ${e.estado.progreso ?? ""}` : "Ejecutar evaluación"}</button>}>
        {e.estado.error && <div className="callout bad">{e.estado.error}</div>}
        {!r ? <div className="empty">Aún no hay evaluación. Pulsa «Ejecutar evaluación».</div> : (
          <p className="faint">Generada {r.fecha} · embargo {r.embargo_dias} días · SL {r.parametros.atr_sl}·ATR · TP {r.parametros.atr_tp}·ATR · tiempo máx. {r.parametros.max_dias} velas (elegidos SOLO con VA) · comisión {pct(r.parametros.comision * 100, 2)} + medio spread {pct(r.parametros.medio_spread * 100, 2)} + deslizamiento {pct(r.parametros.deslizamiento * 100, 2)} por lado.</p>
        )}
      </Card>
      {r && g && (
        <>
          <div className="grid g4">
            <Kpi label="Agentes vs comprar y mantener" value={`${g.cartera.supera_bh} / ${g.cartera.activos}`} sub={<span><Signed v={g.cartera.agente_medio_pct} suffix=" %" /> frente a <Signed v={g.cartera.comprar_y_mantener_medio_pct} suffix=" %" /></span>} />
            <Kpi label="Agentes vs cruce SMA20/50" value={`${g.cartera.supera_cruce} / ${g.cartera.activos}`} sub={<span>cruce <Signed v={g.cartera.cruce_medias_medio_pct} suffix=" %" /></span>} />
            <Kpi label="Agentes vs azar (500 carteras)" value={`p = ${num(g.cartera.p_valor_vs_azar, 2)}`} sub={<span>azar <Signed v={g.cartera.azar_medio_pct} suffix=" %" /> · {g.cartera.p_valor_vs_azar < 0.05 ? "no se explica por suerte" : "no significativo al 5 %"}</span>} />
            <Kpi label="Acierto (IC 95 % de Wilson)" value={pct(g.cartera.metricas_operaciones.win_rate * 100, 1)} sub={`${pct(g.cartera.metricas_operaciones.win_rate_ic95[0] * 100, 1)} – ${pct(g.cartera.metricas_operaciones.win_rate_ic95[1] * 100, 1)} · equilibrio ${pct(g.cartera.metricas_operaciones.acierto_equilibrio * 100, 1)}`} />
          </div>
          <div className="grid g2">
            <Card title="Modelos: ML clásico vs DL (desarrollo, todas las criptos)">
              <Table rows={Object.entries(g.modelos)} cols={[{ h: "Modelo", f: (x) => x[0] }, { h: "Brier", num: true, f: (x) => num(x[1].brier, 4) }, { h: "Brier climatología", num: true, f: (x) => num(x[1].brier_climatologia, 4) },
                { h: "Log-loss", num: true, f: (x) => num(x[1].logloss, 4) }, { h: "Acierto", num: true, f: (x) => pct(x[1].acierto * 100, 1) }, { h: "AUC", num: true, f: (x) => num(x[1].auc, 3) }]} />
              <p className="faint">Prueba final del elegido por activo: Brier {num(g.prueba_final.brier, 4)} vs climatología {num(g.prueba_final.brier_climatologia, 4)} · AUC {num(g.prueba_final.auc, 3)} ({g.prueba_final.n} días).</p>
            </Card>
            <Card title="Operaciones del agente en la prueba final (con costos)">
              <div className="statline">
                <span>Operaciones <b>{g.cartera.metricas_operaciones.operaciones}</b></span><span>Profit factor <b>{num(g.cartera.metricas_operaciones.profit_factor, 2)}</b></span>
                <span>Expectativa <b>{num(g.cartera.metricas_operaciones.expectativa_r, 3)} R</b></span><span>RR neto <b>{num(g.cartera.metricas_operaciones.rr_neto, 2)}</b></span>
                <span>PnL <b><Signed v={g.cartera.metricas_operaciones.pnl_total} /> USDT</b></span><span>Costos pagados <b>{num(g.cartera.metricas_operaciones.costos_totales, 2)} USDT</b></span>
              </div>
            </Card>
          </div>
          <Card title="Por activo">
            <Table rows={Object.entries(r.activos)} cols={[{ h: "Activo", f: (x) => x[0] }, { h: "Modelo elegido", f: (x) => x[1].walk_forward.elegido },
              { h: "Brier vs clim.", num: true, f: (x) => { const m = x[1].walk_forward.resumen_desarrollo[x[1].walk_forward.elegido]; return `${num(m.brier, 4)} / ${num(m.brier_climatologia, 4)}`; } },
              { h: "Umbral", num: true, f: (x) => pct(x[1].backtest.umbral * 100, 0) }, { h: "Ops", num: true, f: (x) => x[1].backtest.agente.metricas.operaciones },
              { h: "Agentes", num: true, f: (x) => <Signed v={x[1].backtest.agente.metricas.rendimiento_neto_pct} suffix=" %" /> },
              { h: "Comprar y mantener", num: true, f: (x) => <Signed v={x[1].backtest.comprar_y_mantener.rendimiento_neto_pct} suffix=" %" /> },
              { h: "Cruce SMA", num: true, f: (x) => <Signed v={x[1].backtest.cruce_medias.rendimiento_neto_pct ?? null} suffix=" %" /> },
              { h: "Azar (media · p)", num: true, f: (x) => `${num(x[1].backtest.azar.media, 2)} % · ${num(x[1].backtest.azar.p_valor, 2)}` },
              { h: "Sharpe", num: true, f: (x) => num(x[1].backtest.agente.metricas.sharpe_anual, 2) }, { h: "Máx. DD", num: true, f: (x) => pct(x[1].backtest.agente.metricas.max_drawdown_pct, 2) }]} />
          </Card>
        </>
      )}
    </div>
  );
}
