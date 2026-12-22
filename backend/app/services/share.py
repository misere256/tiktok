"""Partage temporaire vers un téléphone du même réseau local (à la LocalSend, sans appli).

Sécurité :
- l'app principale reste accessible uniquement depuis le PC ; ce serveur-ci est séparé,
  en lecture seule, et ne sert QUE les fichiers d'un partage actif ;
- chaque partage a un jeton aléatoire de 128 bits, expire après SHARE_TTL secondes
  et peut être arrêté à tout moment (fermeture de la fenêtre dans l'app) ;
- le serveur n'écoute que lorsqu'au moins un partage est actif, puis s'arrête.
"""
from __future__ import annotations

import html
import logging
import mimetypes
import secrets
import threading
import time
import zipfile
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import quote, unquote, urlparse

from ..config import SHARE_PORT, SHARE_TTL, TMP_DIR

log = logging.getLogger("clipdeck.share")


@dataclass
class SharedFile:
    id: int
    name: str  # nom proposé au téléchargement
    path: Path
    size: int
    vertical: bool


@dataclass
class Share:
    token: str
    title: str
    files: list[SharedFile]
    expires_at: float
    downloads: int = 0
    created_at: float = field(default_factory=time.time)

    @property
    def expired(self) -> bool:
        return time.time() >= self.expires_at


_shares: dict[str, Share] = {}
_lock = threading.Lock()
_server: ThreadingHTTPServer | None = None
_reaper: threading.Timer | None = None


# ---------------------------------------------------------------- API interne

def create(title: str, files: list[SharedFile]) -> Share:
    share = Share(token=secrets.token_urlsafe(16), title=title, files=files, expires_at=time.time() + SHARE_TTL)
    with _lock:
        _purge_locked()
        _shares[share.token] = share
        _ensure_server_locked()
    log.info("Partage ouvert (%d fichier(s), %d s)", len(files), SHARE_TTL)
    return share


def get(token: str) -> Share | None:
    with _lock:
        s = _shares.get(token)
        return s if s and not s.expired else None


def revoke(token: str) -> None:
    with _lock:
        _shares.pop(token, None)
        _purge_locked()
    log.info("Partage fermé")


def _purge_locked() -> None:
    for t in [t for t, s in _shares.items() if s.expired]:
        del _shares[t]
    if not _shares:
        _stop_server_locked()


def _schedule_reaper_locked() -> None:
    global _reaper
    if _reaper:
        _reaper.cancel()

    def reap():
        with _lock:
            _purge_locked()
            if _shares:
                _schedule_reaper_locked()

    _reaper = threading.Timer(15, reap)
    _reaper.daemon = True
    _reaper.start()


def _ensure_server_locked() -> None:
    global _server
    _schedule_reaper_locked()
    if _server:
        return
    _server = ThreadingHTTPServer(("0.0.0.0", SHARE_PORT), _Handler)
    _server.daemon_threads = True
    threading.Thread(target=_server.serve_forever, name="share-server", daemon=True).start()
    log.info("Serveur de partage démarré sur le port %d", SHARE_PORT)


def _stop_server_locked() -> None:
    global _server, _reaper
    if _reaper:
        _reaper.cancel()
        _reaper = None
    if _server:
        srv, _server = _server, None
        # shutdown() attend la fin de serve_forever : on le fait hors du verrou
        threading.Thread(target=lambda: (srv.shutdown(), srv.server_close()), daemon=True).start()
        log.info("Serveur de partage arrêté")


# ---------------------------------------------------------------- Serveur HTTP

class _Handler(BaseHTTPRequestHandler):
    server_version = "Clipdeck"
    sys_version = ""

    def log_message(self, fmt, *args):  # journal discret, sans les jetons
        log.debug("share %s %s", self.address_string(), self.command)

    def do_GET(self):
        self._route(send_body=True)

    def do_HEAD(self):
        self._route(send_body=False)

    def _route(self, send_body: bool):
        parts = [unquote(p) for p in urlparse(self.path).path.split("/") if p]
        # /s/<jeton>  ·  /s/<jeton>/f/<id>  ·  /s/<jeton>/zip
        if len(parts) < 2 or parts[0] != "s":
            return self._error(404, "Lien invalide.")
        share = get(parts[1])
        if not share:
            return self._error(410, "Ce partage a expiré ou a été arrêté. Relance-le depuis Clipdeck sur ton PC.")
        rest = parts[2:]
        if not rest:
            return self._page(share, send_body)
        if rest[0] == "f" and len(rest) == 2 and rest[1].isdigit():
            f = next((x for x in share.files if x.id == int(rest[1])), None)
            if not f or not f.path.is_file():
                return self._error(404, "Fichier introuvable.")
            inline = "inline" in urlparse(self.path).query
            return self._file(share, f.path, f.name, send_body, inline)
        if rest == ["zip"] and len(share.files) > 1:
            return self._zip(share, send_body)
        return self._error(404, "Lien invalide.")

    # ---- réponses

    def _headers(self, code: int, ctype: str, length: int | None = None, extra: dict | None = None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        if length is not None:
            self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Robots-Tag", "noindex")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()

    def _error(self, code: int, message: str):
        body = _layout("Clipdeck", f'<div class="msg"><b>Indisponible</b><p>{html.escape(message)}</p></div>').encode()
        self._headers(code, "text/html; charset=utf-8", len(body))
        self.wfile.write(body)

    def _page(self, share: Share, send_body: bool):
        body = _render(share).encode()
        self._headers(200, "text/html; charset=utf-8", len(body), {
            "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; media-src 'self'; img-src 'self' data:",
        })
        if send_body:
            self.wfile.write(body)

    def _file(self, share: Share, path: Path, name: str, send_body: bool, inline: bool):
        size = path.stat().st_size
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        disp = "inline" if inline else "attachment"
        disposition = f"{disp}; filename=\"{_ascii(name)}\"; filename*=UTF-8''{quote(name)}"
        start, end = 0, size - 1
        rng = self.headers.get("Range")
        if rng and rng.startswith("bytes="):  # lecture vidéo / reprise (Safari en a besoin)
            a, _, b = rng[6:].split(",")[0].partition("-")
            try:
                if a:
                    start, end = int(a), (int(b) if b else size - 1)
                else:
                    start, end = size - int(b), size - 1
                end = min(end, size - 1)
                if start > end or start < 0:
                    raise ValueError
            except ValueError:
                self._headers(416, "text/plain", 0, {"Content-Range": f"bytes */{size}"})
                return
            self._headers(206, ctype, end - start + 1, {
                "Content-Disposition": disposition, "Accept-Ranges": "bytes",
                "Content-Range": f"bytes {start}-{end}/{size}",
            })
        else:
            self._headers(200, ctype, size, {"Content-Disposition": disposition, "Accept-Ranges": "bytes"})
            if not inline:
                share.downloads += 1
        if not send_body:
            return
        try:
            with open(path, "rb") as fh:
                fh.seek(start)
                remaining = end - start + 1
                while remaining > 0:
                    chunk = fh.read(min(1 << 16, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _zip(self, share: Share, send_body: bool):
        # Archive sans compression (les MP4 le sont déjà) construite à la volée dans /data/tmp
        tmp = TMP_DIR / f"share-{secrets.token_hex(6)}.zip"
        try:
            with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:
                used: set[str] = set()
                for f in share.files:
                    if f.path.is_file():
                        n = f.name
                        while n in used:
                            n = f"{f.id}_{n}"
                        used.add(n)
                        z.write(f.path, n)
            name = f"{_slug(share.title) or 'clipdeck'}.zip"
            self._file(share, tmp, name, send_body, inline=False)
        finally:
            tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------- Page mobile

def _ascii(s: str) -> str:
    return s.encode("ascii", "ignore").decode().replace('"', "") or "clip"


def _slug(s: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in _ascii(s)).strip("-")[:60]


def _size(n: int) -> str:
    return f"{n / 1_048_576:.1f} Mo" if n >= 1_048_576 else f"{max(1, n // 1024)} Ko"


def _render(share: Share) -> str:
    left = max(0, int(share.expires_at - time.time()))
    items = []
    for f in share.files:
        url = f"/s/{share.token}/f/{f.id}"
        items.append(f"""
        <li>
          <video src="{url}?inline" preload="metadata" playsinline controls class="{'v' if f.vertical else 'h'}"></video>
          <div class="row">
            <div class="meta"><b>{html.escape(f.name)}</b><span>{_size(f.size)}</span></div>
            <a class="btn" href="{url}" download>Télécharger</a>
          </div>
        </li>""")
    total = sum(f.size for f in share.files)
    zip_btn = (
        f'<a class="btn primary block" href="/s/{share.token}/zip" download>Tout télécharger · {_size(total)} (.zip)</a>'
        if len(share.files) > 1 else ""
    )
    body = f"""
      <header>
        <h1>{html.escape(share.title)}</h1>
        <p>{len(share.files)} extrait{'s' if len(share.files) > 1 else ''} · lien valable encore {left // 60} min</p>
      </header>
      {zip_btn}
      <ul>{''.join(items)}</ul>
      <p class="tip">iPhone : après « Télécharger », ouvre le fichier depuis la flèche de téléchargement de Safari
      puis « Partager » → « Enregistrer la vidéo » pour l'avoir dans Photos.</p>
    """
    return _layout(share.title, body)


def _layout(title: str, body: str) -> str:
    return f"""<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>{html.escape(title)} · Clipdeck</title>
<style>
:root{{color-scheme:dark;font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;font-size:15px;background:#0c0c0e;color:#ececf0}}
body{{margin:0;padding:20px 16px 40px;max-width:560px;margin-inline:auto}}
header{{margin-bottom:16px}} h1{{font-size:18px;margin:0 0 4px}} header p,.tip{{color:#8b8b95;font-size:13px;margin:0}}
ul{{list-style:none;padding:0;margin:16px 0;display:flex;flex-direction:column;gap:14px}}
li{{background:#131316;border:1px solid #26262c;border-radius:12px;overflow:hidden}}
video{{display:block;width:100%;background:#000;max-height:60vh}} video.v{{aspect-ratio:9/16;object-fit:contain}}
.row{{display:flex;align-items:center;gap:12px;padding:12px}} .meta{{flex:1;min-width:0}}
.meta b{{display:block;font-size:13px;font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
.meta span{{font-size:12px;color:#8b8b95}}
.btn{{display:inline-flex;align-items:center;justify-content:center;height:40px;padding:0 16px;border-radius:9px;background:#222227;color:#fff;text-decoration:none;font-weight:600;font-size:14px;white-space:nowrap}}
.btn.primary{{background:#e5484d}} .block{{display:flex;width:100%;box-sizing:border-box}}
.msg{{text-align:center;padding:60px 10px}} .msg p{{color:#8b8b95}}
</style></head><body>
<div style="display:flex;align-items:center;gap:8px;margin-bottom:18px;font-weight:600">
<span style="width:22px;height:22px;border-radius:6px;background:#e5484d;display:inline-block"></span>Clipdeck</div>
{body}</body></html>"""


def cleanup_tmp() -> None:
    for p in TMP_DIR.glob("share-*.zip"):
        try:
            p.unlink()
        except OSError:
            pass


__all__ = ["SharedFile", "Share", "create", "get", "revoke", "cleanup_tmp"]
