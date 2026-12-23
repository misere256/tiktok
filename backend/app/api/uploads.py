"""Réception d'un fichier envoyé tel quel (corps de la requête) : écrit au fil de l'eau, jamais en mémoire."""
import time
import uuid
from pathlib import Path

from fastapi import HTTPException, Request

from ..config import TMP_DIR


async def receive(request: Request, limit: int, suffix: str) -> Path:
    path = TMP_DIR / f"envoi-{uuid.uuid4().hex}{suffix}"
    size = 0
    try:
        with path.open("wb") as fh:
            async for chunk in request.stream():
                size += len(chunk)
                if size > limit:
                    raise HTTPException(413, f"Fichier trop gros (max {limit // 1024**2} Mo)")
                fh.write(chunk)
        if not size:
            raise HTTPException(422, "Fichier vide")
        return path
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def cleanup() -> None:
    """Envois abandonnés (app fermée en plein transfert). Un exemple en attente peut encore utiliser les plus récents."""
    for p in TMP_DIR.glob("envoi-*"):
        try:
            if time.time() - p.stat().st_mtime > 2 * 86400:
                p.unlink()
        except OSError:
            pass
