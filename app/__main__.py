"""Arranque: python -m app  (o los lanzadores iniciar.sh / iniciar.bat).

Opciones:
  python -m app                 inicia el dashboard en http://127.0.0.1:8765
  python -m app set-password    cambia la contraseña del dashboard
  python -m app --no-browser    no abre el navegador
"""
from __future__ import annotations

import getpass
import sys
import threading
import webbrowser

import uvicorn

from .auth import Auth
from .config import Config, load_file_config


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    base = load_file_config()
    if argv and argv[0] == "set-password":
        d = Config(base).data_dir()
        pw = getpass.getpass("Nueva contraseña (mín. 8): ")
        if pw != getpass.getpass("Repite: "):
            print("No coinciden.")
            return 1
        Auth(d).set_password(pw)
        print("Contraseña guardada (solo el hash).")
        return 0
    from .core import AppCore
    from .server import create_app
    core = AppCore(base)
    app = create_app(core)
    host, port = base["app"]["host"], int(base["app"]["port"])
    url = f"http://127.0.0.1:{port}/"
    print("=" * 66)
    print("  CRIPTO-SIM · trading con machine learning · datos públicos de Binance")
    print("  Simulación local + cuenta de PRÁCTICA (Binance Spot Testnet) si configuras sus claves.")
    print(f"  Dashboard: {url}")
    if host not in ("127.0.0.1", "localhost"):
        print(f"  ATENCIÓN: escuchando en {host}. Lee docs/ACCESO_MOVIL.md")
    if core.auth.generated_password:
        print(f"  Contraseña generada (se muestra una sola vez): {core.auth.generated_password}")
        print("  Cámbiala con: python -m app set-password")
    print("=" * 66)
    if "--no-browser" not in argv:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    try:
        uvicorn.run(app, host=host, port=port, log_level="warning", proxy_headers=False)
    finally:
        core.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
