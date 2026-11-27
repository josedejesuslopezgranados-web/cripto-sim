import { useEffect, useState } from "react";
import { Badge, Card, Kpi, Signed, Table, isNum, num, pct, ts } from "./ui";

type Quote = { bid: number | null; ask: number | null; ultimo: number | null; cambio_24h_pct: number | null; volumen_24h_usdt: number | null; maximo_24h: number | null; minimo_24h: number | null };
type Market = { generado: number; simbolos: string[]; fuentes: Record<string, { nombre: string; ok: boolean; error?: string; datos?: Record<string, Quote> }> };

async function get<T>(p: string): Promise<T> {
  const r = await fetch(p, { credentials: "same-origin" });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? `Error ${r.status}`);
  return r.json();
}
const mid = (q?: Quote) => (q && isNum(q.bid) && isNum(q.ask) ? (q.bid + q.ask) / 2 : null);

export function MarketView() {
  const [m, setM] = useState<Market | null>(null);
  const [err, setErr] = useState("");
  useEffect(() => {
    const load = () => get<Market>("/api/agente/mercado").then(setM).catch((e) => setErr(e.message));
    load();
    const t = window.setInterval(load, 20000);
    return () => window.clearInterval(t);
  }, []);
  if (!m) return <div className="muted">{err || "Consultando MEXC y Binance…"}</div>;
  const mx = m.fuentes.mexc?.datos ?? {}, bn = m.fuentes.binance?.datos ?? {};
  const rows = m.simbolos.map((s) => ({ s, a: mx[s], b: bn[s], d: mid(mx[s]) && mid(bn[s]) ? (mid(mx[s])! / mid(bn[s])! - 1) * 10000 : null }));
  const up = rows.filter((r) => (r.a?.cambio_24h_pct ?? 0) > 0).length;
  const volM = rows.reduce((x, r) => x + (r.a?.volumen_24h_usdt ?? 0), 0), volB = rows.reduce((x, r) => x + (r.b?.volumen_24h_usdt ?? 0), 0);
  return (
    <div className="stack">
      <div className="grid g4">
        <Kpi label="Fuentes en línea" value={<span>{Object.values(m.fuentes).filter((f) => f.ok).length}/2</span>} sub={Object.values(m.fuentes).map((f) => `${f.nombre}: ${f.ok ? "OK" : "error"}`).join(" · ")} />
        <Kpi label="Activos al alza (24 h, MEXC)" value={`${up} de ${rows.length}`} sub="variación desde la apertura de 24 h" />
        <Kpi label="Volumen 24 h (15 activos)" value={`${num(volM / 1e6, 0)} M USDT`} sub={`MEXC · Binance: ${num(volB / 1e6, 0)} M USDT`} />
        <Kpi label="Actualizado" value={ts(m.generado).slice(11)} sub="se refresca cada 20 s · datos públicos reales" />
      </div>
      {Object.values(m.fuentes).filter((f) => !f.ok).map((f) => <div key={f.nombre} className="callout bad">{f.nombre}: {f.error}</div>)}
      <Card title="Datos reales en vivo: MEXC frente a Binance (15 activos)" right={<span className="muted">diferencia = MEXC / Binance − 1, en puntos básicos</span>}>
        <Table rows={rows} cols={[
          { h: "Activo", f: (r) => <b>{r.s.replace("USDT", " / USDT")}</b> },
          { h: "MEXC bid / ask", num: true, f: (r) => (r.a ? `${num(r.a.bid, 4)} / ${num(r.a.ask, 4)}` : "—") },
          { h: "Binance bid / ask", num: true, f: (r) => (r.b ? `${num(r.b.bid, 4)} / ${num(r.b.ask, 4)}` : "—") },
          { h: "Diferencia", num: true, f: (r) => <Signed v={r.d} d={1} suffix=" pb" /> },
          { h: "24 h MEXC", num: true, f: (r) => <Signed v={r.a?.cambio_24h_pct} suffix=" %" /> },
          { h: "24 h Binance", num: true, f: (r) => <Signed v={r.b?.cambio_24h_pct} suffix=" %" /> },
          { h: "Rango 24 h (MEXC)", num: true, f: (r) => (r.a ? `${num(r.a.minimo_24h, 4)} – ${num(r.a.maximo_24h, 4)}` : "—") },
          { h: "Vol. 24 h MEXC", num: true, f: (r) => (r.a ? `${num((r.a.volumen_24h_usdt ?? 0) / 1e6, 1)} M` : "—") },
          { h: "Vol. 24 h Binance", num: true, f: (r) => (r.b ? `${num((r.b.volumen_24h_usdt ?? 0) / 1e6, 1)} M` : "—") }]} />
        <p className="faint">El agente decide con las velas diarias cerradas de MEXC (fuente del protocolo); Binance se usa para el bot intradía y la cuenta de práctica. Sin claves: solo datos públicos.</p>
      </Card>
    </div>
  );
}

type Trade = { compra: string; precio_compra: number; venta: string; precio_venta: number; neto: number };
type PnlRow = { simbolo: string; periodo: { desde: string; hasta: string; dias: number }; modelo: string; pnl_usdt: number; rendimiento_pct: number; operaciones: number; win_rate: number | null; max_drawdown_pct: number; bh_pct: number; con_llm_pct?: number; con_llm_ops?: number; con_llm_error?: string; operaciones_detalle: Trade[] };
type Pnl = {
  capital_por_activo: number; costo: number;
  replay: { activos: PnlRow[]; pnl_total_usdt: number; operaciones: number; ganadoras: number; win_rate: number | null; capital_total: number; nota: string };
  paper_en_vivo: { ordenes: { id: number; ts: number; symbol: string; side: string; qty: number; price: number; notional: number; status: string; motivo: string }[]; efectivo: number; posiciones: Record<string, { qty: number; entry_price: number }>; inicial: number };
  binance_testnet: { error?: string; modo?: string; total?: { operaciones: number; ganadoras: number; aciertos_pct: number | null; resultado_usdt: number }; cambio_usdt?: number | null; cambio_pct?: number | null;
    saldo_actual?: { total_usdt: number } | null; saldo_inicial?: { total_usdt: number } | null; cerradas?: { position_id: number; symbol: string; t0: number; t1: number; compra: number; venta: number }[];
    por_simbolo?: Record<string, { operaciones: number; resultado_usdt: number; aciertos_pct: number | null }> };
};

export function PnlView() {
  const [p, setP] = useState<Pnl | null>(null);
  const [sel, setSel] = useState<string>("");
  const [err, setErr] = useState("");
  useEffect(() => { get<Pnl>("/api/agente/pnl").then((x) => { setP(x); setSel(x.replay.activos[0]?.simbolo ?? ""); }).catch((e) => setErr(e.message)); }, []);
  if (!p) return <div className="muted">{err || "Calculando operaciones y PnL…"}</div>;
  const R = p.replay, bt = p.binance_testnet;
  const rows = [...R.activos].sort((a, b) => b.pnl_usdt - a.pnl_usdt);
  const cur = R.activos.find((r) => r.simbolo === sel);
  const beat = R.activos.filter((r) => r.rendimiento_pct > r.bh_pct).length;
  return (
    <div className="stack">
      <div className="grid g4">
        <Kpi label={`PnL total del agente (replay, ${R.activos.length} activos)`} value={<Signed v={R.pnl_total_usdt} d={2} suffix=" USDT" />} sub={`sobre ${num(R.capital_total, 0)} USDT (${num(p.capital_por_activo, 0)} por activo) · ${pct(R.capital_total ? (R.pnl_total_usdt / R.capital_total) * 100 : null, 2)}`} />
        <Kpi label="Operaciones cerradas" value={num(R.operaciones, 0)} sub={`${R.ganadoras} ganadoras · win rate ${pct(isNum(R.win_rate) ? R.win_rate * 100 : null, 1)}`} />
        <Kpi label="Activos que superan comprar y mantener" value={`${beat} de ${R.activos.length}`} sub="mismo periodo y mismos costos" />
        <Kpi label="Cuenta Binance Spot Testnet" value={bt.total ? <Signed v={bt.total.resultado_usdt} d={4} suffix=" USDT" /> : "—"} sub={bt.total ? `${bt.total.operaciones} operaciones cerradas reales en la red de prueba · modo ${bt.modo}` : bt.error} />
      </div>
      <Card title="PnL por activo (replay del periodo de prueba, modelo aprobado + regla del agente)" right={<span className="faint">{R.nota}</span>}>
        <Table rows={rows} cols={[
          { h: "Activo", f: (r) => <button className={`btn sm ${r.simbolo === sel ? "primary" : "ghost"}`} onClick={() => setSel(r.simbolo)}>{r.simbolo}</button> },
          { h: "Periodo", f: (r) => `${r.periodo?.desde} → ${r.periodo?.hasta}` }, { h: "Modelo", f: (r) => r.modelo },
          { h: "PnL USDT", num: true, f: (r) => <Signed v={r.pnl_usdt} d={2} /> }, { h: "Rend.", num: true, f: (r) => <Signed v={r.rendimiento_pct} suffix=" %" /> },
          { h: "Comprar y mantener", num: true, f: (r) => <Signed v={r.bh_pct} suffix=" %" /> },
          { h: "Ops", num: true, f: (r) => r.operaciones }, { h: "Win rate", num: true, f: (r) => pct(isNum(r.win_rate) ? r.win_rate * 100 : null, 0) },
          { h: "Máx. DD", num: true, f: (r) => pct(r.max_drawdown_pct, 1) },
          { h: "Con LLM", num: true, f: (r) => (isNum(r.con_llm_pct) ? <Signed v={r.con_llm_pct} suffix=" %" /> : <span className="faint">{r.con_llm_error ? "sin LLM" : "—"}</span>) }]} empty="Aún no hay replays: se generan al terminar la práctica." />
      </Card>
      {cur && (
        <Card title={`Operaciones de ${cur.simbolo} (replay)`} right={<Badge tone={cur.pnl_usdt >= 0 ? "ok" : "bad"}>{cur.pnl_usdt >= 0 ? "ganancia" : "pérdida"} {num(cur.pnl_usdt, 2)} USDT</Badge>}>
          <Table rows={cur.operaciones_detalle} cols={[{ h: "Compra", f: (r) => r.compra }, { h: "Precio compra", num: true, f: (r) => num(r.precio_compra, 4) },
            { h: "Venta", f: (r) => r.venta }, { h: "Precio venta", num: true, f: (r) => num(r.precio_venta, 4) },
            { h: "Variación", num: true, f: (r) => <Signed v={(r.precio_venta / r.precio_compra - 1) * 100} suffix=" %" /> }, { h: "PnL USDT", num: true, f: (r) => <Signed v={r.neto} d={2} /> }]} empty="Sin operaciones cerradas en el periodo." />
        </Card>
      )}
      <div className="grid g2">
        <Card title="Órdenes Paper del agente en vivo (MEXC)">
          <Table rows={p.paper_en_vivo.ordenes} cols={[{ h: "Fecha", f: (r) => ts(r.ts) }, { h: "Activo", f: (r) => r.symbol }, { h: "Lado", f: (r) => <Badge tone={r.side === "BUY" ? "ok" : "bad"}>{r.side === "BUY" ? "compra" : "venta"}</Badge> },
            { h: "Cantidad", num: true, f: (r) => num(r.qty, 6) }, { h: "Precio", num: true, f: (r) => num(r.price, 4) }, { h: "Estado", f: (r) => r.status }, { h: "Motivo", wrap: true, f: (r) => r.motivo }]}
            empty="El agente decide una vez al día por activo (vela diaria de MEXC). Aún no hubo señal de compra en vivo." />
          <p className="faint">Efectivo {num(p.paper_en_vivo.efectivo, 2)} de {num(p.paper_en_vivo.inicial, 0)} USDT · posiciones abiertas: {Object.keys(p.paper_en_vivo.posiciones).join(", ") || "ninguna"}</p>
        </Card>
        <Card title="Operaciones reales en Binance Spot Testnet (dinero de práctica)">
          <Table rows={bt.cerradas ?? []} cols={[{ h: "Activo", f: (r) => r.symbol }, { h: "Compra", f: (r) => ts(r.t0) }, { h: "Venta", f: (r) => ts(r.t1) }, { h: "Invertido", num: true, f: (r) => num(r.compra, 4) },
            { h: "Recibido", num: true, f: (r) => num(r.venta, 4) }, { h: "PnL USDT", num: true, f: (r) => <Signed v={r.venta - r.compra} d={4} /> }, { h: "%", num: true, f: (r) => <Signed v={(r.venta / r.compra - 1) * 100} d={3} suffix=" %" /> }]} empty="Sin operaciones cerradas en el testnet." />
          <p className="faint">Saldo de la cuenta: {num(bt.saldo_inicial?.total_usdt, 2)} → {num(bt.saldo_actual?.total_usdt, 2)} USDT (<Signed v={bt.cambio_pct} d={3} suffix=" %" />). Incluye la variación de precio de las monedas que la cuenta trae de regalo.</p>
        </Card>
      </div>
    </div>
  );
}
