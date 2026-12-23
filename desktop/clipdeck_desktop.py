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
                # macOS / Linux : un port tout juste libéré reste en TIME_WAIT ; uvicorn le réutilise
                # (SO_REUSEADDR), le test doit faire pareil sinon l'app change de port à chaque relance rapide.
                # (Sous Windows, SO_REUSEADDR permettrait de voler un port occupé : pas utilisé.)
                if sys.platform != "win32":
                    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
        except OSError:
            continue
    raise RuntimeError("Aucun port local disponible")


def start_server(port: int):
    import uvicorn

    os.environ["CLIPDECK_PORT"] = str(port)  # l'extension Claude retrouve l'app à cette adresse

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


def patch_old_macos_webkit() -> None:
    """macOS < 11.3 : pywebview appelle WKNavigationAction.shouldPerformDownload (apparu en 11.3) à chaque
    navigation. Sans cette méthode, l'appel échoue, la navigation n'est jamais autorisée et la fenêtre reste
    vide (noire). On ajoute la méthode manquante, qui répond « pas un téléchargement »."""
    if sys.platform != "darwin":
        return
    log = logging.getLogger("clipdeck")
    try:
        import objc  # type: ignore[import-not-found]
        import WebKit  # type: ignore[import-not-found]

        cls = WebKit.WKNavigationAction
        if cls.instancesRespondToSelector_("shouldPerformDownload"):
            return

        @objc.typedSelector(b"Z@:")
        def shouldPerformDownload(self):  # noqa: N802
            return False

        objc.classAddMethods(cls, [shouldPerformDownload])
        log.info("WebKit ancien : shouldPerformDownload ajouté (macOS < 11.3)")
    except Exception:
        log.exception("Correctif WebKit pour ancien macOS impossible")


def log_environment() -> None:
    import platform

    log = logging.getLogger("clipdeck")
    if sys.platform == "darwin":
        osname = f"macOS {platform.mac_ver()[0]} ({platform.machine()})"
    elif sys.platform == "win32":
        osname = f"Windows {platform.version()} ({platform.machine()})"
    else:
        osname = platform.platform()
    try:
        from importlib.metadata import version

        pv = version("pywebview")
    except Exception:
        pv = "?"
    log.info("Système : %s · Python %s · pywebview %s", osname, platform.python_version(), pv)


def log_tools_in_background() -> None:
    """Note dans le journal si les outils embarqués démarrent sur ce système."""
    def run():
        import subprocess

        log = logging.getLogger("clipdeck.tools")
        for tool, arg in (("ffmpeg", "-version"), ("ffprobe", "-version"), ("deno", "--version")):
            try:
                p = subprocess.run([tool, arg], capture_output=True, text=True, errors="replace", timeout=120)
                if p.returncode == 0:
                    log.info("%s OK : %s", tool, p.stdout.splitlines()[0][:80])
                else:
                    log.error("%s ne démarre pas (code %s) : %s", tool, p.returncode, p.stderr.strip()[:600])
            except Exception as exc:
                log.error("%s ne démarre pas : %s", tool, exc)

    threading.Thread(target=run, name="tools-check", daemon=True).start()


ROOT_CHILDREN_JS = "document.getElementById('root') ? document.getElementById('root').children.length : -1"


def selftest(window, result_file: str) -> None:
    """Mode test (CI) : vérifie que l'interface s'affiche réellement dans la fenêtre native, puis ferme."""
    log = logging.getLogger("clipdeck.selftest")
    ok, detail = False, "page jamais chargée"
    try:
        if window.events.loaded.wait(30):
            for _ in range(40):
                n = window.evaluate_js(ROOT_CHILDREN_JS)
                if isinstance(n, (int, float)) and n > 0:
                    ok, detail = True, f"interface affichée ({int(n)} éléments racine)"
                    break
                time.sleep(0.5)
            else:
                body = window.evaluate_js("document.body ? document.body.innerText.slice(0, 2000) : ''")
                detail = f"interface vide après 20 s ; texte de la page : {body!r}"
        if sys.platform == "darwin":
            import subprocess

            subprocess.run(["screencapture", "-x", str(Path(result_file).with_suffix(".png"))], timeout=20)
    except Exception as exc:
        detail = f"erreur pendant le test : {exc!r}"
    log.info("SELFTEST %s : %s", "OK" if ok else "ECHEC", detail)
    Path(result_file).write_text(("OK " if ok else "ECHEC ") + detail, encoding="utf-8")
    window.destroy()


# ---------------------------------------------------------------- Main

def main() -> int:
    parser = argparse.ArgumentParser(prog=APP_NAME)
    parser.add_argument("--headless", action="store_true", help="serveur seul, sans fenêtre")
    parser.add_argument("--port", type=int, default=PREFERRED_PORT)
    parser.add_argument("--debug", action="store_true", help="active l'inspecteur web (clic droit → Inspecter)")
    parser.add_argument("--selftest", metavar="FICHIER", help="ouvre la fenêtre, vérifie l'affichage, écrit le résultat et quitte")
    args, _unknown = parser.parse_known_args()  # macOS peut ajouter -psn_…
    debug = args.debug or os.environ.get("CLIPDECK_DEBUG") == "1"

    data_dir = configure_environment()
    configure_logging(data_dir)
    log = logging.getLogger("clipdeck")
    log_environment()
    hide_child_consoles()
    use_updated_ytdlp(data_dir)

    # Déjà ouverte ? On affiche simplement une nouvelle fenêtre sur l'instance existante
    if not args.headless and not args.selftest and is_clipdeck(args.port):
        url, server = f"http://127.0.0.1:{args.port}/", None
    else:
        port = free_port(args.port)
        server = start_server(port)
        url = f"http://127.0.0.1:{port}/"
        update_ytdlp_in_background(data_dir)
        log_tools_in_background()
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

        patch_old_macos_webkit()
        install_native_bridge()
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
        window = webview.create_window(
            APP_NAME, url, width=1440, height=900, min_size=(1000, 660), background_color="#0c0c0e", text_select=True
        )
        window.events.loaded += lambda: log.info("Page chargée dans la fenêtre")
        func, func_args = (selftest, (window, args.selftest)) if args.selftest else (None, ())
        webview.start(func, func_args, debug=debug, private_mode=False, storage_path=str(data_dir / "webview"))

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
