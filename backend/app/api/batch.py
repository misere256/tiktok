from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session

from ..db import get_session
from ..jobs import runner
from ..models import Job, Project
from ..services.batch import MOMENTS_BATCH_KIND

router = APIRouter(prefix="/batch", tags=["batch"])


class VideoRef(BaseModel):
    provider: str = "youtube"
    id: str
    title: str = ""


class MomentsBatchIn(BaseModel):
    videos: list[VideoRef] = Field(min_length=1, max_length=100)
    project_id: int | None = None
    aspect: str = Field("original", pattern=r"^(original|9:16)$")
    max_moments: int = Field(3, ge=1, le=10)


@router.post("/moments", response_model=Job)
def batch_moments(body: MomentsBatchIn, s: Session = Depends(get_session)):
    if body.project_id is not None and not s.get(Project, body.project_id):
        raise HTTPException(404, "Projet introuvable")
    return runner.submit(MOMENTS_BATCH_KIND, body.model_dump())
