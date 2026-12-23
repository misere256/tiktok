from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlmodel import Session, select
from starlette.concurrency import run_in_threadpool

from ..db import get_session
from ..models import Render, Scene, utcnow
from ..services import renders, scene_spec
from ..services.clips import media_url
from ..services.scene_templates import TEMPLATES

router = APIRouter(tags=["scenes"])


class SceneIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    template: str | None = None
    spec: dict[str, Any] | None = None
    project_id: int | None = None


class ScenePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    spec: dict[str, Any] | None = None
    project_id: int | None = None
    style_id: int | None = None


class RenderIn(BaseModel):
    quality: Literal["draft", "final"] = "draft"
    engine: Literal["eevee", "cycles", "web"] = "eevee"


def render_out(r: Render) -> dict:
    return {**r.model_dump(exclude={"spec", "cache_key"}), "output": renders.output(r.spec, r.quality), "file_url": media_url(r.file_path), "thumb_url": media_url(r.thumb_path)}


def scene_out(x: Scene, full: bool = False) -> dict:
    out = x.model_dump()
    if full:
        try:
            _, resolved = scene_spec.validate(x.spec)
            out["warnings"] = scene_spec.warnings(resolved)
        except scene_spec.SceneError as exc:
            out["warnings"] = [str(exc)]
    return out


def _get(s: Session, scene_id: int) -> Scene:
    x = s.get(Scene, scene_id)
    if not x:
        raise HTTPException(404, "Scène introuvable")
    return x


def _validate(spec: dict) -> dict:
    try:
        return scene_spec.validate(spec)[0]
    except scene_spec.SceneError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/scenes")
def list_scenes(s: Session = Depends(get_session)):
    thumbs: dict[int, str | None] = {}
    for r in s.exec(select(Render).where(Render.status == "ready").order_by(Render.id)).all():
        if r.scene_id:
            thumbs[r.scene_id] = media_url(r.thumb_path)
    return [{**scene_out(x), "thumb_url": thumbs.get(x.id)} for x in s.exec(select(Scene).order_by(Scene.updated_at.desc())).all()]


@router.get("/scenes/templates")
def templates():
    return [{"id": k, **t} for k, t in TEMPLATES.items()]


@router.get("/scenes/fonts/{name}")
def font(name: Literal["Anton", "BebasNeue", "Montserrat-ExtraBold"]):
    """Mêmes polices dans l'aperçu, le rendu et les sous-titres."""
    return FileResponse(renders.FONTS / f"{name}.ttf", media_type="font/ttf", headers={"Cache-Control": "public, max-age=604800"})


@router.post("/scenes")
def create_scene(body: SceneIn, s: Session = Depends(get_session)):
    if body.template:
        if body.template not in TEMPLATES:
            raise HTTPException(404, "Modèle introuvable")
        spec, origin = TEMPLATES[body.template]["spec"], "template"
    elif body.spec:
        spec, origin = body.spec, "manual"
    else:
        raise HTTPException(422, "Choisis un modèle")
    x = Scene(name=body.name.strip() or "Scène", spec=_validate(spec), origin=origin, project_id=body.project_id)
    s.add(x)
    s.commit()
    s.refresh(x)
    return scene_out(x, True)


@router.get("/scenes/{scene_id}")
def get_scene(scene_id: int, s: Session = Depends(get_session)):
    rows = s.exec(select(Render).where(Render.scene_id == scene_id).order_by(Render.id.desc())).all()
    return {**scene_out(_get(s, scene_id), True), "renders": [render_out(r) for r in rows]}


@router.patch("/scenes/{scene_id}")
def update_scene(scene_id: int, body: ScenePatch, s: Session = Depends(get_session)):
    x = _get(s, scene_id)
    for k, v in body.model_dump(exclude_unset=True).items():
        if k == "spec":
            if v is not None:
                x.spec = _validate(v)
        elif v is not None or k in ("project_id", "style_id"):
            setattr(x, k, v)
    x.updated_at = utcnow()
    s.add(x)
    s.commit()
    s.refresh(x)
    return scene_out(x, True)


@router.delete("/scenes/{scene_id}")
def delete_scene(scene_id: int, s: Session = Depends(get_session)):
    x = _get(s, scene_id)
    rows = s.exec(select(Render).where(Render.scene_id == scene_id)).all()
    drop = [r.id for r in rows if r.status != "ready"]
    # Les vidéos déjà rendues restent disponibles pour les montages
    for r in rows:
        if r.status == "ready":
            r.scene_id = None
            s.add(r)
    s.delete(x)
    s.commit()
    for rid in drop:
        renders.delete(rid)
    return {"ok": True}


# ---------------------------------------------------------------- Rendus


@router.post("/scenes/{scene_id}/render")
def start_render(scene_id: int, body: RenderIn):
    try:
        return render_out(renders.start(scene_id, body.quality, body.engine))
    except (renders.RenderError, scene_spec.SceneError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/renders")
def list_renders(s: Session = Depends(get_session)):
    return [render_out(r) for r in s.exec(select(Render).order_by(Render.id.desc()).limit(300)).all()]


@router.put("/renders/{render_id}/frames/{index}")
async def put_frame(render_id: int, index: int, request: Request):
    data = b""
    async for chunk in request.stream():
        data += chunk
        if len(data) > 30_000_000:
            raise HTTPException(413, "Image trop grosse")
    try:
        await run_in_threadpool(renders.save_frame, render_id, index, data)
    except renders.RenderError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {"ok": True}


@router.post("/renders/{render_id}/finish")
def finish(render_id: int):
    try:
        return render_out(renders.finish_web(render_id))
    except renders.RenderError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/renders/{render_id}/stop")
def stop(render_id: int):
    renders.stop(render_id)
    return {"ok": True}


@router.delete("/renders/{render_id}")
def delete_render(render_id: int):
    renders.delete(render_id)
    return {"ok": True}
