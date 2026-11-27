/* Cripto-Sim · dashboard. Sin dependencias externas ni CDN. Todo el texto se inserta como texto (sin innerHTML). */
"use strict";
const S = { csrf: null, status: null, tab: "resumen", timers: [], nn: null, market: { m: "spot", s: null }, opsTab: "abiertas", modelSel: null };

// ================================================================== utilidades DOM
function h(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "disabled" || k === "checked" || k === "selected") e[k] = !!v;
    else e.setAttribute(k, v);
  }
  for (const c of kids.flat(Infinity)) {
    if (c === null || c === undefined || c === false) continue;
    e.appendChild(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return e;
}
const NS = "http://www.w3.org/2000/svg";
function svg(tag, attrs, ...kids) { const e = document.createElementNS(NS, tag); for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v); kids.flat().forEach((c) => c && e.appendChild(c)); return e; }
const ICONS = {
  home: "M3 10.5 12 3l9 7.5V20a1 1 0 0 1-1 1h-5.5v-6h-5v6H4a1 1 0 0 1-1-1z",
  wallet: "M20 7V5a1 1 0 0 0-1-1H5a2 2 0 0 0 0 4h15v12H5a2 2 0 0 1-2-2V6M16.5 14h.01",
  candles: "M7 3v3M7 16v5M5 6h4v10H5zM17 3v6M17 18v3M15 9h4v9h-4z",
  list: "M9 6h12M9 12h12M9 18h12M4 6h.01M4 12h.01M4 18h.01",
  brain: "M9.5 3A2.5 2.5 0 0 0 7 5.5v.3A3 3 0 0 0 4.5 9a3 3 0 0 0 .7 1.9A3.2 3.2 0 0 0 4 13.5 3 3 0 0 0 6 16.3V17a3 3 0 0 0 6 0V5.5A2.5 2.5 0 0 0 9.5 3zM14.5 3A2.5 2.5 0 0 1 17 5.5v.3A3 3 0 0 1 19.5 9a3 3 0 0 1-.7 1.9 3.2 3.2 0 0 1 1.2 2.6 3 3 0 0 1-2 2.8V17a3 3 0 0 1-6 0",
  network: "M5 7a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM5 21a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM19 7a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM19 21a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM12 14a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM6.5 6.5l4 4M17.5 6.5l-4 4M6.5 17.5l4-4M17.5 17.5l-4-4",
  flask: "M9 3h6M10 3v6L4.6 18.4A1.7 1.7 0 0 0 6.1 21h11.8a1.7 1.7 0 0 0 1.5-2.6L14 9V3M7.2 15h9.6",
  database: "M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3zM4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3",
  file: "M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5M9 13h6M9 17h6",
  gear: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z",
  bolt: "M13 2 4 14h7l-1 8 9-12h-7z",
  trend: "M3 17l6-6 4 4 8-8M15 7h6v6",
  play: "M7 4v16l13-8z", pause: "M7 4h4v16H7zM14 4h4v16h-4z",
  download: "M12 3v12M7 10l5 5 5-5M4 21h16",
  shield: "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z",
  target: "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 16a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM12 12h.01",
  layers: "M12 3 2 8l10 5 10-5zM2 13l10 5 10-5M2 17.5l10 5 10-5",
};
function icon(name) { return svg("svg", { viewBox: "0 0 24 24", fill: "none", "stroke-width": "1.8", "stroke-linecap": "round", "stroke-linejoin": "round", "aria-hidden": "true" }, svg("path", { d: ICONS[name] || ICONS.home })); }
let BM = 0;
function brandMark() {
  const gid = "bmg" + (++BM);
  const g = svg("linearGradient", { id: gid, x1: "0", y1: "0", x2: "1", y2: "1" }, svg("stop", { offset: "0", "stop-color": "#ffd25c" }), svg("stop", { offset: "1", "stop-color": "#d99e0e" }));
  return svg("svg", { class: "brand-mark", viewBox: "0 0 40 40", "aria-hidden": "true" }, svg("defs", {}, g),
    svg("path", { d: "M20 2 36 11v18L20 38 4 29V11z", fill: `url(#${gid})` }),
    svg("path", { d: "M13 25v-6M13 15v-2M11 15h4v4h-4zM20 28v-3M20 13v-2M18 13h4v12h-4zM27 22v-2M27 16v-3M25 16h4v4h-4z", stroke: "#1a1202", "stroke-width": "1.7", fill: "none", "stroke-linecap": "round" }));
}
function brandBlock() { return [brandMark(), h("div", {}, h("div", { class: "brand-name" }, "Cripto‑Sim"), h("div", { class: "brand-sub" }, "Trading con machine learning", h("br"), "Binance Spot Testnet"))]; }

const $ = (id) => document.getElementById(id);
const isNum = (v) => v !== null && v !== undefined && !isNaN(v);
const num = (v, d = 2) => !isNum(v) ? "—" : Number(v).toLocaleString("es-MX", { minimumFractionDigits: d, maximumFractionDigits: d });
const px = (v) => !isNum(v) ? "—" : (Math.abs(v) >= 1000 ? num(v, 2) : Math.abs(v) >= 1 ? num(v, 4) : Number(v).toPrecision(6).replace(/\.?0+$/, ""));
const usd = (v, d = 2) => !isNum(v) ? "—" : `${num(v, d)} USDT`;
const pct = (v, d = 2) => !isNum(v) ? "—" : `${num(v, d)} %`;
const signed = (v, d = 4, suf = "") => h("span", { class: v > 0 ? "pos" : v < 0 ? "neg" : "" }, !isNum(v) ? "—" : (v > 0 ? "+" : "") + num(v, d) + suf);
const delta = (v, d = 2, suf = " %") => h("span", { class: "delta " + (!isNum(v) || v === 0 ? "flat" : v > 0 ? "up" : "down") }, !isNum(v) ? "—" : `${v > 0 ? "▲ +" : v < 0 ? "▼ " : ""}${num(v, d)}${suf}`);
function ts(ms) { if (!ms) return "—"; const d = new Date(ms); const p = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`; }
const tshort = (ms) => ms ? ts(ms).slice(5, 16) : "—";
function ago(ms) { if (!ms) return "—"; const s = Math.max(0, (Date.now() - ms) / 1000); if (s < 90) return `hace ${Math.round(s)} s`; if (s < 5400) return `hace ${Math.round(s / 60)} min`; if (s < 172800) return `hace ${Math.round(s / 3600)} h`; return `hace ${Math.round(s / 86400)} d`; }
const badge = (t, cls = "") => h("span", { class: "badge " + cls }, t);
function toast(msg, bad = false) { const t = $("toast"); t.textContent = msg; t.className = "toast" + (bad ? " bad" : ""); clearTimeout(t._h); t._h = setTimeout(() => t.classList.add("hidden"), 5000); }
const MODEL_NAMES = { logistica: "Regresión logística", red_profunda: "Red neuronal profunda (ensemble)", red_multicapa: "Red neuronal multicapa", bosque_aleatorio: "Bosque aleatorio", gradient_boosting: "Gradient boosting" };
const FAM_NAMES = { tendencia: "Tendencia", volatilidad: "Volatilidad", forma: "Forma de vela", flujo: "Flujo de órdenes", posicion: "Posición / osciladores", calendario: "Calendario", otra: "Otra" };
const REASONS = { stop: "stop", objetivo: "objetivo", tiempo: "tiempo", cambio_de_senal: "cambio de señal", stop_con_hueco: "stop con hueco", cierre_manual: "cierre manual", fin_de_periodo: "fin de periodo", liquidacion: "liquidación", migracion_a_binance: "migración a Binance" };

async function api(path, opts = {}) {
  const o = { credentials: "same-origin", headers: {}, ...opts };
  if (o.body !== undefined) { o.method = o.method || "POST"; o.headers["Content-Type"] = "application/json"; o.body = JSON.stringify(o.body); }
  if (o.method && o.method !== "GET") o.headers["X-CSRF-Token"] = S.csrf || "";
  const r = await fetch(path, o);
  if (r.status === 401 && path !== "/api/login") { showLogin(); throw new Error("Sesión requerida"); }
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(data.detail || `Error ${r.status}`);
  return data;
}
const post = (p, body = {}) => api(p, { method: "POST", body });

function confirmModal(title, bodyNodes, { okText = "Confirmar", typed = null, danger = true } = {}) {
  return new Promise((resolve) => {
    $("modalTitle").textContent = title;
    const body = $("modalBody"); body.replaceChildren(...[bodyNodes].flat());
    let inp = null;
    if (typed) { inp = h("input", { placeholder: `Escribe ${typed}`, autocomplete: "off" }); body.append(h("label", {}, `Para confirmar escribe ${typed}`, inp)); }
    const ok = $("modalOk"); ok.textContent = okText; ok.className = "btn " + (danger ? "danger" : "primary");
    $("modal").classList.remove("hidden");
    if (inp) setTimeout(() => inp.focus(), 50);
    const done = (v) => { $("modal").classList.add("hidden"); ok.onclick = null; $("modalCancel").onclick = null; resolve(v); };
    ok.onclick = () => { if (typed && inp.value.trim() !== typed) { inp.focus(); return; } done(typed ? inp.value.trim() : true); };
    $("modalCancel").onclick = () => done(null);
  });
}

function table(cols, rows, empty = "Sin registros", rowClass = null) {
  if (!rows || !rows.length) return h("div", { class: "empty" }, empty);
  return h("div", { class: "tablewrap" }, h("table", {},
    h("thead", {}, h("tr", {}, cols.map((c) => h("th", { class: c.num ? "num" : "" }, c.l)))),
    h("tbody", {}, rows.map((r) => h("tr", { class: rowClass ? rowClass(r) : null }, cols.map((c) => { const v = c.f ? c.f(r) : r[c.k]; return h("td", { class: c.num ? "num" : c.wrap ? "wrap" : "" }, v === null || v === undefined ? "—" : v); }))))));
}
function card(title, ...kids) { return h("div", { class: "card" }, title ? h("div", { class: "card-h" }, h("h3", {}, title)) : null, ...kids); }
function cardX(opts, ...kids) {
  const { title, sub, ico, right, cls = "" } = opts;
  return h("div", { class: "card " + cls }, h("div", { class: "card-h" }, h("h3", {}, ico ? icon(ico) : null, title), sub ? h("span", { class: "sub" }, sub) : null, right || null), ...kids);
}
const kpi = (l, v, s, extra) => h("div", { class: "card tight kpi" }, h("div", { class: "l" }, l), h("div", { class: "v" }, v), s ? h("div", { class: "s" }, s) : null, extra || null);
function meter(frac, cls = "", mark = null) { const m = h("div", { class: "meter " + cls }); const i = h("i"); i.style.width = `${Math.max(0, Math.min(1, frac || 0)) * 100}%`; m.append(i);
  if (mark !== null) { const b = h("b"); b.style.left = `${Math.max(0, Math.min(1, mark)) * 100}%`; m.append(b); } return m; }
function probRow(label, p, cls, mark) { return h("div", { class: "prob" }, h("span", { class: "muted" }, label), meter(p, cls, mark), h("span", { class: "pv" }, pct(p * 100, 1))); }
function hbars(items, fmt = (v) => num(v, 4)) {
  const mx = Math.max(1e-12, ...items.map((x) => Math.abs(x.v)));
  return h("div", { class: "hbars" }, items.map((x) => { const i = h("i", { class: x.cls || "fam-otra" }); i.style.width = `${Math.max(1.5, Math.abs(x.v) / mx * 100)}%`;
    if (x.color) i.style.background = x.color;
    return h("div", { class: "hbar", title: x.title || x.n }, h("span", { class: "n" }, x.n), h("div", { class: "bar" }, i), h("span", { class: "x" }, fmt(x.v))); }));
}
function coin(sym) { const b = sym.replace(/USDT$/, ""); const cls = { BTC: "btc", ETH: "eth", SOL: "sol" }[b] || "other"; return h("div", { class: "coin " + cls }, b.slice(0, 4)); }

// ================================================================== gráficos (canvas, con cursor)
function fitCanvas(c) { const r = c.getBoundingClientRect(); const d = window.devicePixelRatio || 1; c.width = Math.max(10, r.width * d); c.height = Math.max(10, r.height * d); const g = c.getContext("2d"); g.setTransform(d, 0, 0, d, 0, 0); return [g, r.width, r.height]; }
function alpha(hex, a) { const n = parseInt(hex.slice(1), 16); return `rgba(${(n >> 16) & 255},${(n >> 8) & 255},${n & 255},${a})`; }
const FONT = "11px Inter, 'Segoe UI', system-ui, sans-serif";
function roundRect(g, x, y, w, hh, r) { g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + hh, r); g.arcTo(x + w, y + hh, x, y + hh, r); g.arcTo(x, y + hh, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath(); }
function tooltip(g, w, hgt, x, y, lines) {
  g.font = FONT; const pad = 8, lh = 16; const tw = Math.max(...lines.map((l) => g.measureText(l.t).width)) + pad * 2 + 12; const th = lines.length * lh + pad * 2 - 4;
  let bx = x + 14; if (bx + tw > w - 4) bx = x - tw - 14; let by = Math.max(4, Math.min(y - th / 2, hgt - th - 4));
  g.fillStyle = "rgba(14,19,31,.94)"; g.strokeStyle = "#2b3752"; roundRect(g, bx, by, tw, th, 8); g.fill(); g.stroke();
  lines.forEach((l, i) => { const yy = by + pad + 9 + i * lh; if (l.c) { g.fillStyle = l.c; g.fillRect(bx + pad, yy - 7, 7, 7); } g.fillStyle = i === 0 && !l.c ? "#8190a8" : "#e7ecf6"; g.fillText(l.t, bx + pad + (l.c ? 12 : 0), yy); });
}
function plot(canvas, series, opts = {}) {
  const yf = opts.yFmt || px, xf = opts.xFmt || ((x) => x > 1e11 ? tshort(x) : num(x, 0));
  let hover = null;
  const draw = () => {
    const [g, w, hgt] = fitCanvas(canvas); g.clearRect(0, 0, w, hgt);
    const all = series.flatMap((s) => s.pts);
    if (all.length < 2) { g.fillStyle = "#5b6780"; g.font = "12px Inter, system-ui"; g.fillText(opts.empty || "Sin datos suficientes todavía", 14, 24); return; }
    const pad = { l: 10, r: 66, t: opts.legend === false ? 12 : 26, b: 24 };
    const xs = all.map((p) => p[0]), ys = all.map((p) => p[1]);
    const x0 = Math.min(...xs), x1 = Math.max(...xs); let lo = Math.min(...ys), hi = Math.max(...ys);
    if (opts.zero) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
    if (hi === lo) { hi += Math.abs(hi) * 0.001 || 1; lo -= Math.abs(lo) * 0.001 || 1; }
    const sp = (hi - lo) * 0.08; hi += sp; lo -= sp;
    const W = w - pad.l - pad.r, H = hgt - pad.t - pad.b;
    const X = (v) => pad.l + W * (v - x0) / ((x1 - x0) || 1), Y = (v) => pad.t + H * (1 - (v - lo) / (hi - lo));
    g.font = FONT; g.lineWidth = 1;
    for (let i = 0; i <= 4; i++) { const yv = hi - (hi - lo) * i / 4, y = Y(yv); g.strokeStyle = "rgba(43,55,82,.55)"; g.setLineDash([3, 4]); g.beginPath(); g.moveTo(pad.l, y); g.lineTo(w - pad.r, y); g.stroke(); g.setLineDash([]);
      g.fillStyle = "#8190a8"; g.fillText(yf(yv), w - pad.r + 8, y + 4); }
    const nx = w < 520 ? 2 : 3; for (let i = 0; i <= nx; i++) { const xv = x0 + (x1 - x0) * i / nx; const s = xf(xv); const tw = g.measureText(s).width; g.fillStyle = "#5b6780"; g.fillText(s, Math.min(w - pad.r - tw, Math.max(pad.l, X(xv) - tw / 2)), hgt - 7); }
    if (opts.zero && lo < 0 && hi > 0) { g.strokeStyle = "rgba(129,144,168,.5)"; g.beginPath(); g.moveTo(pad.l, Y(0)); g.lineTo(w - pad.r, Y(0)); g.stroke(); }
    series.forEach((s) => { if (s.pts.length < 1) return;
      if (s.fill) { const gr = g.createLinearGradient(0, pad.t, 0, pad.t + H); gr.addColorStop(0, alpha(s.color, 0.32)); gr.addColorStop(1, alpha(s.color, 0)); g.fillStyle = gr; g.beginPath();
        s.pts.forEach((p, i) => i ? g.lineTo(X(p[0]), Y(p[1])) : g.moveTo(X(p[0]), Y(p[1]))); g.lineTo(X(s.pts[s.pts.length - 1][0]), pad.t + H); g.lineTo(X(s.pts[0][0]), pad.t + H); g.closePath(); g.fill(); }
      g.strokeStyle = s.color; g.lineWidth = s.width || 1.8; if (s.dash) g.setLineDash(s.dash); g.beginPath();
      s.pts.forEach((p, i) => i ? g.lineTo(X(p[0]), Y(p[1])) : g.moveTo(X(p[0]), Y(p[1]))); g.stroke(); g.setLineDash([]); });
    if (opts.legend !== false) { let lx = pad.l + 2; series.forEach((s) => { g.fillStyle = s.color; roundRect(g, lx, 8, 12, 4, 2); g.fill(); g.fillStyle = "#c3cbdb"; g.fillText(s.name, lx + 17, 13); lx += g.measureText(s.name).width + 34; }); }
    if (hover !== null && hover >= pad.l && hover <= w - pad.r) {
      const xv = x0 + (hover - pad.l) / W * (x1 - x0); const ref = series.find((s) => s.pts.length) || series[0];
      let bi = 0, bd = Infinity; ref.pts.forEach((p, i) => { const d = Math.abs(p[0] - xv); if (d < bd) { bd = d; bi = i; } });
      const xx = X(ref.pts[bi][0]); g.strokeStyle = "rgba(231,236,246,.35)"; g.beginPath(); g.moveTo(xx, pad.t); g.lineTo(xx, pad.t + H); g.stroke();
      const lines = [{ t: xf(ref.pts[bi][0]) }];
      series.forEach((s) => { if (!s.pts.length) return; let j = 0, jd = Infinity; s.pts.forEach((p, i) => { const d = Math.abs(p[0] - ref.pts[bi][0]); if (d < jd) { jd = d; j = i; } });
        const p = s.pts[j]; g.fillStyle = s.color; g.beginPath(); g.arc(X(p[0]), Y(p[1]), 3.5, 0, Math.PI * 2); g.fill(); lines.push({ t: `${s.name}: ${yf(p[1])}`, c: s.color }); });
      tooltip(g, w, hgt, xx, Y(ref.pts[bi][1]), lines);
    }
  };
  canvas.onpointermove = (e) => { hover = e.offsetX; draw(); };
  canvas.onpointerleave = () => { hover = null; draw(); };
  canvas._redraw = draw; draw();
}
function spark(canvas, vals, color) {
  const draw = () => { const [g, w, hgt] = fitCanvas(canvas); g.clearRect(0, 0, w, hgt); if (!vals || vals.length < 2) return;
    const lo = Math.min(...vals), hi = Math.max(...vals) || 1; const X = (i) => i / (vals.length - 1) * w, Y = (v) => 2 + (hgt - 4) * (1 - (v - lo) / ((hi - lo) || 1));
    const gr = g.createLinearGradient(0, 0, 0, hgt); gr.addColorStop(0, alpha(color, 0.3)); gr.addColorStop(1, alpha(color, 0)); g.fillStyle = gr; g.beginPath();
    vals.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.lineTo(w, hgt); g.lineTo(0, hgt); g.closePath(); g.fill();
    g.strokeStyle = color; g.lineWidth = 1.5; g.beginPath(); vals.forEach((v, i) => i ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v))); g.stroke(); };
  canvas._redraw = draw; draw();
}
function smaArr(v, n) { const out = new Array(v.length).fill(null); let s = 0; for (let i = 0; i < v.length; i++) { s += v[i]; if (i >= n) s -= v[i - n]; if (i >= n - 1) out[i] = s / n; } return out; }
function candleChart(c, bars) {
  let hover = null;
  const draw = () => {
    const [g, w, hgt] = fitCanvas(c); g.clearRect(0, 0, w, hgt);
    if (!bars.length) { g.fillStyle = "#5b6780"; g.font = "12px Inter, system-ui"; g.fillText("Sin velas en disco todavía", 14, 24); return; }
    const pad = { l: 8, r: 70, t: 26, b: 22 }; const volH = (hgt - pad.t - pad.b) * 0.2, gap = 10;
    const H = hgt - pad.t - pad.b - volH - gap, W = w - pad.l - pad.r;
    const closes = bars.map((b) => b.close), s20 = smaArr(closes, 20), s50 = smaArr(closes, 50);
    let lo = Math.min(...bars.map((b) => b.low)), hi = Math.max(...bars.map((b) => b.high)); const sp = (hi - lo) * 0.06 || 1; lo -= sp; hi += sp;
    const vmax = Math.max(...bars.map((b) => b.volume)) || 1;
    const iw = W / bars.length, X = (i) => pad.l + i * iw + iw / 2, Y = (v) => pad.t + H * (1 - (v - lo) / (hi - lo));
    g.font = FONT;
    for (let i = 0; i <= 4; i++) { const yv = hi - (hi - lo) * i / 4, y = Y(yv); g.strokeStyle = "rgba(43,55,82,.5)"; g.setLineDash([3, 4]); g.beginPath(); g.moveTo(pad.l, y); g.lineTo(w - pad.r, y); g.stroke(); g.setLineDash([]); g.fillStyle = "#8190a8"; g.fillText(px(yv), w - pad.r + 8, y + 4); }
    [0, Math.floor(bars.length / 2), bars.length - 1].forEach((i) => { const s = tshort(bars[i].open_time); const tw = g.measureText(s).width; g.fillStyle = "#5b6780"; g.fillText(s, Math.min(w - pad.r - tw, Math.max(pad.l, X(i) - tw / 2)), hgt - 6); });
    bars.forEach((b, i) => { const up = b.close >= b.open; const live = b.source === "live"; const col = b.source === "backfill" ? "#f5a524" : up ? (live ? "#16c784" : "#0f8f60") : (live ? "#ea3943" : "#a52a32");
      const x = X(i); g.strokeStyle = col; g.fillStyle = col; g.lineWidth = 1; g.beginPath(); g.moveTo(x, Y(b.high)); g.lineTo(x, Y(b.low)); g.stroke();
      const bw = Math.max(1, iw * 0.68); g.fillRect(x - bw / 2, Math.min(Y(b.open), Y(b.close)), bw, Math.max(1, Math.abs(Y(b.open) - Y(b.close))));
      const vh = b.volume / vmax * volH; g.fillStyle = alpha(up ? "#16c784" : "#ea3943", 0.35); g.fillRect(x - bw / 2, pad.t + H + gap + volH - vh, bw, vh);
      if (b.taker_buy !== null && b.taker_buy !== undefined && b.volume > 0) { const tb = b.taker_buy / vmax * volH; g.fillStyle = alpha("#38bdf8", 0.45); g.fillRect(x - bw / 2, pad.t + H + gap + volH - tb, Math.max(1, bw * 0.45), tb); } });
    [[s20, "#f3ba2f", "SMA 20"], [s50, "#a78bfa", "SMA 50"]].forEach(([arr, col]) => { g.strokeStyle = col; g.lineWidth = 1.3; g.beginPath(); let st = false; arr.forEach((v, i) => { if (v === null) return; st ? g.lineTo(X(i), Y(v)) : g.moveTo(X(i), Y(v)); st = true; }); g.stroke(); });
    let lx = pad.l + 2; [["SMA 20", "#f3ba2f"], ["SMA 50", "#a78bfa"], ["Volumen", "#16c784"], ["Compra agresiva (taker)", "#38bdf8"]].forEach(([n, col]) => { g.fillStyle = col; roundRect(g, lx, 8, 12, 4, 2); g.fill(); g.fillStyle = "#c3cbdb"; g.fillText(n, lx + 17, 13); lx += g.measureText(n).width + 32; });
    if (hover !== null) { const i = Math.max(0, Math.min(bars.length - 1, Math.floor((hover - pad.l) / iw))); const b = bars[i]; const x = X(i);
      g.strokeStyle = "rgba(231,236,246,.3)"; g.beginPath(); g.moveTo(x, pad.t); g.lineTo(x, hgt - pad.b); g.stroke();
      const chg = (b.close / b.open - 1) * 100;
      tooltip(g, w, hgt, x, Y(b.close), [{ t: ts(b.open_time).slice(0, 16) + " · " + ({ live: "en vivo", historical: "histórico", backfill: "recuperada" }[b.source] || b.source || "") },
        { t: `Apertura ${px(b.open)}  Máx ${px(b.high)}` }, { t: `Mín ${px(b.low)}  Cierre ${px(b.close)}` }, { t: `Variación ${chg >= 0 ? "+" : ""}${num(chg, 3)} %`, c: chg >= 0 ? "#16c784" : "#ea3943" },
        { t: `Volumen ${num(b.volume, 3)}${b.trades ? ` · ${num(b.trades, 0)} operaciones` : ""}` }, b.taker_buy !== null && b.taker_buy !== undefined && b.volume ? { t: `Compra agresiva ${num(b.taker_buy / b.volume * 100, 1)} %`, c: "#38bdf8" } : { t: "" }].filter((l) => l.t)); }
  };
  c.onpointermove = (e) => { hover = e.offsetX; draw(); }; c.onpointerleave = () => { hover = null; draw(); };
  c._redraw = draw; draw();
}
window.addEventListener("resize", () => { document.querySelectorAll("canvas").forEach((c) => c._redraw && c._redraw()); if (S.nn) S.nn.draw(); });

// ================================================================== sesión y navegación
const PAGES = {
  resumen: ["Panel general", "Resultados de la inversión automática y estado del sistema en tiempo real"],
  cuenta: ["Cuenta Binance Spot Testnet", "Inversión automática con dinero de práctica: saldo, operaciones y límites"],
  mercado: ["Mercado", "Velas, cotizaciones y flujo de órdenes con datos públicos de Binance"],
  operaciones: ["Operaciones", "Posiciones, órdenes, decisiones, señales y contabilidad"],
  modelo: ["Modelos de machine learning", "Competencia de modelos, métricas fuera de muestra e importancia de variables"],
  red: ["Red neuronal 3D", "Estructura, pesos y activaciones reales, vela a vela"],
  laboratorio: ["Laboratorio", "Históricos, entrenamiento y simulaciones históricas"],
  datos: ["Datos y errores", "Calidad de datos, conexión con Binance, errores y auditoría"],
  reporte: ["Reporte de resultados", "Documento imprimible con resultados, modelos y metodología"],
  ajustes: ["Configuración", "Fuentes, riesgo, ejecución, estrategia, modelo y acceso"],
};
function showLogin() { $("app").classList.add("hidden"); $("login").classList.remove("hidden"); stopTimers(); }
async function boot() {
  const s = await api("/api/session").catch(() => ({}));
  if (!s.autenticado) return showLogin();
  S.csrf = s.csrf; $("login").classList.add("hidden"); $("app").classList.remove("hidden");
  await refreshStatus(); go(S.tab);
  S.timers.push(setInterval(refreshStatus, 5000));
  S.timers.push(setInterval(() => { if (AUTO[S.tab] && $("modal").classList.contains("hidden") && !document.hidden) render(true); }, 10000));
}
function stopTimers() { S.timers.forEach(clearInterval); S.timers = []; }
$("brand").replaceChildren(...brandBlock()); $("loginBrand").replaceChildren(...brandBlock());
document.querySelectorAll("#nav button[data-tab]").forEach((b) => { b.prepend(icon(b.dataset.icon)); b.addEventListener("click", () => { document.body.classList.remove("nav-open"); go(b.dataset.tab); }); });
$("agentLink").prepend(icon("bolt"));
$("menuBtn").addEventListener("click", () => document.body.classList.toggle("nav-open"));
$("scrim").addEventListener("click", () => document.body.classList.remove("nav-open"));
$("loginForm").addEventListener("submit", async (e) => { e.preventDefault(); $("loginErr").textContent = "";
  try { const r = await api("/api/login", { method: "POST", body: { password: $("pw").value } }); S.csrf = r.csrf; $("pw").value = ""; boot(); }
  catch (err) { $("loginErr").textContent = err.message; } });
$("logout").addEventListener("click", async () => { await post("/api/logout").catch(() => {}); showLogin(); });
function go(tab) {
  S.tab = tab; document.querySelectorAll("#nav button[data-tab]").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  if (S.nn) { S.nn.stop(); S.nn = null; }
  const [t, sub] = PAGES[tab] || [tab, ""]; $("pageTitle").textContent = t; $("pageSub").textContent = sub; document.title = `${t} · Cripto-Sim`;
  window.scrollTo(0, 0); render(false);
}

const STATE_TXT = { active: ["Activa", "ok"], entries_paused: ["Entradas en pausa", "warn"], stopped: ["Detenida", "bad"] };
const LIVE_TXT = { off: ["Apagada", "bad"], ensayo: ["Ensayo (sin ejecutar)", "warn"], demo: ["Invirtiendo sola", "ok"], pausado: ["En pausa (freno)", "bad"] };
async function refreshStatus() {
  try { S.status = await api("/api/status"); } catch (e) { return; }
  const st = S.status, rec = st.recopilacion, sim = st.simulacion, cr = st.cuenta_real || {};
  $("synthetic").classList.toggle("hidden", !rec.sintetica);
  const lm = cr.modo; const lf = $("liveflag");
  lf.textContent = lm === "demo" ? "INVIRTIENDO EN LA CUENTA DE PRÁCTICA" : lm === "ensayo" ? "CUENTA EN ENSAYO (sin ejecutar)" : lm === "pausado" ? "CUENTA CONECTADA EN PAUSA" : "";
  lf.className = "synthetic" + (["ensayo", "pausado", "demo"].includes(lm) ? "" : " hidden") + (lm === "demo" ? " demo" : "");
  const conn = rec.simbolos.filter((x) => x.conectado).length, tot = rec.simbolos.length;
  const [stxt, scls] = STATE_TXT[sim.estado] || [sim.estado, ""]; const [ltxt, lcls] = LIVE_TXT[lm] || [lm || "—", ""];
  $("topstatus").replaceChildren(
    h("span", { class: "chip" }, h("span", { class: "dot " + (rec.en_marcha ? "ok" : "bad") }), rec.en_marcha ? "Recopilando" : "Recopilación detenida"),
    h("span", { class: "chip" }, h("span", { class: "dot " + (tot && conn === tot ? "ok" : conn ? "warn" : "bad") }), `Datos al día ${conn}/${tot}`),
    h("span", { class: "chip" }, h("span", { class: "dot " + scls }), "Simulación: " + stxt),
    h("span", { class: "chip" }, h("span", { class: "dot " + lcls }), "Binance: " + ltxt),
    h("span", { class: "chip" }, h("span", { class: "dot " + (st.errores_bloqueantes ? "bad" : st.errores_abiertos ? "warn" : "ok") }), `Errores ${st.errores_abiertos}`));
  const act = ["spot", "futures"].map((m) => st.politicas[m]).filter((p) => p.modelo_activo).map((p) => `v${p.modelo_activo}`);
  $("navStatus").replaceChildren(
    h("div", { class: "row" }, h("span", { class: "dot " + lcls }), h("b", {}, "Cuenta Binance"), h("span", { class: "spacer" }), h("span", { class: "muted" }, ltxt)),
    h("div", { class: "row" }, h("span", { class: "dot " + (act.length ? "ok" : "warn") }), h("b", {}, "Modelos activos"), h("span", { class: "spacer" }), h("span", { class: "muted" }, act.join(", ") || "ninguno")),
    h("div", { class: "faint" }, rec.fuente));
}

const VIEWS = {};
const AUTO = { resumen: 1, cuenta: 1, mercado: 1, operaciones: 1, datos: 1, laboratorio: 1 };
async function render(auto) {
  const v = $("view"); const tab = S.tab; const y = window.scrollY;
  try {
    const node = await VIEWS[tab](auto);
    if (S.tab !== tab) return;
    if (node) { v.replaceChildren(node); if (auto) window.scrollTo(0, y); }
  } catch (e) { if (!auto) v.replaceChildren(h("div", { class: "callout bad" }, "No se pudo cargar la vista: " + e.message)); }
}
async function act(fn, okMsg) { try { const r = await fn(); if (okMsg) toast(okMsg); await refreshStatus(); render(true); return r; } catch (e) { toast(e.message, true); } }
const later = (fn) => requestAnimationFrame(() => requestAnimationFrame(fn));

// ================================================================== bloques reutilizables
function balanceHero(xs, lv) {
  const cur = xs && xs.saldo_actual, init = xs && xs.saldo_inicial;
  const lm = lv ? lv.modo : "off"; const [ltxt, lcls] = LIVE_TXT[lm] || [lm, ""];
  const canv = h("canvas", { class: "chart md" });
  const inCoins = xs ? Object.values(xs.monedas || {}).reduce((a, m) => a + (m.valor_usdt || 0), 0) : 0;
  const node = cardX({ title: "Saldo de la cuenta Binance Spot Testnet", ico: "wallet", cls: "glow", right: badge(ltxt.toUpperCase(), lcls === "ok" ? "ok" : lcls === "warn" ? "warn" : "bad") },
    h("div", { class: "row between" },
      h("div", {}, h("div", { class: "bignum" }, cur ? num(cur.total_usdt, 2) : "—", h("small", {}, "USDT")),
        h("div", { class: "row" }, delta(xs ? xs.cambio_pct : null, 3), h("span", { class: "muted" }, xs && isNum(xs.cambio_usdt) ? h("span", {}, signed(xs.cambio_usdt, 4, " USDT"), " desde el inicio") : "se registra cada 5 min con la cuenta activa"))),
      h("div", { class: "statline" }, h("span", {}, "USDT libre ", h("b", {}, cur ? num(cur.usdt, 2) : "—")), h("span", {}, "En monedas ", h("b", {}, num(inCoins, 2))),
        lv ? h("span", {}, "Comprometido por el bot ", h("b", {}, num(lv.comprometido, 2))) : null, lv ? h("span", {}, "Comprado hoy ", h("b", {}, num(lv.comprado_hoy, 2))) : null)),
    h("div", { class: "divider" }), canv,
    h("p", { class: "faint" }, cur ? `Última lectura ${ts(cur.ts)} (${ago(cur.ts)}). ` : "", xs ? xs.nota : "Activa la cuenta de práctica para registrar el saldo."));
  later(() => plot(canv, [{ name: "Saldo total (USDT)", color: "#f3ba2f", fill: true, pts: ((xs && xs.curva) || []).map((c) => [c.ts, c.total_usdt]) }], { yFmt: (v) => num(v, 2), empty: "Aún sin lecturas del saldo" }));
  return node;
}
function exchangeKpis(xs, lv) {
  const t = xs ? xs.total : { operaciones: 0 };
  const per = xs ? Object.values(xs.por_simbolo || {}) : [];
  const inv = per.reduce((a, d) => a + d.invertido_usdt, 0);
  return h("div", { class: "grid g4" },
    kpi("Inversiones cerradas", h("span", {}, num(t.operaciones, 0)), t.operaciones ? `${t.ganadoras} ganadoras · ${t.operaciones - t.ganadoras} perdedoras` : "aún sin operaciones cerradas"),
    kpi("Tasa de acierto", pct(t.aciertos_pct, 1), t.operaciones ? "porcentaje de operaciones con ganancia" : "—", meter((t.aciertos_pct || 0) / 100, "gold")),
    kpi("Resultado neto en Binance", signed(t.resultado_usdt, 4, " USDT"), inv ? `rendimiento ${num((t.resultado_usdt || 0) / inv * 100, 3)} % sobre ${num(inv, 2)} USDT invertidos` : "suma de ventas − compras del bot"),
    kpi("Órdenes del bot", lv ? h("span", {}, usd(lv.total_comprado, 2)) : "—", lv ? `comprado · vendido ${usd(lv.total_vendido, 2)}` : ""));
}
function perAssetBlock(xs) {
  const ps = Object.entries((xs && xs.por_simbolo) || {}).map(([sym, d]) => ({ sym, ...d }));
  return h("div", { class: "stack tight" },
    ps.length ? hbars(ps.map((p) => ({ n: p.sym, v: p.resultado_usdt, color: p.resultado_usdt >= 0 ? "#16c784" : "#ea3943" })), (v) => `${v >= 0 ? "+" : ""}${num(v, 3)}`) : null,
    table([{ l: "Activo", f: (r) => h("span", { class: "row" }, coin(r.sym), r.sym) }, { l: "Ops", num: 1, k: "operaciones" }, { l: "Aciertos", num: 1, f: (r) => pct(r.aciertos_pct, 1) }, { l: "Resultado", num: 1, f: (r) => signed(r.resultado_usdt, 4) }, { l: "Rend.", num: 1, f: (r) => pct(r.rendimiento_pct, 3) }, { l: "Mejor", num: 1, f: (r) => signed(r.mejor, 4) }, { l: "Peor", num: 1, f: (r) => signed(r.peor, 4) }, { l: "Duración", num: 1, f: (r) => `${num(r.duracion_media_min, 0)} min` }], ps, "Sin inversiones cerradas todavía."));
}
function orderFeed(orders, n = 8) {
  const rows = (orders || []).slice(0, n);
  if (!rows.length) return h("div", { class: "empty" }, "Sin órdenes enviadas al exchange todavía.");
  return h("div", { class: "feed" }, rows.map((o) => { const buy = o.side === "BUY"; const okS = o.status === "ejecutada" || o.status === "ensayo_ok";
    return h("div", { class: "feed-item" }, h("div", { class: "feed-ico " + (okS ? (buy ? "buy" : "sell") : "other") }, buy ? "C" : "V"),
      h("div", {}, h("div", {}, h("b", {}, `${buy ? "Compra" : "Venta"} ${o.symbol}`), " ", badge(o.status, okS ? "ok" : o.status === "descartada" || o.status === "polvo" ? "warn" : "bad")),
        h("div", { class: "t" }, `${ts(o.created_at)} · ${o.mode}`)),
      h("div", { class: "num" }, isNum(o.quote_filled) ? `${num(o.quote_filled, 2)} USDT` : isNum(o.quote_qty) ? `${num(o.quote_qty, 2)} USDT` : "")); }));
}
function tickerList(tk) {
  if (!tk || !tk.length) return h("div", { class: "empty" }, "Sin precios todavía.");
  const nodes = tk.map((t) => { const c = h("canvas", { class: "spark" }); later(() => spark(c, t.serie, (t.cambio_24h_pct || 0) >= 0 ? "#16c784" : "#ea3943"));
    return h("div", { class: "ticker" }, coin(t.simbolo), h("div", {}, h("div", { class: "sym" }, t.simbolo.replace("USDT", " / USDT")), c),
      h("div", {}, h("div", { class: "px" }, px(t.precio)), h("div", { class: "row end" }, delta(t.cambio_24h_pct, 2)))); });
  return h("div", { class: "tickers" }, nodes);
}
function modelSummary(st, models, preds) {
  const items = ["spot", "futures"].map((m) => {
    const p = st.politicas[m]; const row = models.find((x) => x.id === p.modelo_activo);
    const met = row && row.metrics; const te = met && met.prueba;
    const last = (preds || []).find((x) => x.market === m);
    const imp = te ? (1 - te.modelo.log_loss_medio / te.tasa_base.log_loss_medio) * 100 : null;
    const pol = row && row.config && row.config.politica;
    return h("div", { class: "stack tight" },
      h("div", { class: "row" }, badge(m === "spot" ? "SPOT" : "FUTUROS", "gold"), h("b", {}, row ? `${MODEL_NAMES[row.config.arquitectura_elegida] || "Modelo"} v${row.id}` : p.decide || "sin política lista"), h("span", { class: "spacer" }), row ? badge("activo", "ok") : badge(p.seleccionada === "neural" ? "esperando modelo" : "reglas", "warn")),
      te ? h("div", { class: "statline" }, h("span", {}, "AUC sube ", h("b", {}, num(te.modelo.sube.auc, 3))), h("span", {}, "AUC baja ", h("b", {}, num(te.modelo.baja.auc, 3))), h("span", {}, "Mejora vs base ", h("b", { class: imp > 0 ? "pos" : "neg" }, pct(imp, 2))),
        met.muestras ? h("span", {}, "Prueba ", h("b", {}, num(met.muestras.prueba, 0)), " velas") : null) : h("p", { class: "muted" }, row ? "" : (p.motivo || "Decide la estrategia de reglas.")),
      last && row ? h("div", { class: "stack tight" }, probRow("P(sube)", last.p_up, "up", pol ? pol.p_enter : null), probRow("P(baja)", last.p_down, "down", pol ? pol.p_enter : null),
        h("p", { class: "faint" }, `Última predicción ${last.symbol} · vela ${tshort(last.bar_time)} · la marca blanca es el umbral de entrada`)) : null);
  });
  return h("div", { class: "stack" }, items[0], h("div", { class: "divider" }), items[1]);
}

// ================================================================== Panel general
VIEWS.resumen = async () => {
  const st = S.status || await api("/api/status"); const sim = st.simulacion, cap = st.capital;
  const [xs, lv, models, pos, eq, preds, tk] = await Promise.all([api("/api/live/stats").catch(() => null), api("/api/live").catch(() => null), api("/api/models"),
    api("/api/positions?status=open"), api("/api/equity?limit=1500"), api("/api/predictions?limit=40").then((r) => r.registradas_en_vivo).catch(() => []), api("/api/tickers?market=spot").catch(() => [])]);
  const lm = (st.cuenta_real || {}).modo;
  const warn = lm !== "demo" ? h("div", { class: "callout" }, h("b", {}, "La inversión automática en Binance no está activa. "),
    (st.cuenta_real || {}).claves_configuradas ? "Actívala en la sección Cuenta Binance." : "Falta poner las claves de la cuenta de práctica en data/binance_testnet_claves.env (ver docs/CUENTA_REAL.md).") : null;
  const hero = h("div", { class: "grid hero" }, balanceHero(xs, lv),
    h("div", { class: "stack" }, cardX({ title: "Modelos en producción", ico: "brain", right: h("button", { class: "btn sm ghost", onclick: () => go("modelo") }, "Ver modelos") }, modelSummary(st, models, preds)),
      cardX({ title: "Mercado spot · 24 h", ico: "trend", right: h("button", { class: "btn sm ghost", onclick: () => go("mercado") }, "Ver mercado") }, tickerList(tk))));
  const t = cap.total;
  const simk = h("div", { class: "grid g4" },
    kpi("Patrimonio virtual (simulación)", usd(t.patrimonio), h("span", {}, delta((t.patrimonio / t.inicial - 1) * 100, 3), ` inicial ${usd(t.inicial, 0)}`)),
    kpi("Resultado realizado", signed(t.realizado, 4, " USDT"), "neto de comisiones y funding"),
    kpi("No realizado", signed(t.no_realizado, 4, " USDT"), "posiciones abiertas, sin comisión de salida"),
    kpi("Exposición nominal", usd(t.exposicion_nominal), `${t.posiciones_abiertas} posiciones abiertas`));
  const ctrl = h("div", { class: "ctrl" },
    cardX({ title: "Recopilación de datos", ico: "database" }, h("p", {}, "Descarga velas, cotizaciones y flujo de órdenes públicos de Binance. Es independiente de la simulación."),
      h("div", { class: "row" },
        h("button", { class: "btn primary", disabled: st.recopilacion.en_marcha, onclick: () => act(() => post("/api/collector/start"), "Recopilación iniciada") }, "Iniciar"),
        h("button", { class: "btn", disabled: !st.recopilacion.en_marcha, onclick: () => act(() => post("/api/collector/stop"), "Recopilación detenida") }, "Detener"))),
    cardX({ title: "Simulación y decisiones", ico: "bolt", right: badge((STATE_TXT[sim.estado] || [sim.estado])[0], (STATE_TXT[sim.estado] || [0, ""])[1]) },
      h("p", {}, h("b", {}, "Iniciar"), ": abre y gestiona posiciones. ", h("b", {}, "Pausar entradas"), ": no abre nuevas, sigue gestionando salidas. ", h("b", {}, "Detener gestión"), ": no abre ni gestiona."),
      h("div", { class: "row" },
        h("button", { class: "btn primary", disabled: sim.estado === "active", onclick: () => act(() => post("/api/trading/start"), "Simulación activa") }, "Iniciar"),
        h("button", { class: "btn warn", disabled: sim.estado === "entries_paused", onclick: () => act(() => post("/api/trading/pause"), "Nuevas entradas en pausa") }, "Pausar entradas"),
        h("button", { class: "btn danger", disabled: sim.estado === "stopped", onclick: async () => { if (await confirmModal("Detener la gestión", [h("p", {}, "Las posiciones simuladas quedarán abiertas y SIN gestión de stops, objetivos ni salidas por tiempo. No se cierra nada."), h("p", { class: "muted" }, "Para cerrar posiciones usa el botón separado de cierre.")], { okText: "Detener gestión" })) act(() => post("/api/trading/stop"), "Gestión detenida"); } }, "Detener gestión")),
      sim.pausa_manual ? h("p", { class: "warn" }, "Pausa/detención manual registrada: prevalece sobre el inicio automático, también tras reiniciar.") : null),
    cardX({ title: "Posiciones simuladas", ico: "shield" }, h("p", {}, "Cerrar posiciones es una acción separada: no reinicia capital ni cambia el estado de la simulación."),
      h("div", { class: "row" }, h("button", { class: "btn danger", disabled: !t.posiciones_abiertas, onclick: closeAllDialog }, `Cerrar posiciones (${t.posiciones_abiertas})`))));
  const blk = h("div", { class: "grid g2" }, ["spot", "futures"].map((m) => { const b = st.bloqueos[m]; const items = [...b.generales, ...Object.entries(b.por_simbolo).flatMap(([s, rs]) => rs.map((r) => `${s}: ${r}`))];
    return cardX({ title: `Nuevas entradas · ${m === "spot" ? "spot" : "futuros"}`, ico: "target", right: items.length ? badge(`${items.length} bloqueo(s)`, "warn") : badge("sin bloqueos", "ok") },
      items.length ? h("ul", { class: "blockers" }, items.map((x) => h("li", {}, x))) : h("p", { class: "pos" }, "Se pueden abrir entradas si la política lo indica."),
      h("p", { class: "muted" }, "Decide: ", st.politicas[m].decide || "— (" + (st.politicas[m].motivo || "") + ")")); }));
  const ecanv = h("canvas", { class: "chart sm" });
  later(() => { const by = {}; eq.forEach((r) => { by[r.ts] = (by[r.ts] || 0) + r.equity; });
    plot(ecanv, [{ name: "Patrimonio virtual total", color: "#38bdf8", fill: true, pts: Object.entries(by).map(([k, v]) => [Number(k), v]) }], { yFmt: (v) => num(v, 2) }); });
  return h("div", { class: "stack" }, warn, hero, exchangeKpis(xs, lv),
    h("div", { class: "grid g2" }, cardX({ title: "Rendimiento por activo en Binance", ico: "layers" }, perAssetBlock(xs)),
      cardX({ title: "Actividad reciente en el exchange", ico: "list", right: h("button", { class: "btn sm ghost", onclick: () => go("cuenta") }, "Ver todo") }, orderFeed(lv && lv.ordenes))),
    h("h4", {}, "Simulación local con capital virtual"), simk, ctrl, blk,
    cardX({ title: "Evolución del patrimonio virtual", ico: "trend", sub: "instantáneas cada minuto mientras la aplicación está abierta" }, ecanv),
    cardX({ title: "Posiciones simuladas abiertas", ico: "list" }, positionsTable(pos, true)));
};

async function closeAllDialog() {
  const sel = h("select", {}, h("option", { value: "" }, "Spot y futuros"), h("option", { value: "spot" }, "Solo spot"), h("option", { value: "futures" }, "Solo futuros"));
  const r = await confirmModal("Cerrar posiciones simuladas", [h("p", {}, "Se simula un cierre a mercado con la cotización actual (spread y deslizamiento incluidos). Si una cotización está caducada, esa posición no se cierra."), h("label", {}, "Mercado", sel)], { okText: "Cerrar posiciones", typed: "CERRAR" });
  if (!r) return;
  const res = await act(() => post("/api/positions/close-all", { confirmacion: "CERRAR", market: sel.value || null }));
  if (res) toast(`Cerradas ${res.cerradas.length}; no cerradas ${res.fallidas.length}`, res.fallidas.length > 0);
}

function positionsTable(rows, open) {
  const cols = [
    { l: "#", k: "id" }, { l: "Mercado", f: (r) => h("span", { class: "row" }, badge(r.market === "spot" ? "spot" : "futuros", r.market === "spot" ? "info" : "gold"), r.symbol) }, { l: "Lado", f: (r) => badge(r.side === "long" ? "largo" : "corto", r.side === "long" ? "ok" : "bad") },
    { l: "Política", f: (r) => r.policy + (r.model_version ? ` v${r.model_version}` : "") },
    { l: "Cantidad", num: 1, f: (r) => px(r.qty) }, { l: "Entrada", num: 1, f: (r) => px(r.entry_price) },
    { l: open ? "Actual" : "Salida", num: 1, f: (r) => px(open ? r.precio_actual : r.exit_price) },
    { l: "Stop", num: 1, f: (r) => px(r.stop_price) }, { l: "Objetivo", num: 1, f: (r) => px(r.target_price) },
    { l: "Liq. aprox.", num: 1, f: (r) => r.liq_price ? px(r.liq_price) : "—" },
    { l: "Nominal", num: 1, f: (r) => num(r.notional, 2) }, { l: "Margen", num: 1, f: (r) => r.market === "futures" ? num(r.margin, 2) : "—" },
    { l: "Mov. precio", num: 1, f: (r) => r.metricas ? signed(r.metricas.price_move_pct, 3, " %") : "—" },
    { l: "Resultado", num: 1, f: (r) => r.metricas ? signed(open ? r.metricas.pnl_net_usdt : r.realized_pnl, 4) : "—" },
    { l: "S/ margen", num: 1, f: (r) => r.metricas ? signed(r.metricas.pnl_on_margin_pct, 2, " %") : "—" },
    { l: open ? "Abierta" : "Cerrada", f: (r) => tshort(open ? r.entry_ts : r.exit_ts) },
  ];
  if (!open) cols.push({ l: "Motivo", f: (r) => h("span", {}, REASONS[r.exit_reason] || r.exit_reason, r.reconstructed_exit ? badge("reconstrucción", "warn") : null) });
  if (open) cols.push({ l: "", f: (r) => h("button", { class: "btn sm danger", onclick: async () => { if (await confirmModal(`Cerrar posición #${r.id}`, h("p", {}, `${r.market} ${r.symbol} ${r.side}. Cierre simulado a mercado con la cotización actual.`), { okText: "Cerrar" })) act(() => post(`/api/positions/${r.id}/close`, { confirmar: true }), "Posición cerrada"); } }, "Cerrar") });
  return h("div", { class: "stack tight" }, table(cols, rows, open ? "No hay posiciones abiertas." : "Sin posiciones cerradas."),
    h("p", { class: "faint" }, "Movimiento del precio ≠ resultado en USDT ≠ resultado sobre margen: con apalancamiento, un movimiento pequeño puede ser una pérdida grande respecto al margen."));
}

// ================================================================== Cuenta Binance
VIEWS.cuenta = async () => {
  const [lv, settings, xs] = await Promise.all([api("/api/live"), api("/api/settings"), api("/api/live/stats")]);
  const ed = settings.editables; const chk = lv.ultima_verificacion;
  const modeTxt = { off: "Apagada: no se envía nada al exchange", ensayo: "Ensayo: Binance valida las órdenes pero NO las ejecuta", demo: "Compra y vende sola en tu cuenta de práctica siguiendo al modelo", pausado: "En pausa por un freno automático: revisa Datos y errores" }[lv.modo] || lv.modo;
  const inputs = {};
  const keys = ["live.order_usdt", "live.demo_max_daily_usdt", "live.demo_max_open_usdt", "live.demo_symbols"];
  const labels = { "live.order_usdt": "USDT por compra", "live.demo_max_daily_usdt": "Tope de compras por día (USDT)", "live.demo_max_open_usdt": "Tope comprometido a la vez (USDT)", "live.demo_symbols": "Símbolos permitidos (coma)" };
  const form = h("div", { class: "form" }, keys.map((k) => { const v = ed[k]; const inp = Array.isArray(v) ? h("input", { value: v.join(", ") }) : h("input", { type: "number", step: "any", value: v }); inputs[k] = inp; return h("label", {}, labels[k], inp); }));
  const saveLim = async () => { const body = {}; for (const [k, i] of Object.entries(inputs)) body[k] = i.value; const r = await post("/api/settings", body).catch((e) => ({ errores: { general: e.message } })); const er = Object.entries(r.errores || {}); toast(er.length ? er.map(([k, v]) => `${k}: ${v}`).join("; ") : "Límites guardados", er.length > 0); };
  const saldos = chk && chk.saldos ? Object.entries(chk.saldos).map(([k, v]) => `${k} ${num(v, k === "USDT" ? 2 : 6)}`).join(" · ") : "";
  const [ltxt, lcls] = LIVE_TXT[lv.modo] || [lv.modo, ""];
  const lim = lv.limites || {};
  const used = lim.tope_comprometido ? lv.comprometido / lim.tope_comprometido : 0, usedDay = lim.tope_diario ? lv.comprado_hoy / lim.tope_diario : 0;
  const mon = Object.entries(xs.monedas || {}).map(([a, d]) => ({ a, ...d }));
  const controls = cardX({ title: "Control de la inversión automática", ico: "bolt", right: badge(ltxt.toUpperCase(), lcls === "ok" ? "ok" : lcls === "warn" ? "warn" : "bad") },
    h("p", { class: "muted" }, modeTxt),
    h("div", { class: "row" },
      h("button", { class: "btn primary", disabled: !lv.claves_configuradas || lv.modo === "demo", onclick: async () => { if (await confirmModal("Activar inversión automática en la cuenta de práctica", h("p", {}, `Cripto-Sim comprará y venderá solo en ${lv.exchange_nombre}: ${ed["live.order_usdt"]} USDT por compra, en ${ed["live.demo_symbols"].join(", ")}, siguiendo las decisiones spot del modelo. Es dinero de práctica.`), { okText: "Activar", danger: false })) act(() => post("/api/live/mode", { modo: "demo" }), "Inversión automática ACTIVA"); } }, "Activar inversión automática"),
      h("button", { class: "btn warn", disabled: !lv.claves_configuradas || lv.modo === "ensayo", onclick: () => act(() => post("/api/live/mode", { modo: "ensayo" }), "Modo ensayo activo") }, "Modo ensayo"),
      h("button", { class: "btn", disabled: !lv.claves_configuradas, onclick: () => act(() => post("/api/live/check"), "Cuenta verificada") }, "Verificar cuenta"),
      h("button", { class: "btn danger", disabled: lv.modo === "off", onclick: () => act(() => post("/api/live/mode", { modo: "off" }), "Cuenta apagada") }, "Apagar")),
    h("div", { class: "divider" }),
    h("div", { class: "grid g2" },
      h("div", { class: "stack tight" }, h("div", { class: "row between" }, h("span", { class: "muted" }, "Comprometido ahora"), h("b", { class: "tnum" }, `${num(lv.comprometido, 2)} / ${num(lim.tope_comprometido, 0)} USDT`)), meter(used, "gold")),
      h("div", { class: "stack tight" }, h("div", { class: "row between" }, h("span", { class: "muted" }, "Comprado hoy (UTC)"), h("b", { class: "tnum" }, `${num(lv.comprado_hoy, 2)} / ${num(lim.tope_diario, 0)} USDT`)), meter(usedDay, "gold"))),
    h("div", { class: "statline" }, h("span", {}, "Claves ", h("b", {}, lv.claves_configuradas ? "configuradas (nunca se muestran)" : "no configuradas")), h("span", {}, "Archivo ", h("b", { class: "mono" }, lv.archivo_claves)),
      chk ? h("span", {}, "Verificada ", h("b", {}, ago(chk.verificado))) : null, chk ? h("span", {}, "Saldos ", h("b", {}, saldos)) : null),
    h("p", { class: "faint" }, "Apagar detiene nuevas órdenes; lo ya comprado queda en la cuenta. La simulación local sigue igual. Nunca se solicita recarga de fondos y no existe modo de dinero real."));
  return h("div", { class: "stack" },
    h("div", { class: "callout info" }, h("b", {}, lv.exchange_nombre + ". "), lv.aviso),
    h("div", { class: "grid hero" }, balanceHero(xs, lv), controls),
    exchangeKpis(xs, lv),
    h("div", { class: "grid g2" }, cardX({ title: "Estadísticas por activo", ico: "layers" }, perAssetBlock(xs)),
      cardX({ title: "Composición y motivos de salida", ico: "target" },
        table([{ l: "Moneda", f: (r) => h("span", { class: "row" }, coin(r.a), r.a) }, { l: "Cantidad", num: 1, f: (r) => num(r.cantidad, 6) }, { l: "Precio", num: 1, f: (r) => px(r.precio) }, { l: "Valor USDT", num: 1, f: (r) => num(r.valor_usdt, 2) }], mon, "Todo el saldo está en USDT."),
        h("h4", {}, "Salidas por motivo"), hbars(Object.entries(xs.salidas_por_motivo || {}).map(([m, n]) => ({ n: REASONS[m] || m, v: n, color: "#a78bfa" })), (v) => num(v, 0)))),
    cardX({ title: "Límites de la cuenta de práctica", ico: "shield" }, form, h("div", { class: "row end" }, h("button", { class: "btn primary", onclick: saveLim }, "Guardar límites")),
      h("p", { class: "faint" }, `Total comprado ${usd(lv.total_comprado)} · total vendido ${usd(lv.total_vendido)}`)),
    cardX({ title: "Operaciones cerradas en Binance", ico: "list", sub: `${lv.operaciones_cerradas} cerradas · ${lv.ganadoras} ganadoras` },
      table([{ l: "Posición", k: "position_id" }, { l: "Activo", f: (r) => h("span", { class: "row" }, coin(r.symbol), r.symbol) }, { l: "Compra", f: (r) => tshort(r.t0) }, { l: "Venta", f: (r) => tshort(r.t1) }, { l: "Invertido", num: 1, f: (r) => num(r.compra, 4) }, { l: "Recibido", num: 1, f: (r) => num(r.venta, 4) }, { l: "Resultado", num: 1, f: (r) => signed(r.venta - r.compra, 4) }, { l: "%", num: 1, f: (r) => signed((r.venta / r.compra - 1) * 100, 3, " %") }], lv.cerradas, "Aún no hay operaciones cerradas en el exchange.")),
    cardX({ title: "Órdenes enviadas", ico: "file" }, table([{ l: "Fecha", f: (r) => ts(r.created_at) }, { l: "Modo", k: "mode" }, { l: "Símbolo", k: "symbol" }, { l: "Lado", f: (r) => badge(r.side === "BUY" ? "compra" : "venta", r.side === "BUY" ? "ok" : "bad") }, { l: "USDT", num: 1, f: (r) => num(r.quote_filled ?? r.quote_qty, 4) }, { l: "Cantidad", num: 1, f: (r) => px(r.executed_qty ?? r.qty) }, { l: "Estado", f: (r) => badge(r.status, r.status === "ejecutada" || r.status === "ensayo_ok" ? "ok" : r.status === "descartada" || r.status === "polvo" ? "warn" : "bad") }, { wrap: 1, l: "Detalle", f: (r) => { try { const d = JSON.parse(r.detail); return Array.isArray(d) ? d.join(" · ") : JSON.stringify(d); } catch (e) { return r.detail; } } }], lv.ordenes, "Sin órdenes enviadas.")));
};

// ================================================================== Mercado
VIEWS.mercado = async () => {
  const st = S.status; const syms = st.recopilacion.simbolos; const m = S.market.m;
  const symbols = Object.keys(m === "spot" ? st.bloqueos.spot.por_simbolo : st.bloqueos.futures.por_simbolo); if (!S.market.s || !symbols.includes(S.market.s)) S.market.s = symbols[0];
  const d = await api(`/api/market?market=${m}&symbol=${encodeURIComponent(S.market.s)}&n=300`);
  const seg = (vals, cur, on) => h("div", { class: "seg" }, vals.map(([v, l]) => h("button", { class: v === cur ? "active" : "", onclick: () => on(v) }, l)));
  const q = d.cotizacion_memoria || d.ultima_cotizacion_disco; const canv = h("canvas", { class: "chart lg" });
  const inst = d.instrumento ? JSON.parse(d.instrumento.data) : null;
  const info = syms.find((x) => x.mercado === m && x.simbolo === S.market.s);
  const spread = q ? (q.ask - q.bid) / ((q.ask + q.bid) / 2) * 10000 : null;
  const v = d.velas; const last = v[v.length - 1]; const day = v.length > 288 ? v[v.length - 289] : v[0];
  const chg = last && day ? (last.close / day.close - 1) * 100 : null;
  const tb = v.slice(-12).filter((b) => b.taker_buy !== null && b.volume > 0); const press = tb.length ? tb.reduce((a, b) => a + b.taker_buy, 0) / tb.reduce((a, b) => a + b.volume, 0) : null;
  const sig = d.ultima_senal; const det = (sig && sig.details) || {};
  const sigBlock = sig ? h("div", { class: "stack tight" },
    h("div", { class: "row" }, badge(sig.direction === "long" ? "LARGO" : sig.direction === "short" ? "CORTO" : "SIN ENTRADA", sig.direction === "long" ? "ok" : sig.direction === "short" ? "bad" : ""), h("b", {}, sig.policy + (sig.model_version ? ` v${sig.model_version}` : "")), h("span", { class: "muted" }, "vela " + tshort(sig.bar_time))),
    isNum(det.p_sube) ? h("div", { class: "stack tight" }, probRow("P(sube)", det.p_sube, "up", det.umbral_entrada), probRow("P(baja)", det.p_baja, "down", det.umbral_entrada), h("p", { class: "faint" }, `Evento: ${det.evento || ""} · umbral ${pct(det.umbral_entrada * 100, 0)} · margen mínimo ${pct(det.margen_minimo * 100, 0)}`)) : null,
    table([{ wrap: 1, l: "Detalle", k: "k" }, { l: "Valor", f: (r) => r.v }], Object.entries(det).filter(([k]) => !["p_sube", "p_baja"].includes(k)).map(([k, val]) => ({ k, v: typeof val === "number" ? px(val) : String(val) })))) : h("div", { class: "empty" }, "Aún no hay señales para este símbolo.");
  const node = h("div", { class: "stack" },
    h("div", { class: "row" }, seg([["spot", "Spot"], ["futures", "Futuros perpetuos"]], m, (x) => { S.market.m = x; S.market.s = null; render(); }), seg(symbols.map((s) => [s, s]), S.market.s, (x) => { S.market.s = x; render(); }), h("span", { class: "spacer" }), h("span", { class: "muted" }, `Intervalo ${d.intervalo} · Binance`)),
    h("div", { class: "grid g5" },
      kpi("Último precio", last ? px(q ? (q.bid + q.ask) / 2 : last.close) : "—", h("span", {}, delta(chg, 2), " 24 h")),
      kpi("Bid / Ask", q ? `${px(q.bid)} / ${px(q.ask)}` : "—", isNum(spread) ? `Spread ${num(spread, 2)} pb` : ""),
      kpi(m === "futures" ? "Precio de marca · funding" : "Presión compradora (1 h)", m === "futures" ? (q && q.mark ? px(q.mark) : "—") : pct(isNum(press) ? press * 100 : null, 1),
        m === "futures" ? (q && isNum(q.funding_rate) ? `Funding ${num(q.funding_rate * 100, 4)} %` : "") : "volumen comprado agresivamente / total", m === "spot" && isNum(press) ? meter(press, press >= 0.5 ? "up" : "down", 0.5) : null),
      kpi("Operaciones por vela", last && last.trades ? num(last.trades, 0) : "—", last ? `volumen ${num(last.volume, 3)}` : ""),
      kpi("Edad de los datos", info && isNum(info.edad_s) ? `${num(info.edad_s, 0)} s` : "—", info ? (info.caducado ? h("span", { class: "neg" }, "caducados") : h("span", { class: "pos" }, "al día")) : "")),
    cardX({ title: `${S.market.s} · ${m === "spot" ? "spot" : "futuros"}`, ico: "candles", sub: "verde/rojo vivos = en vivo · apagados = histórico · ámbar = recuperadas" }, canv),
    h("div", { class: "grid g2" }, cardX({ title: "Última señal", ico: "target" }, sigBlock),
      cardX({ title: "Reglas del instrumento (Binance)", ico: "shield" }, inst ? table([{ l: "Campo", k: "k" }, { l: "Valor", f: (r) => r.v }], Object.entries(inst).filter(([k]) => k !== "raw_keys").map(([k, val]) => ({ k, v: typeof val === "number" ? String(val) : String(val) }))) : h("div", { class: "empty" }, "Sin reglas descargadas; se obtienen al recopilar."))));
  later(() => candleChart(canv, v.slice(-200)));
  return node;
};

// ================================================================== Operaciones
VIEWS.operaciones = async () => {
  const tabs = [["abiertas", "Posiciones abiertas"], ["cerradas", "Historial"], ["ordenes", "Órdenes"], ["ejecuciones", "Ejecuciones"], ["decisiones", "Decisiones"], ["senales", "Señales"], ["libro", "Libro contable"]];
  const t = S.opsTab; let body;
  if (t === "abiertas") body = positionsTable(await api("/api/positions?status=open"), true);
  else if (t === "cerradas") body = positionsTable(await api("/api/positions?status=closed&limit=300"), false);
  else if (t === "ordenes") body = table([{ l: "#", k: "id" }, { l: "Fecha", f: (r) => ts(r.created_at) }, { l: "Mercado", f: (r) => `${r.market} ${r.symbol}` }, { l: "Lado", k: "side" }, { l: "Intención", k: "intent" }, { l: "Cantidad", num: 1, f: (r) => px(r.qty) }, { l: "Precio ref.", num: 1, f: (r) => px(r.ref_price) }, { l: "Estado", k: "status" }, { wrap: 1, l: "Motivo", f: (r) => h("span", {}, r.reason, r.reconstructed ? badge("reconstrucción", "warn") : null) }, { l: "Posición", k: "position_id" }], await api("/api/orders?limit=300"));
  else if (t === "ejecuciones") body = table([{ l: "#", k: "id" }, { l: "Fecha", f: (r) => ts(r.ts) }, { l: "Mercado", f: (r) => `${r.market} ${r.symbol}` }, { l: "Lado", k: "side" }, { l: "Precio", num: 1, f: (r) => px(r.price) }, { l: "Cantidad", num: 1, f: (r) => px(r.qty) }, { l: "Nominal", num: 1, f: (r) => num(r.notional, 4) }, { l: "Comisión", num: 1, f: (r) => num(r.fee, 6) }, { l: "Spread", num: 1, f: (r) => num(r.spread_cost, 6) }, { l: "Desliz.", num: 1, f: (r) => num(r.slippage_cost, 6) }, { wrap: 1, l: "Nota", f: (r) => r.note }], await api("/api/fills?limit=300"));
  else if (t === "decisiones") body = table([{ l: "Fecha", f: (r) => ts(r.created_at) }, { l: "Vela", f: (r) => tshort(r.bar_time) }, { l: "Mercado", f: (r) => `${r.market} ${r.symbol}` }, { l: "Política", k: "policy" }, { l: "Tipo", k: "kind" },
    { l: "Acción", f: (r) => badge(r.action, r.action === "entrar" ? "ok" : r.action === "descartar" ? "warn" : r.action === "cerrar" ? "info" : "") },
    { wrap: 1, l: "Motivos", f: (r) => h("span", {}, (Array.isArray(r.reasons) ? r.reasons : [r.reasons]).join(" · "), r.reconstructed ? badge("reconstrucción", "warn") : null) }], await api("/api/decisions?limit=400"));
  else if (t === "senales") body = table([{ l: "Vela", f: (r) => tshort(r.bar_time) }, { l: "Mercado", f: (r) => `${r.market} ${r.symbol}` }, { l: "Política", f: (r) => r.policy + (r.model_version ? ` v${r.model_version}` : "") }, { l: "Dirección", f: (r) => badge(r.direction, r.direction === "long" ? "ok" : r.direction === "short" ? "bad" : "") }, { l: "Fuerza", num: 1, f: (r) => num(r.strength, 3) }, { wrap: 1, l: "Detalles", f: (r) => Object.entries(r.details || {}).map(([k, val]) => `${k}: ${typeof val === "number" ? px(val) : val}`).join(" · ") }], await api("/api/signals?limit=300"));
  else body = table([{ l: "#", k: "id" }, { l: "Fecha", f: (r) => ts(r.ts) }, { l: "Cuenta", k: "account" }, { l: "Concepto", k: "kind" }, { l: "Importe", num: 1, f: (r) => signed(r.amount, 6) }, { l: "Saldo", num: 1, f: (r) => num(r.balance_after, 6) }, { l: "Ref.", k: "ref" }, { l: "Época", k: "epoch" }], await api("/api/ledger?limit=400"));
  return h("div", { class: "stack" }, h("div", { class: "seg" }, tabs.map(([k, l]) => h("button", { class: k === t ? "active" : "", onclick: () => { S.opsTab = k; render(); } }, l))), card(null, body));
};

// ================================================================== Modelos ML
function metricRow(name, m) { return { n: name, ll: m.log_loss_medio, bu: m.sube.brier, bd: m.baja.brier, au: m.sube.auc, ad: m.baja.auc, eu: m.sube.ece, pu: m.sube.prevalencia, pd: m.baja.prevalencia }; }
function metricTable(block) {
  return table([{ l: "", k: "n" }, { l: "Log-loss", num: 1, f: (r) => num(r.ll, 5) }, { l: "Brier ↑", num: 1, f: (r) => num(r.bu, 4) }, { l: "Brier ↓", num: 1, f: (r) => num(r.bd, 4) }, { l: "AUC ↑", num: 1, f: (r) => num(r.au, 3) }, { l: "AUC ↓", num: 1, f: (r) => num(r.ad, 3) }, { l: "ECE ↑", num: 1, f: (r) => num(r.eu, 4) }, { l: "Frec. ↑", num: 1, f: (r) => pct(r.pu * 100, 1) }, { l: "Frec. ↓", num: 1, f: (r) => pct(r.pd * 100, 1) }],
    [metricRow("Modelo elegido", block.modelo), metricRow("Referencia logística", block.logistica), metricRow("Tasa base (constante)", block.tasa_base)]);
}
function zooTable(met) {
  const comp = met.comparacion_modelos; if (!comp) return h("div", { class: "empty" }, "Este modelo se entrenó antes de la competencia de modelos: vuelve a entrenar para ver la comparación.");
  const base = met.prueba.tasa_base.log_loss_medio, bval = met.validacion.tasa_base.log_loss_medio;
  const rows = Object.entries(comp).map(([k, c]) => ({ k, ...c }));
  const ok = rows.filter((r) => r.validacion);
  return h("div", { class: "stack" },
    table([{ l: "Modelo", f: (r) => h("span", { class: "row" }, h("b", {}, r.nombre || MODEL_NAMES[r.k]), r.elegido ? badge("ELEGIDO", "gold") : null, r.omitido ? badge("omitido", "warn") : null) },
      { l: "Log-loss val.", num: 1, f: (r) => r.validacion ? num(r.validacion.log_loss_medio, 5) : "—" },
      { l: "Mejora val.", num: 1, f: (r) => r.validacion ? signed((1 - r.validacion.log_loss_medio / bval) * 100, 2, " %") : "—" },
      { l: "Log-loss prueba", num: 1, f: (r) => r.prueba ? num(r.prueba.log_loss_medio, 5) : "—" },
      { l: "Mejora prueba", num: 1, f: (r) => r.prueba ? signed((1 - r.prueba.log_loss_medio / base) * 100, 2, " %") : "—" },
      { l: "AUC ↑ / ↓", num: 1, f: (r) => r.prueba ? `${num(r.prueba.sube.auc, 3)} / ${num(r.prueba.baja.auc, 3)}` : "—" },
      { l: "Simulado prueba", num: 1, f: (r) => r.trading_prueba ? signed(r.trading_prueba.resultado_neto_usdt, 3) : "—" },
      { l: "Ops · aciertos", num: 1, f: (r) => r.trading_prueba ? `${r.trading_prueba.operaciones} · ${num(r.trading_prueba.aciertos_pct, 0)} %` : "—" },
      { l: "Umbral", num: 1, f: (r) => r.politica && isNum(r.politica.p_enter) ? `${r.politica.p_enter} / ${r.politica.p_margin}` : "—" },
      { l: "Tamaño", num: 1, f: (r) => r.parametros ? `${num(r.parametros, 0)} parám.` : r.k === "bosque_aleatorio" ? "árboles" : r.k === "gradient_boosting" ? "boosting" : "—" },
      { l: "Tiempo", num: 1, f: (r) => isNum(r.segundos) ? `${num(r.segundos, 1)} s` : (r.omitido || "—") }], rows, "—", (r) => r.elegido ? "chosen" : null),
    h("div", { class: "grid g2" },
      h("div", {}, h("h4", {}, "Mejora de log-loss sobre la tasa base · prueba reservada"), hbars(ok.map((r) => ({ n: r.nombre, v: (1 - r.prueba.log_loss_medio / base) * 100, color: r.elegido ? "#f3ba2f" : "#38bdf8" })), (v) => `${num(v, 2)} %`)),
      h("div", {}, h("h4", {}, "Resultado simulado con costos · prueba reservada (USDT)"), hbars(ok.filter((r) => r.trading_prueba).map((r) => ({ n: r.nombre, v: r.trading_prueba.resultado_neto_usdt, color: r.trading_prueba.resultado_neto_usdt >= 0 ? "#16c784" : "#ea3943" })), (v) => `${v >= 0 ? "+" : ""}${num(v, 3)}`))),
    h("p", { class: "faint" }, "El modelo se elige SOLO con validación (menor log-loss); la prueba reservada no participa en ninguna elección. Umbral = probabilidad mínima / margen sube−baja, ajustados en validación con simulación con costos."));
}
function importanceBlock(met, n = 16) {
  const imp = met.importancia_variables; if (!imp) return h("div", { class: "empty" }, "Sin importancia de variables (modelo anterior a la versión 2).");
  const fam = met.importancia_familias || {};
  return h("div", { class: "grid g2" },
    h("div", {}, h("h4", {}, `Variables más importantes (top ${n})`), hbars(imp.slice(0, n).map((d) => ({ n: d.variable, v: d.aumento_log_loss, cls: "fam-" + d.familia, title: FAM_NAMES[d.familia] })), (v) => num(v, 4)),
      h("div", { class: "legend" }, Object.keys(FAM_NAMES).filter((k) => k !== "otra").map((k) => h("span", { class: "fam-" + k }, FAM_NAMES[k])))),
    h("div", {}, h("h4", {}, "Importancia por familia"), hbars(Object.entries(fam).map(([k, v]) => ({ n: FAM_NAMES[k] || k, v, cls: "fam-" + k })), (v) => num(v, 4)),
      h("p", { class: "faint" }, "Importancia por permutación en validación: cuánto empeora la log-loss del modelo elegido al barajar cada variable. Valores ≤ 0 indican que la variable no aporta.")));
}
VIEWS.modelo = async () => {
  const [models, preds, settings] = await Promise.all([api("/api/models"), api("/api/predictions?limit=150"), api("/api/settings")]);
  const ed = settings.editables; const st = S.status;
  const polSel = (m) => h("select", { onchange: (e) => act(() => post("/api/settings", { [`strategy.policy_${m}`]: e.target.value }), "Política actualizada") },
    h("option", { value: "rules", selected: ed[`strategy.policy_${m}`] === "rules" }, "Estrategia de reglas"), h("option", { value: "neural", selected: ed[`strategy.policy_${m}`] === "neural" }, "Modelo de machine learning activo"));
  const pol = h("div", { class: "grid g2" }, ["spot", "futures"].map((m) => { const p = st.politicas[m];
    return cardX({ title: m === "spot" ? "Política spot" : "Política futuros", ico: "target", right: p.modelo_activo ? badge(`modelo activo v${p.modelo_activo}`, "ok") : badge("sin modelo activo", "warn") },
      h("label", {}, "Quién decide", polSel(m)), p.preparada ? h("p", { class: "pos" }, "Decide: " + p.decide) : h("div", { class: "callout bad" }, p.motivo)); }));
  if (!models.length) return h("div", { class: "stack" }, pol, h("div", { class: "callout" }, "Aún no hay modelos. Al iniciar con datos de Binance se descargan históricos y se entrenan automáticamente; también puedes entrenar en Laboratorio."));
  const act0 = models.find((x) => x.status === "active");
  if (!S.modelSel || !models.some((x) => x.id === S.modelSel)) S.modelSel = (act0 || models[0]).id;
  const r = await api(`/api/models/${S.modelSel}`); const met = r.metrics, di = r.data_info, c = r.config;
  const msel = h("select", { onchange: (e) => { S.modelSel = Number(e.target.value); render(); } }, models.map((x) => h("option", { value: x.id, selected: x.id === S.modelSel }, `v${x.id} · ${x.scope} · ${({ active: "activo", candidate: "candidato", retired: "retirado", rejected: "descartado" })[x.status] || x.status}`)));
  const desc = met.modelo_descripcion || { nombre: MODEL_NAMES[c.arquitectura_elegida] || "Red neuronal" };
  const te = met.prueba; const imp = (1 - te.modelo.log_loss_medio / te.tasa_base.log_loss_medio) * 100;
  const tp = met.trading_prueba;
  const canv = h("canvas", { class: "chart sm" });
  const evalHolder = h("div", {});
  const head = h("div", { class: "grid g5" },
    kpi("Modelo elegido", h("span", { class: "gold txt" }, desc.nombre), desc.capas ? `${desc.capas.join(" → ")} · ${desc.redes || 1} red(es) · ${num(desc.parametros, 0)} parámetros` : (desc.estimador || "")),
    kpi("Mejora sobre la tasa base", signed(imp, 2, " %"), "log-loss en prueba reservada"),
    kpi("AUC sube / baja", `${num(te.modelo.sube.auc, 3)} / ${num(te.modelo.baja.auc, 3)}`, "0,5 = azar · 1 = perfecto"),
    kpi("Simulado en prueba", tp && tp.disponible ? signed(tp.neuronal.resultado_neto_usdt, 3, " USDT") : "—", tp && tp.disponible ? `${tp.neuronal.operaciones} ops · reglas ${num(tp.reglas.resultado_neto_usdt, 3)} · B&H ${pct(tp.reglas.referencia_comprar_y_mantener_pct, 2)}` : ""),
    kpi("Muestras", met.muestras ? `${num(met.muestras.entrenamiento, 0)} / ${num(met.muestras.validacion, 0)} / ${num(met.muestras.prueba, 0)}` : "—", `entren. / valid. / prueba · ${c.feature_names.length} variables`));
  const mtable = table([
    { l: "Versión", f: (x) => h("b", {}, `v${x.id}`) }, { l: "Ámbito", k: "scope" }, { l: "Estado", f: (x) => badge({ active: "activo", candidate: "candidato", retired: "retirado", rejected: "descartado" }[x.status] || x.status, x.status === "active" ? "ok" : x.status === "candidate" ? "info" : "") },
    { l: "Modelo", f: (x) => MODEL_NAMES[(x.config || {}).arquitectura_elegida] || "Red multicapa" },
    { l: "Creado", f: (x) => tshort(x.created_at) },
    { l: "Log-loss prueba (modelo / base)", num: 1, f: (x) => x.metrics && x.metrics.prueba ? `${num(x.metrics.prueba.modelo.log_loss_medio, 4)} / ${num(x.metrics.prueba.tasa_base.log_loss_medio, 4)}` : "—" },
    { l: "Simulado prueba", num: 1, f: (x) => x.metrics && x.metrics.trading_prueba && x.metrics.trading_prueba.disponible ? signed(x.metrics.trading_prueba.neuronal.resultado_neto_usdt, 3) : "—" },
    { l: "", f: (x) => h("div", { class: "row" },
      h("button", { class: "btn sm", onclick: () => { S.modelSel = x.id; render(); } }, "Ver"),
      x.status === "candidate" ? h("button", { class: "btn sm primary", onclick: () => evalModel(x.id, evalHolder) }, "Evaluar / promover") : null,
      x.status === "retired" ? h("button", { class: "btn sm warn", onclick: async () => { if (await confirmModal(`Volver a v${x.id}`, h("p", {}, "La versión vigente pasará a retirada y v" + x.id + " será la activa de su ámbito."), { okText: "Activar", danger: false })) act(() => post(`/api/models/${x.id}/activate`), "Versión reactivada"); } }, "Volver a esta versión") : null,
      x.status === "candidate" ? h("button", { class: "btn sm", onclick: () => act(() => post(`/api/models/${x.id}/reject`), "Candidato descartado") }, "Descartar") : null) }], models, "—", (x) => x.id === S.modelSel ? "chosen" : null);
  const pr = preds.registradas_en_vivo;
  const ptab = table([{ l: "Vela", f: (x) => tshort(x.bar_time) }, { l: "Mercado", f: (x) => `${x.market} ${x.symbol}` }, { l: "Modelo", f: (x) => `v${x.model_version}` }, { l: "P(sube)", num: 1, f: (x) => pct(x.p_up * 100, 1) }, { l: "P(baja)", num: 1, f: (x) => pct(x.p_down * 100, 1) }, { l: "Evento", f: (x) => `${x.horizon_bars} velas, ±${num(x.threshold * 100, 2)}%` },
    { l: "Resultado real", f: (x) => x.resolved_at ? (x.outcome_up < 0 ? badge("no evaluable (hueco)", "warn") : h("span", {}, badge(x.outcome_up ? "subió" : "no subió", x.outcome_up ? "ok" : ""), " ", badge(x.outcome_down ? "bajó" : "no bajó", x.outcome_down ? "bad" : ""))) : badge("pendiente") }], pr, "Sin predicciones en vivo. Aparecen cuando la política del modelo está activa y llegan velas nuevas.");
  const summ = table([{ l: "Modelo", f: (x) => `v${x.model_version}` }, { l: "Resueltas", num: 1, k: "n" }, { l: "P(sube) media", num: 1, f: (x) => pct(x.pu * 100, 1) }, { l: "Frecuencia real sube", num: 1, f: (x) => pct(x.yu * 100, 1) }, { l: "P(baja) media", num: 1, f: (x) => pct(x.pd * 100, 1) }, { l: "Frecuencia real baja", num: 1, f: (x) => pct(x.yd * 100, 1) }], preds.resumen_resueltas, "Sin predicciones resueltas todavía.");
  const polc = c.politica || {};
  later(() => { const hist = met.entrenamiento.historial || [], hl = met.entrenamiento.historial_logistica || [];
    plot(canv, [{ name: "Red: entrenamiento", color: "#38bdf8", pts: hist.map((p) => [p.epoca, p.perdida_entrenamiento]) }, { name: "Red: validación", color: "#f3ba2f", pts: hist.map((p) => [p.epoca, p.perdida_validacion]) },
      { name: "Logística: validación", color: "#a78bfa", dash: [4, 4], pts: hl.map((p) => [p.epoca, p.perdida_validacion]) }], { yFmt: (v) => num(v, 4), xFmt: (v) => `época ${num(v, 0)}` }); });
  return h("div", { class: "stack" }, pol,
    h("div", { class: "row" }, h("label", {}, "Modelo a analizar", msel), h("span", { class: "spacer" }), badge(`${c.horizon_bars} velas · ±${num(c.event_threshold * 100, 2)} %`, "info"), badge(`datos ${di.hash}`, "")),
    head,
    cardX({ title: "Competencia de modelos", ico: "layers", sub: "mismos datos, mismas variables, mismo evento" }, zooTable(met)),
    cardX({ title: "¿En qué se fija el modelo?", ico: "brain" }, importanceBlock(met)),
    h("div", { class: "grid g2" },
      cardX({ title: "Curvas de entrenamiento", ico: "trend", sub: "early stopping con validación" }, canv),
      cardX({ title: "Política de entrada ajustada", ico: "target" },
        h("div", { class: "statline" }, h("span", {}, "P mínima ", h("b", {}, polc.p_enter ?? "—")), h("span", {}, "Margen sube−baja ", h("b", {}, polc.p_margin ?? "—")), h("span", {}, "Neto validación ", h("b", {}, isNum(polc.neto_validacion) ? num(polc.neto_validacion, 3) : "—")), h("span", {}, "Ops validación ", h("b", {}, polc.ops_validacion ?? "—"))),
        h("p", { class: "muted" }, polc.origen ? `${polc.origen}${polc.nota ? " · " + polc.nota : ""}` : ""),
        tp && tp.disponible ? h("div", {}, h("h4", {}, "Simulación con costos en la prueba reservada"),
          table([{ l: "", k: "n" }, { l: "Ops", num: 1, k: "operaciones" }, { l: "Neto USDT", num: 1, f: (x) => signed(x.resultado_neto_usdt, 4) }, { l: "Aciertos", num: 1, f: (x) => pct(x.aciertos_pct, 1) }, { l: "Factor benef.", num: 1, f: (x) => num(x.factor_beneficio, 2) }, { l: "Máx. caída", num: 1, f: (x) => pct(x.max_drawdown_pct, 2) }],
            [{ n: "Modelo", ...tp.neuronal }, { n: "Reglas", ...tp.reglas }])) : null)),
    cardX({ title: "Métricas de probabilidad", ico: "file", sub: `cortes: entrenamiento hasta ${tshort(di.corte_entrenamiento)} · prueba desde ${tshort(di.corte_prueba)} · embargo ${di.embargo_velas} velas` },
      h("h4", {}, "Validación (selección, early stopping y calibración)"), metricTable(met.validacion), h("h4", {}, "Prueba reservada (no ajusta nada)"), metricTable(met.prueba)),
    cardX({ title: "Versiones", ico: "list" }, mtable), evalHolder,
    h("div", { class: "grid g2" }, cardX({ title: "Predicciones registradas en vivo", ico: "bolt", sub: preds.nota }, ptab), cardX({ title: "Calibración en vivo", ico: "target", sub: "predicciones ya resueltas" }, summ)),
    h("div", { class: "callout info" }, "Los modelos estiman dos eventos: que el cierre dentro de H velas supere +umbral (sube) o quede por debajo de −umbral (baja). Una mejor log-loss no garantiza rentabilidad: revisa siempre la simulación con costos."));
};

async function evalModel(id, target) {
  let ev; try { ev = await api(`/api/models/${id}/evaluation`); } catch (e) { return toast(e.message, true); }
  target.replaceChildren(cardX({ title: `Evaluación del candidato v${id}`, ico: "shield", right: badge(ev.promovible ? "promovible" : "no promovible", ev.promovible ? "ok" : "bad") },
    h("div", { class: "stack tight" }, ev.criterios.map((c) => h("div", { class: "row" }, badge(c.ok ? "cumple" : "no cumple", c.ok ? "ok" : "bad"), h("b", {}, c.id), h("span", { class: "muted" }, c.texto)))),
    h("div", { class: "callout " + (ev.promovible ? "good" : "") }, ev.conclusion), h("p", { class: "faint" }, ev.nota),
    h("div", { class: "row" }, h("button", { class: "btn primary", disabled: !ev.promovible, onclick: async () => { if (await confirmModal(`Promover v${id}`, h("p", {}, "Pasará a ser el modelo activo de su ámbito. La versión anterior queda retirada y se puede volver a ella."), { okText: "Promover", danger: false })) act(() => post(`/api/models/${id}/promote`), "Modelo promovido"); } }, "Promover a activo"))));
  target.scrollIntoView({ behavior: "smooth" });
}

// ================================================================== Laboratorio
const JOB_NAMES = { history: "descarga histórica", train: "entrenamiento", backtest: "simulación histórica", research: "investigación walk-forward" };
function jobsTable(jobs) {
  return table([{ l: "#", k: "id" }, { l: "Tipo", f: (r) => JOB_NAMES[r.kind] || r.kind }, { l: "Creado", f: (r) => tshort(r.created_at) }, { l: "Estado", f: (r) => badge(r.status, r.status === "terminado" ? "ok" : r.status === "fallido" || r.status === "interrumpido" ? "bad" : "info") },
    { wrap: 1, l: "Progreso / resultado", f: (r) => r.error ? h("span", { class: "neg" }, String(r.error).split("\n")[0]) : r.result ? JSON.stringify(r.result).slice(0, 200) : (r.progress || "") }], jobs, "Sin trabajos.");
}
VIEWS.laboratorio = async (auto) => {
  const [jobs, bts, models] = await Promise.all([api("/api/jobs?limit=30"), api("/api/backtests?limit=30"), api("/api/models")]);
  if (auto) { const holder = $("jobsHolder"); if (holder) { holder.replaceChildren(jobsTable(jobs)); const bh = $("btHolder"); if (bh) bh.replaceChildren(btTable(bts)); } return null; }
  const settings = (await api("/api/settings")).editables;
  const days = h("input", { type: "number", min: 1, max: 365, value: settings["collector.history_days"] });
  const hm = h("select", {}, h("option", { value: "both" }, "Spot y futuros"), h("option", { value: "spot" }, "Solo spot"), h("option", { value: "futures" }, "Solo futuros"));
  const scopes = ["spot", "futures", ...Object.keys(S.status.bloqueos.spot.por_simbolo).map((s) => "spot:" + s), ...Object.keys(S.status.bloqueos.futures.por_simbolo).map((s) => "futures:" + s)];
  const scope = h("select", {}, scopes.map((s) => h("option", { value: s }, s)));
  const bm = h("select", {}, h("option", { value: "spot" }, "Spot"), h("option", { value: "futures" }, "Futuros"));
  const bp = h("select", {}, h("option", { value: "rules" }, "Estrategia de reglas"), h("option", { value: "neural" }, "Modelo de ML"));
  const bmod = h("select", {}, h("option", { value: "" }, "Activo del mercado"), models.map((m) => h("option", { value: m.id }, `v${m.id} · ${m.scope} · ${m.status}`)));
  const bs = h("input", { type: "datetime-local" }), be = h("input", { type: "datetime-local" });
  const toMs = (i) => i.value ? new Date(i.value).getTime() : null;
  return h("div", { class: "stack" },
    h("div", { class: "callout info" }, "Los trabajos corren en segundo plano, uno a la vez; la recopilación continúa. Cada entrenamiento compite entre 4 modelos (logística, red profunda, bosque aleatorio y gradient boosting) y elige en validación."),
    h("div", { class: "grid g3" },
      cardX({ title: "Descargar históricos", ico: "download" }, h("p", { class: "muted" }, "Velas de Binance con operaciones y volumen comprador. Se reutiliza lo que ya está en disco."), h("div", { class: "form" }, h("label", {}, "Días", days), h("label", {}, "Mercados", hm)),
        h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => act(() => post("/api/jobs/history", { days: Number(days.value), markets: hm.value === "both" ? ["spot", "futures"] : [hm.value] }), "Descarga en cola") }, "Descargar"))),
      cardX({ title: "Entrenar candidato", ico: "brain" }, h("p", { class: "muted" }, "Usa todas las velas acumuladas. Queda como candidato: no reemplaza al activo salvo que cumpla C1–C5 (y la promoción automática esté activada)."), h("label", {}, "Ámbito", scope),
        h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => act(() => post("/api/jobs/train", { scope: scope.value }), "Entrenamiento en cola") }, "Entrenar"),
          h("button", { class: "btn", onclick: () => act(() => post("/api/jobs/research", {}), "Investigación en cola") }, "Investigación walk-forward"))),
      cardX({ title: "Simulación histórica", ico: "trend" }, h("div", { class: "form" }, h("label", {}, "Mercado", bm), h("label", {}, "Política", bp), h("label", {}, "Modelo", bmod), h("label", {}, "Inicio (vacío = todo)", bs), h("label", {}, "Fin", be)),
        h("div", { class: "row" }, h("button", { class: "btn primary", onclick: () => act(() => post("/api/jobs/backtest", { market: bm.value, policy: bp.value, model_id: bmod.value ? Number(bmod.value) : null, start: toMs(bs), end: toMs(be) }), "Simulación en cola") }, "Simular")),
        h("p", { class: "faint" }, "Con un modelo de ML, el inicio debe ser posterior a los datos usados para ajustarlo."))),
    cardX({ title: "Práctica de Deep Learning (cap. 7–11) y agente de IA", ico: "bolt" },
      h("p", { class: "muted" }, "La práctica del protocolo (MLP, LSTM, referencias, ventanas expansivas, umbrales, indicadores, TE y CSV de entrega) para los 15 activos se ejecuta en la interfaz del agente."),
      h("div", { class: "row" }, h("a", { class: "btn primary", href: "/agente/" }, icon("bolt"), "Abrir el agente de IA"))),
    cardX({ title: "Trabajos", ico: "list" }, h("div", { id: "jobsHolder" }, jobsTable(jobs))), cardX({ title: "Simulaciones históricas", ico: "trend" }, h("div", { id: "btHolder" }, btTable(bts))), h("div", { id: "btDetail" }));
};
function btTable(bts) {
  return table([{ l: "#", k: "id" }, { l: "Creada", f: (r) => tshort(r.created_at) }, { l: "Mercado", k: "market" }, { l: "Política", f: (r) => r.policy + (r.model_version ? ` v${r.model_version}` : "") }, { l: "Periodo", f: (r) => `${tshort(r.start)} → ${tshort(r.end)}` }, { l: "Ops", num: 1, f: (r) => r.summary.operaciones }, { l: "Neto USDT", num: 1, f: (r) => signed(r.summary.resultado_neto_usdt, 4) }, { l: "Máx. caída", num: 1, f: (r) => pct(r.summary.max_drawdown_pct, 2) }, { l: "", f: (r) => h("button", { class: "btn sm", onclick: () => showBt(r.id) }, "Ver") }], bts, "Sin simulaciones históricas.");
}
async function showBt(id) {
  const r = await api(`/api/backtests/${id}`); const s = r.summary; const canv = h("canvas", { class: "chart md" });
  $("btDetail").replaceChildren(cardX({ title: `Simulación histórica #${id} · ${r.market} · ${r.policy}`, ico: "trend" }, h("div", { class: "callout" }, s.aviso),
    h("div", { class: "grid g4" }, kpi("Resultado neto", signed(s.resultado_neto_usdt, 4, " USDT"), pct(s.rentabilidad_pct, 3)), kpi("Operaciones", s.operaciones, `aciertos ${pct(s.aciertos_pct, 1)}`), kpi("Máxima caída", usd(s.max_drawdown_usdt, 4), pct(s.max_drawdown_pct, 2)), kpi("Comprar y mantener", pct(s.referencia_comprar_y_mantener_pct, 2), "referencia del periodo")),
    canv,
    h("div", { class: "grid g3" }, h("div", {}, h("h4", {}, "Costos simulados (USDT)"), hbars(Object.entries(s.costos_usdt || {}).map(([k, v]) => ({ n: k, v, color: "#ea3943" })), (v) => num(v, 4))),
      h("div", {}, h("h4", {}, "Salidas por motivo"), hbars(Object.entries(s.salidas_por_motivo || {}).map(([k, v]) => ({ n: REASONS[k] || k, v, color: "#a78bfa" })), (v) => num(v, 0))),
      h("div", {}, h("h4", {}, "Supuestos"), h("pre", {}, JSON.stringify(r.assumptions, null, 2)))),
    h("h4", {}, "Operaciones (últimas 500)"),
    table([{ l: "Símbolo", k: "simbolo" }, { l: "Lado", k: "lado" }, { l: "Entrada", f: (t) => tshort(t.entrada_t) }, { l: "Salida", f: (t) => tshort(t.salida_t) }, { l: "P. entrada", num: 1, f: (t) => px(t.precio_entrada) }, { l: "P. salida", num: 1, f: (t) => px(t.precio_salida) }, { l: "Motivo", f: (t) => REASONS[t.motivo] || t.motivo }, { l: "Mov.", num: 1, f: (t) => pct(t.price_move_pct, 3) }, { l: "Neto USDT", num: 1, f: (t) => signed(t.pnl_net_usdt, 4) }], (r.trades || []).slice().reverse())));
  later(() => plot(canv, [{ name: "Patrimonio simulado", color: "#38bdf8", fill: true, pts: r.equity_curve }], { yFmt: (v) => num(v, 2) }));
  $("btDetail").scrollIntoView({ behavior: "smooth" });
}

// ================================================================== Datos y errores
VIEWS.datos = async () => {
  const [dq, errs, aud] = await Promise.all([api("/api/data-quality"), api("/api/errors?include_resolved=true"), api("/api/audit?limit=120")]);
  const conn = table([{ l: "Mercado", k: "mercado" }, { l: "Símbolo", k: "simbolo" }, { l: "Estado", f: (r) => badge(r.conectado ? "al día" : "caducado / sin datos", r.conectado ? "ok" : "bad") }, { l: "Último dato correcto", f: (r) => ts(r.ultimo_ok) }, { l: "Edad", num: 1, f: (r) => r.edad_s === null ? "—" : `${num(r.edad_s, 0)} s` }, { l: "Fallos seguidos", num: 1, k: "fallos_seguidos" }, { wrap: 1, l: "Último error", f: (r) => r.ultimo_error || "" }], dq.recopilacion.simbolos, "La recopilación no ha corrido en esta sesión.");
  const src = table([{ l: "Mercado", k: "market" }, { l: "Símbolo", k: "symbol" }, { l: "Origen", f: (r) => badge({ live: "en vivo", historical: "histórico", backfill: "recuperado" }[r.source] || r.source, r.source === "live" ? "ok" : r.source === "backfill" ? "warn" : "") }, { l: "Velas", num: 1, f: (r) => num(r.n, 0) }, { l: "Desde", f: (r) => ts(r.desde) }, { l: "Hasta", f: (r) => ts(r.hasta) }, { l: "Última recepción", f: (r) => ts(r.recibido) }], dq.velas_por_origen);
  const ev = table([{ l: "Fecha", f: (r) => ts(r.ts) }, { l: "Mercado", f: (r) => `${r.market || ""} ${r.symbol || ""}` }, { l: "Evento", f: (r) => badge(r.kind, r.kind === "hueco" || r.kind === "caducado" ? "warn" : r.kind === "recuperado" ? "ok" : "info") }, { wrap: 1, l: "Detalle", f: (r) => typeof r.detail === "object" ? Object.entries(r.detail).map(([k, v]) => `${k}: ${k.match(/desde|hasta|ultimo/) && v > 1e11 ? ts(v) : v}`).join(" · ") : r.detail }], dq.eventos, "Sin eventos de calidad de datos.");
  const er = table([{ l: "Último", f: (r) => ts(r.last_ts) }, { l: "Componente", k: "component" }, { wrap: 1, l: "Mensaje", k: "message" }, { l: "Veces", num: 1, k: "count" }, { l: "Tipo", f: (r) => r.blocking ? badge("bloquea entradas", "bad") : badge("informativo") }, { l: "Estado", f: (r) => r.resolved ? `resuelto: ${r.resolution || ""}` : badge("abierto", "warn") },
    { l: "", f: (r) => r.resolved ? null : h("button", { class: "btn sm", onclick: async () => { if (await confirmModal("Marcar error como resuelto", h("p", {}, r.blocking ? "Este error bloquea nuevas entradas. Márcalo resuelto solo si revisaste la causa; si persiste, volverá a registrarse." : "El error se marcará como resuelto."), { okText: "Marcar resuelto", danger: false })) act(() => post(`/api/errors/${r.id}/resolve`, { nota: "revisado por el usuario" }), "Error resuelto"); } }, "Resolver") }], errs, "Sin errores registrados.");
  const open = errs.filter((e) => !e.resolved).length;
  return h("div", { class: "stack" }, h("div", { class: "grid g4" }, kpi("Fuente de datos", h("span", { class: dq.recopilacion.sintetica ? "neg" : "gold" }, dq.recopilacion.sintetica ? "Sintéticos" : "Binance"), dq.recopilacion.fuente), kpi("Ciclos de recopilación", num(dq.recopilacion.ciclos, 0), "último " + (dq.recopilacion.ultimo_ciclo ? ts(dq.recopilacion.ultimo_ciclo).slice(11) : "—")), kpi("Desfase de reloj", `${num(dq.recopilacion.desfase_reloj_ms, 0)} ms`, "respecto a Binance"), kpi("Errores abiertos", h("span", { class: open ? "warn" : "pos" }, num(open, 0)), `duplicados ignorados ${dq.recopilacion.duplicados_ignorados}`)),
    cardX({ title: "Conexión por símbolo", ico: "bolt" }, conn), cardX({ title: `Velas en disco por origen (${dq.intervalo})`, ico: "database", sub: "los huecos no se rellenan: las ventanas que los cruzan no se usan" }, src),
    cardX({ title: "Eventos de calidad de datos", ico: "list" }, ev), cardX({ title: "Errores", ico: "shield" }, er), cardX({ title: "Auditoría de acciones", ico: "file" }, table([{ l: "Fecha", f: (r) => ts(r.ts) }, { l: "Actor", k: "actor" }, { l: "Acción", k: "action" }, { wrap: 1, l: "Detalle", f: (r) => JSON.stringify(r.detail) }], aud)));
};

// ================================================================== Reporte
VIEWS.reporte = async () => {
  const r = await api("/api/report"); const xs = r.exchange; const cu = r.cuenta; const st = r.estado;
  const dl = (k, l) => h("a", { class: "btn sm", href: `/api/export/${k}.csv`, download: `criptosim_${k}.csv` }, icon("download"), l);
  const models = r.modelos_activos || []; const sim = r.simulacion_cerradas || [];
  const mrow = (name, m) => m ? { n: name, ll: m.log_loss_medio, au: m.sube.auc, ad: m.baja.auc, bu: m.sube.brier } : null;
  const t = xs.total;
  return h("div", { class: "stack report" },
    h("div", { class: "row noprint" }, h("button", { class: "btn primary", onclick: () => window.print() }, icon("file"), "Imprimir / guardar PDF"),
      dl("exchange_ordenes", "Órdenes Binance"), dl("exchange_saldo", "Saldo Binance"), dl("simulacion_posiciones", "Posiciones simuladas"), dl("decisiones", "Decisiones"), dl("predicciones", "Predicciones")),
    h("div", { class: "card glow" }, h("div", { class: "row" }, brandMark(), h("div", {}, h("h2", {}, "Cripto‑Sim · Reporte de resultados"), h("p", { class: "muted" }, `Generado ${ts(r.generado)} · datos de mercado: Binance (públicos) · cuenta: ${cu.exchange_nombre}`))),
      h("div", { class: "divider" }), h("div", { class: "section-title" }, "Arquitectura del sistema"),
      h("div", { class: "flow" }, ["Datos públicos de Binance (velas 5 m, libro, flujo de órdenes)", "30 variables sin filtración temporal", "Competencia de 4 modelos ML (logística, red profunda, bosque, boosting)", "Elección y umbrales en validación", "Control de riesgo y topes", "Orden automática en Binance Spot Testnet", "Gestión de salida (stop, objetivo, tiempo, señal)", "Contabilidad, auditoría y reporte"].map((x, i, a) => [h("span", {}, x), i < a.length - 1 ? h("i", {}, "→") : null])),
      h("p", { class: "muted" }, "El sistema invierte de forma autónoma: recopila datos, reentrena candidatos por lotes, los promueve solo si cumplen criterios definidos (C1–C5) y envía órdenes a la cuenta de práctica sin intervención.")),
    cardX({ title: "Resultados en la cuenta de Binance", ico: "wallet" }, h("div", { class: "grid g4" },
      kpi("Saldo actual", xs.saldo_actual ? usd(xs.saldo_actual.total_usdt) : "—", xs.saldo_inicial ? `inicial ${usd(xs.saldo_inicial.total_usdt)}` : ""), kpi("Cambio desde el inicio", signed(xs.cambio_usdt, 4, " USDT"), pct(xs.cambio_pct, 3)),
      kpi("Inversiones cerradas", num(t.operaciones, 0), `aciertos ${pct(t.aciertos_pct, 1)}`), kpi("Resultado de las operaciones", signed(t.resultado_usdt, 4, " USDT"), "ventas − compras del bot")), perAssetBlock(xs)),
    ...models.map((m) => cardX({ title: `Modelo activo ${m.ambito === "spot" ? "spot" : "futuros"} · v${m.id}`, ico: "brain", sub: (m.descripcion && m.descripcion.nombre) || MODEL_NAMES[m.arquitectura] },
      h("p", {}, `Muestras entrenamiento/validación/prueba ${m.muestras ? `${m.muestras.entrenamiento}/${m.muestras.validacion}/${m.muestras.prueba}` : "—"} · ${m.variables || "—"} variables${m.descripcion && m.descripcion.capas ? ` · capas ${m.descripcion.capas.join("-")}` : ""}`),
      m.politica ? h("p", { class: "muted" }, `Umbrales: P ≥ ${m.politica.p_enter} y margen ≥ ${m.politica.p_margin} (${m.politica.origen}${m.politica.nota ? " · " + m.politica.nota : ""})`) : null,
      m.prueba ? table([{ l: "Prueba reservada", k: "n" }, { l: "Log-loss", num: 1, f: (x) => num(x.ll, 5) }, { l: "AUC sube", num: 1, f: (x) => num(x.au, 3) }, { l: "AUC baja", num: 1, f: (x) => num(x.ad, 3) }, { l: "Brier sube", num: 1, f: (x) => num(x.bu, 4) }], [mrow("Modelo elegido", m.prueba.modelo), mrow("Logística", m.prueba.logistica), mrow("Tasa base", m.prueba.tasa_base)].filter(Boolean)) : null,
      m.comparacion && Object.keys(m.comparacion).length ? h("div", {}, h("h4", {}, "Competencia de modelos"), zooTable({ comparacion_modelos: m.comparacion, prueba: m.prueba, validacion: { tasa_base: m.prueba.tasa_base } })) : null,
      m.importancia && m.importancia.length ? h("div", {}, h("h4", {}, "Variables más importantes"), hbars(m.importancia.map((d) => ({ n: d.variable, v: d.aumento_log_loss, cls: "fam-" + d.familia })), (v) => num(v, 4))) : null,
      m.trading_prueba && m.trading_prueba.disponible ? h("p", { class: "muted" }, `Simulación con costos en la prueba: modelo ${num(m.trading_prueba.neuronal.resultado_neto_usdt, 3)} USDT en ${m.trading_prueba.neuronal.operaciones} operaciones · reglas ${num(m.trading_prueba.reglas.resultado_neto_usdt, 3)} USDT · comprar y mantener ${pct(m.trading_prueba.reglas.referencia_comprar_y_mantener_pct, 2)}`) : null)),
    models.length ? null : h("div", { class: "callout" }, "Aún no hay un modelo activo: mientras tanto decide la estrategia de reglas (respaldo). El sistema reentrena periódicamente y promueve solo si cumple los criterios."),
    cardX({ title: "Simulación local (capital virtual)", ico: "layers" }, h("div", { class: "grid g4" }, kpi("Patrimonio virtual", usd(st.capital.total.patrimonio), `inicial ${usd(st.capital.total.inicial)}`), kpi("Resultado realizado", signed(st.capital.total.realizado, 4)), ...sim.map((x) => kpi(`Cerradas ${x.market}`, x.n, `ganadoras ${x.g} · ${num(x.r, 4)} USDT`)))),
    cardX({ title: "Investigador automático (walk-forward)", ico: "flask" }, h("p", {}, r.investigador ? r.investigador.conclusion : "Sin investigación todavía."), r.investigador ? h("p", { class: "faint" }, r.investigador.aviso) : null),
    cardX({ title: "Datos utilizados", ico: "database" }, table([{ l: "Mercado", k: "market" }, { l: "Origen", k: "source" }, { l: "Velas", num: 1, f: (x) => num(x.n, 0) }], r.velas)),
    cardX({ title: "Limitaciones", ico: "shield" }, h("ul", {}, [
      "La cuenta de práctica (Binance Spot Testnet) ejecuta órdenes reales en su red de prueba con dinero ficticio; sus precios y su liquidez pueden diferir del mercado real.",
      "Las decisiones usan datos públicos del mercado real de Binance; la ejecución ocurre al precio del testnet.",
      "La cuenta de práctica solo admite spot: las decisiones de futuros se quedan en la simulación local.",
      "Los resultados mostrados son los que ocurrieron, sin retoques; no garantizan resultados futuros.",
      "Las métricas predictivas (log-loss, AUC) no equivalen a rentabilidad: la rentabilidad depende además de costos y de la gestión de salidas."].map((x) => h("li", {}, x)))));
};

// ================================================================== Configuración
const SETTING_LABELS = {
  "collector.spot_symbols": "Símbolos spot (coma)", "collector.futures_symbols": "Símbolos futuros (coma)", "collector.interval": "Intervalo de velas", "collector.poll_seconds": "Sondeo (s)", "collector.stale_seconds": "Datos caducados tras (s)", "collector.history_days": "Días de histórico",
  "risk.entry_budget_usdt": "Presupuesto por entrada (USDT, nominal + comisión)", "risk.leverage": "Apalancamiento futuros (reduce margen)", "risk.max_open_positions": "Máx. posiciones abiertas", "risk.max_positions_per_symbol": "Máx. posiciones por símbolo", "risk.max_exposure_usdt": "Máx. exposición nominal (USDT)", "risk.risk_per_trade_pct": "Riesgo máx. por operación (% de la subcuenta)", "risk.daily_loss_limit_enabled": "Activar límite de pérdida diaria", "risk.daily_loss_limit_usdt": "Límite de pérdida diaria (USDT)",
  "execution.slippage_bps": "Deslizamiento (pb)", "execution.fallback_spread_bps": "Spread supuesto en simulación histórica (pb)", "execution.max_spread_bps": "Spread máximo para entrar (pb)", "execution.backtest_funding_bps_per_8h": "Funding supuesto en simulación histórica (pb/8h)",
  "strategy.policy_spot": "Política spot", "strategy.policy_futures": "Política futuros", "strategy.ma_fast": "Reglas: media rápida", "strategy.ma_slow": "Reglas: media lenta", "strategy.stop_atr": "Stop (× ATR)", "strategy.target_atr": "Objetivo (× ATR)", "strategy.max_hold_bars": "Salida por tiempo (velas)", "strategy.exit_on_signal_change": "Salir por cambio de señal", "strategy.neural_fallback_rules": "Usar reglas mientras no haya modelo",
  "model.horizon_bars": "Horizonte del evento (velas)", "model.event_threshold": "Umbral del evento (fracción)", "model.epochs": "Red: épocas máx.", "model.p_enter": "Probabilidad mínima para entrar", "model.p_margin": "Margen mínimo sube−baja", "model.scope": "Modelos por", "model.auto_train_hours": "Entrenar candidato cada N horas (0 = no)", "model.auto_promote": "Promover automáticamente si cumple C1–C5" };
const OPTIONS = { "collector.interval": ["1m", "5m", "15m", "30m", "60m"], "strategy.policy_spot": ["rules", "neural"], "strategy.policy_futures": ["rules", "neural"], "model.scope": ["market_type", "symbol"] };
VIEWS.ajustes = async () => {
  const s = await api("/api/settings"); const ed = s.editables; const inputs = {};
  const groups = { "Fuentes de datos (Binance)": ["collector.", "database"], "Riesgo y capital": ["risk.", "shield"], "Ejecución simulada": ["execution.", "bolt"], "Estrategia": ["strategy.", "target"], "Modelos de machine learning": ["model.", "brain"] };
  const forms = Object.entries(groups).map(([g, [pre, ic]]) => cardX({ title: g, ico: ic }, h("div", { class: "form" }, Object.keys(ed).filter((k) => k.startsWith(pre)).map((k) => { const v = ed[k]; let inp;
    if (typeof v === "boolean") inp = h("input", { type: "checkbox", checked: v });
    else if (OPTIONS[k]) inp = h("select", {}, OPTIONS[k].map((o) => h("option", { value: o, selected: o === v }, o)));
    else if (Array.isArray(v)) inp = h("input", { value: v.join(", ") });
    else inp = h("input", { type: "number", step: "any", value: v });
    inputs[k] = inp; return h("label", { class: typeof v === "boolean" ? "row" : "" }, typeof v === "boolean" ? [inp, SETTING_LABELS[k] || k] : [SETTING_LABELS[k] || k, inp]); }))));
  const save = async () => { const body = {}; for (const [k, i] of Object.entries(inputs)) { const v = i.type === "checkbox" ? i.checked : i.value; const old = ed[k]; const cur = Array.isArray(old) ? old.join(", ") : old; if (String(v) !== String(cur)) body[k] = v; }
    if (!Object.keys(body).length) return toast("Sin cambios");
    const r = await post("/api/settings", body).catch((e) => ({ errores: { general: e.message } }));
    const errs = Object.entries(r.errores || {}); toast(errs.length ? "Errores: " + errs.map(([k, v]) => `${k}: ${v}`).join("; ") : `Guardados ${Object.keys(r.cambiados || {}).length} ajustes`, errs.length > 0); refreshStatus(); };
  const st = S.status.simulacion;
  const auto = cardX({ title: "Inicio automático de la simulación", ico: "bolt", right: st.inicio_automatico_autorizado ? badge("autorizado", "warn") : badge("no autorizado", "ok") },
    h("p", { class: "muted" }, "Si lo autorizas, al conectar con Binance la simulación se activa sola. Una pausa o detención manual prevalece siempre, incluso tras reiniciar."),
    h("div", { class: "row" }, st.inicio_automatico_autorizado ? h("button", { class: "btn", onclick: () => act(() => post("/api/automation", { autostart: false }), "Inicio automático revocado") }, "Revocar autorización")
      : h("button", { class: "btn warn", onclick: async () => { const r = await confirmModal("Autorizar inicio automático", h("p", {}, "La simulación (con capital virtual) se iniciará automáticamente al conectar, salvo que haya una pausa o detención manual."), { okText: "Autorizar", typed: "AUTORIZO", danger: false }); if (r) act(() => post("/api/automation", { autostart: true, confirmacion: "AUTORIZO" }), "Inicio automático autorizado"); } }, "Autorizar inicio automático")));
  const ini = h("input", { type: "number", value: s.solo_archivo["capital.initial_usdt"], min: 1 }), alloc = h("input", { type: "number", value: 50, min: 0, max: 100 });
  const reset = cardX({ title: "Reiniciar capital virtual", ico: "layers" }, h("p", { class: "muted" }, "Requiere gestión detenida y ninguna posición abierta. Comienza una nueva época contable; el historial anterior se conserva."),
    h("div", { class: "form" }, h("label", {}, "Capital virtual inicial (USDT)", ini), h("label", {}, "Asignación a spot (%) — el resto a futuros", alloc)),
    h("div", { class: "row" }, h("button", { class: "btn danger", onclick: async () => { const r = await confirmModal("Reiniciar capital virtual", h("p", {}, `Nuevo capital ${ini.value} USDT: ${alloc.value}% spot / ${100 - Number(alloc.value)}% futuros. No es dinero real.`), { okText: "Reiniciar", typed: "REINICIAR" }); if (r) act(() => post("/api/capital/reset", { confirmacion: "REINICIAR", inicial: Number(ini.value), asignacion_spot: Number(alloc.value) / 100 }), "Capital reiniciado"); } }, "Reiniciar capital")));
  const testOut = h("pre", {}, "—");
  const test = cardX({ title: "Probar conexión con Binance", ico: "database" }, h("p", { class: "muted" }, "Consulta la hora, una cotización y las reglas del primer símbolo de cada mercado. Solo datos públicos."),
    h("div", { class: "row" }, h("button", { class: "btn", onclick: async () => { testOut.textContent = "Consultando…"; try { testOut.textContent = JSON.stringify(await post("/api/connect/test"), null, 2); } catch (e) { testOut.textContent = e.message; } } }, "Probar conexión")), testOut);
  const a = h("input", { type: "password", autocomplete: "current-password" }), n = h("input", { type: "password", autocomplete: "new-password" });
  const pw = cardX({ title: "Contraseña del dashboard", ico: "shield" }, h("div", { class: "form" }, h("label", {}, "Actual", a), h("label", {}, "Nueva (mín. 8)", n)),
    h("div", { class: "row" }, h("button", { class: "btn", onclick: async () => { try { await post("/api/password", { actual: a.value, nueva: n.value }); toast("Contraseña cambiada"); showLogin(); } catch (e) { toast(e.message, true); } } }, "Cambiar contraseña")));
  const fileOnly = cardX({ title: "Solo editable en config.toml (requiere reiniciar)", ico: "file" }, h("pre", {}, JSON.stringify(s.solo_archivo, null, 2)));
  return h("div", { class: "stack" }, ...forms, h("div", { class: "row end" }, h("button", { class: "btn primary", onclick: save }, "Guardar ajustes")), h("div", { class: "grid g2" }, auto, test, reset, pw), fileOnly);
};

// ================================================================== Red neuronal 3D
VIEWS.red = async () => {
  const models = await api("/api/models");
  if (!models.length) return h("div", { class: "callout" }, "No hay modelos entrenados todavía. Al entrenar, esta vista mostrará la estructura, los pesos y las activaciones reales de la red.");
  const preds = (await api("/api/predictions?limit=200")).registradas_en_vivo;
  const pref = (models.find((m) => m.status === "active") || models[0]).id;
  const STN = { active: "activo", candidate: "candidato", retired: "retirado", rejected: "descartado" };
  const msel = h("select", {}, models.map((m) => h("option", { value: m.id, selected: m.id === pref }, `v${m.id} · ${m.scope} · ${STN[m.status] || m.status}`)));
  const psel = h("select", {}); const canv = h("canvas", { class: "nn" }); const side = h("div", { class: "stack" });
  const opt = { rot: h("input", { type: "checkbox", checked: true }), pulse: h("input", { type: "checkbox", checked: true }), contrib: h("input", { type: "checkbox", checked: true }), labels: h("input", { type: "checkbox" }) };
  const filmBar = h("div", { class: "card tight" });
  const fill = () => { const mp = preds.filter((p) => String(p.model_version) === msel.value); psel.replaceChildren(h("option", { value: "" }, "Película: últimas velas cerradas"), mp.length ? h("option", { value: "live" }, "Última predicción en vivo") : null, ...mp.slice(0, 80).map((p) => h("option", { value: p.id }, `${tshort(p.bar_time)} ${p.symbol} ↑${num(p.p_up * 100, 0)}% ↓${num(p.p_down * 100, 0)}%`))); };
  const load = async () => { const q = psel.value === "live" ? "" : psel.value ? `?prediction_id=${psel.value}` : "?pelicula=1"; const d = await api(`/api/nn/${msel.value}${q}`); if (S.nn) S.nn.stop(); S.nn = nnView(canv, side, filmBar, d, opt); };
  msel.onchange = () => { fill(); load(); }; psel.onchange = load; Object.values(opt).forEach((i) => { i.onchange = () => S.nn && S.nn.draw(); });
  fill(); later(load);
  return h("div", { class: "stack" },
    h("div", { class: "row" }, h("label", {}, "Modelo", msel), h("label", {}, "Predicción", psel), h("span", { class: "spacer" }),
      h("label", { class: "row" }, opt.rot, "Rotación"), h("label", { class: "row" }, opt.pulse, "Animar propagación"), h("label", { class: "row" }, opt.contrib, "Color por contribución"), h("label", { class: "row" }, opt.labels, "Etiquetas"),
      h("button", { class: "btn sm", onclick: () => S.nn && S.nn.zoom(1.2) }, "+"), h("button", { class: "btn sm", onclick: () => S.nn && S.nn.zoom(1 / 1.2) }, "−"), h("button", { class: "btn sm", onclick: () => S.nn && S.nn.reset() }, "Vista inicial")),
    h("div", { class: "nnwrap" }, h("div", { class: "stack" }, canv, filmBar), side),
    h("div", { class: "callout info" }, "Los nodos, pesos y activaciones son los REALES del modelo para la vela elegida. Arrastra para rotar; rueda o pellizco para acercar; pasa el cursor por un nodo para ver su valor. Las líneas muestran las conexiones de mayor peso (o de mayor contribución peso × activación). La rotación y los pulsos que viajan por las conexiones son solo animación visual."));
};

function nnView(canvas, side, filmBar, d, opt) {
  const sizes = d.capas; const L = sizes.length;
  const film = d.pelicula || []; let frame = film.length ? film.length - 1 : -1; let playing = false, playT = null;
  let acts = d.activaciones ? d.activaciones.capas : null;
  const probsOf = () => frame >= 0 && !d.prediccion ? { m: film[frame].p_modelo, r: film[frame].p_red } : d.activaciones ? { m: d.activaciones.probabilidades_modelo || d.activaciones.probabilidades_calibradas, r: d.activaciones.probabilidades_calibradas } : null;
  if (!d.prediccion && frame >= 0) acts = film[frame].capas;
  const fam = {}; Object.entries(d.familias || {}).forEach(([k, arr]) => arr.forEach((n) => { fam[n] = k; }));
  const FAMC = { tendencia: "#f3ba2f", volatilidad: "#a78bfa", forma: "#f472b6", flujo: "#38bdf8", posicion: "#16c784", calendario: "#94a3b8" };
  const names = (l, i) => l === 0 ? d.entradas[i] : l === L - 1 ? (i === 0 ? "P(sube)" : "P(baja)") : `oculta ${l}.${i + 1}`;
  const gap = 4.2; const nodes = [];
  sizes.forEach((n, l) => { const cols = l === L - 1 ? 1 : Math.ceil(Math.sqrt(n)); const rows = Math.ceil(n / cols); const sp = l === 0 ? 0.95 : l === L - 1 ? 2.2 : 0.85;
    for (let i = 0; i < n; i++) { const cI = i % cols, rI = Math.floor(i / cols);
      nodes.push({ l, i, x: (l - (L - 1) / 2) * gap, y: (rI - (rows - 1) / 2) * sp, z: (cI - (cols - 1) / 2) * sp }); } });
  const base = []; let k0 = 0; sizes.forEach((n) => { base.push(k0); k0 += n; });
  const idx = (l, i) => base[l] + i;
  let edges = [];
  const buildEdges = () => {
    edges = [];
    d.pesos.forEach((W, l) => { const flat = []; const a = acts ? acts[l] : null;
      W.w.forEach((row, i) => row.forEach((w, j) => { const c = opt.contrib.checked && a ? w * a[i] : w; flat.push([Math.abs(c), i, j, c]); }));
      flat.sort((p, q) => q[0] - p[0]); const keep = flat.slice(0, Math.min(flat.length, l === d.pesos.length - 1 ? 32 : 170)); const mx = keep.length ? keep[0][0] : 1;
      keep.forEach(([m, i, j, w]) => edges.push({ a: idx(l, i), b: idx(l + 1, j), w, s: m / (mx || 1), ph: Math.random() })); });
  };
  buildEdges();
  let yaw = -0.55, pitch = 0.22, dist = 1, drag = null, hover = null, raf = null, pinch = null, t0 = performance.now();
  const proj = (n, w, hgt) => { const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
    let x = n.x * cy - n.z * sy, z = n.x * sy + n.z * cy; const y = n.y * cp - z * sp; z = n.y * sp + z * cp;
    const f = Math.min(w * 0.82 / (gap * L), hgt * 0.7 / 7.5) * dist, p = 14 / (14 + z); return { X: w / 2 - 28 + x * f * p, Y: hgt / 2 + y * f * p, p, z }; };
  const val = (n) => acts ? acts[n.l][n.i] : null;
  const nodeCol = (n, v) => {
    if (n.l === L - 1) { const pr = probsOf(); const p = pr ? pr.r[n.i] : 0.5; return n.i === 0 ? `rgba(22,199,132,${0.35 + 0.65 * p})` : `rgba(234,57,67,${0.35 + 0.65 * p})`; }
    if (v === null) return "#3a4660";
    const t = Math.max(-1, Math.min(1, n.l === 0 ? v / 2.5 : v));
    return t >= 0 ? `rgba(56,189,248,${0.25 + 0.75 * t})` : `rgba(244,114,182,${0.25 + 0.75 * -t})`;
  };
  function draw() {
    const [g, w, hgt] = fitCanvas(canvas); g.clearRect(0, 0, w, hgt);
    const P = nodes.map((n) => proj(n, w, hgt)); const now = (performance.now() - t0) / 1000;
    // planos de capa
    sizes.forEach((n, l) => { const ns = nodes.filter((q) => q.l === l); const ys = ns.map((q) => q.y), zs = ns.map((q) => q.z); const m = 0.45;
      const cs = [[Math.min(...ys) - m, Math.min(...zs) - m], [Math.min(...ys) - m, Math.max(...zs) + m], [Math.max(...ys) + m, Math.max(...zs) + m], [Math.max(...ys) + m, Math.min(...zs) - m]].map(([y, z]) => proj({ x: ns[0].x, y, z }, w, hgt));
      g.beginPath(); cs.forEach((c, i) => i ? g.lineTo(c.X, c.Y) : g.moveTo(c.X, c.Y)); g.closePath(); g.fillStyle = l === 0 ? "rgba(243,186,47,.035)" : l === L - 1 ? "rgba(22,199,132,.04)" : "rgba(56,189,248,.03)"; g.fill();
      g.strokeStyle = "rgba(129,144,168,.14)"; g.stroke();
      const lab = l === 0 ? `Entrada · ${n}` : l === L - 1 ? "Salida · 2" : `Oculta ${l} · ${n}`; const bottom = cs.reduce((a, c) => c.Y > a.Y ? c : a, cs[0]);
      g.fillStyle = "#8190a8"; g.font = "600 11px Inter, system-ui"; const tw = g.measureText(lab).width; g.fillText(lab, bottom.X - tw / 2, Math.min(hgt - 8, bottom.Y + 18)); });
    // conexiones
    g.globalCompositeOperation = "lighter";
    edges.forEach((e) => { const a = P[e.a], b = P[e.b]; const col = e.w >= 0 ? "56,189,248" : "244,114,182";
      g.strokeStyle = `rgba(${col},${0.04 + 0.32 * e.s})`; g.lineWidth = 0.4 + 1.5 * e.s; g.beginPath(); g.moveTo(a.X, a.Y); g.lineTo(b.X, b.Y); g.stroke();
      if (opt.pulse.checked && e.s > 0.35) { const tt = (now * 0.45 + e.ph) % 1; const x = a.X + (b.X - a.X) * tt, y = a.Y + (b.Y - a.Y) * tt; g.fillStyle = `rgba(${col},${0.5 * e.s + 0.2})`; g.beginPath(); g.arc(x, y, 1.2 + 1.6 * e.s, 0, Math.PI * 2); g.fill(); } });
    g.globalCompositeOperation = "source-over";
    // nodos (de atrás hacia delante)
    nodes.map((n, k) => [n, P[k], k]).sort((a, b) => b[1].z - a[1].z).forEach(([n, p, k]) => { const v = val(n); const out = n.l === L - 1;
      const r = (out ? 11 : n.l === 0 ? 4.6 : 3.8) * p.p * Math.sqrt(dist); const col = nodeCol(n, v); const mag = out ? 0.9 : v === null ? 0 : Math.min(1, Math.abs(n.l === 0 ? v / 2.5 : v));
      if (mag > 0.25) { const gr = g.createRadialGradient(p.X, p.Y, 0, p.X, p.Y, r * 3.2); gr.addColorStop(0, col.replace(/[\d.]+\)$/, `${0.45 * mag})`)); gr.addColorStop(1, "rgba(0,0,0,0)"); g.fillStyle = gr; g.beginPath(); g.arc(p.X, p.Y, r * 3.2, 0, Math.PI * 2); g.fill(); }
      g.fillStyle = col; g.strokeStyle = hover === k ? "#ffffff" : n.l === 0 && fam[d.entradas[n.i]] ? FAMC[fam[d.entradas[n.i]]] : "rgba(8,11,18,.9)"; g.lineWidth = hover === k ? 2 : n.l === 0 ? 1.4 : 1;
      g.beginPath(); g.arc(p.X, p.Y, r, 0, Math.PI * 2); g.fill(); g.stroke();
      if (out) { const pr = probsOf(); g.fillStyle = "#e7ecf6"; g.font = "600 12px Inter, system-ui"; g.fillText(`${names(n.l, n.i)} ${pr ? pct(pr.m[n.i] * 100, 1) : ""}`, p.X + r + 6, p.Y + 4); }
      else if (opt.labels.checked && n.l === 0) { g.fillStyle = "#c3cbdb"; g.font = "10px Inter, system-ui"; g.fillText(names(n.l, n.i), p.X + r + 4, p.Y + 3); } });
    if (hover !== null) { const n = nodes[hover], p = P[hover]; const v = val(n);
      const lines = [{ t: `${names(n.l, n.i)} · capa ${n.l}` }, { t: v === null ? "sin valor" : n.l === 0 ? `estandarizada ${num(v, 3)}` : n.l === L - 1 ? `logit ${num(v, 3)}` : `activación tanh ${num(v, 3)}`, c: nodeCol(n, v).startsWith("#") ? n.l === 0 ? "#f3ba2f" : "#38bdf8" : "#38bdf8" }];
      if (n.l === 0 && fam[d.entradas[n.i]]) lines.push({ t: `familia: ${FAM_NAMES[fam[d.entradas[n.i]]]}`, c: FAMC[fam[d.entradas[n.i]]] });
      tooltip(g, w, hgt, p.X, p.Y, lines); }
    g.fillStyle = "#5b6780"; g.font = "11px Inter, system-ui"; g.fillText(`${sizes.join(" → ")} · ${acts ? "activaciones reales" : "sin activaciones"} · ${d.red_dibujada || ""}`, 12, hgt - 10);
    P.forEach((p, k) => (nodes[k]._p = p));
  }
  function info() {
    const pr = probsOf(); const desc = d.descripcion || {};
    const fr = frame >= 0 && !d.prediccion ? film[frame] : null;
    const items = [cardX({ title: desc.nombre || `Modelo v${d.modelo}`, ico: "brain", right: badge(`v${d.modelo}`, "gold") },
      h("div", { class: "statline" }, desc.capas ? h("span", {}, "Capas ", h("b", {}, desc.capas.join("-"))) : null, desc.redes ? h("span", {}, "Redes ", h("b", {}, desc.redes)) : null, desc.parametros ? h("span", {}, "Parámetros ", h("b", {}, num(desc.parametros, 0))) : null, desc.estimador ? h("span", {}, "Estimador ", h("b", {}, desc.estimador)) : null),
      h("p", { class: "faint" }, `Red dibujada: ${d.red_dibujada}. ${d.nota}`))];
    if (pr) items.push(cardX({ title: "Salida del modelo", ico: "target", sub: d.prediccion ? `${d.prediccion.symbol} · vela ${tshort(d.prediccion.bar_time)}` : fr ? `${d.pelicula_simbolo} · vela ${tshort(fr.bar_time)}` : "" },
      probRow("P(sube)", pr.m[0], "up"), probRow("P(baja)", pr.m[1], "down"), fr ? h("p", { class: "faint" }, `Cierre ${px(fr.cierre)}`) : null));
    if (d.importancia && d.importancia.length) items.push(cardX({ title: "Variables que más pesan", ico: "layers" }, hbars(d.importancia.slice(0, 8).map((x) => ({ n: x.variable, v: x.aumento_log_loss, cls: "fam-" + x.familia })), (v) => num(v, 4))));
    if (acts) { const inp = d.entradas.map((n, i) => ({ n, z: acts[0][i] })).sort((a, b) => Math.abs(b.z) - Math.abs(a.z)).slice(0, 8);
      items.push(cardX({ title: "Entradas más extremas ahora", ico: "bolt", sub: "valor estandarizado (desviaciones)" }, hbars(inp.map((x) => ({ n: x.n, v: x.z, cls: "fam-" + (fam[x.n] || "otra") })), (v) => num(v, 2)))); }
    side.replaceChildren(...items);
  }
  function filmUI() {
    if (!film.length || d.prediccion) { filmBar.replaceChildren(h("p", { class: "muted" }, d.prediccion ? `Mostrando la predicción en vivo del ${ts(d.prediccion.bar_time)}. Elige "Última vela cerrada" para ver la película de las últimas velas.` : "Sin velas suficientes para la película.")); return; }
    const rng = h("input", { type: "range", min: 0, max: film.length - 1, value: frame });
    const lab = h("span", { class: "muted tnum" }, `${tshort(film[frame].bar_time)} · ${frame + 1}/${film.length}`);
    const btn = h("button", { class: "btn sm" }, icon(playing ? "pause" : "play"), playing ? "Pausa" : "Reproducir");
    const setF = (f) => { frame = f; acts = film[frame].capas; rng.value = f; lab.textContent = `${tshort(film[frame].bar_time)} · ${frame + 1}/${film.length}`; buildEdges(); draw(); info(); };
    rng.oninput = () => setF(Number(rng.value));
    btn.onclick = () => { playing = !playing; btn.replaceChildren(icon(playing ? "pause" : "play"), playing ? "Pausa" : "Reproducir");
      clearInterval(playT); if (playing) playT = setInterval(() => setF((frame + 1) % film.length), 700); };
    filmBar.replaceChildren(h("div", { class: "film" }, btn, rng, lab), h("p", { class: "faint" }, `Película: activaciones reales de las últimas ${film.length} velas cerradas de ${d.pelicula_simbolo}.`));
  }
  const loop = () => { if (opt.rot.checked && !drag) yaw += 0.0025; if (opt.rot.checked || opt.pulse.checked) draw(); raf = requestAnimationFrame(loop); };
  canvas.onpointerdown = (e) => { drag = { x: e.clientX, y: e.clientY }; canvas.setPointerCapture(e.pointerId); };
  canvas.onpointermove = (e) => { if (drag) { yaw += (e.clientX - drag.x) * 0.008; pitch = Math.max(-1.4, Math.min(1.4, pitch + (e.clientY - drag.y) * 0.008)); drag = { x: e.clientX, y: e.clientY }; draw(); return; }
    const r = canvas.getBoundingClientRect(); const mx = e.clientX - r.left, my = e.clientY - r.top; let best = null, bd = 100;
    nodes.forEach((n, k) => { if (!n._p) return; const dd = (n._p.X - mx) ** 2 + (n._p.Y - my) ** 2; if (dd < bd) { bd = dd; best = k; } }); if (best !== hover) { hover = best; draw(); } };
  canvas.onpointerup = () => { drag = null; };
  canvas.onpointerleave = () => { hover = null; };
  canvas.onwheel = (e) => { e.preventDefault(); dist = Math.max(0.4, Math.min(4, dist * (e.deltaY < 0 ? 1.1 : 0.9))); draw(); };
  canvas.addEventListener("touchmove", (e) => { if (e.touches.length === 2) { const dd = Math.hypot(e.touches[0].clientX - e.touches[1].clientX, e.touches[0].clientY - e.touches[1].clientY); if (pinch) dist = Math.max(0.4, Math.min(4, dist * dd / pinch)); pinch = dd; draw(); } }, { passive: true });
  canvas.addEventListener("touchend", () => { pinch = null; });
  const prevDraw = () => { buildEdges(); draw(); };
  opt.contrib.onchange = prevDraw;
  draw(); info(); filmUI(); loop();
  return { stop: () => { cancelAnimationFrame(raf); clearInterval(playT); }, draw, zoom: (f) => { dist = Math.max(0.4, Math.min(4, dist * f)); draw(); }, reset: () => { yaw = -0.55; pitch = 0.22; dist = 1; draw(); } };
}
boot();
