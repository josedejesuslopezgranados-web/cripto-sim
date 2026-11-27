# Acceso privado desde el celular

Por defecto el dashboard solo escucha en `127.0.0.1`: **no es accesible desde otros dispositivos**,
y así debe quedarse salvo que sigas una de estas opciones. **No abras puertos en tu router ni
publiques la aplicación en internet.**

## Opción recomendada: Tailscale (red privada cifrada)

1. Instala Tailscale en la computadora y en el celular, e inicia sesión con la misma cuenta.
2. Obtén la IP de Tailscale de la computadora (por ejemplo `100.101.102.103`) con `tailscale ip -4`.
3. Elige una de estas dos formas:
   - **A — Tailscale Serve (sin cambiar la configuración de la app):**
     `tailscale serve --bg 8765`. Abre desde el celular la dirección `https://…ts.net` que te
     indique y añade esa dirección exacta a `allowed_origins` en `config.toml`.
   - **B — Escuchar en la IP de Tailscale.** En `config.toml`:
     ```toml
     [app]
     host = "100.101.102.103"
     allowed_origins = ["http://100.101.102.103:8765"]
     ```
     Reinicia la app y abre `http://100.101.102.103:8765/` desde el celular.
4. Inicia sesión con la contraseña del dashboard.

## Alternativa: túnel SSH

Si el celular tiene un cliente SSH (por ejemplo Termius):
`ssh -L 8765:127.0.0.1:8765 usuario@tu-computadora`. Luego abre `http://127.0.0.1:8765/` en el
navegador del celular.

## Qué protege y qué no

- La app exige contraseña, cookie de sesión HttpOnly/SameSite=Strict, token CSRF en cada acción,
  Host y origen permitidos, y bloquea el acceso tras intentos fallidos.
- **No** sirve HTTPS por sí misma. Por eso se recomienda Tailscale (cifra el tráfico) o SSH. No la
  uses en una wifi pública escuchando en `0.0.0.0`.
- Usa una contraseña larga: `python -m app set-password`.
