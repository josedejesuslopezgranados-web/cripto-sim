import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";

export const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
export const num = (v: number | null | undefined, d = 2) =>
  isNum(v) ? v.toLocaleString("es-MX", { minimumFractionDigits: d, maximumFractionDigits: d }) : "—";
export const pct = (v: number | null | undefined, d = 2) => (isNum(v) ? `${num(v, d)} %` : "—");
export const ts = (ms: number | null | undefined) => {
  if (!ms) return "—";
  const d = new Date(ms);
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
};

export function Signed({ v, d = 2, suffix = "" }: { v: number | null | undefined; d?: number; suffix?: string }) {
  if (!isNum(v)) return <span>—</span>;
  return <span className={v > 0 ? "pos" : v < 0 ? "neg" : ""}>{(v > 0 ? "+" : "") + num(v, d) + suffix}</span>;
}

export function Badge({ children, tone = "" }: { children: ReactNode; tone?: "ok" | "bad" | "warn" | "info" | "gold" | "" }) {
  return <span className={`badge ${tone}`}>{children}</span>;
}

export function Card({ title, right, children, className = "" }: { title?: ReactNode; right?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className}`}>
      {title !== undefined && (
        <header className="card-h">
          <h3>{title}</h3>
          {right}
        </header>
      )}
      {children}
    </section>
  );
}

export function Kpi({ label, value, sub }: { label: string; value: ReactNode; sub?: ReactNode }) {
  return (
    <div className="card kpi">
      <div className="l">{label}</div>
      <div className="v">{value}</div>
      {sub !== undefined && <div className="s">{sub}</div>}
    </div>
  );
}

export function Meter({ frac, tone = "gold" }: { frac: number; tone?: string }) {
  const ref = useRef<HTMLElement | null>(null);
  return (
    <div className={`meter ${tone}`}>
      <i ref={(el) => { ref.current = el; if (el) el.style.width = `${Math.max(0, Math.min(1, frac)) * 100}%`; }} />
    </div>
  );
}

export interface Series { name: string; color: string; points: { x: number; y: number; label?: string }[] }

/** Gráfico de líneas en SVG con cursor (sin dependencias). */
export function LineChart({ series, height = 260, yFmt = (v: number) => num(v, 2) }: { series: Series[]; height?: number; yFmt?: (v: number) => string }) {
  const box = useRef<HTMLDivElement | null>(null);
  const [W, setW] = useState(900);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setW(Math.max(280, Math.round(el.clientWidth))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const H = height, pad = { l: 12, r: 78, t: 26, b: 26 };
  const [hover, setHover] = useState<number | null>(null);
  const all = series.flatMap((s) => s.points);
  const geo = useMemo(() => {
    if (all.length < 2) return null;
    const xs = all.map((p) => p.x), ys = all.map((p) => p.y);
    const x0 = Math.min(...xs), x1 = Math.max(...xs);
    let lo = Math.min(...ys), hi = Math.max(...ys);
    if (hi === lo) { hi += 1; lo -= 1; }
    const sp = (hi - lo) * 0.08; lo -= sp; hi += sp;
    const X = (v: number) => pad.l + (W - pad.l - pad.r) * (v - x0) / ((x1 - x0) || 1);
    const Y = (v: number) => pad.t + (H - pad.t - pad.b) * (1 - (v - lo) / (hi - lo));
    return { x0, x1, lo, hi, X, Y };
  }, [series, W]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!geo) return <div ref={box} className="empty">Sin datos suficientes todavía</div>;
  const ref = series.find((s) => s.points.length) ?? series[0];
  const hi = hover !== null ? ref.points.reduce((b, p, i) => (Math.abs(geo.X(p.x) - hover) < Math.abs(geo.X(ref.points[b].x) - hover) ? i : b), 0) : null;
  return (
    <div ref={box}><svg className="chart" width={W} height={H} viewBox={`0 0 ${W} ${H}`}
      onMouseMove={(e) => { const r = (e.currentTarget as SVGSVGElement).getBoundingClientRect(); setHover((e.clientX - r.left) / r.width * W); }}
      onMouseLeave={() => setHover(null)}>
      {[0, 1, 2, 3, 4].map((i) => {
        const v = geo.hi - (geo.hi - geo.lo) * i / 4, y = geo.Y(v);
        return <g key={i}><line x1={pad.l} x2={W - pad.r} y1={y} y2={y} className="grid" /><text x={W - pad.r + 8} y={y + 4} className="axis">{yFmt(v)}</text></g>;
      })}
      {series.map((s, k) => (
        <g key={s.name}>
          {k === 0 && (
            <path d={`M${s.points.map((p) => `${geo.X(p.x)},${geo.Y(p.y)}`).join("L")}L${geo.X(s.points[s.points.length - 1].x)},${H - pad.b}L${geo.X(s.points[0].x)},${H - pad.b}Z`}
              fill={s.color} fillOpacity={0.12} />
          )}
          <polyline points={s.points.map((p) => `${geo.X(p.x)},${geo.Y(p.y)}`).join(" ")} fill="none" stroke={s.color} strokeWidth={2} vectorEffect="non-scaling-stroke" />
        </g>
      ))}
      {series.map((s, k) => (
        <g key={`l${k}`}><rect x={pad.l + k * 170} y={8} width={12} height={4} rx={2} fill={s.color} /><text x={pad.l + 17 + k * 170} y={13} className="legend">{s.name}</text></g>
      ))}
      <text x={pad.l} y={H - 7} className="axis">{ref.points[0].label ?? ""}</text>
      <text x={W - pad.r} y={H - 7} className="axis" textAnchor="end">{ref.points[ref.points.length - 1].label ?? ""}</text>
      {hi !== null && (
        <g>
          <line x1={geo.X(ref.points[hi].x)} x2={geo.X(ref.points[hi].x)} y1={pad.t} y2={H - pad.b} className="cross" />
          {series.map((s) => s.points[hi] && <circle key={s.name} cx={geo.X(s.points[hi].x)} cy={geo.Y(s.points[hi].y)} r={4} fill={s.color} />)}
          <g transform={`translate(${Math.min(geo.X(ref.points[hi].x) + 10, W - 250)},${pad.t + 6})`}>
            <rect width={240} height={18 + series.length * 16} rx={7} className="tip" />
            <text x={10} y={15} className="axis">{ref.points[hi].label}</text>
            {series.map((s, k) => s.points[hi] && <text key={s.name} x={10} y={31 + k * 16} className="tiptext" fill={s.color}>{`${s.name}: ${yFmt(s.points[hi].y)}`}</text>)}
          </g>
        </g>
      )}
    </svg></div>
  );
}

export function Table<T>({ rows, cols, empty = "Sin registros" }: { rows: T[]; cols: { h: string; f: (r: T) => ReactNode; num?: boolean; wrap?: boolean }[]; empty?: string }) {
  if (!rows.length) return <div className="empty">{empty}</div>;
  return (
    <div className="tablewrap">
      <table>
        <thead><tr>{cols.map((c) => <th key={c.h} className={c.num ? "num" : ""}>{c.h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{cols.map((c) => <td key={c.h} className={c.num ? "num" : c.wrap ? "wrap" : ""}>{c.f(r)}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}
