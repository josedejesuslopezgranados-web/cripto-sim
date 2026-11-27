import { useCallback, useEffect, useState } from "react";
import { api, type PracticeResult, type PracticeState, type ReportRow, type Summary } from "./api";
import { Badge, Card, Kpi, LineChart, Signed, Table, isNum, num, pct, ts } from "./ui";

type M3 = { mae: number; rmse: number; precision_direccional: number | null };
const dir = (v: number | null | undefined) => (isNum(v) ? pct(v * 100, 1) : "no definida");

export default function PracticeView({ s, notify }: { s: Summary; notify: (m: string, bad?: boolean) => void }) {
  const [list, setList] = useState<ReportRow[]>([]);
  const [st, setSt] = useState<PracticeState | null>(null);
  const [sel, setSel] = useState<number | null>(null);
  const [res, setRes] = useState<PracticeResult | null>(null);
  const [only, setOnly] = useState("");
  const load = useCallback(async () => {
    const r = await api.practiceList();
    setList(r.informes); setSt(r.estado);
    if (sel === null && r.informes.length) setSel(r.informes[0].id);
  }, [sel]);
  useEffect(() => { load().catch(() => undefined); const t = window.setInterval(() => load().catch(() => undefined), 5000); return () => window.clearInterval(t); }, [load]);
  useEffect(() => { if (sel !== null) api.report<PracticeResult>(sel).then((r) => setRes(r.data)).catch(() => undefined); }, [sel]);
  const start = async (syms: string[] | null) => { try { setSt(await api.practice(syms)); notify("Práctica iniciada"); } catch (e) { notify((e as Error).message, true); } };
  const latest: Record<string, ReportRow> = {};
  list.forEach((r) => { if (!latest[r.symbol]) latest[r.symbol] = r; });
  const file = (n: string) => sel !== null && <a key={n} className="btn sm" href={`/api/agente/practica/${sel}/archivo/${n}`}>{n}</a>;
  const fin = res ? Object.entries(res.metricas_finales).filter(([, v]) => typeof v !== "string") as [string, { TR: M3; VA: M3; TE: M3 }][] : [];
  return (
    <div className="stack">
      <Card title="Práctica de Deep Learning para Finanzas · capítulos 7–11" right={st && <Badge tone={st.estado === "en curso" ? "info" : st.estado === "terminado" ? "ok" : ""}>{st.estado}</Badge>}>
        <p className="muted">Ejecuta el protocolo completo para cada activo: datos diarios auditados (≥1,500), objetivo del día siguiente, TR/VA/TE 70/15/15 por fecha objetivo, pronóstico cero y regresión lineal, MLP y LSTM (3 configuraciones + 3 semillas), 3 ventanas expansivas, 5 umbrales, indicadores (SMA20, volatilidad 20), filtro técnico, TE evaluado una vez, simulación con 100,000 y 0.10 %, 4 fallos provocados y CSV de entrega. El modelo aprobado de cada activo pasa al agente.</p>
        <div className="row">
          <button className="btn primary" disabled={st?.estado === "en curso"} onClick={() => start(null)}>Ejecutar para los {s.config.simbolos.length} activos</button>
          <label>Un activo<input value={only} onChange={(e) => setOnly(e.target.value.toUpperCase())} placeholder="p. ej. ETHUSDT" /></label>
          <button className="btn" disabled={!only || st?.estado === "en curso"} onClick={() => start([only])}>Ejecutar solo ese</button>
        </div>
        {st?.estado === "en curso" && <div className="callout">{st.progreso} · terminados {st.hechos?.length ?? 0}/{st.simbolos?.length ?? 0}</div>}
        {st?.fallidos && st.fallidos.length > 0 && <div className="callout bad">{st.fallidos.map((f) => `${f.simbolo}: ${f.error}`).join(" · ")}</div>}
        <div className="callout bad">Sin Google Colab no hay evidencia de GPU T4: ese apartado de la rúbrica queda en 0/10 (máximo posible 90/100). Todo se entrenó en la CPU local y así se declara.</div>
      </Card>
      <Card title="Activos procesados" right={<span className="muted">{Object.keys(latest).length} de {s.config.simbolos.length}</span>}>
        <div className="row">{s.config.simbolos.map((sym) => latest[sym]
          ? <button key={sym} className={`btn sm ${latest[sym].id === sel ? "primary" : ""}`} onClick={() => setSel(latest[sym].id)}>{sym}</button>
          : <span key={sym} className="badge">{sym} · pendiente</span>)}</div>
      </Card>
      {res && (
        <>
          <div className="grid g4">
            <Kpi label={`${String(res.ficha.activo)} · modelo aprobado`} value={`${res.configuracion_congelada.modelo.toUpperCase()}`} sub={`${res.configuracion_congelada.variables} · ${res.configuracion_congelada.config} · hash ${res.configuracion_congelada.hash}`} />
            <Kpi label="Rendimiento neto en TE" value={<Signed v={res.simulacion_TE.estrategia.rendimiento_neto_pct} suffix=" %" />} sub={<>comprar y mantener <Signed v={res.simulacion_TE.comprar_y_mantener.rendimiento_neto_pct} suffix=" %" /></>} />
            <Kpi label="¿DL supera a la regresión lineal?" value={<Badge tone={res.respuesta_pregunta.es_profundo && res.respuesta_pregunta.reduce_error_vs_lineal ? "ok" : "bad"}>{res.respuesta_pregunta.es_profundo && res.respuesta_pregunta.reduce_error_vs_lineal ? "SÍ" : "NO"}</Badge>} sub="RMSE en TE" />
            <Kpi label="¿+20 % de rentabilidad?" value={<Badge tone={res.respuesta_pregunta.supera_20_pct ? "ok" : "bad"}>{res.respuesta_pregunta.supera_20_pct ? "SÍ" : "NO"}</Badge>} sub="resultado real, sin ajustar con TE" />
          </div>
          <Card title="Respuesta a la pregunta de investigación"><p>{res.respuesta_pregunta.conclusion}</p>
            <div className="row">{["experimentos.csv", "predicciones_TE.csv", "prediccion_futura.csv", "simulacion.csv", "bitacora.csv", "datos_originales.csv", "datos_procesados.csv", "resultados.json"].map(file)}{sel !== null && <a className="btn sm primary" href={`/api/agente/practica/${sel}/archivo/entrega.zip`}>Descargar todo (.zip)</a>}</div>
          </Card>
          <Card title="Datos y capítulo 7 · referencias">
            <div className="grid g2">
              <Table rows={Object.entries(res.ficha)} cols={[{ h: "Ficha del activo", f: (r) => r[0] }, { h: "", f: (r) => Array.isArray(r[1]) ? r[1].join(" → ") : String(r[1]) }]} />
              <Table rows={Object.entries(res.particion)} cols={[{ h: "Conjunto", f: (r) => r[0] }, { h: "n", num: true, f: (r) => r[1].n }, { h: "Emisión", f: (r) => `${r[1].emision_desde} → ${r[1].emision_hasta}` }, { h: "Objetivo", f: (r) => `${r[1].objetivo_desde} → ${r[1].objetivo_hasta}` }]} />
            </div>
            <LineChart series={[{ name: "Precio de cierre", color: "#38bdf8", points: res.cap7.series.precio.map((y, i) => ({ x: i, y, label: res.cap7.series.fechas[i] })) }]} />
            <p className="muted"><b>Control de aprendizaje:</b> entradas {res.control_aprendizaje.fechas_entrada.join(" → ")}, emisión {res.control_aprendizaje.fecha_emision}, objetivo {res.control_aprendizaje.fecha_objetivo}. {res.control_aprendizaje.explicacion}</p>
            <p className="muted"><b>Hipótesis técnica:</b> {res.cap7.hipotesis}</p>
          </Card>
          <Card title="Capítulo 8 · MLP y LSTM">
            <Table rows={Object.entries(res.cap8.mejores).flatMap(([k, v]) => v.configuraciones.map((c) => ({ k, c, best: c.nombre === v.nombre })))} cols={[
              { h: "Red", f: (r) => r.k.toUpperCase() }, { h: "Configuración", f: (r) => <span>{r.c.nombre} {r.best && <Badge tone="gold">mejor</Badge>}</span> },
              { h: "Parámetros", num: true, f: (r) => String(r.c.info.parametros ?? "—") }, { h: "Mejor época", num: true, f: (r) => String(r.c.info.mejor_epoca ?? "—") },
              { h: "RMSE TR", num: true, f: (r) => num(r.c.tr, 5) }, { h: "RMSE VA", num: true, f: (r) => num(r.c.va, 5) }]} />
            <div className="statline">
              {Object.entries(res.cap8.mejores).map(([k, v]) => <span key={k}>{k.toUpperCase()} con 3 semillas: <b>{num(v.media, 5)} ± {num(v.desv, 5)}</b></span>)}
              <span>Lineal VA <b>{num(res.cap8.lineal_rmse_va, 5)}</b></span><span>Cero VA <b>{num(res.cap8.cero_rmse_va, 5)}</b></span>
            </div>
            <div className="grid g2">{Object.entries(res.cap8.mejores).map(([k, v]) => { const b = v.configuraciones.find((c) => c.nombre === v.nombre)!;
              return <div key={k}><p className="muted">{k.toUpperCase()} {v.nombre}: pérdida por época (TR y VA)</p><LineChart height={200} yFmt={(x) => num(x, 3)} series={[{ name: "TR", color: "#38bdf8", points: b.curva.map((p) => ({ x: p.epoca, y: p.perdida_tr, label: `época ${p.epoca}` })) }, { name: "VA", color: "#f3ba2f", points: b.curva.map((p) => ({ x: p.epoca, y: p.perdida_va, label: `época ${p.epoca}` })) }]} /><p className="faint">{res.cap8.sobreajuste[k]}</p></div>; })}</div>
          </Card>
          <Card title="Capítulo 9 · ventanas expansivas dentro de TR">
            <Table rows={res.cap9.ventanas_expansivas} cols={[{ h: "Ventana", f: (r) => r.ventana }, { h: "Entrena (objetivos)", f: (r) => r.entrena.join(" → ") }, { h: "Evalúa", f: (r) => r.evalua.join(" → ") },
              { h: "RMSE cero", num: true, f: (r) => num((r.cero as M3).rmse, 5) }, { h: "RMSE lineal", num: true, f: (r) => num((r.lineal as M3).rmse, 5) }, { h: `RMSE ${res.cap9.red_evaluada}`, num: true, f: (r) => num((r[res.cap9.red_evaluada] as M3).rmse, 5) }]} />
            <p className="faint">{res.cap9.diferenciacion_fraccionaria}</p>
          </Card>
          <Card title="Capítulo 11 · con y sin indicadores (mismas fechas de VA) y filtro técnico">
            <Table rows={res.cap11.comparacion_variables} cols={[{ h: "Modelo", f: (r) => r.modelo }, { h: "Variables", f: (r) => r.variables }, { h: "MAE VA", num: true, f: (r) => num(r.mae_va, 5) }, { h: "RMSE VA", num: true, f: (r) => num(r.rmse_va, 5) }, { h: "Dir. VA", num: true, f: (r) => dir(r.dir_va) }, { h: "", f: (r) => r.casi_constante ? <Badge tone="warn">casi constante</Badge> : null }]} />
            <Table rows={Object.entries(res.cap11.estrategias_va).flatMap(([k, v]) => v.tabla.map((t) => ({ k, t, best: t.delta === v.delta })))} cols={[{ h: "Estrategia", f: (r) => r.k.replace(/_/g, " ") }, { h: "δ", num: true, f: (r) => <span>{pct(r.t.delta * 100, 2)} {r.best && <Badge tone="gold">elegido</Badge>}</span> },
              { h: "Rend. neto VA", num: true, f: (r) => <Signed v={r.t.rendimiento_neto_pct} suffix=" %" /> }, { h: "Máx. DD", num: true, f: (r) => pct(r.t.max_drawdown_pct, 2) }, { h: "Ops", num: true, f: (r) => r.t.operaciones }]} />
            <Table rows={res.cap11.indicadores} cols={[{ h: "Indicador", f: (r) => r.nombre }, { h: "Representa", wrap: true, f: (r) => r.representa }, { h: "Fórmula", wrap: true, f: (r) => r.formula }, { h: "Primera fecha válida", f: (r) => r.primera_fecha_valida }]} />
          </Card>
          <Card title={`Evaluación final en TE (configuración congelada ${res.configuracion_congelada.hash})`}>
            <Table rows={fin.flatMap(([n, v]) => (["TR", "VA", "TE"] as const).map((k) => ({ n, k, m: v[k] })))} cols={[{ h: "Configuración", f: (r) => r.n }, { h: "Conjunto", f: (r) => r.k }, { h: "MAE", num: true, f: (r) => num(r.m.mae, 5) }, { h: "RMSE", num: true, f: (r) => num(r.m.rmse, 5) }, { h: "Precisión direccional", num: true, f: (r) => dir(r.m.precision_direccional) }]} />
            <LineChart series={[{ name: "Estrategia", color: "#f3ba2f", points: res.simulacion_TE.curvas.estrategia.map((y, i) => ({ x: i, y, label: res.simulacion_TE.curvas.fechas[i] })) },
              { name: "Comprar y mantener", color: "#a78bfa", points: res.simulacion_TE.curvas.comprar_y_mantener.map((y, i) => ({ x: i, y, label: res.simulacion_TE.curvas.fechas[i] })) }]} />
            <Table rows={[["Estrategia", res.simulacion_TE.estrategia], ["Comprar y mantener", res.simulacion_TE.comprar_y_mantener]] as [string, typeof res.simulacion_TE.estrategia][]} cols={[{ h: "", f: (r) => r[0] }, { h: "Patrimonio final", num: true, f: (r) => num(r[1].patrimonio_final, 2) }, { h: "Rend. neto", num: true, f: (r) => <Signed v={r[1].rendimiento_neto_pct} suffix=" %" /> }, { h: "Máx. DD", num: true, f: (r) => pct(r[1].max_drawdown_pct, 2) }, { h: "Ops", num: true, f: (r) => r[1].operaciones }, { h: "Win rate", num: true, f: (r) => (isNum(r[1].win_rate) ? pct(r[1].win_rate * 100, 1) : "no definido") }, { h: "Costos", num: true, f: (r) => num(r[1].costos_totales, 2) }]} />
            <p className="faint">{res.simulacion_TE.supuestos}</p>
            {res.pronostico_futuro.proximo_periodo && <div className="callout">Pronóstico futuro: al cierre de {res.pronostico_futuro.fecha_corte}, rendimiento estimado para {res.pronostico_futuro.proximo_periodo} <b><Signed v={isNum(res.pronostico_futuro.rendimiento_estimado) ? res.pronostico_futuro.rendimiento_estimado * 100 : null} d={3} suffix=" %" /></b> · señal {res.pronostico_futuro.senal} · valor real: pendiente de observar.</div>}
          </Card>
          <div className="grid g2">
            <Card title="Capítulo 10 · entorno del agente y transición manual">
              <Table rows={Object.entries(res.cap10.transicion_manual)} cols={[{ h: "Transición", f: (r) => r[0] }, { h: "", wrap: true, f: (r) => typeof r[1] === "object" ? JSON.stringify(r[1]) : String(r[1]) }]} />
              <p className="muted">Acciones: {res.cap10.acciones.join(" · ")}. {res.cap10.restricciones}. Recompensa: {res.cap10.recompensa}.</p>
            </Card>
            <Card title="Errores provocados (copias pequeñas)">
              <Table rows={res.fallos_provocados} cols={[{ h: "Fallo", f: (r) => r.fallo }, { h: "Mensaje", wrap: true, f: (r) => r.mensaje }, { h: "Respuesta", wrap: true, f: (r) => r.respuesta }]} />
              <p className="faint">{res.dispositivo} · {num(res.segundos, 0)} s · modelo exportado al agente: {res.exportacion.tipo} (diferencia de reproducción {res.exportacion.diferencia_max.toExponential(1)})</p>
            </Card>
          </div>
          <Card title="experimentos.csv"><Table rows={res.experimentos} cols={["id", "capitulo", "modelo", "variables", "configuracion", "semilla", "segundos", "rmse_tr", "rmse_va", "mae_va"].map((k) => ({ h: k, num: typeof res.experimentos[0]?.[k] === "number", f: (r: Record<string, string | number | null>) => (typeof r[k] === "number" && !Number.isInteger(r[k]) ? num(r[k] as number, 5) : String(r[k] ?? "—")) }))} /></Card>
          <p className="faint">Informe generado {ts(list.find((l) => l.id === sel)?.created_at)}.</p>
        </>
      )}
    </div>
  );
}
