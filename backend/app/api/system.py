"""Fonctions système de l'app installée : ouvrir le dossier des extraits, AirDrop."""
import os
import subprocess
import sys
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from .. import desktop
from ..config import DESKTOP, MEDIA_DIR
from ..db import get_session
from ..models import Clip, Montage
from ..services.media import media_file

router = APIRouter(prefix="/system", tags=["system"])

PLATFORM = "windows" if sys.platform == "win32" else "mac" if sys.platform == "darwin" else "linux"


@router.get("")
def info():
    return {
        "desktop": DESKTOP,
        "platform": PLATFORM,
        "airdrop": DESKTOP and desktop.airdrop is not None,
        "media_dir": str(MEDIA_DIR / "clips") if DESKTOP else None,
        "remote": False,  # True quand la page est ouverte depuis un téléphone (voir remote_gate.py)
    }


def _clip_path(c: Clip | None) -> Path | None:
    if not c or not c.file_path:
        return None
    p = (MEDIA_DIR / c.file_path).resolve()
    return p if p.is_file() and p.is_relative_to(MEDIA_DIR.resolve()) else None


def open_folder(folder: Path, target: Path | None = None) -> None:
    """Montre un dossier dans l'explorateur, en sélectionnant `target` s'il est donné."""
    if PLATFORM == "windows":
        if target:
            subprocess.Popen(["explorer", f"/select,{target}"])
        else:
            os.startfile(folder)  # type: ignore[attr-defined]
    elif PLATFORM == "mac":
        subprocess.Popen(["open", "-R", str(target)] if target else ["open", str(folder)])
    else:
        subprocess.Popen(["xdg-open", str(target.parent if target else folder)])


class RevealIn(BaseModel):
    clip_id: int | None = None
    montage_id: int | None = None


@router.post("/reveal")
def reveal(body: RevealIn, s: Session = Depends(get_session)):
    """Ouvre le dossier des extraits (en sélectionnant le fichier si un extrait est donné)."""
    if not DESKTOP:
        raise HTTPException(400, "Disponible uniquement dans l'app installée")
    folder = MEDIA_DIR / "clips"
    folder.mkdir(parents=True, exist_ok=True)
    target = _clip_path(s.get(Clip, body.clip_id)) if body.clip_id else None
    if body.montage_id:
        m = s.get(Montage, body.montage_id)
        target = media_file(m.file_path) if m else None
        if not target:
            raise HTTPException(404, "Fichier introuvable")
        folder = target.parent
    open_folder(folder, target)
    return {"ok": True}


class AirdropIn(BaseModel):
    clip_ids: list[int] = Field(default_factory=list, max_length=200)
    project_id: int | None = None


@router.post("/airdrop")
def airdrop(body: AirdropIn, s: Session = Depends(get_session)):
    if not DESKTOP or desktop.airdrop is None:
        raise HTTPException(400, "AirDrop n'est disponible que dans l'app Mac")
    if body.project_id is not None:
        clips = s.exec(select(Clip).where(Clip.project_id == body.project_id)).all()
    else:
        clips = s.exec(select(Clip).where(Clip.id.in_(body.clip_ids))).all()
    paths = [p for p in (_clip_path(c) for c in clips if c.status == "ready") if p]
    if not paths:
        raise HTTPException(422, "Aucun extrait prêt")
    desktop.airdrop(paths)
    return {"ok": True, "count": len(paths)}
