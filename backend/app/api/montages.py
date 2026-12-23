from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from ..db import get_session
from ..jobs import runner
from ..models import Montage, utcnow
from ..services import montage
from ..services.clips import media_url
from ..services.scene_spec import fingerprint

router = APIRouter(prefix="/montages", tags=["montages"])


class MontageIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    project_id: int | None = None


class Stats(BaseModel):
    views: int | None = Field(None, ge=0)
    likes: int | None = Field(None, ge=0)
    comments: int | None = Field(None, ge=0)
    shares: int | None = Field(None, ge=0)


class MontagePatch(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    spec: dict[str, Any] | None = None
    caption: str | None = Field(None, max_length=4000)
    review: Literal["todo", "approved", "published"] | None = None
    published_url: str | None = Field(None, max_length=2000, pattern=r"^(https?://\S+)?$")
    stats: Stats | None = None
    project_id: int | None = None
    style_id: int | None = None


class CaptionsIn(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)
    start: float = Field(0, ge=0)
    end: float = Field(gt=0, le=montage.MAX_SECONDS)
    words_per_cue: int = Field(4, ge=1, le=10)


def montage_out(m: Montage) -> dict:
    version = int(m.updated_at.timestamp())
    return {**m.model_dump(exclude={"rendered_key"}), "file_url": f"{media_url(m.file_path)}?v={version}" if m.file_path else None,
            "thumb_url": f"{media_url(m.thumb_path)}?v={version}" if m.thumb_path else None, "up_to_date": m.rendered_key == fingerprint(m.spec)}


def _full(m: Montage, s: Session) -> dict:
    p = montage.plan(montage.validate(m.spec), s)
    return {**montage_out(m), "duration": p["duration"], "problems": p["problems"],
            "timeline": [{"at": r["at"], "duration": round(r["frames"] / m.spec.get("fps", 30), 3), "loops": r["frames"] > r["base"]} if r else None for r in p["rows"]]}


def _get(s: Session, montage_id: int) -> Montage:
    m = s.get(Montage, montage_id)
    if not m:
        raise HTTPException(404, "Montage introuvable")
    return m


@router.get("")
def list_montages(s: Session = Depends(get_session)):
    return [montage_out(m) for m in s.exec(select(Montage).order_by(Montage.updated_at.desc())).all()]


@router.post("")
def create_montage(body: MontageIn, s: Session = Depends(get_session)):
    m = Montage(title=body.title, project_id=body.project_id, spec=montage.validate({}))
    s.add(m)
    s.commit()
    s.refresh(m)
    return _full(m, s)


@router.post("/captions")
def captions(body: CaptionsIn):
    if body.end <= body.start:
        raise HTTPException(422, "La fin doit être après le début")
    return montage.cues_from_text(body.text, body.start, body.end, body.words_per_cue)


@router.get("/{montage_id}")
def get_montage(montage_id: int, s: Session = Depends(get_session)):
    return _full(_get(s, montage_id), s)


@router.patch("/{montage_id}")
def update_montage(montage_id: int, body: MontagePatch, s: Session = Depends(get_session)):
    m = _get(s, montage_id)
    changes = body.model_dump(exclude_unset=True)
    if changes.get("spec") is not None:
        try:
            changes["spec"] = montage.validate(changes["spec"])
        except montage.MontageError as exc:
            raise HTTPException(422, str(exc)) from exc
    if changes.get("review") in ("approved", "published") and m.review == "todo":
        # On ne valide que ce qu'on a vu : la version finale, à jour
        if m.status != "ready" or m.quality != "final" or m.rendered_key != fingerprint(changes.get("spec") or m.spec):
            raise HTTPException(409, "Lance d'abord la version finale, puis regarde-la avant de valider")
    for k, v in changes.items():
        if v is not None or k in ("project_id", "style_id"):
            setattr(m, k, v)
    m.updated_at = utcnow()
    s.add(m)
    s.commit()
    s.refresh(m)
    return _full(m, s)


@router.post("/{montage_id}/render")
def render(montage_id: int, quality: Literal["draft", "final"] = "draft", s: Session = Depends(get_session)):
    try:
        montage.start(montage_id, quality)
    except montage.MontageError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _full(_get(s, montage_id), s)


@router.post("/{montage_id}/stop")
def stop(montage_id: int, s: Session = Depends(get_session)):
    m = _get(s, montage_id)
    if m.status in ("pending", "processing") and (not m.job_id or not runner.cancel(m.job_id)):
        montage.update(montage_id, status="cancelled")
    return {"ok": True}


@router.delete("/{montage_id}")
def delete_montage(montage_id: int):
    montage.delete(montage_id)
    return {"ok": True}
