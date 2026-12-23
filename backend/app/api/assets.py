from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlmodel import Session, select
from starlette.concurrency import run_in_threadpool

from ..db import engine, get_session
from ..models import Asset, Montage, Scene
from ..services import assets, media
from ..services.clips import media_url
from .uploads import receive

router = APIRouter(prefix="/assets", tags=["assets"])


class AssetPatch(BaseModel):
    name: str = Field(min_length=1, max_length=200)


def asset_out(a: Asset) -> dict:
    return {**a.model_dump(), "file_url": media_url(a.file_path)}


@router.get("")
def list_assets(kind: str | None = None, s: Session = Depends(get_session)):
    q = select(Asset).where(Asset.kind == kind) if kind else select(Asset)
    return [asset_out(a) for a in s.exec(q.order_by(Asset.id.desc())).all()]


@router.put("")
async def upload(name: str, request: Request):
    try:
        _, ext = assets.kind_of(name)
        tmp = await receive(request, assets.MAX_BYTES, ext)
        try:
            return await run_in_threadpool(_register, tmp, name)
        finally:
            tmp.unlink(missing_ok=True)
    except assets.AssetError as exc:
        raise HTTPException(422, str(exc)) from exc


def _register(tmp, name: str) -> dict:
    with Session(engine) as s:
        return asset_out(assets.register(s, tmp, name))


@router.patch("/{asset_id}")
def rename(asset_id: int, body: AssetPatch, s: Session = Depends(get_session)):
    a = s.get(Asset, asset_id)
    if not a:
        raise HTTPException(404, "Fichier introuvable")
    a.name = body.name
    s.add(a)
    s.commit()
    s.refresh(a)
    return asset_out(a)


def _uses(s: Session, asset_id: int) -> list[str]:
    out = [f"la scène « {x.name} »" for x in s.exec(select(Scene)).all() if any(isinstance(o, dict) and o.get("asset_id") == asset_id for o in x.spec.get("objects") or [])]
    for m in s.exec(select(Montage)).all():
        refs = [seg.get("id") for seg in m.spec.get("segments") or [] if seg.get("source") == "asset"]
        refs += [(m.spec.get(k) or {}).get("asset_id") for k in ("music", "voice")]
        if asset_id in refs:
            out.append(f"le montage « {m.title} »")
    return out


@router.delete("/{asset_id}")
def delete_asset(asset_id: int, s: Session = Depends(get_session)):
    a = s.get(Asset, asset_id)
    if not a:
        raise HTTPException(404, "Fichier introuvable")
    uses = _uses(s, asset_id)
    if uses:
        raise HTTPException(409, "Fichier utilisé par " + ", ".join(uses[:3]))
    path = media.media_file(a.file_path)
    s.delete(a)
    s.commit()
    if path:
        path.unlink(missing_ok=True)
    return {"ok": True}
