"""File de tâches de fond générique.

Chaque type de tâche s'enregistre avec @handler("kind"). Pour ajouter une feature, il suffit d'écrire un handler.
Une tâche appartient à une voie (`lane`) qui a son propre nombre de places : un long rendu 3D ne bloque
jamais un export, et deux rendus ne se disputent jamais la carte graphique.
"""
import logging
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlmodel import Session, select

from .config import JOB_WORKERS
from .db import engine
from .models import Job, utcnow

log = logging.getLogger("clipdeck.jobs")

LANES = {"default": JOB_WORKERS, "render": 1, "ai": 1}


class Cancelled(Exception):
    """Tâche arrêtée à la demande de l'utilisateur."""


class JobContext:
    def __init__(self, job_id: int, payload: dict[str, Any], cancel: threading.Event | None = None):
        self.job_id = job_id
        self.payload = payload
        self.cancel_event = cancel or threading.Event()
        self._last = (-1.0, "", 0.0)

    def check(self) -> None:
        """À appeler entre deux étapes : interrompt la tâche si l'arrêt a été demandé."""
        if self.cancel_event.is_set():
            raise Cancelled("Arrêté")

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


class _Kind:
    def __init__(self, fn: Handler, lane: str, resume: bool, on_stop: Callable[[dict, str], None] | None):
        self.fn, self.lane, self.resume, self.on_stop = fn, lane, resume, on_stop


_kinds: dict[str, _Kind] = {}


def handler(kind: str, lane: str = "default", resume: bool = True, on_stop: Callable[[dict, str], None] | None = None):
    """`resume=False` : non relancée après un redémarrage (ex. appel payant).
    `on_stop(payload, statut)` : prévient que la tâche s'arrête sans que le handler ait tourné."""
    assert lane in LANES

    def deco(fn: Handler) -> Handler:
        _kinds[kind] = _Kind(fn, lane, resume, on_stop)
        return fn

    return deco


class JobRunner:
    def __init__(self) -> None:
        self._pools: dict[str, ThreadPoolExecutor] = {}
        self._cancels: dict[int, threading.Event] = {}
        self._lock = threading.Lock()

    def start(self) -> None:
        self._closing = False
        self._pools = {name: ThreadPoolExecutor(max_workers=n, thread_name_prefix=f"job-{name}") for name, n in LANES.items()}
        # Reprend les tâches interrompues par un redémarrage
        with Session(engine) as s:
            pending = s.exec(select(Job).where(Job.status.in_(["queued", "running"])).order_by(Job.id)).all()
            todo = []
            for job in pending:
                k = _kinds.get(job.kind)
                if k and not k.resume:
                    job.status, job.message = "error", "Interrompu par la fermeture de l'app"
                    todo.append((job.id, job.kind, dict(job.payload or {}), False))
                else:
                    job.status = "queued"
                    todo.append((job.id, job.kind, dict(job.payload or {}), True))
                s.add(job)
            s.commit()
        for job_id, kind, payload, again in todo:
            if again:
                self._enqueue(job_id, kind)
            else:
                self._stopped(kind, payload, "error")

    def shutdown(self) -> None:
        # Le statut « running » est conservé : la tâche reprendra au prochain démarrage
        self._closing = True
        with self._lock:
            events = list(self._cancels.values())
        for e in events:
            e.set()
        for pool in self._pools.values():
            pool.shutdown(wait=False, cancel_futures=True)

    _closing = False

    def _enqueue(self, job_id: int, kind: str) -> None:
        k = _kinds.get(kind)
        with self._lock:
            self._cancels[job_id] = threading.Event()
        self._pools[k.lane if k else "default"].submit(self._run, job_id)

    def submit(self, kind: str, payload: dict[str, Any]) -> Job:
        assert self._pools, "JobRunner non démarré"
        with Session(engine) as s:
            job = Job(kind=kind, payload=payload)
            s.add(job)
            s.commit()
            s.refresh(job)
        self._enqueue(job.id, kind)  # type: ignore[arg-type]
        return job

    def cancel(self, job_id: int) -> bool:
        """Arrête une tâche en attente ou en cours. False si elle est déjà finie."""
        with self._lock:
            event = self._cancels.get(job_id)
            if event is None:
                return False
            event.set()
        return True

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

    @staticmethod
    def _stopped(kind: str, payload: dict[str, Any], status: str) -> None:
        k = _kinds.get(kind)
        if k and k.on_stop:
            try:
                k.on_stop(payload, status)
            except Exception:  # noqa: BLE001
                log.exception("Nettoyage de la tâche %s impossible", kind)

    def _run(self, job_id: int) -> None:
        with self._lock:
            event = self._cancels.get(job_id) or threading.Event()
        try:
            self._execute(job_id, event)
        finally:
            with self._lock:
                self._cancels.pop(job_id, None)

    def _execute(self, job_id: int, event: threading.Event) -> None:
        with Session(engine) as s:
            job = s.get(Job, job_id)
            if not job or job.status != "queued":
                return
            kind, payload = job.kind, dict(job.payload or {})
        try:
            if event.is_set():
                raise Cancelled("Arrêté")
            self._set(job_id, status="running", progress=0.0, message="Démarrage")
            k = _kinds.get(kind)
            if k is None:
                raise RuntimeError(f"Aucun handler pour le type de tâche « {kind} »")
            result = k.fn(JobContext(job_id, payload, event)) or {}
            self._set(job_id, status="done", progress=1.0, message=str(result.get("message", "Terminé")), result=result)
        except Exception as exc:  # noqa: BLE001
            if self._closing:
                return  # fermeture de l'app : reprise au prochain démarrage
            if isinstance(exc, Cancelled) or event.is_set():
                self._set(job_id, status="cancelled", message="Arrêté")
                self._stopped(kind, payload, "cancelled")
                return
            log.exception("Job %s (%s) en échec", job_id, kind)
            self._set(job_id, status="error", message=str(exc)[:2000])


runner = JobRunner()
