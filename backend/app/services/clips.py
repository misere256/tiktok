"""Export d'extraits : téléchargement du segment + rendu ffmpeg."""
import re
import tempfile
import unicodedata
from types import SimpleNamespace
from pathlib import Path

from sqlmodel import Session

from ..config import MEDIA_DIR, TMP_DIR
from ..db import engine
from ..jobs import JobContext, handler, runner
from ..models import Clip
from ..providers import get_provider
from . import ffmpeg

EXPORT_KIND = "clip.export"


def slugify(text: str, max_len: int = 60) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^\w\s-]", "", text).strip().lower()
    return re.sub(r"[-\s]+", "-", text)[:max_len].strip("-") or "clip"


def _ts(seconds: float) -> str:
    m, s = divmod(int(seconds), 60)
    return f"{m:02d}m{s:02d}"


def media_url(rel: str | None) -> str | None:
    return f"/media/{rel}" if rel else None


def enqueue_export(clip: Clip) -> int:
    job = runner.submit(EXPORT_KIND, {"clip_id": clip.id})
    with Session(engine) as s:
        c = s.get(Clip, clip.id)
        if c:
            c.job_id = job.id
            c.status = "pending"
            c.error = None
            s.add(c)
            s.commit()
    return job.id  # type: ignore[return-value]


def create_and_enqueue(data: dict) -> Clip:
    """Crée un extrait en base et lance son export."""
    with Session(engine) as s:
        clip = Clip(**data)
        s.add(clip)
        s.commit()
        s.refresh(clip)
    enqueue_export(clip)
    with Session(engine) as s:
        return s.get(Clip, clip.id)  # type: ignore[return-value]


def _update(clip_id: int, **fields) -> None:
    with Session(engine) as s:
        c = s.get(Clip, clip_id)
        if c:
            for k, v in fields.items():
                setattr(c, k, v)
            s.add(c)
            s.commit()


def remove_files(clip: Clip | SimpleNamespace) -> None:
    for rel in (clip.file_path, clip.thumb_path):
        if rel:
            (MEDIA_DIR / rel).unlink(missing_ok=True)


def _on_stop(payload: dict, _status: str) -> None:
    _update(int(payload["clip_id"]), status="error", error="Arrêté")


@handler(EXPORT_KIND, on_stop=_on_stop)
def export_clip(ctx: JobContext) -> dict:
    clip_id = int(ctx.payload["clip_id"])
    with Session(engine) as s:
        clip = s.get(Clip, clip_id)
        if not clip:
            return {"skipped": "clip supprimé"}
        snap = SimpleNamespace(**clip.model_dump())
    _update(clip_id, status="processing", error=None)

    try:
        ffmpeg.ensure_runs()
        provider = get_provider(snap.provider)
        ws_dir = MEDIA_DIR / "clips"
        ws_dir.mkdir(parents=True, exist_ok=True)
        suffix = "_vertical" if snap.aspect == "9:16" else ""
        name = slugify(snap.source_title, 50) + (f"_{slugify(snap.label, 30)}" if snap.label else "")
        stem = f"{name}_{_ts(snap.start)}-{_ts(snap.end)}{suffix}_{clip_id}"
        final = ws_dir / f"{stem}.mp4"
        thumb = ws_dir / f"{stem}.jpg"

        with tempfile.TemporaryDirectory(dir=TMP_DIR) as tmp:
            ctx.progress(0.02, "Téléchargement du segment")
            raw = provider.download_section(
                snap.source_id, snap.start, snap.end, Path(tmp), progress=lambda p: ctx.progress(0.02 + p * 0.68)
            )
            ctx.progress(0.75, "Encodage")
            ffmpeg.render(raw, final, aspect=snap.aspect, crop_x=snap.crop_x)
        ctx.progress(0.95, "Miniature")
        ffmpeg.thumbnail(final, thumb, at=(snap.end - snap.start) / 2)

        new_file = final.relative_to(MEDIA_DIR).as_posix()
        if snap.file_path and snap.file_path != new_file:
            remove_files(snap)  # ancien rendu (ex : libellé modifié puis ré-export)
        _update(clip_id, status="ready", file_path=new_file, thumb_path=thumb.relative_to(MEDIA_DIR).as_posix())
        return {"clip_id": clip_id, "file": final.name}
    except Exception as exc:
        _update(clip_id, status="error", error=str(exc)[:2000])
        raise
