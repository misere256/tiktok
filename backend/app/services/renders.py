"""Rendus 3D : une file à une seule place, reprise après coupure, et jamais deux fois le même calcul."""
import json
import re
import shutil
import time
from pathlib import Path
from types import SimpleNamespace

from sqlmodel import Session, select

from ..config import DATA_DIR, MEDIA_DIR
from ..db import engine
from ..jobs import JobContext, handler, runner
from ..models import Asset, Render, Scene
from . import blender, ffmpeg, media, proc, scene_spec
from .clips import slugify

KIND = "scene.render"
ENCODE_KIND = "scene.encode"
FRAMES = DATA_DIR / "renders"  # images intermédiaires, effacées une fois la vidéo faite
HERE = Path(__file__).resolve().parent
FONTS = HERE.parent / "assets" / "fonts"
PIPELINE = 1  # à augmenter quand le résultat d'un rendu change : invalide les anciens
FRAME = re.compile(r"^f_\d+\.(png|jpg)$")

SAMPLES = {("eevee", "draft"): 16, ("eevee", "final"): 64, ("cycles", "draft"): 24, ("cycles", "final"): 160}


class RenderError(RuntimeError):
    pass


def output(spec: dict, quality: str) -> dict:
    """Taille et cadence : un aperçu calcule 8 fois moins de points qu'un rendu final."""
    if quality == "final":
        w, h, fps = spec["width"], spec["height"], spec["fps"]
    else:
        w, h, fps = (spec["width"] // 4 * 2, spec["height"] // 4 * 2, max(12, spec["fps"] // 2))
    return {"width": w, "height": h, "fps": fps, "frames": max(1, round(spec["duration"] * fps))}


def _models(spec: dict, s: Session) -> dict[str, Path]:
    out = {}
    for o in spec["objects"]:
        if o["type"] != "model":
            continue
        a = s.get(Asset, o["asset_id"])
        path = media.media_file(a.file_path) if a and a.kind == "model" else None
        if not path:
            raise scene_spec.SceneError(f"modèle 3D introuvable : asset_id {o['asset_id']}")
        out[str(o["asset_id"])] = path
    return out


def update(render_id: int, **fields) -> None:
    with Session(engine) as s:
        r = s.get(Render, render_id)
        if r:
            for k, v in fields.items():
                setattr(r, k, v)
            s.add(r)
            s.commit()


def start(scene_id: int, quality: str, engine_name: str) -> Render:
    """Lance un rendu, ou renvoie celui qui existe déjà pour exactement la même image."""
    with Session(engine) as s:
        scene = s.get(Scene, scene_id)
        if not scene:
            raise RenderError("Scène introuvable")
        _, resolved = scene_spec.validate(scene.spec)
        models = _models(resolved, s)
        if engine_name != "web":
            found = blender.locate()
            if not found["ok"]:
                raise RenderError(found["error"] or "Blender n'est pas installé : utilise le rendu rapide, ou installe Blender.")
        key = scene_spec.fingerprint(PIPELINE, resolved, quality, engine_name, {k: media.stamp(p) for k, p in models.items()})
        same = s.exec(select(Render).where(Render.cache_key == key).order_by(Render.id.desc())).all()
        for r in same:
            if r.status in ("pending", "processing") or (r.status == "ready" and media.media_file(r.file_path)):
                return r
        # Un rendu arrêté ou en échec est repris : ses images déjà calculées sont réutilisées
        render = next((r for r in same if r.status in ("cancelled", "error", "recording")), None) or Render(cache_key=key)
        render.scene_id, render.name, render.engine, render.quality, render.spec = scene.id, scene.name, engine_name, quality, resolved
        render.status, render.error = ("recording" if engine_name == "web" else "pending"), None
        s.add(render)
        s.commit()
        s.refresh(render)
        rid = render.id
    if engine_name != "web":
        job = runner.submit(KIND, {"render_id": rid})
        update(rid, job_id=job.id)
    with Session(engine) as s:
        return s.get(Render, rid)  # type: ignore[return-value]


def frames_dir(render) -> Path:
    return FRAMES / re.sub(r"\W", "", render.cache_key)


def _frames(folder: Path, ext: str) -> list[Path]:
    return sorted(p for p in folder.glob(f"f_*.{ext}") if FRAME.match(p.name))


def save_frame(render_id: int, index: int, data: bytes) -> None:
    """Image envoyée par la page (rendu rapide)."""
    with Session(engine) as s:
        r = s.get(Render, render_id)
        if not r or r.engine != "web" or r.status != "recording":
            raise RenderError("Ce rendu n'attend pas d'images")
        folder, total = frames_dir(r), output(r.spec, r.quality)["frames"]
    if not 0 <= index < total:
        raise RenderError("Numéro d'image hors de la scène")
    if data[:3] != b"\xff\xd8\xff":
        raise RenderError("Image attendue au format JPEG")
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / f"{index}.tmp"
    tmp.write_bytes(data)
    tmp.replace(folder / f"f_{index + 1:04d}.jpg")


def finish_web(render_id: int) -> Render:
    with Session(engine) as s:
        r = s.get(Render, render_id)
        if not r or r.engine != "web" or r.status != "recording":
            raise RenderError("Ce rendu n'attend pas d'images")
        have, total = len(_frames(frames_dir(r), "jpg")), output(r.spec, r.quality)["frames"]
        if have != total:
            raise RenderError(f"Il manque des images ({have} sur {total})")
        r.status = "pending"
        s.add(r)
        s.commit()
    job = runner.submit(ENCODE_KIND, {"render_id": render_id})
    update(render_id, job_id=job.id)
    with Session(engine) as s:
        return s.get(Render, render_id)  # type: ignore[return-value]


def stop(render_id: int) -> None:
    with Session(engine) as s:
        r = s.get(Render, render_id)
        if not r:
            return
        job_id, status = r.job_id, r.status
    if status == "recording":
        update(render_id, status="cancelled")
    elif status in ("pending", "processing") and (not job_id or not runner.cancel(job_id)):
        update(render_id, status="cancelled")


def delete(render_id: int) -> None:
    stop(render_id)
    with Session(engine) as s:
        r = s.get(Render, render_id)
        if not r:
            return
        snap = SimpleNamespace(**r.model_dump())
        s.delete(r)
        s.commit()
    for rel in (snap.file_path, snap.thumb_path):
        p = media.media_file(rel)
        if p:
            p.unlink(missing_ok=True)
    if snap.status not in ("pending", "processing"):  # sinon le rendu en cours efface son dossier en s'arrêtant
        shutil.rmtree(frames_dir(snap), ignore_errors=True)


def startup() -> None:
    """Remet en ordre après une fermeture : rendus de la page interrompus, images qui ne servent plus."""
    with Session(engine) as s:
        for r in s.exec(select(Render).where(Render.status == "recording")).all():
            r.status = "cancelled"  # la page qui calculait les images n'existe plus
            s.add(r)
        s.commit()
    if not FRAMES.is_dir():
        return
    with Session(engine) as s:
        known = {k for k in s.exec(select(Render.cache_key).where(Render.status != "ready")).all()}
    for d in FRAMES.iterdir():
        if d.is_dir() and d.name not in known:
            shutil.rmtree(d, ignore_errors=True)


# ---------------------------------------------------------------- Encodage

def encode_args(pattern: str, out: dict, bloom: float, dst: Path, final: bool) -> list[str]:
    args = ["-framerate", str(out["fps"]), "-start_number", "1", "-i", pattern]
    chain = "format=gbrp"
    if bloom > 0:
        # Halo : zones claires isolées, floutées, puis ajoutées en « écran »
        sigma = out["height"] / 60
        chain += (f",split[base][clair];[clair]colorlevels=rimin=0.55:gimin=0.55:bimin=0.55,gblur=sigma={sigma:.1f}:steps=2[halo];"
                  f"[base][halo]blend=all_mode=screen:all_opacity={bloom:.3f}")
    # Couleurs converties et étiquetées en BT.709, comme une vidéo de téléphone
    chain += ",scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"
    return [*args, "-filter_complex", chain, "-r", str(out["fps"]), "-c:v", "libx264", "-preset", "medium" if final else "veryfast",
            "-crf", "16" if final else "23", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-movflags", "+faststart", str(dst)]


def _finish(ctx: JobContext, snap: SimpleNamespace, folder: Path, ext: str, began: float) -> dict:
    out = output(snap.spec, snap.quality)
    have = len(_frames(folder, ext))
    if have != out["frames"]:
        raise RenderError(f"Le rendu est incomplet ({have} images sur {out['frames']})")
    ctx.progress(0.96, "Création de la vidéo")
    dest = MEDIA_DIR / "renders"
    dest.mkdir(parents=True, exist_ok=True)
    final = snap.quality == "final"
    stem = f"{slugify(snap.name, 50)}{'' if final else '_apercu'}_{snap.id}"
    video, thumb, tmp = dest / f"{stem}.mp4", dest / f"{stem}.jpg", folder / "video.mp4"
    media.run_ffmpeg(encode_args(str(folder / f"f_%04d.{ext}"), out, snap.spec["bloom"], tmp, final), ctx.cancel_event)
    shutil.move(tmp, video)
    ffmpeg.thumbnail(video, thumb, at=min(snap.spec["duration"] / 2, snap.spec["duration"] - 1 / out["fps"]))
    with Session(engine) as s:
        alive = s.get(Render, snap.id) is not None
    if not alive:  # supprimé pendant l'encodage
        video.unlink(missing_ok=True)
        thumb.unlink(missing_ok=True)
    update(snap.id, status="ready", file_path=video.relative_to(MEDIA_DIR).as_posix(), thumb_path=thumb.relative_to(MEDIA_DIR).as_posix(),
           duration=out["frames"] / out["fps"], seconds=round(time.monotonic() - began, 1))
    shutil.rmtree(folder, ignore_errors=True)
    return {"render_id": snap.id, "file": video.name}


def _on_stop(payload: dict, status: str) -> None:
    rid = int(payload["render_id"])
    update(rid, status=status if status == "cancelled" else "error", error=None)


def _begin(ctx: JobContext) -> SimpleNamespace | None:
    rid = int(ctx.payload["render_id"])
    with Session(engine) as s:
        r = s.get(Render, rid)
        if not r:
            return None
        snap = SimpleNamespace(**r.model_dump())
    update(rid, status="processing", error=None)
    return snap


def write_job(snap, folder: Path, models: dict[str, Path], check_only: bool = False) -> Path:
    path = folder / "tache.json"
    path.write_text(json.dumps({
        "spec": snap.spec, "engine": snap.engine, "quality": snap.quality, "samples": SAMPLES[(snap.engine, snap.quality)],
        **output(snap.spec, snap.quality), "frames_dir": str(folder), "check_only": check_only,
        "fonts": {p.stem: str(p) for p in FONTS.glob("*.ttf")}, "models": {k: str(p) for k, p in models.items()},
    }, ensure_ascii=False), encoding="utf-8")
    return path


@handler(KIND, lane="render", on_stop=_on_stop)
def render_scene(ctx: JobContext) -> dict:
    snap = _begin(ctx)
    if not snap:
        return {"skipped": "rendu supprimé"}
    began = time.monotonic()
    folder = frames_dir(snap)
    try:
        found = blender.locate()
        if not found["ok"]:
            raise RenderError(found["error"] or "Blender est introuvable")
        with Session(engine) as s:
            models = _models(snap.spec, s)
        folder.mkdir(parents=True, exist_ok=True)
        total = output(snap.spec, snap.quality)["frames"]
        done = _frames(folder, "png")
        if done:
            done.pop().unlink()  # la dernière image a pu être coupée en pleine écriture
        script = write_job(snap, folder, models)
        ctx.progress(0.01, "Ouverture de Blender")
        state = {"count": len(done), "error": "", "device": "", "first": 0.0}

        def on_line(line: str) -> None:
            if not line.startswith("CLIPDECK "):
                return
            _, kind, *rest = line.split(" ", 2)
            value = rest[0] if rest else ""
            if kind == "FRAME":
                state["count"] += 1
                now = time.monotonic()
                state["first"] = state["first"] or now
                n = state["count"]
                made = n - len(done)
                left = f", encore {_human((now - state['first']) / (made - 1) * (total - n))}" if made > 2 else ""
                ctx.progress(0.03 + 0.92 * n / total, f"Image {n} sur {total}{left}")
            elif kind == "DEVICE":
                state["device"] = value
                ctx.progress(0.03, f"Rendu avec : {value}")
            elif kind == "STEP":
                ctx.progress(0.02, value)
            elif kind == "ERROR":
                state["error"] = value

        if len(done) < total:
            code, tail = proc.run([found["path"], "-b", "-t", str(proc.spare_threads()), "--factory-startup", "--python-exit-code", "1",
                                   "-P", str(HERE / "blender_runner.py"), "--", str(script)], ctx.cancel_event, on_line)
            if code != 0 or state["error"]:
                raise RenderError(f"Blender s'est arrêté : {state['error'] or tail[-600:]}")
        return _finish(ctx, snap, folder, "png", began)
    except Exception as exc:
        _failed(ctx, snap, folder, exc)
        raise


@handler(ENCODE_KIND, on_stop=_on_stop)
def encode_web(ctx: JobContext) -> dict:
    snap = _begin(ctx)
    if not snap:
        return {"skipped": "rendu supprimé"}
    folder = frames_dir(snap)
    try:
        return _finish(ctx, snap, folder, "jpg", time.monotonic())
    except Exception as exc:
        _failed(ctx, snap, folder, exc)
        raise


def _failed(ctx: JobContext, snap, folder: Path, exc: Exception) -> None:
    with Session(engine) as s:
        alive = s.get(Render, snap.id) is not None
    if not alive:
        shutil.rmtree(folder, ignore_errors=True)
    elif not ctx.cancel_event.is_set():
        update(snap.id, status="error", error=str(exc)[:2000])


def _human(seconds: float) -> str:
    if seconds < 90:
        return f"{max(1, round(seconds))} s"
    minutes = round(seconds / 60)
    return f"{minutes} min" if minutes < 90 else f"{minutes // 60} h {minutes % 60:02d}"
