"""Lanceur de l'application installée Clipdeck (Windows / macOS).

Démarre le serveur local (FastAPI) sur 127.0.0.1 et l'affiche dans une fenêtre native (pywebview).
Tout est embarqué : Python, ffmpeg, deno (runtime JS de yt-dlp) et l'interface compilée.

    Clipdeck                 fenêtre de l'app
    Clipdeck --headless      serveur seul (tests / diagnostic), http://127.0.0.1:<port>
"""
from __future__ import annotations

import argparse
import logging
import os
import socket
import sys
import threading
import time
import urllib.request
from pathlib import Path

APP_NAME = "Clipdeck"
PREFERRED_PORT = 8765

if not getattr(sys, "frozen", False):  # lancement depuis les sources : rend le backend importable
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))


# ---------------------------------------------------------------- Emplacements

def resource_dir() -> Path:
    """Fichiers embarqués (interface, binaires) : dossier PyInstaller, ou le dépôt en développement."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent / "build"


def user_dirs() -> tuple[Path, Path]:
    """(données de l'app, dossier des vidéos exportées)."""
    home = Path.home()
    if sys.platform == "win32":
        data = Path(os.environ.get("LOCALAPPDATA", home / "AppData" / "Local")) / APP_NAME
        media = home / "Videos" / APP_NAME
    elif sys.platform == "darwin":
        data = home / "Library" / "Application Support" / APP_NAME
        media = home / "Movies" / APP_NAME
    else:
        data = Path(os.environ.get("XDG_DATA_HOME", home / ".local" / "share")) / APP_NAME.lower()
        media = home / "Videos" / APP_NAME
    return data, media


def configure_environment() -> Path:
    res = resource_dir()
    data, media = user_dirs()
    # Surchargeables (tests) ; sinon emplacements standards de l'utilisateur
    os.environ.setdefault("DATA_DIR", str(data))
    os.environ.setdefault("MEDIA_DIR", str(media))
    os.environ.setdefault("FRONTEND_DIST", str(res / "frontend_dist"))
    os.environ["CLIPDECK_DESKTOP"] = "1"
    # ffmpeg, ffprobe et deno embarqués passent avant ceux du système
    bin_dir = res / "bin"
    if bin_dir.is_dir():
        os.environ["PATH"] = str(bin_dir) + os.pathsep + os.environ.get("PATH", "")
    # Certificats HTTPS fiables même sur un vieux macOS
    try:
        import certifi

        os.environ.setdefault("SSL_CERT_FILE", certifi.where())
    except ImportError:
        pass
    Path(os.environ["DATA_DIR"]).mkdir(parents=True, exist_ok=True)
    return Path(os.environ["DATA_DIR"])


def configure_logging(data_dir: Path) -> None:
    log_file = data_dir / "clipdeck.log"
    # Journal tournant simple : on repart de zéro s'il devient gros
    if log_file.exists() and log_file.stat().st_size > 5_000_000:
        log_file.replace(data_dir / "clipdeck.old.log")
    stream = open(log_file, "a", encoding="utf-8", buffering=1)  # noqa: SIM115
    # App fenêtrée (sans console) : stdout/stderr n'existent pas, uvicorn/yt-dlp planteraient
    if sys.stdout is None or getattr(sys, "frozen", False):
        sys.stdout = stream
    if sys.stderr is None or getattr(sys, "frozen", False):
        sys.stderr = stream
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.StreamHandler(stream)],
        force=True,
    )


def hide_child_consoles() -> None:
    """Windows : ffmpeg/deno lancés par l'app ne doivent pas ouvrir de fenêtre noire."""
    if sys.platform != "win32":
        return
    import subprocess

    no_window = 0x08000000  # CREATE_NO_WINDOW
    original = subprocess.Popen.__init__

    def patched(self, *args, **kwargs):
        if not kwargs.get("creationflags"):
            kwargs["creationflags"] = no_window
        original(self, *args, **kwargs)

    subprocess.Popen.__init__ = patched  # type: ignore[method-assign]


# ---------------------------------------------------------------- yt-dlp à jour

YTDLP_LATEST = "https://github.com/yt-dlp/yt-dlp/releases/latest"


def use_updated_ytdlp(data_dir: Path) -> None:
    """YouTube change souvent : une version plus récente de yt-dlp, téléchargée lors d'un lancement
    précédent, est prioritaire sur celle embarquée dans l'app."""
    z = data_dir / "yt-dlp" / "yt-dlp.zip"
    if z.is_file():
        sys.path.insert(0, str(z))


def update_ytdlp_in_background(data_dir: Path) -> None:
    def run():
        log = logging.getLogger("clipdeck.update")
        try:
            import hashlib
            import zipfile

            from yt_dlp.version import __version__ as current

            with urllib.request.urlopen(urllib.request.Request(YTDLP_LATEST, method="HEAD"), timeout=15) as r:
                latest = r.geturl().rstrip("/").rsplit("/", 1)[-1]
            if not latest or latest <= current:
                log.info("yt-dlp à jour (%s)", current)
                return
            base = f"https://github.com/yt-dlp/yt-dlp/releases/download/{latest}"
            with urllib.request.urlopen(f"{base}/SHA2-256SUMS", timeout=30) as r:
                sums = dict(line.split()[::-1] for line in r.read().decode().splitlines() if line.strip())
            with urllib.request.urlopen(f"{base}/yt-dlp", timeout=120) as r:
                payload = r.read()
            if hashlib.sha256(payload).hexdigest() != sums.get("yt-dlp"):
                log.warning("Mise à jour yt-dlp ignorée : empreinte invalide")
                return
            target_dir = data_dir / "yt-dlp"
            target_dir.mkdir(exist_ok=True)
            tmp = target_dir / "yt-dlp.zip.part"
            tmp.write_bytes(payload)
            with zipfile.ZipFile(tmp) as zf:
                if "yt_dlp/__init__.py" not in zf.namelist():
                    raise ValueError("archive inattendue")
            tmp.replace(target_dir / "yt-dlp.zip")
            log.info("yt-dlp %s téléchargé (actif au prochain lancement, actuel %s)", latest, current)
        except Exception as exc:  # hors ligne, GitHub indisponible… sans conséquence
            log.info("Vérification de mise à jour yt-dlp impossible : %s", exc)

    threading.Thread(target=run, name="ytdlp-update", daemon=True).start()


# ---------------------------------------------------------------- Serveur

def is_clipdeck(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1) as r:
            return r.status == 200 and b'"ok"' in r.read()
    except Exception:
        return False


def free_port(preferred: int) -> int:
    for port in (preferred, 0):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
        except OSError:
            continue
    raise RuntimeError("Aucun port local disponible")


def start_server(port: int):
    import uvicorn

    from app.main import app  # importé après la configuration de l'environnement

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None, access_log=False, lifespan="on")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, name="server", daemon=True)
    thread.start()
    for _ in range(300):
        if server.started:
            return server
        if not thread.is_alive():
            raise RuntimeError("Le serveur n'a pas pu démarrer (voir clipdeck.log)")
        time.sleep(0.05)
    raise RuntimeError("Le serveur met trop de temps à démarrer")


# ---------------------------------------------------------------- Fonctions natives

def install_native_bridge() -> None:
    from app import desktop

    if sys.platform == "darwin":
        try:
            from AppKit import NSURL, NSSharingService  # type: ignore[import-not-found]
            from PyObjCTools import AppHelper  # type: ignore[import-not-found]

            try:
                from AppKit import NSSharingServiceNameSendViaAirDrop as AIRDROP  # type: ignore[import-not-found]
            except ImportError:
                AIRDROP = "com.apple.share.AirDrop.send"

            def airdrop(paths):
                def run():
                    service = NSSharingService.sharingServiceNamed_(AIRDROP)
                    items = [NSURL.fileURLWithPath_(str(p)) for p in paths]
                    if service is not None and service.canPerformWithItems_(items):
                        service.performWithItems_(items)
                    else:
                        logging.getLogger("clipdeck").warning("AirDrop indisponible (Wi-Fi / Bluetooth coupés ?)")

                AppHelper.callAfter(run)  # AppKit n'accepte que le thread principal

            desktop.airdrop = airdrop
        except Exception as exc:
            logging.getLogger("clipdeck").warning("AirDrop désactivé : %s", exc)


# ---------------------------------------------------------------- Main

def main() -> int:
    parser = argparse.ArgumentParser(prog=APP_NAME)
    parser.add_argument("--headless", action="store_true", help="serveur seul, sans fenêtre")
    parser.add_argument("--port", type=int, default=PREFERRED_PORT)
    args, _unknown = parser.parse_known_args()  # macOS peut ajouter -psn_…

    data_dir = configure_environment()
    configure_logging(data_dir)
    log = logging.getLogger("clipdeck")
    hide_child_consoles()
    use_updated_ytdlp(data_dir)

    # Déjà ouverte ? On affiche simplement une nouvelle fenêtre sur l'instance existante
    if not args.headless and is_clipdeck(args.port):
        url, server = f"http://127.0.0.1:{args.port}/", None
    else:
        port = free_port(args.port)
        server = start_server(port)
        url = f"http://127.0.0.1:{port}/"
        update_ytdlp_in_background(data_dir)
        import yt_dlp.version

        log.info("Clipdeck prêt sur %s (yt-dlp %s, données %s)", url, yt_dlp.version.__version__, data_dir)

    if args.headless:
        print(url, flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
    else:
        import webview  # pywebview : WebView2 (Windows) / WebKit (macOS)

        install_native_bridge()
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
        webview.settings["ALLOW_DOWNLOADS"] = True
        webview.create_window(
            APP_NAME, url, width=1440, height=900, min_size=(1000, 660), background_color="#0c0c0e", text_select=True
        )
        webview.start(private_mode=False, storage_path=str(data_dir / "webview"))

    if server:
        server.should_exit = True
        time.sleep(0.5)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        logging.getLogger("clipdeck").exception("Erreur fatale")
        raise
