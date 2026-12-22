from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, model_validator
from sqlmodel import Session, select

from ..db import get_session
from ..models import Clip, Project
from ..services.clips import create_and_enqueue, enqueue_export, media_url, remove_files

router = APIRouter(prefix="/clips", tags=["clips"])

MAX_CLIP_SECONDS = 600


class ClipIn(BaseModel):
    project_id: int | None = None
    provider: str = "youtube"
    source_id: str
    source_url: str
    source_title: str = ""
    source_channel: str = ""
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    aspect: str = Field("original", pattern=r"^(original|9:16)$")
    crop_x: float = Field(0.5, ge=0, le=1)
    label: str = ""
    tags: list[str] = []
    origin: str = "manual"

    @model_validator(mode="after")
    def _check_range(self):
        if self.end <= self.start:
            raise ValueError("La fin doit être après le début")
        if self.end - self.start > MAX_CLIP_SECONDS:
            raise ValueError(f"Extrait trop long (max {MAX_CLIP_SECONDS // 60} min)")
        return self


class ClipBatchIn(BaseModel):
    items: list[ClipIn]


class ClipPatch(BaseModel):
    label: str | None = None
    tags: list[str] | None = None
    project_id: int | None = None
    detach_project: bool = False


def clip_out(c: Clip) -> dict:
    return {**c.model_dump(), "file_url": media_url(c.file_path), "thumb_url": media_url(c.thumb_path)}


def _check_project(project_id: int | None, s: Session) -> None:
    if project_id is not None and not s.get(Project, project_id):
        raise HTTPException(404, "Projet introuvable")


@router.get("")
def list_clips(project_id: int | None = None, unassigned: bool = False, s: Session = Depends(get_session)):
    q = select(Clip)
    if unassigned:
        q = q.where(Clip.project_id.is_(None))
    elif project_id is not None:
        q = q.where(Clip.project_id == project_id)
    return [clip_out(c) for c in s.exec(q.order_by(Clip.id.desc())).all()]


@router.post("")
def create_clip(body: ClipIn, s: Session = Depends(get_session)):
    _check_project(body.project_id, s)
    return clip_out(create_and_enqueue(body.model_dump()))


@router.post("/batch")
def create_clips(body: ClipBatchIn, s: Session = Depends(get_session)):
    for item in body.items:
        _check_project(item.project_id, s)
    return [clip_out(create_and_enqueue(item.model_dump())) for item in body.items]


@router.patch("/{clip_id}")
def update_clip(clip_id: int, body: ClipPatch, s: Session = Depends(get_session)):
    c = s.get(Clip, clip_id)
    if not c:
        raise HTTPException(404, "Extrait introuvable")
    if body.label is not None:
        c.label = body.label
    if body.tags is not None:
        c.tags = body.tags
    if body.detach_project:
        c.project_id = None
    elif body.project_id is not None:
        _check_project(body.project_id, s)
        c.project_id = body.project_id
    s.add(c)
    s.commit()
    s.refresh(c)
    return clip_out(c)


@router.post("/{clip_id}/retry")
def retry_clip(clip_id: int, s: Session = Depends(get_session)):
    c = s.get(Clip, clip_id)
    if not c:
        raise HTTPException(404, "Extrait introuvable")
    enqueue_export(c)
    s.refresh(c)
    return clip_out(c)


@router.delete("/{clip_id}")
def delete_clip(clip_id: int, s: Session = Depends(get_session)):
    c = s.get(Clip, clip_id)
    if not c:
        raise HTTPException(404, "Extrait introuvable")
    remove_files(c)
    s.delete(c)
    s.commit()
    return {"ok": True}
