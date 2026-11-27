"""Protección del dashboard.

- Contraseña local guardada solo como hash PBKDF2 (data/auth.json). Si no existe, se genera una
  aleatoria en el primer arranque y se muestra UNA vez en la consola.
- Sesión por cookie HttpOnly + SameSite=Strict; token CSRF obligatorio en acciones.
- Orígenes y encabezado Host validados contra una lista (mitiga CSRF y DNS rebinding).
- Bloqueo temporal tras intentos fallidos.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path

ITER = 240_000


def hash_password(pw: str, salt: bytes | None = None) -> dict:
    salt = salt or os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, ITER)
    return {"salt": salt.hex(), "hash": dk.hex(), "iter": ITER}


def verify(pw: str, rec: dict) -> bool:
    dk = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(rec["salt"]), int(rec["iter"]))
    return hmac.compare_digest(dk.hex(), rec["hash"])


class Auth:
    def __init__(self, data_dir: Path, session_hours: float = 12):
        self.file = Path(data_dir) / "auth.json"
        self.session_s = session_hours * 3600
        self.sessions: dict[str, dict] = {}
        self.fails: list[float] = []
        self.lock = threading.Lock()
        self.generated_password: str | None = None
        if not self.file.exists():
            pw = os.environ.get("CRIPTOSIM_PASSWORD") or secrets.token_urlsafe(12)
            if not os.environ.get("CRIPTOSIM_PASSWORD"):
                self.generated_password = pw
            self.set_password(pw)

    def set_password(self, pw: str):
        if len(pw) < 8:
            raise ValueError("La contraseña debe tener al menos 8 caracteres")
        self.file.parent.mkdir(parents=True, exist_ok=True)
        self.file.write_text(json.dumps(hash_password(pw)))
        try:
            os.chmod(self.file, 0o600)
        except OSError:
            pass
        with self.lock:
            self.sessions.clear()

    def login(self, pw: str) -> dict | None:
        with self.lock:
            now = time.time()
            self.fails = [t for t in self.fails if now - t < 300]
            if len(self.fails) >= 5:
                raise PermissionError("Demasiados intentos fallidos. Espera 5 minutos.")
        rec = json.loads(self.file.read_text())
        if not verify(pw, rec):
            with self.lock:
                self.fails.append(time.time())
            return None
        sid, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
        with self.lock:
            self.sessions[sid] = {"csrf": csrf, "exp": time.time() + self.session_s}
        return {"sid": sid, "csrf": csrf}

    def session(self, sid: str | None) -> dict | None:
        if not sid:
            return None
        with self.lock:
            s = self.sessions.get(sid)
            if not s:
                return None
            if s["exp"] < time.time():
                self.sessions.pop(sid, None)
                return None
            return s

    def logout(self, sid: str | None):
        with self.lock:
            self.sessions.pop(sid or "", None)


def allowed_hosts(host: str, port: int, extra_origins: list[str]) -> tuple[set[str], set[str]]:
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
    if host not in ("127.0.0.1", "localhost", "0.0.0.0"):
        hosts.add(f"{host}:{port}")
    origins = {f"http://{h}" for h in hosts}
    for o in extra_origins or []:
        o = o.rstrip("/")
        origins.add(o)
        hosts.add(o.split("://", 1)[-1])
    return hosts, origins
