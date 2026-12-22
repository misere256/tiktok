"""File de tâches de fond générique.

Chaque type de tâche s'enregistre avec @handler("kind"). Pour ajouter une feature
(transcription, détection de scènes, montage...), il suffit d'écrire un handler.
"""
import logging
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlmodel import Session, select

from .config import JOB_WORKERS
from .db import engine
from .models import Job, utcnow

log = logging.getLogger("clipdeck.jobs")


class JobContext:
    def __init__(self, job_id: int, payload: dict[str, Any]):
        self.job_id = job_id
        self.payload = payload
        self._last = (-1.0, "", 0.0)

    def progress(self, value: float, message: str | None = None) -> None:
        value = max(0.0, min(1.0, value))
        last_v, last_m, last_t = self._last
        msg = last_m if message is None else message
        now = time.monotonic()
        if msg == last_m and abs(value - last_v) < 0.01 and now - last_t < 1:
            return
        self._last = (value, msg, now)
        with Session(engine) as s:
            job = s.get(Job, self.job_id)
            if job:
                job.progress = value
                job.message = msg
                job.updated_at = utcnow()
                s.add(job)
                s.commit()


Handler = Callable[[JobContext], dict[str, Any] | None]
_handlers: dict[str, Handler] = {}


def handler(kind: str) -> Callable[[Handler], Handler]:
    def deco(fn: Handler) -> Handler:
        _handlers[kind] = fn
        return fn

    return deco


class JobRunner:
    def __init__(self, workers: int = JOB_WORKERS):
        self.workers = workers
        self._pool: ThreadPoolExecutor | None = None

    def start(self) -> None:
        self._pool = ThreadPoolExecutor(max_workers=self.workers, thread_name_prefix="job")
        # Reprend les tâches interrompues par un redémarrage
        with Session(engine) as s:
            pending = s.exec(select(Job).where(Job.status.in_(["queued", "running"]))).all()
            for job in pending:
                job.status = "queued"
                s.add(job)
            s.commit()
            ids = [j.id for j in pending]
        for job_id in ids:
            self._pool.submit(self._run, job_id)

    def shutdown(self) -> None:
        if self._pool:
            self._pool.shutdown(wait=False, cancel_futures=True)

    def submit(self, kind: str, payload: dict[str, Any]) -> Job:
        with Session(engine) as s:
            job = Job(kind=kind, payload=payload)
            s.add(job)
            s.commit()
            s.refresh(job)
        assert self._pool is not None, "JobRunner non démarré"
        self._pool.submit(self._run, job.id)
        return job

    def _set(self, job_id: int, **fields: Any) -> None:
        with Session(engine) as s:
            job = s.get(Job, job_id)
            if not job:
                return
            for k, v in fields.items():
                setattr(job, k, v)
            job.updated_at = utcnow()
            s.add(job)
            s.commit()

    def _run(self, job_id: int) -> None:
        with Session(engine) as s:
            job = s.get(Job, job_id)
            if not job or job.status != "queued":
                return
            kind, payload = job.kind, dict(job.payload or {})
        self._set(job_id, status="running", progress=0.0, message="Démarrage")
        try:
            fn = _handlers.get(kind)
            if fn is None:
                raise RuntimeError(f"Aucun handler pour le type de tâche « {kind} »")
            result = fn(JobContext(job_id, payload)) or {}
            self._set(job_id, status="done", progress=1.0, message=str(result.get("message", "Terminé")), result=result)
        except Exception as exc:  # noqa: BLE001
            log.exception("Job %s (%s) en échec", job_id, kind)
            self._set(job_id, status="error", message=str(exc)[:2000])


runner = JobRunner()
