from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, func, select

from ..db import get_session
from ..models import Clip, Project

router = APIRouter(prefix="/projects", tags=["projects"])


class ProjectIn(BaseModel):
    title: str
    status: str = "idea"
    notes: str = ""
    data: dict[str, Any] = {}


class ProjectPatch(BaseModel):
    title: str | None = None
    status: str | None = None
    notes: str | None = None
    data: dict[str, Any] | None = None


def _out(p: Project, clip_count: int = 0) -> dict:
    return {**p.model_dump(), "clip_count": clip_count}


@router.get("")
def list_projects(s: Session = Depends(get_session)):
    counts = dict(s.exec(select(Clip.project_id, func.count(Clip.id)).group_by(Clip.project_id)).all())
    projects = s.exec(select(Project).order_by(Project.id.desc())).all()
    return [_out(p, counts.get(p.id, 0)) for p in projects]


@router.post("")
def create_project(body: ProjectIn, s: Session = Depends(get_session)):
    p = Project(**body.model_dump())
    s.add(p)
    s.commit()
    s.refresh(p)
    return _out(p)


@router.patch("/{project_id}")
def update_project(project_id: int, body: ProjectPatch, s: Session = Depends(get_session)):
    p = s.get(Project, project_id)
    if not p:
        raise HTTPException(404, "Projet introuvable")
    for k, v in body.model_dump(exclude_none=True).items():
        setattr(p, k, v)
    s.add(p)
    s.commit()
    s.refresh(p)
    count = s.exec(select(func.count(Clip.id)).where(Clip.project_id == p.id)).one()
    return _out(p, count)


@router.delete("/{project_id}")
def delete_project(project_id: int, s: Session = Depends(get_session)):
    p = s.get(Project, project_id)
    if not p:
        raise HTTPException(404, "Projet introuvable")
    # Les extraits restent dans la bibliothèque, simplement détachés du projet
    for c in s.exec(select(Clip).where(Clip.project_id == project_id)).all():
        c.project_id = None
        s.add(c)
    s.delete(p)
    s.commit()
    return {"ok": True}
