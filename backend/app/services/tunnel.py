"""Accès hors de chez soi : pont vers le relais OpenTunnel, lancé avec Deno (déjà embarqué pour yt-dlp).

Le pont (frontend/tunnel/bridge.mjs) termine le TLS sur cette machine : le relais ne voit que des données
chiffrées. Il s'arrête de lui-même si l'app se ferme (stdin fermé) et est relancé s'il tombe.
"""
import json
import logging
import os
import shutil
import subprocess
import threading
import time

from ..config import TMP_DIR, TUNNEL_DIR, TUNNEL_SCRIPT

log = logging.getLogger("clipdeck.tunnel")


def available() -> bool:
    return TUNNEL_SCRIPT.is_file() and shutil.which("deno") is not None


def _command(*args: str) -> list[str]:
    # Permissions minimales : réseau, et uniquement le dossier d'identité du tunnel sur le disque
    return [
        shutil.which("deno") or "deno", "run", "--no-config", "--no-prompt", "--no-remote", "--no-npm",
        "--allow-net", "--allow-env", "--allow-sys", f"--allow-read={TUNNEL_DIR}", f"--allow-write={TUNNEL_DIR}",
        str(TUNNEL_SCRIPT), str(TUNNEL_DIR), *args,
    ]


def _env() -> dict[str, str]:
    return {
        **os.environ,
        "DENO_NO_UPDATE_CHECK": "1",
        "DENO_TLS_CA_STORE": "system,mozilla",
        "DENO_DIR": str(TMP_DIR / "deno"),
        "NO_COLOR": "1",
    }


class Tunnel:
    """Un pont actif. `state` : starting → online ⇄ reconnecting, ou error (nouvel essai automatique)."""

    def __init__(self, port: int, route: str) -> None:
        self.port, self.route = port, route
        self.state, self.stage, self.url, self.error = "starting", "", None, None
        self._stop = threading.Event()
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        threading.Thread(target=self._run, name="tunnel", daemon=True).start()

    def _run(self) -> None:
        delay = 3
        while not self._stop.is_set():
            started = time.monotonic()
            try:
                self._session()
            except Exception as exc:
                self._failed(str(exc))
            if time.monotonic() - started > 120:
                delay = 3
            if self._stop.wait(delay):
                return
            delay = min(delay * 2, 120)

    def _session(self) -> None:
        TUNNEL_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self._lock:
            if self._stop.is_set():
                return
            proc = self._proc = subprocess.Popen(
                _command(str(self.port), self.route), env=_env(), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, text=True, encoding="utf-8", errors="replace",
            )
        last = ""
        assert proc.stdout
        for line in proc.stdout:
            line = line.strip()
            try:
                msg = json.loads(line)
                kind = msg["type"]
            except (ValueError, KeyError, TypeError):
                last = line or last
                continue
            if kind == "progress":
                self.stage = msg.get("stage", "")
            elif kind == "ready":
                self.url, self.state, self.error = msg["url"], "online", None
                log.info("Accès à distance actif")
            elif kind == "connected" and self.url:
                self.state, self.error = "online", None
            elif kind in ("disconnected", "reconnecting") and self.url:
                self.state = "reconnecting"
            elif kind == "route-conflict":
                self.error = "Adresse déjà utilisée par une autre instance de Clipdeck, nouvel essai…"
            elif kind == "error":
                last = msg.get("message", "")
        proc.wait()
        if not self._stop.is_set():
            self._failed(last or "le pont s'est arrêté")

    def _failed(self, reason: str) -> None:
        if self._stop.is_set():
            return
        self.state, self.error = "error", f"Relais injoignable ({reason[:200]}). Nouvel essai automatique."
        log.warning("Tunnel interrompu : %s", reason)

    def stop(self) -> None:
        self._stop.set()
        with self._lock:
            proc = self._proc
        if proc and proc.poll() is None:
            try:
                proc.stdin.close()  # type: ignore[union-attr]
                proc.wait(3)
            except (OSError, subprocess.TimeoutExpired):
                proc.kill()


def forget() -> None:
    """Supprime définitivement l'adresse publique (une nouvelle sera créée au besoin)."""
    if TUNNEL_DIR.exists():
        r = subprocess.run(_command("--remove"), env=_env(), capture_output=True, text=True, timeout=45, stdin=subprocess.DEVNULL)
        if r.returncode != 0:
            raise RuntimeError("Le relais n'a pas répondu, réessaie plus tard")
