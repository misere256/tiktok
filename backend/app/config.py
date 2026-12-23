"""Configuration centrale (chemins, réglages). Tout est surchargeable par variables d'env."""
import os
from pathlib import Path

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
# En mode app (desktop), les vidéos vont dans le dossier Vidéos / Films de l'utilisateur
MEDIA_DIR = Path(os.environ.get("MEDIA_DIR", str(DATA_DIR / "media")))
TMP_DIR = DATA_DIR / "tmp"
DB_PATH = DATA_DIR / "clipdeck.db"
FRONTEND_DIST = Path(os.environ.get("FRONTEND_DIST", "/app/frontend_dist"))

# Mode application installée (lanceur desktop) : active les fonctions natives (dossier, AirDrop…)
DESKTOP = os.environ.get("CLIPDECK_DESKTOP") == "1"

JOB_WORKERS = int(os.environ.get("JOB_WORKERS", "2"))
# Qualité max des extraits téléchargés
MAX_HEIGHT = int(os.environ.get("MAX_HEIGHT", "1080"))


def ensure_dirs() -> None:
    for d in (DATA_DIR, MEDIA_DIR, TMP_DIR):
        d.mkdir(parents=True, exist_ok=True)


ensure_dirs()

# Partage vers mobile (réseau local) : port interne du serveur de partage, port publié sur la machine
# hôte (celui que le téléphone appelle), durée de validité d'un lien et IP du PC sur le Wi-Fi
SHARE_PORT = int(os.environ.get("SHARE_PORT", "8766"))
SHARE_PUBLIC_PORT = int(os.environ.get("SHARE_PUBLIC_PORT", str(SHARE_PORT)))
SHARE_TTL = int(os.environ.get("SHARE_TTL", "600"))
LAN_IP = os.environ.get("CLIPDECK_LAN_IP", "").strip()

# Contrôle depuis le téléphone : serveur séparé, authentifié (voir services/remote.py)
REMOTE_PORT = int(os.environ.get("REMOTE_PORT", "8767"))
REMOTE_PUBLIC_PORT = int(os.environ.get("REMOTE_PUBLIC_PORT", str(REMOTE_PORT)))
REMOTE_STATE = DATA_DIR / "remote.json"
TUNNEL_DIR = DATA_DIR / "tunnel"
TUNNEL_SCRIPT = FRONTEND_DIST / "tunnel" / "bridge.js"

# Port de l'app installée, donné par le lanceur : permet à l'extension Claude de la retrouver
SERVER_PORT = int(os.environ.get("CLIPDECK_PORT", "0"))
