import { useEffect, useMemo, useState } from "react";
import { Badge, Card, Kpi, Signed, Table, isNum, num, pct } from "./ui";

type Asset = {
  simbolo: string; sin_datos?: boolean; fecha?: string; precio?: number; rend_1d?: number | null; rend_7d?: number | null; rend_30d?: number | null; rend_90d?: number | null;
  vol_anual?: number | null; rsi?: number | null; dist_sma200?: number | null; tendencia?: string; caida_max_90d?: number | null; volumen_usdt_24h?: number | null;
  corr_btc_90d?: number | null; peso?: number; modelo_aprobado?: boolean; en_posicion?: boolean; serie?: number[];
};
type Universe = { fuente: string; activos: Asset[]; resumen: { n: number; alcistas: number; bajistas: number; rend_30d_medio: number | null; vol_media: number | null; corr_btc_media: number | null; mejor: string | null; peor: string | null } };

async function get<T>(p: string): Promise<T> {
  const r = await fetch(p, { credentials: "same-origin" });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail ?? `Error ${r.status}`);
  return r.json();
}

function Spark({ s, w = 120, h = 34 }: { s: number[]; w?: number; h?: number }) {
  if (!s || s.length < 2) return null;
  const lo = Math.min(...s), hi = Math.max(...s), up = s[s.length - 1] >= s[0];
  const pts = s.map((v, i) => `${(i / (s.length - 1)) * w},${h - 2 - ((v - lo) / (hi - lo || 1)) * (h - 4)}`).join(" ");
  return <svg className={`spark ${up ? "up" : "down"}`} width={w} height={h} viewBox={`0 0 ${w} ${h}`} aria-hidden="true"><polyline points={pts} /></svg>;
}

const heat = (r: number | null | undefined) => {
  if (!isNum(r)) return "rgba(129,144,168,.10)";
  const a = Math.min(0.55, Math.abs(r) * 2.2 + 0.06);
  return r >= 0 ? `rgba(22,199,132,${a})` : `rgba(234,57,67,${a})`;
};
const TREND: Record<string, "ok" | "bad" | "warn"> = { alcista: "ok", bajista: "bad", lateral: "warn" };
type SortKey = "rend_30d" | "rend_7d" | "vol_anual" | "rsi" | "corr_btc_90d" | "peso";

/** Universo de activos: mapa de calor por rendimiento a 30 días, minigráficas de 60 días y métricas comparables. */
export function UniverseView({ notify }: { notify: (m: string, bad?: boolean) => void }) {
  const [u, setU] = useState<Universe | null>(null);
  const [err, setErr] = useState("");
  const [sort, setSort] = useState<SortKey>("rend_30d");
  useEffect(() => {
    const load = () => get<Universe>("/api/agente/universo").then((d) => { setU(d); setErr(""); }).catch((e) => { setErr((e as Error).message); notify((e as Error).message, true); });
    load(); const t = window.setInterval(load, 60000); return () => window.clearInterval(t);
  }, [notify]);
  const rows = useMemo(() => (u?.activos ?? []).filter((a) => !a.sin_datos).sort((a, b) => ((b[sort] as number) ?? -9) - ((a[sort] as number) ?? -9)), [u, sort]);
  if (err && !u) return <div className="callout bad">No se pudo cargar el universo: {err}</div>;
  if (!u) return <div className="skeleton">Calculando el universo de activos…</div>;
  const r = u.resumen;
  return (
    <div className="stack">
      <div className="grid g4">
        <Kpi label="Activos en el universo" value={`${r.n}`} sub={`${r.alcistas} en tendencia alcista · ${r.bajistas} bajista · fuente ${u.fuente.replace(" (datos públicos)", "")}`} />
        <Kpi label="Rendimiento medio 30 días" value={<Signed v={isNum(r.rend_30d_medio) ? r.rend_30d_medio * 100 : null} suffix=" %" />} sub={`mejor ${r.mejor?.replace("USDT", "") ?? "—"} · peor ${r.peor?.replace("USDT", "") ?? "—"}`} />
        <Kpi label="Volatilidad anualizada media" value={pct(isNum(r.vol_media) ? r.vol_media * 100 : null, 0)} sub="desviación de 20 días × √365" />
        <Kpi label="Correlación media con BTC (90 d)" value={num(r.corr_btc_media, 2)} sub="cuánto se mueve el resto con Bitcoin: poca diversificación si es alta" />
      </div>
      <Card title="Mapa de calor · rendimiento a 30 días" right={<span className="faint">verde sube · rojo baja · intensidad = magnitud</span>}>
        <div className="heat">
          {rows.map((a) => (
            <div key={a.simbolo} className="tile" ref={(el) => { if (el) el.style.background = heat(a.rend_30d); }}>
              <div className="tile-h"><b>{a.simbolo.replace("USDT", "")}</b>{a.en_posicion && <Badge tone="gold">posición</Badge>}</div>
              <div className="tile-p">{num(a.precio, (a.precio ?? 0) < 1 ? 5 : 2)}</div>
              <Signed v={isNum(a.rend_30d) ? a.rend_30d * 100 : null} suffix=" %" />
              <Spark s={a.serie ?? []} />
              <div className="tile-f"><span>RSI {num(a.rsi, 0)}</span><Badge tone={TREND[a.tendencia ?? "lateral"]}>{a.tendencia}</Badge></div>
            </div>
          ))}
        </div>
      </Card>
      <Card title="Comparativa del universo" right={
        <div className="seg">{([["rend_30d", "30 d"], ["rend_7d", "7 d"], ["vol_anual", "volatilidad"], ["rsi", "RSI"], ["corr_btc_90d", "correlación"], ["peso", "peso"]] as [SortKey, string][]).map(([k, l]) => (
          <button key={k} className={sort === k ? "on" : ""} onClick={() => setSort(k)}>{l}</button>))}</div>}>
        <Table rows={rows} cols={[
          { h: "Activo", f: (a) => <b>{a.simbolo.replace("USDT", "")}<span className="faint"> /USDT</span></b> },
          { h: "Precio", num: true, f: (a) => num(a.precio, (a.precio ?? 0) < 1 ? 5 : 2) },
          { h: "60 días", f: (a) => <Spark s={a.serie ?? []} w={90} h={24} /> },
          { h: "1 d", num: true, f: (a) => <Signed v={isNum(a.rend_1d) ? a.rend_1d * 100 : null} suffix=" %" /> },
          { h: "7 d", num: true, f: (a) => <Signed v={isNum(a.rend_7d) ? a.rend_7d * 100 : null} suffix=" %" /> },
          { h: "30 d", num: true, f: (a) => <Signed v={isNum(a.rend_30d) ? a.rend_30d * 100 : null} suffix=" %" /> },
          { h: "90 d", num: true, f: (a) => <Signed v={isNum(a.rend_90d) ? a.rend_90d * 100 : null} suffix=" %" /> },
          { h: "Vol. anual", num: true, f: (a) => pct(isNum(a.vol_anual) ? a.vol_anual * 100 : null, 0) },
          { h: "RSI", num: true, f: (a) => num(a.rsi, 1) },
          { h: "vs SMA200", num: true, f: (a) => <Signed v={isNum(a.dist_sma200) ? a.dist_sma200 * 100 : null} suffix=" %" /> },
          { h: "Caída desde máx. 90 d", num: true, f: (a) => pct(isNum(a.caida_max_90d) ? a.caida_max_90d * 100 : null, 1) },
          { h: "Corr. BTC", num: true, f: (a) => num(a.corr_btc_90d, 2) },
          { h: "Tendencia", f: (a) => <Badge tone={TREND[a.tendencia ?? "lateral"]}>{a.tendencia}</Badge> },
          { h: "Modelo", f: (a) => (a.modelo_aprobado ? <Badge tone="ok">aprobado</Badge> : <Badge tone="warn">pendiente</Badge>) },
          { h: "Peso", num: true, f: (a) => pct((a.peso ?? 0) * 100, 1) },
        ]} />
        <p className="faint">Todo se calcula con velas diarias cerradas guardadas en la base (última: {rows[0]?.fecha ?? "—"}). Tendencia: alcista si el precio y la SMA50 están sobre la SMA200.</p>
      </Card>
    </div>
  );
}

type Op = { summary?: string; description?: string; tags?: string[]; parameters?: { name: string; in: string; required?: boolean; schema?: { type?: string } }[]; requestBody?: unknown };
type Spec = { info: { title: string; version: string; description?: string }; paths: Record<string, Record<string, Op>> };
const METHOD_TONE: Record<string, string> = { get: "m-get", post: "m-post", put: "m-put", delete: "m-del", ws: "m-ws" };

/** Referencia de la API generada desde OpenAPI (protegida por sesión), agrupada por categoría y con búsqueda. */
export function ApiView() {
  const [spec, setSpec] = useState<Spec | null>(null);
  const [err, setErr] = useState("");
  const [q, setQ] = useState("");
  useEffect(() => { get<Spec>("/api/openapi.json").then(setSpec).catch((e) => setErr((e as Error).message)); }, []);
  const groups = useMemo(() => {
    const g: Record<string, { m: string; p: string; op: Op }[]> = {};
    if (!spec) return g;
    for (const [p, ops] of Object.entries(spec.paths)) for (const [m, op] of Object.entries(ops)) {
      const hay = `${m} ${p} ${op.summary ?? ""} ${(op.tags ?? []).join(" ")}`.toLowerCase();
      if (q && !hay.includes(q.toLowerCase())) continue;
      (g[op.tags?.[0] ?? "Otros"] ??= []).push({ m, p, op });
    }
    if (!q || "websocket tiempo real ws".includes(q.toLowerCase())) (g["Tiempo real"] ??= []).push({ m: "ws", p: "/ws/agente", op: { summary: "Resumen del agente cada 5 s (sesión obligatoria; reconexión exponencial y sondeo REST de respaldo en el cliente)" } });
    return g;
  }, [spec, q]);
  if (err) return <div className="callout bad">No se pudo cargar la especificación OpenAPI: {err}</div>;
  if (!spec) return <div className="skeleton">Cargando la especificación OpenAPI…</div>;
  const total = Object.values(groups).reduce((n, x) => n + x.length, 0);
  return (
    <div className="stack">
      <Card title={`${spec.info.title} · v${spec.info.version}`} right={<a className="btn sm" href="/api/openapi.json" download="cripto-sim-openapi.json">Descargar OpenAPI (JSON)</a>}>
        <p className="muted">{spec.info.description}</p>
        <div className="statline">
          <span>Rutas <b>{total}</b></span><span>Autenticación <b>cookie de sesión HttpOnly + CSRF en escrituras</b></span>
          <span>Consulta al LLM <b>X-API-Key obligatoria</b></span><span>Errores <b>JSON {"{"}"detail": "…"{"}"} con código HTTP</b></span>
        </div>
        <input className="search" placeholder="Buscar ruta, método o categoría…" value={q} onChange={(e) => setQ(e.target.value)} />
      </Card>
      {Object.entries(groups).sort(([a], [b]) => a.localeCompare(b)).map(([tag, ops]) => (
        <Card key={tag} title={tag} right={<Badge>{ops.length}</Badge>}>
          <div className="endpoints">
            {ops.sort((a, b) => a.p.localeCompare(b.p)).map(({ m, p, op }) => (
              <div key={m + p} className="ep">
                <span className={`method ${METHOD_TONE[m] ?? ""}`}>{m.toUpperCase()}</span>
                <code>{p}</code>
                <span className="ep-s">{op.summary}</span>
                {op.parameters && op.parameters.length > 0 && (
                  <span className="ep-params">{op.parameters.map((x) => <em key={x.name}>{x.name}{x.required ? "" : "?"}<small> · {x.in}</small></em>)}</span>
                )}
              </div>
            ))}
          </div>
        </Card>
      ))}
    </div>
  );
}
