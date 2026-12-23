from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, or_, select

from ..db import get_session
from ..jobs import runner
from ..models import Job, utcnow

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("", response_model=list[Job])
def list_jobs(active: bool = False, limit: int = 50, s: Session = Depends(get_session)):
    q = select(Job)
    if active:
        # en cours + terminées depuis peu (pour afficher le résultat dans l'UI)
        recent = utcnow() - timedelta(seconds=15)
        q = q.where(or_(Job.status.in_(["queued", "running"]), Job.updated_at >= recent))
    return s.exec(q.order_by(Job.id.desc()).limit(limit)).all()


@router.post("/{job_id}/cancel")
def cancel_job(job_id: int):
    if not runner.cancel(job_id):
        raise HTTPException(409, "Cette tâche est déjà terminée")
    return {"ok": True}
