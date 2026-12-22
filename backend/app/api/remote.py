"""Réglage de l'accès depuis un téléphone. Réservé à l'interface du PC : jamais servi par remote_gate."""
from typing import Literal
from urllib.parse import urlsplit

import segno
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from ..config import REMOTE_PUBLIC_PORT
from ..services import remote
from .share import _check_host, _default_host

_LOCAL = {"localhost", "127.0.0.1", "::1"}


def _local_page_only(request: Request) -> None:
    """Un site web ouvert sur ce PC ne doit pas pouvoir activer l'accès ni lire un code (CSRF, DNS rebinding)."""
    origin = request.headers.get("origin")
    if urlsplit(f"//{request.headers.get('host', '')}").hostname not in _LOCAL or (origin and urlsplit(origin).hostname not in _LOCAL):
        raise HTTPException(403, "Disponible uniquement depuis l'app sur ce PC")


router = APIRouter(prefix="/remote", tags=["remote"], dependencies=[Depends(_local_page_only)])


class ModeIn(BaseModel):
    mode: Literal["off", "lan", "remote"]


class PairIn(BaseModel):
    host: str | None = None  # adresse du PC sur le Wi-Fi si la détection a échoué


def _status() -> dict:
    return {**remote.status(), "lan_ip": _default_host()}


@router.get("")
def status():
    return _status()


@router.put("")
def set_mode(body: ModeIn):
    try:
        remote.set_mode(body.mode)
    except remote.RemoteError as exc:
        raise HTTPException(409, str(exc)) from exc
    return _status()


@router.post("/pair")
def pair(body: PairIn):
    st = remote.status()
    if st["mode"] == "remote":
        if not st["url"]:
            raise HTTPException(409, "L'adresse à distance n'est pas encore prête")
        base = st["url"]
    else:
        host = body.host or _default_host()
        if not host:
            raise HTTPException(422, "Adresse du PC sur le réseau local inconnue")
        base = f"http://{_check_host(host)}:{REMOTE_PUBLIC_PORT}"
    try:
        code = remote.new_code()
    except remote.RemoteError as exc:
        raise HTTPException(409, str(exc)) from exc
    url = f"{base}/connect/{code['value']}"
    return {
        "url": url, "base": base, "code": f"{code['value'][:4]}-{code['value'][4:]}", "expires_at": code["expires_at"],
        "qr_svg": segno.make(url, error="m").svg_inline(border=2, dark="#0c0c0e", light="#ffffff", omitsize=True),
    }


@router.delete("/devices/{device_id}")
def revoke(device_id: str):
    remote.revoke(device_id)
    return _status()


@router.post("/reset")
def reset():
    """Change l'adresse publique et déconnecte tous les appareils."""
    try:
        remote.reset_address()
    except RuntimeError as exc:
        raise HTTPException(502, str(exc)) from exc
    return _status()
