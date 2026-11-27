import { useCallback, useEffect, useState, type FormEvent } from "react";
import { api, type LlmStatus, type MarketContext, type Portfolio, type Summary } from "./api";
import { Badge, Card, Kpi, Meter, Signed, Table, isNum, num, pct } from "./ui";

/** Cartera del agente: invertir en más activos (entrena su modelo antes de operar) y reparto por volatilidad. */
export function PortfolioView({ s, notify }: { s: Summary; notify: (m: string, bad?: boolean) => void }) {
  const [p, setP] = useState<Portfolio | null>(null);
  const [sym, setSym] = useState("");
  const [busy, setBusy] = useState(false);
  const load = useCallback(() => api.portfolio().then(setP).catch((e) => notify((e as Error).message, true)), [notify]);
  useEffect(() => { load(); const t = window.setInterval(load, 15000); return () => window.clearInterval(t); }, [load]);
  const change = async (accion: "agregar" | "quitar", simbolo: string) => {
    setBusy(true);
    try { notify((await api.portfolioChange(accion, simbolo)).mensaje); setSym(""); await load(); } catch (e) { notify((e as Error).message, true); } finally { setBusy(false); }
  };
  const submit = (e: FormEvent) => { e.preventDefault(); if (sym) change("agregar", sym); };
  if (!p) return <div className="muted">Cargando cartera…</div>;
  const approved = p.simbolos.filter((r) => r.modelo_aprobado).length;
  const inPos = p.simbolos.filter((r) => r.en_posicion).length;
  const maxW = Math.max(...p.simbolos.map((r) => r.peso), 0.0001);
  const pr = p.practica;
  return (
    <div className="stack">
      <div className="grid g4">
        <Kpi label="Activos en la cartera" value={`${p.simbolos.length} / ${p.maximo}`} sub={`${p.simbolos.filter((r) => r.base).length} del protocolo + ${p.simbolos.filter((r) => !r.base).length} agregados`} />
        <Kpi label="Con modelo aprobado" value={`${approved}`} sub={approved < p.simbolos.length ? "los demás esperan su práctica cap. 7–11" : "todos listos para operar"} />
        <Kpi label="Posiciones abiertas" value={`${inPos}`} sub={`efectivo ${num(s.cuenta.efectivo, 0)} USDT`} />
        <Kpi label="Reparto del capital" value={p.dimensionado === "volatilidad" ? "Por volatilidad" : "Igual"} sub={`exposición máxima ${pct(p.exposicion_max * 100, 0)} del patrimonio`} />
      </div>
      <Card title="Invertir en más activos" right={pr?.estado === "en curso" ? <Badge tone="info">entrenando · {pr.progreso}</Badge> : undefined}>
        <form className="row" onSubmit={submit}>
          <label className="grow">Par contra USDT · se valida en {s.fuentes[s.config.fuente].replace(" (datos públicos)", "")}<input value={sym} onChange={(e) => setSym(e.target.value.toUpperCase())} placeholder="p. ej. NEARUSDT" maxLength={20} /></label>
          <button className="btn primary" disabled={busy || !sym}>Agregar y entrenar</button>
        </form>
        <div className="chips">
          <span className="muted">Sugeridos con historia larga:</span>
          {p.sugeridos.map((x) => <button key={x} className="chip" disabled={busy} onClick={() => change("agregar", x)}>+ {x.replace("USDT", "")}</button>)}
        </div>
        <p className="faint">Al agregar un activo se descargan sus velas diarias, se exige un mínimo de 700 días y se ejecuta su práctica completa (partición por fecha, MLP/LSTM, configuración congelada, TE una vez). El agente no lo opera hasta tener su modelo aprobado. Todo sigue siendo Paper.</p>
      </Card>
      <Card title="Composición y presupuesto por activo">
        <Table rows={p.simbolos} cols={[
          { h: "Activo", f: (r) => <b>{r.simbolo.replace("USDT", "")}<span className="faint"> /USDT</span></b> },
          { h: "Origen", f: (r) => (r.base ? <Badge>protocolo</Badge> : <Badge tone="info">agregado</Badge>) },
          { h: "Modelo", f: (r) => (r.modelo_aprobado ? <Badge tone="ok">aprobado</Badge> : <Badge tone="warn">pendiente</Badge>) },
          { h: "Posición", f: (r) => (r.en_posicion ? <Badge tone="gold">abierta</Badge> : <span className="faint">efectivo</span>) },
          { h: "Volatilidad diaria", num: true, f: (r) => pct(r.vol_diaria_pct, 2) },
          { h: "Peso", f: (r) => <div className="wbar"><Meter frac={r.peso / maxW} /><span>{pct(r.peso * 100, 1)}</span></div> },
          { h: "Presupuesto máx.", num: true, f: (r) => `${num(r.presupuesto_max_usdt, 0)} USDT` },
          { h: "", f: (r) => <button className="btn sm ghost" disabled={busy || r.en_posicion} title={r.en_posicion ? "Tiene posición abierta" : "Quitar de la cartera"} onClick={() => { if (window.confirm(`¿Quitar ${r.simbolo} de la cartera del agente?`)) change("quitar", r.simbolo); }}>Quitar</button> },
        ]} />
        <p className="faint">Peso inverso a la volatilidad de 20 días (activos más tranquilos reciben más capital), con tope de 2× el reparto igual para no concentrar la cartera.</p>
      </Card>
    </div>
  );
}

const REG_TONE = (r?: string) => (r === "alcista" ? "ok" : r === "bajista" ? "bad" : "warn");

/** Contexto de mercado que también recibe el LLM. */
export function MarketIntel({ c }: { c?: MarketContext }) {
  if (!c || c.error) return <div className="empty">Contexto de mercado no disponible todavía{c?.error ? `: ${c.error}` : ""}.</div>;
  const fg = c.miedo_codicia;
  return (
    <div className="intel">
      <div className="intel-cell">
        <small>Régimen de BTC</small>
        <Badge tone={REG_TONE(c.regimen_btc)}>{(c.regimen_btc ?? "—").toUpperCase()}</Badge>
        <span className="faint">30 días <Signed v={isNum(c.btc_rend_30d) ? c.btc_rend_30d * 100 : null} suffix=" %" /> · vs SMA200 <Signed v={isNum(c.btc_dist_sma200) ? c.btc_dist_sma200 * 100 : null} suffix=" %" /></span>
      </div>
      <div className="intel-cell">
        <small>Amplitud · activos sobre su SMA20</small>
        <b className="bigline">{pct(isNum(c.amplitud_sobre_sma20) ? c.amplitud_sobre_sma20 * 100 : null, 0)}</b>
        <Meter frac={c.amplitud_sobre_sma20 ?? 0} />
        <span className="faint">sobre SMA200: {pct(isNum(c.amplitud_sobre_sma200) ? c.amplitud_sobre_sma200 * 100 : null, 0)} de {c.activos_medidos ?? 0}</span>
      </div>
      <div className="intel-cell">
        <small>Miedo y codicia</small>
        {fg ? (
          <>
            <div className="gauge"><i className={fg.valor < 25 ? "g1" : fg.valor < 45 ? "g2" : fg.valor < 55 ? "g3" : fg.valor < 75 ? "g4" : "g5"} ref={(el) => { if (el) el.style.left = `${Math.max(0, Math.min(100, fg.valor))}%`; }} /></div>
            <span><b className="bigline">{fg.valor}</b> <span className="muted">{fg.clasificacion}</span></span>
          </>
        ) : <span className="faint">sin conexión con alternative.me</span>}
      </div>
    </div>
  );
}

export function LlmCard({ llm, notify }: { llm: LlmStatus | null; notify: (m: string, bad?: boolean) => void }) {
  const ok = !!(llm?.disponible && llm.modelo_instalado);
  const pull = async () => { try { notify((await api.pullLlm()).mensaje); } catch (e) { notify((e as Error).message, true); } };
  return (
    <Card title="Cerebro del agente · LLM local" right={<Badge tone={ok ? "ok" : llm?.disponible ? "warn" : "bad"}>{ok ? "listo" : llm?.disponible ? "falta el modelo" : "Ollama apagado"}</Badge>}>
      <div className="statline">
        <span>Modelo <b>{llm?.modelo ?? "—"}</b>{llm?.alternativo ? <span className="faint"> (alternativo a {llm.modelo_configurado})</span> : null}</span>
        <span>Ollama <b>{llm?.version ? `v${llm.version}` : "—"}</b></span>
        <span>Ejecución <b>{llm?.local ? "100 % local, sin nube" : "—"}</b></span>
        {isNum(llm?.latencia_ms) && <span>Latencia <b>{num(llm?.latencia_ms, 0)} ms</b></span>}
      </div>
      {!ok && <p className="muted">{llm?.motivo} Si el modelo principal no se puede descargar, el agente prueba solo espejos equivalentes (Hugging Face) y modelos más pequeños.</p>}
      {llm?.intentos_descarga && llm.intentos_descarga.length > 0 && (
        <Table rows={llm.intentos_descarga} cols={[{ h: "Intento", f: (r) => r.modelo }, { h: "Resultado", f: (r) => (r.ok ? <Badge tone="ok">descargado</Badge> : <Badge tone="bad">falló</Badge>) }, { h: "Detalle", wrap: true, f: (r) => r.error ?? "—" }]} />
      )}
      {!ok && llm?.disponible && <div className="row"><button className="btn primary" onClick={pull}>Descargar modelo ahora</button></div>}
    </Card>
  );
}
