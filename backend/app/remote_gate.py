"""Porte d'entrée du téléphone : enveloppe l'app principale et exige une session sur chaque requête.

Ne jamais se fier à l'adresse du client ni à Host pour décider qu'une requête est locale : ce qui arrive par
le tunnel vient de 127.0.0.1. Tout ce qui n'est pas explicitement autorisé est refusé.
"""
import html
import re
from http.cookies import CookieError, SimpleCookie
from urllib.parse import parse_qs, quote

from starlette.concurrency import run_in_threadpool

from .services import remote

SESSION_DAYS = 400
MAX_LOGIN_BODY = 1024

# API ouverte au téléphone. Absents volontairement : gestion des accès, partage, dossiers du PC, réglages du studio et Claude, /docs
_API = re.compile(r"^/api/(projects|videos|clips|batch|jobs|styles|texts|assets|scenes|renders|montages)(/|$)|^/api/(health|client-log)$")
# Fichiers sans secret nécessaires avant connexion (icône et nom sur l'écran d'accueil)
_PUBLIC = {"/favicon.svg", "/manifest.webmanifest", "/icon-180.png", "/icon-192.png", "/icon-512.png"}


class RemoteGate:
    def __init__(self, app, secure: bool) -> None:
        self.app = app
        self.secure = secure
        # Le préfixe __Host- interdit à un autre sous-domaine d'imposer ce cookie
        self.cookie = "__Host-clipdeck" if secure else "clipdeck"

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            if scope["type"] == "websocket":
                await receive()
                await send({"type": "websocket.close", "code": 1008})
            return
        path, method = scope["path"], scope["method"]
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}

        if path == "/connect" or path.startswith("/connect/"):
            return await self._connect(path, method, headers, receive, send)
        if path in _PUBLIC and method in ("GET", "HEAD"):
            return await self.app(scope, receive, self._secure_headers(send))

        if not await run_in_threadpool(remote.check_session, self._token(headers)):
            if path.startswith(("/api/", "/media/")):
                return await self._reply(send, 401, b'{"detail":"Appareil non connecte"}', "application/json")
            return await self._page(send, 401)

        if method not in ("GET", "HEAD") and not self._same_origin(headers):
            return await self._reply(send, 403, b'{"detail":"Origine refusee"}', "application/json")

        if path == "/api/system" and method == "GET":
            return await self._reply(send, 200, b'{"desktop":false,"platform":"web","airdrop":false,"media_dir":null,"remote":true}', "application/json")
        if path == "/api/logout" and method == "POST":
            return await self._logout(headers, send)
        allowed = bool(_API.match(path)) if path.startswith("/api") else path not in ("/docs", "/redoc", "/openapi.json") and not path.startswith("/docs/")
        if not allowed:
            return await self._reply(send, 403, b'{"detail":"Disponible uniquement sur le PC"}', "application/json")

        download = path.rsplit("/", 1)[-1] if path.startswith("/media/") and b"dl=1" in scope.get("query_string", b"") else None
        await self.app(scope, receive, self._secure_headers(send, download))

    # ---------------------------------------------------------------- Outils

    def _token(self, headers: dict[str, str]) -> str | None:
        try:
            morsel = SimpleCookie(headers.get("cookie", "")).get(self.cookie)
        except CookieError:
            return None
        return morsel.value if morsel else None

    @staticmethod
    def _same_origin(headers: dict[str, str]) -> bool:
        origin = headers.get("origin")
        return origin is not None and origin.split("://", 1)[-1] == headers.get("host")

    def _extra(self) -> list[tuple[bytes, bytes]]:
        out = [
            (b"x-frame-options", b"DENY"),
            (b"x-content-type-options", b"nosniff"),
            (b"x-robots-tag", b"noindex, nofollow"),
            # YouTube exige l'origine de la page pour autoriser le lecteur intégré
            (b"referrer-policy", b"strict-origin-when-cross-origin"),
        ]
        if self.secure:
            out.append((b"strict-transport-security", b"max-age=31536000"))
        return out

    def _secure_headers(self, send, download: str | None = None):
        async def wrapped(message):
            if message["type"] == "http.response.start":
                message = {**message, "headers": [*message.get("headers", []), *self._extra()]}
                if download:
                    message["headers"].append((b"content-disposition", f"attachment; filename*=UTF-8''{quote(download)}".encode()))
            await send(message)

        return wrapped

    async def _reply(self, send, status: int, body: bytes, ctype: str, extra: list[tuple[bytes, bytes]] | None = None) -> None:
        await send({"type": "http.response.start", "status": status, "headers": [
            (b"content-type", ctype.encode()), (b"content-length", str(len(body)).encode()),
            (b"cache-control", b"no-store"), *self._extra(), *(extra or []),
        ]})
        await send({"type": "http.response.body", "body": body})

    def _set_cookie(self, value: str, max_age: int) -> tuple[bytes, bytes]:
        flags = "; Secure" if self.secure else ""
        return b"set-cookie", f"{self.cookie}={value}; Path=/; Max-Age={max_age}; HttpOnly; SameSite=Lax{flags}".encode()

    # ---------------------------------------------------------------- Connexion

    async def _connect(self, path: str, method: str, headers: dict[str, str], receive, send) -> None:
        if method in ("GET", "HEAD"):
            # Le code n'est consommé qu'au clic : un aperçu de lien automatique ne le grille pas
            return await self._page(send, 200, remote.normalize_code(path[len("/connect/"):]))
        if method != "POST" or not self._same_origin(headers):
            return await self._page(send, 403, error="Demande refusée. Scanne à nouveau le QR code.")
        body = b""
        while True:
            msg = await receive()
            if msg["type"] == "http.disconnect":
                return
            body += msg.get("body", b"")
            if len(body) > MAX_LOGIN_BODY:
                return await self._page(send, 413, error="Demande trop longue.")
            if not msg.get("more_body"):
                break
        code = parse_qs(body.decode("latin-1")).get("code", [""])[0]
        token = await run_in_threadpool(remote.redeem, code, headers.get("user-agent", ""))
        if not token:
            return await self._page(send, 401, error="Code incorrect ou expiré. Affiche un nouveau code sur le PC.")
        await self._reply(send, 303, b"", "text/plain", [(b"location", b"/"), self._set_cookie(token, SESSION_DAYS * 86400)])

    async def _logout(self, headers: dict[str, str], send) -> None:
        await run_in_threadpool(remote.revoke_token, self._token(headers) or "")
        await self._reply(send, 200, b'{"ok":true}', "application/json", [self._set_cookie("", 0)])

    async def _page(self, send, status: int, code: str = "", error: str = "") -> None:
        body = (
            _PAGE.replace("{{error}}", f'<p class="err" role="alert">{html.escape(error)}</p>' if error else "")
            .replace("{{text}}", "Touche le bouton pour contrôler Clipdeck depuis ce téléphone." if code
                     else "Sur le PC, ouvre <b>Téléphone</b> dans Clipdeck, puis scanne le QR code ou saisis le code affiché.")
            .replace("{{code}}", html.escape(code, quote=True))
        )
        await self._reply(send, status, body.encode(), "text/html; charset=utf-8", [
            (b"content-security-policy", b"default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; manifest-src 'self'; form-action 'self'; base-uri 'none'"),
        ])


_PAGE = """<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover"><title>Clipdeck</title>
<link rel="icon" href="/favicon.svg"><link rel="apple-touch-icon" href="/icon-180.png"><link rel="manifest" href="/manifest.webmanifest">
<style>
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;padding:24px;
background:#0c0c0e;color:#ececf0;font:16px/1.5 -apple-system,"Segoe UI",Roboto,sans-serif}
main{width:100%;max-width:340px}img{width:48px;height:48px;border-radius:12px}h1{font-size:22px;margin:16px 0 6px}
p{color:#a1a1aa;margin:0 0 20px}b{color:#ececf0}.err{color:#f2555a}label{display:block;font-size:14px;color:#a1a1aa;margin-bottom:6px}
input,button{width:100%;height:52px;border-radius:10px;font:inherit}
input{background:#1a1a1e;border:1px solid #34343b;color:#ececf0;text-align:center;font:600 22px ui-monospace,Menlo,monospace;letter-spacing:.14em;text-transform:uppercase}
button{margin-top:12px;border:0;background:#e5484d;color:#fff;font-weight:600}
input:focus-visible,button:focus-visible{outline:2px solid #ececf0;outline-offset:2px}
</style></head><body><main><img src="/icon-180.png" alt=""><h1>Connecter ce téléphone</h1>{{error}}<p>{{text}}</p>
<form method="post" action="/connect"><label for="c">Code affiché sur le PC</label>
<input id="c" name="code" value="{{code}}" required maxlength="12" autocomplete="off" autocapitalize="characters" spellcheck="false">
<button>Connecter</button></form></main></body></html>"""
