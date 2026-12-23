"""Envoi d'extraits vers un téléphone du réseau local (QR code)."""
import ipaddress
import re

import segno
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from ..config import DESKTOP, LAN_IP, MEDIA_DIR, SHARE_PUBLIC_PORT, SHARE_TTL
from ..db import get_session
from ..models import Clip, Montage, Project
from ..services import share as shares
from ..services.clips import media_url
from ..services.netinfo import detect_lan_ip

router = APIRouter(prefix="/share", tags=["share"])

_HOST_RE = re.compile(r"^[A-Za-z0-9.-]{1,253}$")


class ShareIn(BaseModel):
    clip_ids: list[int] = Field(default_factory=list, max_length=500)
    project_id: int | None = None
    montage_id: int | None = None
    # Adresse du PC sur le réseau local, vue par le téléphone (IP détectée au démarrage ou saisie)
    host: str | None = None


def _check_host(host: str) -> str:
    host = host.strip()
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        if not _HOST_RE.match(host):
            raise HTTPException(422, "Adresse invalide")
        return host  # nom local, ex. mon-mac.local
    if ip.is_loopback or ip.is_unspecified:
        raise HTTPException(422, "Il faut l'adresse du PC sur le Wi-Fi, pas localhost")
    return f"[{ip}]" if ip.version == 6 else str(ip)


def _default_host() -> str | None:
    # Docker : IP fournie au démarrage · app installée : détectée à chaque fois (le Wi-Fi peut changer)
    return LAN_IP or (detect_lan_ip() if DESKTOP else None)


@router.get("/config")
def config():
    return {"lan_ip": _default_host(), "port": SHARE_PUBLIC_PORT, "ttl": SHARE_TTL}


@router.post("")
def create(body: ShareIn, s: Session = Depends(get_session)):
    default = _default_host()
    if not body.host and not default:
        raise HTTPException(422, "Adresse du PC sur le réseau local inconnue")
    host = _check_host(body.host or default)

    clips: list[Clip] | list[Montage]
    if body.montage_id is not None:
        m = s.get(Montage, body.montage_id)
        if not m:
            raise HTTPException(404, "Montage introuvable")
        clips, title = [m], m.title
    elif body.project_id is not None:
        project = s.get(Project, body.project_id)
        if not project:
            raise HTTPException(404, "Projet introuvable")
        clips = s.exec(select(Clip).where(Clip.project_id == body.project_id).order_by(Clip.created_at)).all()
        title = project.title
    else:
        if not body.clip_ids:
            raise HTTPException(422, "Aucun extrait à partager")
        clips = s.exec(select(Clip).where(Clip.id.in_(body.clip_ids)).order_by(Clip.created_at)).all()
        title = clips[0].label or clips[0].source_title if len(clips) == 1 else "Sélection d'extraits"

    files: list[shares.SharedFile] = []
    local_urls: dict[int, str | None] = {}
    for c in clips:
        # Un montage garde son dernier fichier pendant qu'un nouvel aperçu se calcule
        if not c.file_path or (isinstance(c, Clip) and c.status != "ready"):
            continue
        path = (MEDIA_DIR / c.file_path).resolve()
        if not path.is_file() or not path.is_relative_to(MEDIA_DIR.resolve()):
            continue
        files.append(shares.SharedFile(id=c.id, name=path.name, path=path, size=path.stat().st_size, vertical=isinstance(c, Montage) or c.aspect == "9:16"))
        local_urls[c.id] = media_url(c.file_path)
    if not files:
        raise HTTPException(422, "Aucun extrait prêt à partager")

    try:
        share = shares.create(title or "Clipdeck", files)
    except OSError as exc:
        raise HTTPException(500, f"Impossible de démarrer le partage : {exc}") from exc

    url = f"http://{host}:{SHARE_PUBLIC_PORT}/s/{share.token}"
    qr = segno.make(url, error="m")
    return {
        "token": share.token,
        "url": url,
        "expires_at": share.expires_at,
        "ttl": SHARE_TTL,
        "title": share.title,
        "files": [{"id": f.id, "name": f.name, "size": f.size, "local_url": local_urls.get(f.id)} for f in files],
        "qr_svg": qr.svg_inline(border=2, dark="#0c0c0e", light="#ffffff", omitsize=True),
    }


@router.get("/{token}")
def status(token: str):
    share = shares.get(token)
    if not share:
        raise HTTPException(410, "Partage expiré")
    return {"expires_at": share.expires_at, "downloads": share.downloads}


@router.delete("/{token}")
def revoke(token: str):
    shares.revoke(token)
    return {"ok": True}
