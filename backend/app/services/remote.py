"""Contrôle de Clipdeck depuis un téléphone : appairage, appareils, et serveur dédié.

L'interface du PC (127.0.0.1) reste sans mot de passe et n'est jamais exposée. Le téléphone passe par un
serveur séparé qui exige une session (voir remote_gate.py), selon le mode choisi :

- off    : rien n'écoute (par défaut) ;
- lan    : accessible sur le Wi-Fi, en HTTP ;
- remote : accessible de partout en HTTPS via OpenTunnel ; écoute seulement en local, le pont s'y connecte.

Appairage : code à usage unique, 5 minutes, invalidé après 10 erreurs. Seules les empreintes des jetons de
session sont enregistrées.
"""
import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import socket
import sys
import threading
import time

import uvicorn

from ..config import REMOTE_PORT, REMOTE_STATE
from . import tunnel as tunnels

log = logging.getLogger("clipdeck.remote")

MODES = ("off", "lan", "remote")
CODE_TTL = 300
CODE_ATTEMPTS = 10
_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # sans 0/O, 1/I/L
SEEN_SAVE_EVERY = 600

_lock = threading.RLock()  # état et appareils
_switch = threading.Lock()  # un seul changement de mode à la fois
_asgi = None
_state: dict = {"mode": "off", "route": "", "devices": []}
_code: dict | None = None
_listener: "_Listener | None" = None
_tunnel: tunnels.Tunnel | None = None
_error: str | None = None


class RemoteError(Exception):
    pass


# ---------------------------------------------------------------- Enregistrement

def _load() -> None:
    try:
        data = json.loads(REMOTE_STATE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return
    with _lock:
        _state["mode"] = data.get("mode") if data.get("mode") in MODES else "off"
        _state["route"] = str(data.get("route") or "")
        _state["devices"] = [d for d in data.get("devices", []) if isinstance(d, dict) and d.get("hash") and d.get("id")]


def _save() -> None:
    with _lock:
        tmp = REMOTE_STATE.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(_state, f)
        os.replace(tmp, REMOTE_STATE)


# ---------------------------------------------------------------- Appairage et sessions

def normalize_code(code: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", code.upper())[:16]


def new_code() -> dict:
    global _code
    with _lock:
        if _state["mode"] == "off":
            raise RemoteError("Active d'abord l'accès depuis le téléphone")
        value = "".join(secrets.choice(_ALPHABET) for _ in range(8))
        _code = {"value": value, "expires_at": time.time() + CODE_TTL, "attempts": 0}
        return dict(_code)


def _device_name(ua: str) -> str:
    system = next((n for k, n in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("Macintosh", "Mac"),
                                  ("Windows", "Windows"), ("Linux", "Linux")) if k in ua), "Appareil")
    browser = next((n for k, n in (("EdgA", "Edge"), ("EdgiOS", "Edge"), ("Edg/", "Edge"), ("SamsungBrowser", "Samsung Internet"),
                                   ("FxiOS", "Firefox"), ("Firefox", "Firefox"), ("CriOS", "Chrome"), ("Chrome", "Chrome"),
                                   ("Safari", "Safari")) if k in ua), "")
    return f"{system} · {browser}" if browser else system


def redeem(code: str, user_agent: str) -> str | None:
    """Échange un code valide contre un jeton de session. Le code ne sert qu'une fois."""
    global _code
    with _lock:
        c = _code
        if not c or time.time() >= c["expires_at"]:
            _code = None
            return None
        if not hmac.compare_digest(normalize_code(code).encode(), c["value"].encode()):
            c["attempts"] += 1
            if c["attempts"] >= CODE_ATTEMPTS:
                _code = None
                log.warning("Code d'appairage annulé : trop d'erreurs")
            return None
        _code = None
        token = secrets.token_urlsafe(32)
        now = time.time()
        _state["devices"].append({
            "id": secrets.token_hex(6), "name": _device_name(user_agent),
            "hash": hashlib.sha256(token.encode()).hexdigest(), "created_at": now, "last_seen": now,
        })
        _save()
    log.info("Nouvel appareil appairé : %s", _device_name(user_agent))
    return token


def check_session(token: str | None) -> bool:
    if not token or len(token) > 200:
        return False
    digest = hashlib.sha256(token.encode()).hexdigest()
    with _lock:
        for d in _state["devices"]:
            if hmac.compare_digest(d["hash"], digest):
                now = time.time()
                stale = now - d["last_seen"] > SEEN_SAVE_EVERY
                d["last_seen"] = now
                if stale:
                    _save()
                return True
    return False


def revoke(device_id: str | None) -> None:
    """Déconnecte un appareil (ou tous si None)."""
    with _lock:
        _state["devices"] = [d for d in _state["devices"] if device_id and d["id"] != device_id]
        _save()


def revoke_token(token: str) -> None:
    digest = hashlib.sha256(token.encode()).hexdigest()
    with _lock:
        _state["devices"] = [d for d in _state["devices"] if d["hash"] != digest]
        _save()


# ---------------------------------------------------------------- Serveur dédié

class _Listener:
    def __init__(self, host: str, port: int, secure: bool) -> None:
        from ..remote_gate import RemoteGate

        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if sys.platform != "win32":
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((host, port))
        except OSError as exc:
            sock.close()
            raise RemoteError(f"Le port {port} est déjà utilisé par un autre programme") from exc
        self.port = sock.getsockname()[1]
        self._server = uvicorn.Server(uvicorn.Config(
            RemoteGate(_asgi, secure=secure), log_config=None, access_log=False, lifespan="off",
            proxy_headers=False, server_header=False, timeout_graceful_shutdown=2,
        ))
        self._thread = threading.Thread(target=self._server.run, kwargs={"sockets": [sock]}, name="remote-server", daemon=True)
        self._thread.start()
        for _ in range(200):  # prêt à répondre avant d'annoncer l'accès comme actif
            if self._server.started:
                return
            if not self._thread.is_alive():
                break
            time.sleep(0.025)
        self._server.should_exit = True
        raise RemoteError("Le serveur pour téléphone n'a pas démarré")

    def stop(self) -> None:
        self._server.should_exit = True
        self._thread.join(5)


def _stop_all() -> None:
    global _listener, _tunnel
    if _tunnel:
        _tunnel.stop()
    if _listener:
        _listener.stop()
    _listener = _tunnel = None


def _start(mode: str) -> None:
    global _listener, _tunnel
    if mode == "lan":
        _listener = _Listener("0.0.0.0", REMOTE_PORT, secure=False)
    elif mode == "remote":
        if not tunnels.available():
            raise RemoteError("Le module d'accès à distance est absent de cette installation")
        with _lock:
            if not _state["route"]:
                # Le nom de route n'apparaît pas dans les registres publics de certificats : adresse non devinable
                _state["route"] = secrets.token_hex(8)
        _listener = _Listener("127.0.0.1", 0, secure=True)
        _tunnel = tunnels.Tunnel(_listener.port, _state["route"])
    if mode != "off":
        log.info("Accès téléphone : %s", mode)


def set_mode(mode: str) -> None:
    global _code, _error
    with _switch:
        if mode == _state["mode"] and (mode == "off" or _listener):
            return
        _stop_all()
        _error = None
        with _lock:
            _code = None
        try:
            _start(mode)
        except RemoteError:
            _stop_all()
            with _lock:
                _state["mode"] = "off"
                _save()
            raise
        with _lock:
            _state["mode"] = mode
            _save()


def reset_address() -> None:
    """Nouvelle adresse publique et déconnexion de tous les appareils."""
    with _switch:
        was = _state["mode"]
        _stop_all()
        try:
            tunnels.forget()
            with _lock:
                _state["route"] = ""
            revoke(None)
        finally:
            _start(was)


def status() -> dict:
    with _lock:
        mode = _state["mode"]
        t = _tunnel
        state = "off" if mode == "off" else (t.state if t else "online" if _listener else "error")
        return {
            "mode": mode,
            "state": state,
            "stage": t.stage if t else "",
            "url": t.url if t else None,
            "error": (t.error if t else None) or _error,
            "remote_available": tunnels.available(),
            "code_active": bool(_code and time.time() < _code["expires_at"]),
            "devices": [{k: d[k] for k in ("id", "name", "created_at", "last_seen")} for d in _state["devices"]],
        }


def startup(asgi_app) -> None:
    """Au lancement de l'app : reprend le mode choisi précédemment."""
    global _asgi, _error
    _asgi = asgi_app
    _load()
    if _state["mode"] == "off":
        return
    try:
        with _switch:
            _start(_state["mode"])
    except RemoteError as exc:
        _error = str(exc)
        log.warning("Accès téléphone indisponible : %s", exc)


def shutdown() -> None:
    with _switch:
        _stop_all()
