"""Réglages du studio (chemin de Blender, connexion à Claude) : un fichier lisible par le seul utilisateur."""
import json
import os
import threading
from typing import Any

from ..config import DATA_DIR

PATH = DATA_DIR / "studio.json"
_lock = threading.Lock()


def load() -> dict[str, Any]:
    try:
        data = json.loads(PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save(**changes: Any) -> dict[str, Any]:
    """Modifie des réglages ; None efface."""
    with _lock:
        data = {k: v for k, v in {**load(), **changes}.items() if v is not None}
        write_private(PATH, json.dumps(data, ensure_ascii=False))
        return data


def write_private(path, text: str) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    # Droits limités dès la création : le contenu n'est jamais lisible par un autre compte
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(text)
    tmp.replace(path)
