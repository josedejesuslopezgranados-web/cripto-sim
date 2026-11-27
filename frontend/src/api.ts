// Cliente de la API del backend. Usa la sesión (cookie HttpOnly) + token CSRF del dashboard.
// La interfaz NUNCA contiene la API key del agente: esa clave solo vive en el servidor.

let csrf: string | null = null;

export class ApiError extends Error {
  status: number;
  constructor(msg: string, status: number) {
    super(msg);
    this.status = status;
  }
}

async function call<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET") headers["X-CSRF-Token"] = csrf ?? "";
  const r = await fetch(path, { method, headers, credentials: "same-origin", body: body === undefined ? undefined : JSON.stringify(body) });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new ApiError((data as { detail?: string }).detail ?? `Error ${r.status}`, r.status);
  return data as T;
}

export const api = {
  async session(): Promise<boolean> {
    const s = await call<{ autenticado: boolean; csrf: string | null }>("/api/session");
    csrf = s.csrf;
    return s.autenticado;
  },
  async login(password: string): Promise<void> {
    const r = await call<{ csrf: string }>("/api/login", "POST", { password });
    csrf = r.csrf;
  },
  summary: () => call<Summary>("/api/agente"),
  llm: () => call<LlmStatus>("/api/agente/llm"),
  setState: (estado: AgentState) => call<Summary>("/api/agente/estado", "POST", { estado }),
  cycle: (simbolo?: string) => call<{ resultados: CycleResult[] }>("/api/agente/ciclo", "POST", simbolo ? { simbolo } : {}),
  liquidate: () => call<{ liquidadas: string[]; efectivo: number }>("/api/agente/liquidar", "POST", { confirmacion: "LIQUIDAR" }),
  analyze: (simbolo: string, fuente: string, llm: boolean) => call<Analysis>("/api/agente/analizar", "POST", { simbolo, fuente, llm }),
  reports: (kind: "analisis" | "replay") => call<ReportRow[]>(`/api/agente/analisis?kind=${kind}`),
  report: <T,>(id: number) => call<{ data: T; created_at: number; symbol: string }>(`/api/agente/analisis/${id}`),
  replay: (simbolo: string, dias: number | null, llm: boolean) => call<ReplayState>("/api/agente/replay", "POST", { simbolo, dias, llm }),
  practice: (simbolos: string[] | null) => call<PracticeState>("/api/agente/practica", "POST", { simbolos }),
  practiceList: () => call<{ estado: PracticeState; informes: ReportRow[] }>("/api/agente/practica"),
  portfolio: () => call<Portfolio>("/api/agente/cartera"),
  portfolioChange: (accion: "agregar" | "quitar", simbolo: string) => call<{ ok: boolean; mensaje: string; simbolo: string }>("/api/agente/cartera", "POST", { accion, simbolo }),
  runEvaluation: () => call<{ estado: string }>("/api/agente/evaluacion", "POST", {}),
  rearm: () => call<{ ok: boolean; estado: string }>("/api/agente/rearmar", "POST", { confirmacion: "REARMAR" }),
  pullLlm: () => call<{ ok: boolean; mensaje: string }>("/api/agente/llm/descargar", "POST", {}),
  saveSettings: (body: Record<string, unknown>) => call<{ cambiados: Record<string, unknown>; errores: Record<string, string> }>("/api/settings", "POST", body),
};

// ------------------------------------------------------------------ tipos
export type AgentState = "activo" | "pausado" | "detenido";

export interface Position { qty: number; entry_price: number; entry_cost: number; fecha: string; sl?: number; tp?: number; max_dias?: number; riesgo_usdt?: number }

export interface Cycle {
  id: number; fecha: string; symbol: string; source: string; status: string; created_at: number;
  pronostico: number | null; delta: number | null; filtro_sma: number | null;
  indicadores: Record<string, number | null> | null; propuesta_modelo: string | null;
  llm: { crudo?: string; latencia_ms?: number; modelo?: string; herramientas?: string[] } | null;
  propuesta_llm: { accion: string; justificacion: string } | null; rechazo: string | null;
  riesgo: string[] | null; accion_final: string | null; patrimonio: number | null; latencia_ms: number | null;
  error: string | null; modelo: { tipo: string; origen: string; version?: string } | null;
  decision?: import("./Decision").Decision | null;
}

export interface Order { id: number; symbol: string; side: string; qty: number | null; price: number | null; notional: number | null; fee: number | null; status: string; motivo: string; ts: number }
export interface LogRow { id: number; ts: number; etapa: string; error: string; causa: string; accion: string; verificacion: string }

export interface Summary {
  estado: AgentState; fallos_seguidos: number;
  config: { fuente: string; simbolos: string[]; capital: number; costo: number; deslizamiento_bps: number; exposicion_max: number;
    perdida_diaria_max_pct: number; antiguedad_max_horas: number; minutos_entre_revisiones: number; usar_llm: boolean; llm_model: string; max_fallos_seguidos: number;
    dimensionado?: string; contexto_mercado?: boolean; llm_obligatorio?: boolean };
  fuentes: Record<string, string>;
  cuenta: { efectivo: number; posiciones: Record<string, Position>; patrimonio: number; inicial: number; rendimiento_pct: number | null; precios: Record<string, number> };
  operaciones_cerradas: number; ganadoras: number;
  ciclos: Cycle[]; ordenes: Order[]; curva: { ts: number; fecha: string; equity: number }[]; bitacora: LogRow[];
  ultima_revision: number | null; replay: ReplayState; aviso: string;
  practica?: PracticeState; modelos_aprobados?: string[]; contexto?: MarketContext;
  pesos?: { pesos: Record<string, number>; acierto: Record<string, number>; operaciones: number; origen?: string };
  estrategia?: Record<string, number>; kill_switch?: boolean; auditoria?: { ok: boolean; registros: number; mensaje: string };
  historial_operaciones?: { n: number; ganadoras: number };
}

export interface MarketContext {
  regimen_btc?: string; btc_rend_30d?: number | null; btc_dist_sma200?: number | null;
  amplitud_sobre_sma20?: number | null; amplitud_sobre_sma200?: number | null; activos_medidos?: number;
  miedo_codicia?: { valor: number; clasificacion: string; fuente: string } | null; error?: string;
}

export interface Portfolio {
  simbolos: { simbolo: string; peso: number; presupuesto_max_usdt: number; vol_diaria_pct: number | null; modelo_aprobado: boolean; en_posicion: boolean; base: boolean }[];
  dimensionado: string; exposicion_max: number; sugeridos: string[]; maximo: number; practica: PracticeState;
}

export interface LlmStatus { disponible: boolean; version?: string; modelo: string; modelo_configurado?: string; alternativo?: boolean;
  intentos_descarga?: { modelo: string; ok: boolean; error: string | null; segundos: number }[]; modelo_instalado?: boolean; modelos_instalados?: string[]; local: boolean; latencia_ms?: number; motivo: string | null; base?: string }

export interface CycleResult { ciclo?: number; fecha?: string; pronostico?: number; accion?: string; rechazo?: string | null; riesgo?: string[]; error?: string; duplicado?: boolean; mensaje?: string; estado?: string }

export interface Metric { n: number; mae: number; rmse: number; precision_direccional: number | null }
export interface SimResult { patrimonio_final: number; rendimiento_neto_pct: number; max_drawdown_pct: number; operaciones: number; win_rate: number | null; costos_totales: number; curva?: number[] }

export interface Analysis {
  simbolo: string; fuente: string; generado: number;
  auditoria: { fuente: string; filas_validas: number; desde: string; hasta: string; duplicadas_eliminadas: number; dias_faltantes: { despues_de: string; dias_faltantes: number }[]; antiguedad_horas: number; zona_horaria: string; velas_abiertas_descartadas: number; invalidas_descartadas: string[] };
  reglas: { qty_step: number; min_qty: number; min_notional: number; operable: boolean };
  modelo: { tipo: string; origen: string; version?: string; umbral: number;
    metricas?: { experimentos?: { modelo: string; config: string; TR: Metric; VA: Metric; parametros?: number }[];
      particion?: Record<string, { n: number; emision_desde: string; emision_hasta: string; objetivo_desde: string; objetivo_hasta: string }>;
      umbral?: { delta: number; tabla: { delta: number; rendimiento_neto_pct: number; max_drawdown_pct: number; operaciones: number }[] };
      TE?: { metricas: Metric; lineal: Metric; cero: Metric; simulacion: SimResult; comprar_y_mantener: SimResult } } };
  pronostico: { fecha_corte: string; proximo_periodo: string; rendimiento_estimado: number | null; senal: string; real: null };
  indicadores: Record<string, number | null>; cierre_sobre_sma20: boolean;
  estadisticas: { observaciones: number; rend_medio_diario_pct: number; vol_diaria_pct: number; max_caida_historica_pct: number; rend_30d_pct: number | null; rend_365d_pct: number | null };
  serie: { fecha: string; cierre: number }[];
  llm: { propuesta?: { accion: string; justificacion: string } | null; rechazo?: string | null; latencia_ms?: number; modelo?: string; error?: string } | null;
}

export interface ReplayState { estado: string; progreso?: string; error?: string; resultado_id?: number }
export interface ReplayResult {
  tipo: string; simbolo: string; fuente: string; periodo: { desde: string; hasta: string; dias: number }; costo: number; capital: number;
  modelo: { tipo: string; origen: string; umbral: number };
  sin_llm: SimResult; comprar_y_mantener: SimResult; con_llm: SimResult & { error?: string; latencia_media_ms?: number; acciones_rechazadas?: number; modelo_llm?: string };
}
export interface ReportRow { id: number; kind: string; symbol: string; source: string; created_at: number }

export interface PracticeState { estado: string; simbolos?: string[]; hechos?: string[]; fallidos?: { simbolo: string; error: string }[]; progreso?: string }
type M3 = { n: number; mae: number; rmse: number; precision_direccional: number | null };
export interface PracticeResult {
  ficha: Record<string, unknown>; auditoria: Record<string, unknown> & { extremos_abs_z_gt_5: { fecha: string; rendimiento: number }[] };
  particion: Record<string, { n: number; emision_desde: string; emision_hasta: string; objetivo_desde: string; objetivo_hasta: string }>;
  control_aprendizaje: { fechas_entrada: string[]; fecha_emision: string; fecha_objetivo: string; explicacion: string };
  t4: { utilizada: boolean; puntaje_rubrica: string; nota: string }; dispositivo: string;
  cap7: { hipotesis: string; pregunta: string; series: { fechas: string[]; precio: number[]; vol20: (number | null)[] } };
  cap8: { mejores: Record<string, { nombre: string; rmse_va_semillas: number[]; media: number; desv: number; configuraciones: { nombre: string; va: number; tr: number; curva: { epoca: number; perdida_tr: number; perdida_va: number }[]; info: Record<string, unknown> }[] }>; lineal_rmse_va: number; cero_rmse_va: number; sobreajuste: Record<string, string> };
  cap9: { ventanas_expansivas: ({ ventana: number; entrena: string[]; evalua: string[] } & Record<string, unknown>)[]; red_evaluada: string; diferenciacion_fraccionaria: string };
  cap10: { estado: Record<string, unknown>; acciones: string[]; restricciones: string; recompensa: string; transicion_manual: Record<string, unknown>; conceptos: Record<string, string> };
  cap11: { comparacion_variables: { modelo: string; variables: string; mae_va: number; rmse_va: number; dir_va: number | null; casi_constante: boolean }[];
    redundancia: { a: string; b: string; corr: number }[]; indicadores: { nombre: string; representa: string; ventana: number; formula: string; primera_fecha_valida: string }[];
    estrategias_va: Record<string, { filtro: boolean; delta: number; tabla: { delta: number; rendimiento_neto_pct: number; max_drawdown_pct: number; operaciones: number }[] }> };
  configuracion_congelada: { modelo: string; variables: string; regla: string; delta: number; filtro_sma20: boolean; config: string; hash: string };
  metricas_finales: Record<string, { TR: M3; VA: M3; TE: M3 } | string>;
  simulacion_TE: { estrategia: SimResult; comprar_y_mantener: SimResult; curvas: { estrategia: number[]; comprar_y_mantener: number[]; fechas: string[] }; supuestos: string };
  pronostico_futuro: { fecha_corte?: string; proximo_periodo?: string; rendimiento_estimado?: number; senal?: string; error?: string };
  fallos_provocados: { fallo: string; mensaje: string; respuesta: string }[];
  experimentos: Record<string, string | number | null>[]; bitacora: Record<string, string>[];
  respuesta_pregunta: { conclusion: string; supera_20_pct: boolean; reduce_error_vs_lineal: boolean; es_profundo: boolean; rentabilidad_neta_TE_pct: number; comprar_y_mantener_TE_pct: number };
  exportacion: { carpeta: string; tipo: string; con_indicadores: boolean; diferencia_max: number }; segundos: number; informe_id?: number;
}
