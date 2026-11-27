import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// La interfaz se sirve desde el backend FastAPI en /agente (mismo origen: comparte la sesión del dashboard).
// No hay secretos ni variables VITE_*: la API key del agente vive solo en el servidor (data/agente.env).
export default defineConfig({
  plugins: [react()],
  base: "/agente/",
  build: { outDir: "../app/agent_ui", emptyOutDir: true, modulePreload: { polyfill: false } },
  server: { proxy: { "/api": "http://127.0.0.1:8765" } },
});
