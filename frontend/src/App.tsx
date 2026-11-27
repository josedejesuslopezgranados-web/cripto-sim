import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api, ApiError, type Analysis, type AgentState, type Cycle, type LlmStatus, type ReplayResult, type ReportRow, type Summary } from "./api";
import { Badge, Card, Kpi, LineChart, Meter, Signed, Table, isNum, num, pct, ts } from "./ui";
import PracticeView from "./Practice";
import { MarketView, PnlView } from "./Extra";
import { LlmCard, MarketIntel, PortfolioView } from "./Portfolio";
import { CandleChart, DecisionTrace, EvaluationView } from "./Decision";
import { ApiView, UniverseView } from "./Universe";

type Tab = "agente" | "universo" | "api" | "cartera" | "pnl" | "mercado" | "practica" | "evaluacion" | "analizar" | "comparar" | "bitacora";
const ICON: Record<Tab, string> = {
  agente: "M12 2a4 4 0 0 1 4 4v1h1a3 3 0 0 1 3 3v6a3 3 0 0 1-3 3H7a3 3 0 0 1-3-3v-6a3 3 0 0 1 3-3h1V6a4 4 0 0 1 4-4Zm-3 10a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3Zm6 0a1.5 1.5 0 1 0 0 3 1.5 1.5 0 0 0 0-3Z",
  cartera: "M12 2a10 10 0 1 0 10 10h-10V2Zm2 0v8h8a8 8 0 0 0-8-8Z",
  universo: "M3 3h8v8H3V3Zm10 0h8v5h-8V3ZM3 13h5v8H3v-8Zm7 0h11v8H10v-8Zm3-3h8v1h-8v-1Z",
  api: "M8.6 16.6 4 12l4.6-4.6L10 8.8 6.8 12l3.2 3.2-1.4 1.4Zm6.8 0L14 15.2l3.2-3.2L14 8.8l1.4-1.4L20 12l-4.6 4.6Z",
  pnl: "M3 3h2v16h16v2H3V3Zm4 10 4-4 3 3 5-6 1.5 1.3-6.4 7.6-3.1-3.1L8.4 14.4 7 13Z",
  mercado: "M4 4h7v7H4V4Zm9 0h7v7h-7V4ZM4 13h7v7H4v-7Zm9 3h7v2h-7v-2Zm0-3h7v2h-7v-2Zm0 6h7v2h-7v-2Z",
  practica: "M12 3 1 9l11 6 9-4.9V17h2V9L12 3Zm-6 9.8V16c0 1.7 2.7 3 6 3s6-1.3 6-3v-3.2l-6 3.2-6-3.2Z",
  analizar: "M10 2a8 8 0 0 1 6.3 12.9l5.4 5.4-1.4 1.4-5.4-5.4A8 8 0 1 1 10 2Zm0 2a6 6 0 1 0 0 12 6 6 0 0 0 0-12Z",
  comparar: "M7 3h2v18H7V3Zm8 4h2v14h-2V7ZM3 11h2v10H3V11Zm16-6h2v16h-2V5Zm-8 9h2v7h-2v-7Z",
  evaluacion: "M4 20h16v2H4v-2Zm2-3 4-6 3 3 5-8 1.7 1-6.4 10.4-3.1-3.1L7.7 18 6 17Z",
  bitacora: "M6 2h9l5 5v15H6a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2Zm8 1.5V8h4.5L14 3.5ZM8 12h8v2H8v-2Zm0 4h8v2H8v-2Z",
};
const NAV: [string, [Tab, string][]][] = [
  ["Operación", [["agente", "Agente en vivo"], ["cartera", "Cartera"], ["pnl", "Operaciones y PnL"]]],
  ["Mercado", [["universo", "Universo de activos"], ["mercado", "MEXC vs Binance"], ["analizar", "Analizar activo"]]],
  ["Investigación", [["practica", "Práctica cap. 7–11"], ["evaluacion", "Evaluación y rúbrica"], ["comparar", "Comparación"]]],
  ["Registro", [["bitacora", "Bitácora y errores"], ["api", "Referencia de la API"]]],
];
const TITLES: Record<Tab, [string, string]> = {
  agente: ["Agente en vivo", "Decisiones diarias con modelo aprobado, LLM local y reglas de riesgo deterministas"],
  universo: ["Universo de activos", "Mapa de calor, minigráficas y métricas comparables de todos los activos vigilados"],
  api: ["Referencia de la API", "Rutas REST y WebSocket generadas desde OpenAPI, agrupadas por categoría"],
  cartera: ["Cartera", "Activos que vigila e invierte el agente y presupuesto por activo"],
  pnl: ["Operaciones y PnL", "Replay histórico, cuenta Paper en vivo y cuenta de práctica de Binance"],
  mercado: ["MEXC vs Binance", "Precios reales de las dos bolsas en tiempo real"],
  practica: ["Práctica de Deep Learning", "Protocolo cap. 7–11 por activo, con entregables descargables"],
  analizar: ["Analizar cualquier activo", "Auditoría, modelos, prueba reservada y opinión del LLM para cualquier par"],
  evaluacion: ["Evaluación de modelos y estrategia", "Walk-forward con embargo, calibración, líneas base, prueba de suerte y métricas con costos"],
  comparar: ["Comparación histórica", "Modelo sin LLM frente a agente con LLM frente a comprar y mantener"],
  bitacora: ["Bitácora y errores", "Cada evento con su causa, acción correctiva y verificación"],
};
const Icon = ({ d }: { d: string }) => <svg viewBox="0 0 24 24" className="ico" aria-hidden="true"><path d={d} /></svg>;
const STATE_TONE: Record<AgentState, "ok" | "warn" | "bad"> = { activo: "ok", pausado: "warn", detenido: "bad" };
const ACTION_TONE = (a?: string | null) => (a === "comprar" ? "ok" : a === "vender" ? "bad" : "");

export default function App() {
  const [auth, setAuth] = useState<boolean | null>(null);
  const [tab, setTab] = useState<Tab>("agente");
  const [sum, setSum] = useState<Summary | null>(null);
  const [llm, setLlm] = useState<LlmStatus | null>(null);
  const [toast, setToast] = useState<{ msg: string; bad: boolean } | null>(null);

  const notify = (msg: string, bad = false) => { setToast({ msg, bad }); window.setTimeout(() => setToast(null), 5000); };
  const refresh = useCallback(async () => {
    try {
      const [s, l] = await Promise.all([api.summary(), api.llm()]);
      setSum(s); setLlm(l);
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setAuth(false);
    }
  }, []);

  const [link, setLink] = useState<"ws" | "sondeo" | "conectando">("conectando");
  useEffect(() => { api.session().then(setAuth).catch(() => setAuth(false)); }, []);
  useEffect(() => {
    if (!auth) return;
    refresh();
    // Tiempo real: WebSocket con reconexión exponencial; mientras no hay socket, sondeo REST cada 10 s.
    let ws: WebSocket | null = null, retry = 1000, closed = false, timer = 0;
    const poll = window.setInterval(() => { if (!ws || ws.readyState !== WebSocket.OPEN) { setLink("sondeo"); refresh(); } }, 10000);
    const llmPoll = window.setInterval(() => api.llm().then(setLlm).catch(() => undefined), 30000);
    const connect = () => {
      ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws/agente`);
      ws.onopen = () => { retry = 1000; setLink("ws"); };
      ws.onmessage = (ev) => { try { const m = JSON.parse(ev.data); if (m.tipo === "resumen") setSum(m.datos); } catch { /* latido */ } };
      ws.onclose = () => { if (closed) return; setLink("sondeo"); timer = window.setTimeout(connect, retry); retry = Math.min(retry * 2, 30000); };
    };
    connect();
    return () => { closed = true; ws?.close(); window.clearInterval(poll); window.clearInterval(llmPoll); window.clearTimeout(timer); };
  }, [auth, refresh]);

  if (auth === null) return <div className="center muted">Cargando…</div>;
  if (!auth) return <Login onOk={() => setAuth(true)} />;

  const run = async (fn: () => Promise<unknown>, ok: string) => {
    try { await fn(); notify(ok); await refresh(); } catch (e) { notify((e as Error).message, true); }
  };

  const llmOk = !!(llm?.disponible && llm.modelo_instalado);
  const [title, subtitle] = TITLES[tab];
  return (
    <div className="shell">
      <aside className="side">
        <div className="brand"><span className="logo"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 17 9 11l4 3 7-8" /><circle cx="20" cy="6" r="1.6" /></svg></span><div><b>Cripto-Sim</b><small>Agente de IA financiero</small></div></div>
        <nav className="nav">
          {NAV.map(([g, items]) => (
            <div key={g} className="navgroup">
              <small>{g}</small>
              {items.map(([k, l]) => (
                <button key={k} data-tab={k} className={tab === k ? "active" : ""} onClick={() => setTab(k)}><Icon d={ICON[k]} />{l}{k === "cartera" && sum ? <em>{sum.config.simbolos.length}</em> : null}</button>
              ))}
            </div>
          ))}
        </nav>
        <div className="side-foot">
          <div className="sf-row"><span className={`dot ${sum?.estado === "activo" ? "ok" : sum?.estado === "pausado" ? "warn" : "bad"}`} />Agente {sum?.estado ?? "…"}</div>
          <div className="sf-row"><span className={`dot ${llmOk ? "ok" : llm?.disponible ? "warn" : "bad"}`} />LLM {llmOk ? llm?.modelo : llm?.disponible ? "sin modelo" : "apagado"}</div>
          <div className="sf-row"><span className="dot ok" />Datos {sum ? sum.fuentes[sum.config.fuente].replace(" (datos públicos)", "") : "…"}</div>
          <a className="btn ghost sm block" href="/">Dashboard del bot intradía ↗</a>
        </div>
      </aside>
      <div className="content">
        <div className="simbar"><strong>SIMULACIÓN</strong> Dinero virtual: el agente opera en Paper y el bot en la cuenta de práctica de Binance · nunca órdenes reales</div>
        <header className="pagehead">
          <div><h1>{title}</h1><p className="muted">{subtitle}</p></div>
          {sum && (
            <div className="headchips">
              <span className="hchip"><small>Patrimonio Paper</small><b>{num(sum.cuenta.patrimonio, 2)}</b><Signed v={sum.cuenta.rendimiento_pct} d={2} suffix=" %" /></span>
              <span className="hchip"><small>Activos</small><b>{sum.config.simbolos.length}</b></span>
              <span className="hchip"><small>Última revisión</small><b>{ts(sum.ultima_revision).slice(11) || "—"}</b></span>
              <span className="hchip"><small>Tiempo real</small><b><span className={`dot ${link === "ws" ? "ok" : "warn"}`} /> {link === "ws" ? "WebSocket" : link === "sondeo" ? "sondeo REST" : "conectando"}</b></span>
            </div>
          )}
        </header>
        <main>
          {!sum ? <div className="muted">Cargando estado del agente…</div> : (
            <>
              {tab === "agente" && <AgentView s={sum} llm={llm} run={run} notify={notify} />}
              {tab === "cartera" && <PortfolioView s={sum} notify={notify} />}
              {tab === "universo" && <UniverseView notify={notify} />}
              {tab === "api" && <ApiView />}
              {tab === "pnl" && <PnlView />}
              {tab === "mercado" && <MarketView />}
              {tab === "practica" && <PracticeView s={sum} notify={notify} />}
              {tab === "analizar" && <AnalyzeView s={sum} notify={notify} />}
              {tab === "evaluacion" && <EvaluationView notify={notify} />}
              {tab === "comparar" && <CompareView s={sum} run={run} />}
              {tab === "bitacora" && <LogView s={sum} />}
            </>
          )}
        </main>
      </div>
      {toast && <div className={`toast ${toast.bad ? "bad" : ""}`}>{toast.msg}</div>}
    </div>
  );
}

function Login({ onOk }: { onOk: () => void }) {
  const [pw, setPw] = useState("");
  const [err, setErr] = useState("");
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    try { await api.login(pw); onOk(); } catch (x) { setErr((x as Error).message); }
  };
  return (
    <div className="center">
      <form className="card login" onSubmit={submit}>
        <div className="brand"><span className="logo">AI</span><div><b>Agente de IA financiero</b><small>Usa la contraseña del dashboard</small></div></div>
        <label>Contraseña<input type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="current-password" required /></label>
        <button className="btn primary" type="submit">Entrar</button>
        {err && <p className="neg">{err}</p>}
      </form>
    </div>
  );
}

// ------------------------------------------------------------------ agente en vivo
const IND_LABEL: Record<string, string> = {
  cierre: "Cierre", sma20: "SMA 20", dist_sma20: "Distancia a SMA20", vol20: "Volatilidad 20 d", rsi14: "RSI 14 (media simple, protocolo)", macd: "MACD", macd_senal: "Señal MACD",
  bollinger_sup: "Bollinger superior", bollinger_inf: "Bollinger inferior", rend_1d: "Rendimiento 1 d", rend_7d: "Rendimiento 7 d", rend_30d: "Rendimiento 30 d",
  rend_90d: "Rendimiento 90 d", dist_sma50: "Distancia a SMA50", dist_sma200: "Distancia a SMA200", caida_desde_max_90d: "Caída desde máx. 90 d",
  atr14_pct: "ATR 14 (% del precio)", rsi_wilder: "RSI 14 de Wilder", macd_hist: "Histograma MACD", vwap20: "VWAP 20 d", atr14: "ATR 14 de Wilder", volumen_relativo_20d: "Volumen relativo 20 d", percentil_volatilidad_1a: "Percentil de volatilidad (1 año)",
};
const PLAIN_PCT = new Set(["vol20", "atr14_pct"]);
const AS_PCT = new Set(["dist_sma20", "rend_1d", "rend_7d", "rend_30d", "rend_90d", "dist_sma50", "dist_sma200", "caida_desde_max_90d"]);
const fmtInd = (k: string, v: unknown) => (typeof v === "string" ? v : !isNum(v) ? "—" : PLAIN_PCT.has(k) ? pct(v * 100, 2) : AS_PCT.has(k) ? <Signed v={v * 100} d={2} suffix=" %" /> : k === "percentil_volatilidad_1a" ? pct(v * 100, 0) : Math.abs(v) < 1 ? num(v, 5) : num(v, 2));

function AgentView({ s, llm, run, notify }: { s: Summary; llm: LlmStatus | null; run: (fn: () => Promise<unknown>, ok: string) => void; notify: (m: string, bad?: boolean) => void }) {
  const last: Cycle | undefined = s.ciclos.find((c) => c.status === "completado" || c.status === "rechazado") ?? s.ciclos[0];
  const ind = last?.indicadores ?? {};
  const pos = Object.entries(s.cuenta.posiciones);
  const c = s.config;
  const [chartSym, setChartSym] = useState<string>(pos[0]?.[0] ?? last?.symbol ?? c.simbolos[0] ?? "BTCUSDT");
  return (
    <div className="stack">
      {llm && !llm.disponible && <div className="callout bad"><b>LLM local no disponible.</b> {llm.motivo} Abre Ollama (iniciar_ollama.bat). {c.llm_obligatorio ? "Mientras tanto el agente no opera." : "Mientras tanto decide el modelo aprobado y queda registrado."}</div>}
      <div className="grid g4">
        <Kpi label="Estado del agente" value={<Badge tone={STATE_TONE[s.estado]}>{s.estado.toUpperCase()}</Badge>} sub={`fallos seguidos ${s.fallos_seguidos}/${c.max_fallos_seguidos} · revisa cada ${c.minutos_entre_revisiones} min`} />
        <Kpi label="Patrimonio Paper" value={`${num(s.cuenta.patrimonio, 2)} USDT`} sub={<span><Signed v={s.cuenta.rendimiento_pct} d={3} suffix=" %" /> desde {num(s.cuenta.inicial, 0)}</span>} />
        <Kpi label="Efectivo" value={`${num(s.cuenta.efectivo, 2)} USDT`} sub={pos.length ? `${pos.length} posición(es) abierta(s)` : "sin posición: en efectivo"} />
        <Kpi label="Operaciones Paper cerradas" value={`${s.operaciones_cerradas}`} sub={s.operaciones_cerradas ? `${s.ganadoras} ganadoras · ${pct(s.ganadoras / s.operaciones_cerradas * 100, 0)}` : `${s.ciclos.length} ciclos de decisión registrados`} />
      </div>
      <div className="grid g2">
        <Card title="Inteligencia de mercado" right={<span className="faint">el LLM recibe estos datos en cada decisión</span>}>
          <MarketIntel c={s.contexto} />
        </Card>
        <LlmCard llm={llm} notify={notify} />
      </div>
      <Card title="Control humano" right={<span className="muted">las órdenes nunca salen del simulador Paper</span>}>
        <div className="row">
          <button className="btn primary" disabled={s.estado === "activo"} onClick={() => run(() => api.setState("activo"), "Agente iniciado")}>Iniciar</button>
          <button className="btn warn" disabled={s.estado !== "activo"} onClick={() => run(() => api.setState("pausado"), "Agente en pausa")}>Pausar</button>
          <button className="btn danger" disabled={s.estado === "detenido"} onClick={() => run(() => api.setState("detenido"), "Agente detenido: nuevas órdenes bloqueadas")}>Detener</button>
          <span className="spacer" />
          <button className="btn" onClick={() => run(() => api.cycle(), "Ciclo ejecutado")}>Ejecutar ciclo ahora</button>
          {s.kill_switch && <button className="btn warn" onClick={() => { if (window.confirm("¿Rearmar el agente tras el kill switch o la racha de pérdidas?")) run(() => api.rearm(), "Agente rearmado"); }}>Rearmar (kill switch)</button>}
          <button className="btn danger ghost" disabled={!pos.length} onClick={() => { if (window.confirm("¿Vender en Paper todas las posiciones del agente? Detener NO liquida; esta es la acción explícita.")) run(() => api.liquidate(), "Posiciones liquidadas en Paper"); }}>Liquidar posición</button>
        </div>
        <p className="muted">Pausar: no toma nuevas decisiones. Detener: bloquea nuevas órdenes y conserva la posición (no liquida). Liquidar es una acción aparte. El kill switch se activa solo con un drawdown ≥ 10 % o 3 pérdidas seguidas, y se rearma a mano.</p>
        <div className="statline">
          <span>Bitácora encadenada <b>{s.auditoria?.ok ? <Badge tone="ok">íntegra · {s.auditoria.registros} registros</Badge> : <Badge tone="bad">{s.auditoria?.mensaje ?? "—"}</Badge>}</b></span>
          <span>Pesos de los agentes <b>{s.pesos ? Object.entries(s.pesos.pesos).map(([k, v]) => `${k} ${pct(v * 100, 0)}`).join(" · ") : "—"}</b></span>
          <span>Operaciones para Kelly <b>{s.historial_operaciones?.n ?? 0} / 30</b></span>
          <a className="btn sm" href="/api/agente/exportar/auditoria.csv">Exportar auditoría</a><a className="btn sm" href="/api/agente/exportar/decisiones.csv">Exportar decisiones</a>
        </div>
      </Card>
      <div className="grid g2">
        <Card title={`Última decisión${last ? ` · ${last.symbol} · vela ${last.fecha}` : ""}`} right={last && <Badge tone={ACTION_TONE(last.accion_final)}>{(last.accion_final ?? last.status).toUpperCase()}</Badge>}>
          {!last ? <div className="empty">Aún no hay ciclos. Pulsa «Iniciar» o «Ejecutar ciclo ahora».</div> : (
            <div className="stack tight">
              <div className="statline">
                <span>Pronóstico <b><Signed v={isNum(last.pronostico) ? last.pronostico * 100 : null} d={3} suffix=" %" /></b></span>
                <span>Umbral δ <b>{pct(isNum(last.delta) ? last.delta * 100 : null, 2)}</b></span>
                <span>Cierre &gt; SMA20 <b>{last.filtro_sma ? "sí" : "no"}</b></span>
                <span>Modelo <b>{last.modelo?.tipo ?? "—"}</b></span>
              </div>
              <div className="steps">
                <div><small>1 · Modelo sin LLM</small><Badge tone={ACTION_TONE(last.propuesta_modelo)}>{last.propuesta_modelo ?? "—"}</Badge></div>
                <div><small>2 · Propuesta del LLM</small><Badge tone={ACTION_TONE(last.propuesta_llm?.accion)}>{last.propuesta_llm?.accion ?? (last.rechazo ? "rechazada" : "—")}</Badge></div>
                <div><small>3 · Riesgo</small>{last.riesgo && last.riesgo.length ? <Badge tone="warn">{last.riesgo.length} bloqueo(s)</Badge> : <Badge tone="ok">aprobado</Badge>}</div>
                <div><small>4 · Ejecución Paper</small><Badge tone={ACTION_TONE(last.accion_final)}>{last.accion_final ?? "—"}</Badge></div>
              </div>
              {last.propuesta_llm && <blockquote>“{last.propuesta_llm.justificacion}”<small> — {last.llm?.modelo} · {num(last.latencia_ms, 0)} ms{last.llm?.herramientas?.length ? ` · herramientas: ${last.llm.herramientas.join(", ")}` : ""}</small></blockquote>}
              {last.rechazo && <div className="callout">Propuesta rechazada: {last.rechazo}. Se aplicó «mantener».</div>}
              {last.riesgo && last.riesgo.length > 0 && <ul className="blockers">{last.riesgo.map((r) => <li key={r}>{r}</li>)}</ul>}
              {last.error && <div className="callout bad">{last.error}</div>}
              <p className="faint">{last.modelo?.origen}</p>
            </div>
          )}
        </Card>
        <Card title={`Indicadores de la vela${last ? ` · ${last.symbol}` : ""}`} right={<Badge>{Object.keys(ind).length} variables</Badge>}>
          <Table rows={Object.entries(ind)} cols={[{ h: "Indicador", f: (r) => IND_LABEL[r[0]] ?? r[0] }, { h: "Valor", num: true, f: (r) => fmtInd(r[0], r[1]) }]} empty="Sin indicadores todavía." />
        </Card>
      </div>
      {last?.decision && (
        <Card title={`Traza de la decisión · ${last.symbol} · vela ${last.fecha}`} right={<Badge tone={ACTION_TONE(last.accion_final)}>{(last.accion_final ?? "").toUpperCase()}</Badge>}>
          <DecisionTrace d={last.decision} symbol={last.symbol} fecha={last.fecha} />
        </Card>
      )}
      <Card title={`Gráfico de velas · ${chartSym}`} right={<select value={chartSym} onChange={(e) => setChartSym(e.target.value)}>{c.simbolos.map((x) => <option key={x}>{x}</option>)}</select>}>
        <CandleChart symbol={chartSym} sl={s.cuenta.posiciones[chartSym]?.sl} tp={s.cuenta.posiciones[chartSym]?.tp} entry={s.cuenta.posiciones[chartSym]?.entry_price} />
      </Card>
      <div className="grid g2">
        <Card title="Patrimonio del agente (Paper)">
          <LineChart series={[{ name: "Patrimonio USDT", color: "#f3ba2f", points: s.curva.map((p) => ({ x: p.ts, y: p.equity, label: p.fecha })) }]} />
        </Card>
        <Card title="Posición y límites (configuración, el LLM no puede cambiarlos)">
          <Table rows={pos} cols={[{ h: "Activo", f: (r) => r[0] }, { h: "Cantidad", num: true, f: (r) => num(r[1].qty, 6) }, { h: "Entrada", num: true, f: (r) => num(r[1].entry_price, 2) },
            { h: "Actual", num: true, f: (r) => num(s.cuenta.precios[r[0]], 2) }, { h: "SL", num: true, f: (r) => <span className="neg">{num(r[1].sl, 4)}</span> }, { h: "TP", num: true, f: (r) => <span className="pos">{num(r[1].tp, 4)}</span> }, { h: "Resultado", num: true, f: (r) => <Signed v={r[1].qty * (s.cuenta.precios[r[0]] ?? r[1].entry_price) - r[1].entry_cost} d={2} /> }]} empty="Sin posición: el agente está en efectivo." />
          <div className="statline">
            <span>Exposición máx. <b>{pct(c.exposicion_max * 100, 0)}</b></span>
            <span>Pérdida diaria máx. <b>{pct(c.perdida_diaria_max_pct, 1)}</b></span>
            <span>Antigüedad máx. del dato <b>{num(c.antiguedad_max_horas, 0)} h</b></span>
            <span>Costo <b>{pct(c.costo * 100, 2)}</b></span>
            <span>Deslizamiento supuesto <b>{num(c.deslizamiento_bps, 1)} pb</b></span>
          </div>
          <Meter frac={pos.length ? 1 - s.cuenta.efectivo / Math.max(s.cuenta.patrimonio, 1) : 0} />
          <p className="faint">Exposición actual vs. patrimonio · símbolos vigilados: {c.simbolos.join(", ")} · fuente {s.fuentes[c.fuente]}</p>
        </Card>
      </div>
      <Card title="Ciclos de decisión" right={<a className="btn sm" href="/api/agente/exportar/ciclos.csv">CSV</a>}>
        <Table rows={s.ciclos} cols={[
          { h: "#", f: (r) => r.id }, { h: "Vela", f: (r) => r.fecha }, { h: "Activo", f: (r) => r.symbol }, { h: "Estado", f: (r) => <Badge tone={r.status === "completado" ? "ok" : r.status === "rechazado" ? "warn" : "bad"}>{r.status}</Badge> },
          { h: "Pronóstico", num: true, f: (r) => <Signed v={isNum(r.pronostico) ? r.pronostico * 100 : null} d={3} suffix=" %" /> },
          { h: "Modelo", f: (r) => r.propuesta_modelo ?? "—" }, { h: "LLM", f: (r) => r.propuesta_llm?.accion ?? (r.rechazo ? "rechazada" : "—") },
          { h: "Final", f: (r) => <Badge tone={ACTION_TONE(r.accion_final)}>{r.accion_final ?? "—"}</Badge> }, { h: "Latencia", num: true, f: (r) => (isNum(r.latencia_ms) ? `${num(r.latencia_ms, 0)} ms` : "—") },
          { h: "Patrimonio", num: true, f: (r) => num(r.patrimonio, 2) }, { h: "Motivo / error", wrap: true, f: (r) => r.error ?? r.rechazo ?? (r.riesgo ?? []).join(" · ") }]} empty="Sin ciclos todavía." />
      </Card>
      <Card title="Órdenes Paper" right={<a className="btn sm" href="/api/agente/exportar/ordenes.csv">CSV</a>}>
        <Table rows={s.ordenes} cols={[{ h: "Fecha", f: (r) => ts(r.ts) }, { h: "Activo", f: (r) => r.symbol }, { h: "Lado", f: (r) => <Badge tone={r.side === "BUY" ? "ok" : "bad"}>{r.side === "BUY" ? "compra" : "venta"}</Badge> },
          { h: "Cantidad", num: true, f: (r) => num(r.qty, 6) }, { h: "Precio", num: true, f: (r) => num(r.price, 2) }, { h: "Monto", num: true, f: (r) => num(r.notional, 2) }, { h: "Costo", num: true, f: (r) => num(r.fee, 4) },
          { h: "Estado", f: (r) => <Badge tone={r.status === "ejecutada" ? "ok" : "warn"}>{r.status}</Badge> }, { h: "Motivo", wrap: true, f: (r) => r.motivo }]} empty="Sin órdenes Paper todavía." />
      </Card>
      <p className="faint">{s.aviso} Última revisión programada: {ts(s.ultima_revision)}.</p>
    </div>
  );
}

// ------------------------------------------------------------------ análisis de cualquier activo
function AnalyzeView({ s, notify }: { s: Summary; notify: (m: string, bad?: boolean) => void }) {
  const [sym, setSym] = useState("BTCUSDT");
  const [src, setSrc] = useState(s.config.fuente);
  const [useLlm, setUseLlm] = useState(true);
  const [busy, setBusy] = useState(false);
  const [rep, setRep] = useState<Analysis | null>(null);
  const [hist, setHist] = useState<ReportRow[]>([]);
  useEffect(() => { api.reports("analisis").then(setHist).catch(() => undefined); }, [rep]);
  const go = async (e?: FormEvent) => {
    e?.preventDefault();
    setBusy(true);
    try { setRep(await api.analyze(sym, src, useLlm)); } catch (x) { notify((x as Error).message, true); } finally { setBusy(false); }
  };
  const m = rep?.modelo.metricas;
  return (
    <div className="stack">
      <Card title="Analizar cualquier activo">
        <form className="row" onSubmit={go}>
          <label>Par (p. ej. BTCUSDT, ETHUSDT, SOLUSDT, XRPUSDT)<input value={sym} onChange={(e) => setSym(e.target.value.toUpperCase())} maxLength={20} /></label>
          <label>Fuente<select value={src} onChange={(e) => setSrc(e.target.value)}>{Object.entries(s.fuentes).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></label>
          <label className="check"><input type="checkbox" checked={useLlm} onChange={(e) => setUseLlm(e.target.checked)} /> Opinión del LLM local</label>
          <button className="btn primary" disabled={busy}>{busy ? "Analizando… (descarga ≥1,500 días y entrena)" : "Analizar"}</button>
        </form>
        <p className="faint">Descarga velas diarias cerradas, audita los datos, separa TR/VA/TE por fecha, compara pronóstico cero, regresión lineal y MLP, elige con VA, evalúa TE una vez y emite el pronóstico del próximo día. No opera.</p>
        {hist.length > 0 && <div className="row">{hist.slice(0, 8).map((h) => <button key={h.id} className="btn sm ghost" onClick={async () => setRep((await api.report<Analysis>(h.id)).data)}>{h.symbol} · {ts(h.created_at)}</button>)}</div>}
      </Card>
      {rep && (
        <>
          <div className="grid g4">
            <Kpi label={`Pronóstico para ${rep.pronostico.proximo_periodo}`} value={<Signed v={isNum(rep.pronostico.rendimiento_estimado) ? rep.pronostico.rendimiento_estimado * 100 : null} d={3} suffix=" %" />} sub={`emitido al cierre de ${rep.pronostico.fecha_corte} · real: pendiente`} />
            <Kpi label="Señal de la regla" value={<Badge tone={rep.pronostico.senal === "comprar" ? "ok" : ""}>{rep.pronostico.senal.toUpperCase()}</Badge>} sub={`δ = ${pct(rep.modelo.umbral * 100, 2)} · cierre ${rep.cierre_sobre_sma20 ? ">" : "≤"} SMA20`} />
            <Kpi label="Modelo elegido con VA" value={rep.modelo.tipo} sub={rep.modelo.origen} />
            <Kpi label="Datos auditados" value={`${num(rep.auditoria.filas_validas, 0)} días`} sub={`${rep.auditoria.desde} → ${rep.auditoria.hasta} · ${rep.auditoria.fuente}`} />
          </div>
          {rep.llm && <Card title="Opinión del LLM local">{rep.llm.error ? <div className="callout bad">{rep.llm.error}</div> : rep.llm.propuesta ? <blockquote><Badge tone={ACTION_TONE(rep.llm.propuesta.accion)}>{rep.llm.propuesta.accion}</Badge> “{rep.llm.propuesta.justificacion}”<small> — {rep.llm.modelo} · {num(rep.llm.latencia_ms, 0)} ms</small></blockquote> : <div className="callout">Respuesta rechazada: {rep.llm.rechazo}</div>}</Card>}
          <Card title={`${rep.simbolo} · cierre diario (último año)`}>
            <LineChart series={[{ name: "Cierre", color: "#38bdf8", points: rep.serie.map((p, i) => ({ x: i, y: p.cierre, label: p.fecha })) }]} />
            <div className="statline">
              <span>Rend. medio diario <b>{pct(rep.estadisticas.rend_medio_diario_pct, 3)}</b></span><span>Volatilidad diaria <b>{pct(rep.estadisticas.vol_diaria_pct, 2)}</b></span>
              <span>30 días <b><Signed v={rep.estadisticas.rend_30d_pct} suffix=" %" /></b></span><span>365 días <b><Signed v={rep.estadisticas.rend_365d_pct} suffix=" %" /></b></span>
              <span>Peor caída histórica <b>{pct(rep.estadisticas.max_caida_historica_pct, 1)}</b></span>
            </div>
          </Card>
          <div className="grid g2">
            <Card title="Partición temporal (por fecha objetivo)">
              <Table rows={Object.entries(m?.particion ?? {})} cols={[{ h: "Conjunto", f: (r) => r[0] }, { h: "Ejemplos", num: true, f: (r) => r[1].n }, { h: "Emisión", f: (r) => `${r[1].emision_desde} → ${r[1].emision_hasta}` }, { h: "Objetivo", f: (r) => `${r[1].objetivo_desde} → ${r[1].objetivo_hasta}` }]} />
            </Card>
            <Card title="Experimentos (selección con VA)">
              <Table rows={m?.experimentos ?? []} cols={[{ h: "Modelo", f: (r) => r.modelo }, { h: "Config.", f: (r) => r.config }, { h: "MAE TR", num: true, f: (r) => num(r.TR.mae, 5) }, { h: "RMSE TR", num: true, f: (r) => num(r.TR.rmse, 5) }, { h: "MAE VA", num: true, f: (r) => num(r.VA.mae, 5) }, { h: "RMSE VA", num: true, f: (r) => num(r.VA.rmse, 5) }, { h: "Dir. VA", num: true, f: (r) => pct(isNum(r.VA.precision_direccional) ? r.VA.precision_direccional * 100 : null, 1) }]} />
            </Card>
          </div>
          {m?.TE && (
            <div className="grid g2">
              <Card title="Prueba reservada TE (evaluada una vez)">
                <Table rows={[["Modelo elegido", m.TE.metricas], ["Regresión lineal", m.TE.lineal], ["Pronóstico cero", m.TE.cero]] as [string, { mae: number; rmse: number; precision_direccional: number | null }][]}
                  cols={[{ h: "", f: (r) => r[0] }, { h: "MAE", num: true, f: (r) => num(r[1].mae, 5) }, { h: "RMSE", num: true, f: (r) => num(r[1].rmse, 5) }, { h: "Precisión direccional", num: true, f: (r) => pct(isNum(r[1].precision_direccional) ? r[1].precision_direccional * 100 : null, 1) }]} />
              </Card>
              <Card title="Simulación en TE (100,000 · 0.10 % por operación)">
                <Table rows={[["Estrategia del modelo", m.TE.simulacion], ["Comprar y mantener", m.TE.comprar_y_mantener]] as [string, { rendimiento_neto_pct: number; max_drawdown_pct: number; operaciones: number; win_rate: number | null; costos_totales: number }][]}
                  cols={[{ h: "", f: (r) => r[0] }, { h: "Rend. neto", num: true, f: (r) => <Signed v={r[1].rendimiento_neto_pct} suffix=" %" /> }, { h: "Máx. DD", num: true, f: (r) => pct(r[1].max_drawdown_pct, 2) }, { h: "Ops", num: true, f: (r) => r[1].operaciones }, { h: "Win rate", num: true, f: (r) => pct(isNum(r[1].win_rate) ? r[1].win_rate * 100 : null, 1) }, { h: "Costos", num: true, f: (r) => num(r[1].costos_totales, 2) }]} />
                {m.umbral && <p className="faint">δ elegido en VA: {pct(m.umbral.delta * 100, 2)} entre {m.umbral.tabla.map((t) => pct(t.delta * 100, 2)).join(", ")}.</p>}
              </Card>
            </div>
          )}
          <Card title="Indicadores actuales y auditoría">
            <div className="grid g2">
              <Table rows={Object.entries(rep.indicadores)} cols={[{ h: "Indicador", f: (r) => r[0] }, { h: "Valor", num: true, f: (r) => (isNum(r[1]) ? (Math.abs(r[1]) < 1 ? num(r[1], 5) : num(r[1], 2)) : "—") }]} />
              <Table rows={Object.entries({ "Zona horaria": rep.auditoria.zona_horaria, "Duplicadas eliminadas": rep.auditoria.duplicadas_eliminadas, "Velas abiertas descartadas": rep.auditoria.velas_abiertas_descartadas,
                "Valores inválidos": rep.auditoria.invalidas_descartadas.length, "Días faltantes (no se rellenan)": rep.auditoria.dias_faltantes.reduce((a, g) => a + g.dias_faltantes, 0), "Antigüedad de la última vela": `${num(rep.auditoria.antiguedad_horas, 1)} h`,
                "Paso de cantidad": rep.reglas.qty_step, "Mínimo nocional": rep.reglas.min_notional })} cols={[{ h: "Auditoría", f: (r) => r[0] }, { h: "", num: true, f: (r) => String(r[1]) }]} />
            </div>
          </Card>
        </>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ comparación
function CompareView({ s, run }: { s: Summary; run: (fn: () => Promise<unknown>, ok: string) => void }) {
  const [sym, setSym] = useState(s.config.simbolos[0] ?? "BTCUSDT");
  const [dias, setDias] = useState<string>("");
  const [useLlm, setUseLlm] = useState(true);
  const [res, setRes] = useState<ReplayResult | null>(null);
  const loadLast = useCallback(async () => {
    const rows = await api.reports("replay");
    if (rows.length) setRes((await api.report<ReplayResult>(rows[0].id)).data);
  }, []);
  useEffect(() => { loadLast().catch(() => undefined); }, [loadLast, s.replay.estado]);
  const rows: [string, ReplayResult["sin_llm"] & { latencia_media_ms?: number; acciones_rechazadas?: number; error?: string }][] = res ? [["Modelo sin LLM", res.sin_llm], ["Agente con LLM", res.con_llm], ["Comprar y mantener", res.comprar_y_mantener]] : [];
  return (
    <div className="stack">
      <Card title="Replay histórico: modelo sin LLM vs agente con LLM vs comprar y mantener" right={<Badge tone={s.replay.estado === "en curso" ? "info" : s.replay.estado === "fallido" ? "bad" : ""}>{s.replay.estado}{s.replay.progreso ? ` · ${s.replay.progreso}` : ""}</Badge>}>
        <div className="row">
          <label>Par<input value={sym} onChange={(e) => setSym(e.target.value.toUpperCase())} /></label>
          <label>Días (vacío = periodo TE del modelo)<input value={dias} onChange={(e) => setDias(e.target.value.replace(/\D/g, ""))} placeholder="TE" /></label>
          <label className="check"><input type="checkbox" checked={useLlm} onChange={(e) => setUseLlm(e.target.checked)} /> Incluir agente con LLM</label>
          <button className="btn primary" disabled={s.replay.estado === "en curso"} onClick={() => run(() => api.replay(sym, dias ? Number(dias) : null, useLlm), "Replay iniciado")}>Ejecutar comparación</button>
        </div>
        <p className="faint">Mismo periodo y mismos costos para las tres estrategias. Es una REPETICIÓN de datos históricos, separada de la operación en vivo; no se acelera la frecuencia diaria para aparentar observaciones nuevas.</p>
        {s.replay.error && <div className="callout bad">{s.replay.error}</div>}
      </Card>
      {res && (
        <>
          <Card title={`${res.tipo} · ${res.simbolo} · ${res.periodo.desde} → ${res.periodo.hasta} (${res.periodo.dias} días)`}>
            <Table rows={rows} cols={[{ h: "Estrategia", f: (r) => r[0] }, { h: "Rend. neto", num: true, f: (r) => (r[1].error ? r[1].error : <Signed v={r[1].rendimiento_neto_pct} suffix=" %" />) },
              { h: "Máx. drawdown", num: true, f: (r) => pct(r[1].max_drawdown_pct, 2) }, { h: "Win rate", num: true, f: (r) => pct(isNum(r[1].win_rate) ? r[1].win_rate * 100 : null, 1) },
              { h: "Operaciones", num: true, f: (r) => r[1].operaciones ?? "—" }, { h: "Latencia media", num: true, f: (r) => (isNum(r[1].latencia_media_ms) ? `${num(r[1].latencia_media_ms, 0)} ms` : "—") },
              { h: "Rechazadas", num: true, f: (r) => r[1].acciones_rechazadas ?? "—" }]} />
            <p className="faint">Capital {num(res.capital, 0)} · costo {pct(res.costo * 100, 2)} · modelo {res.modelo.tipo} (δ {pct(res.modelo.umbral * 100, 2)}) · {res.modelo.origen}</p>
          </Card>
          <Card title="Patrimonio en el replay">
            <LineChart series={[["Modelo sin LLM", "#38bdf8", res.sin_llm.curva], ["Agente con LLM", "#f3ba2f", res.con_llm.curva], ["Comprar y mantener", "#a78bfa", res.comprar_y_mantener.curva]]
              .filter((x) => Array.isArray(x[2])).map(([n, c, v]) => ({ name: n as string, color: c as string, points: (v as number[]).map((y, i) => ({ x: i, y, label: `día ${i + 1}` })) }))} />
          </Card>
        </>
      )}
    </div>
  );
}

// ------------------------------------------------------------------ bitácora
function LogView({ s }: { s: Summary }) {
  return (
    <Card title="Bitácora: fecha | etapa | error | causa | acción correctiva | verificación" right={<a className="btn sm" href="/api/agente/exportar/bitacora.csv">CSV</a>}>
      <Table rows={s.bitacora} cols={[{ h: "Fecha", f: (r) => ts(r.ts) }, { h: "Etapa", f: (r) => r.etapa }, { h: "Error", f: (r) => <Badge tone={r.error === "—" ? "" : "warn"}>{r.error}</Badge> },
        { h: "Causa", wrap: true, f: (r) => r.causa }, { h: "Acción", wrap: true, f: (r) => r.accion }, { h: "Verificación", wrap: true, f: (r) => r.verificacion }]} empty="Sin eventos." />
    </Card>
  );
}
