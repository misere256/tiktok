"""Montage : assemble extraits, rendus 3D et fichiers, avec musique, voix et sous-titres.

Chaque plan est d'abord mis au format (1080×1920, même cadence) dans un fichier gardé en cache : changer un
sous-titre ou la musique ne refait que l'assemblage final.
"""
import re
import shutil
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlmodel import Session

from ..config import DATA_DIR, MEDIA_DIR, TMP_DIR
from ..db import engine
from ..jobs import JobContext, handler, runner
from ..models import Asset, Clip, Montage, Render, utcnow
from . import ffmpeg, media
from .clips import slugify
from .scene_spec import HEX, fingerprint

KIND = "montage.render"
CACHE = DATA_DIR / "montage"
CACHE_LIMIT = 4 * 1024**3
FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"
FONT_NAMES = {"Anton": "Anton", "BebasNeue": "Bebas Neue", "Montserrat-ExtraBold": "Montserrat ExtraBold"}
PIPELINE = 1
MAX_SECONDS = 600


class MontageError(ValueError):
    pass


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Segment(_Base):
    source: Literal["clip", "render", "asset"]
    id: int
    start: float = Field(0, ge=0, description="début dans la source, en secondes")
    end: float | None = Field(None, gt=0, description="fin dans la source (absent = jusqu'au bout)")
    duration: float | None = Field(None, gt=0, le=MAX_SECONDS, description="durée à l'écran ; plus long que la source = répétée en boucle")
    speed: float = Field(1, ge=0.5, le=3)
    fit: Literal["cover", "contain", "blur"] = Field("cover", description="cover = recadre, contain = bandes noires, blur = fond flouté")
    crop_x: float = Field(0.5, ge=0, le=1)
    volume: float = Field(1, ge=0, le=2)
    effect: Literal["none", "fade", "flash"] = Field("none", description="à l'entrée du plan")


class Music(_Base):
    asset_id: int
    volume: float = Field(0.5, ge=0, le=2)
    start: float = Field(0, ge=0, description="départ dans le morceau")
    duck: bool = Field(True, description="baisse automatiquement sous la voix")


class Voice(_Base):
    asset_id: int
    volume: float = Field(1, ge=0, le=2)
    at: float = Field(0, ge=0, description="moment où la voix commence")


class Cue(_Base):
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    text: str = Field(min_length=1, max_length=200, description="*mot* = mis en valeur")

    @model_validator(mode="after")
    def _order(self):
        if self.end <= self.start:
            raise ValueError("la fin doit être après le début")
        return self


class CaptionStyle(_Base):
    font: Literal["Anton", "BebasNeue", "Montserrat-ExtraBold"] = "Montserrat-ExtraBold"
    size: int = Field(84, ge=24, le=260)
    color: str = Field("#ffffff", pattern=HEX)
    highlight: str = Field("#f5b83d", pattern=HEX)
    outline: float = Field(6, ge=0, le=20)
    position: float = Field(0.7, ge=0.05, le=0.95, description="hauteur : 0 = haut, 1 = bas")
    uppercase: bool = True
    pop: bool = Field(True, description="petite animation d'apparition")


class Captions(_Base):
    style: CaptionStyle = Field(default_factory=CaptionStyle)
    cues: list[Cue] = Field(default_factory=list, max_length=600)


class MontageSpec(_Base):
    fps: Literal[24, 25, 30, 60] = 30
    segments: list[Segment] = Field(default_factory=list, max_length=200)
    music: Music | None = None
    voice: Voice | None = None
    captions: Captions = Field(default_factory=Captions)


def validate(raw: dict[str, Any]) -> dict:
    try:
        return MontageSpec.model_validate(raw).model_dump(mode="json")
    except ValidationError as exc:
        raise MontageError(" ; ".join(f"{'.'.join(map(str, e['loc'])) or 'montage'} : {e['msg']}" for e in exc.errors()[:8])) from exc


def cues_from_text(text: str, start: float, end: float, words_per_cue: int = 4) -> list[dict]:
    """Répartit un texte sur une durée, au prorata de la longueur des mots. À ajuster ensuite à l'oreille."""
    groups: list[str] = []
    for line in re.split(r"\n+|(?<=[.!?…])\s+", text.strip()):
        w = line.split()
        groups += [" ".join(w[i : i + words_per_cue]) for i in range(0, len(w), words_per_cue)]
    weights = [len(g) + 2 for g in groups]
    total, at, out = sum(weights), start, []
    for g, w in zip(groups, weights):
        stop = at + (end - start) * w / total
        out.append({"start": round(at, 2), "end": round(stop, 2), "text": g[:200]})
        at = stop
    return [c for c in out if c["end"] > c["start"]]


# ---------------------------------------------------------------- Sources et durées

def _find(s: Session, source: str, ident: int) -> tuple[Path | None, str]:
    row = s.get({"clip": Clip, "render": Render, "asset": Asset}[source], ident)
    if row is None:
        return None, ""
    kind = row.kind if source == "asset" else "video"
    return media.media_file(row.file_path), kind


_probes: dict[tuple, dict] = {}


def _probe(path: Path) -> dict:
    key = (str(path), *media.stamp(path))
    if key not in _probes:
        if len(_probes) > 500:
            _probes.clear()
        _probes[key] = media.probe(path)
    return _probes[key]


def plan(spec: dict, s: Session) -> dict:
    """Durée réelle de chaque plan. {duration, segments:[…], problems:[…]} ; ne lance rien."""
    fps, at, rows, problems = spec["fps"], 0.0, [], []
    for i, seg in enumerate(spec["segments"], 1):
        path, kind = _find(s, seg["source"], seg["id"])
        if not path or kind not in ("video", "image"):
            problems.append(f"Plan {i} : fichier introuvable ou pas encore prêt")
            rows.append(None)
            continue
        try:
            info = _probe(path)
        except ffmpeg.FFmpegError as exc:
            problems.append(f"Plan {i} : {exc}")
            rows.append(None)
            continue
        if kind == "image":
            base = seg["duration"] or 3.0
        else:
            stop = min(seg["end"] or info["duration"] or 0, info["duration"] or 0)
            base = (stop - seg["start"]) / seg["speed"]
        base_frames = round(base * fps)
        if base_frames < 1:
            problems.append(f"Plan {i} : début et fin en dehors de la vidéo")
            rows.append(None)
            continue
        frames = max(1, round(seg["duration"] * fps)) if seg["duration"] else base_frames
        rows.append({"path": path, "kind": kind, "audio": info["has_audio"] and seg["volume"] > 0, "base": min(base_frames, frames),
                     "frames": frames, "at": round(at, 3), "seg": seg})
        at += frames / fps
    for name in ("music", "voice"):
        track = spec[name]
        if track:
            path, kind = _find(s, "asset", track["asset_id"])
            if not path or not _probe(path)["has_audio"]:
                problems.append("Musique introuvable" if name == "music" else "Voix introuvable")
    if at > MAX_SECONDS:
        problems.append(f"Montage trop long (max {MAX_SECONDS // 60} min)")
    if not spec["segments"]:
        problems.append("Ajoute au moins un plan")
    return {"duration": round(at, 3), "rows": rows, "problems": problems}


# ---------------------------------------------------------------- Sous-titres

def _ass_time(t: float) -> str:
    cs = max(0, round(t * 100))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _ass_color(hexa: str) -> str:
    return f"&H00{hexa[5:7]}{hexa[3:5]}{hexa[1:3]}&".upper()


def ass_file(captions: dict, duration: float) -> str:
    st = captions["style"]
    x, y = 540, round(1920 * st["position"])
    white, high = _ass_color(st["color"]), _ass_color(st["highlight"])
    lines = [
        "[Script Info]", "ScriptType: v4.00+", "PlayResX: 1080", "PlayResY: 1920", "WrapStyle: 0", "ScaledBorderAndShadow: yes", "YCbCr Matrix: TV.709", "",
        "[V4+ Styles]",
        "Format: Name,Fontname,Fontsize,PrimaryColour,SecondaryColour,OutlineColour,BackColour,Bold,Italic,Underline,StrikeOut,ScaleX,ScaleY,Spacing,Angle,BorderStyle,Outline,Shadow,Alignment,MarginL,MarginR,MarginV,Encoding",
        f"Style: S,{FONT_NAMES[st['font']]},{st['size']},{white},{white},&H00000000&,&H80000000&,0,0,0,0,100,100,0,0,1,{st['outline']:g},{st['outline'] / 3:.1f},5,90,90,60,1", "",
        "[Events]", "Format: Layer,Start,End,Style,Name,MarginL,MarginR,MarginV,Effect,Text",
    ]
    for c in sorted(captions["cues"], key=lambda c: c["start"]):
        if c["start"] >= duration:
            continue
        # Accolades et barres obliques sont des commandes pour ce format : neutralisées
        text = " ".join(c["text"].replace("\\", "/").replace("{", "(").replace("}", ")").split())
        text = text.upper() if st["uppercase"] else text
        text = re.sub(r"\*([^*]+)\*", lambda m: f"{{\\c{high}}}{m[1]}{{\\c{white}}}", text)
        pop = r"\fscx82\fscy82\t(0,90,\fscx100\fscy100)" if st["pop"] else ""
        lines.append(f"Dialogue: 0,{_ass_time(c['start'])},{_ass_time(min(c['end'], duration))},S,,0,0,0,,{{\\pos({x},{y}){pop}}}{text}")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- Rendu

def _size(quality: str) -> tuple[int, int]:
    return (1080, 1920) if quality == "final" else (540, 960)


def segment_args(row: dict, frames: int, first: bool, fps: int, size: tuple[int, int], final: bool, dst: Path) -> list[str]:
    seg, (w, h) = row["seg"], size
    seconds = frames / fps
    if row["kind"] == "image":
        source = ["-loop", "1", "-framerate", str(fps), "-t", f"{seconds + 0.5:.4f}", "-i", str(row["path"])]
        speed = 1
    else:
        speed = seg["speed"]
        source = ["-ss", f"{seg['start']:.4f}", "-t", f"{seconds * speed + 0.5:.4f}", "-i", str(row["path"])]
    audio = row["audio"] and row["kind"] != "image"
    if not audio:
        source += ["-f", "lavfi", "-t", f"{seconds:.4f}", "-i", "anullsrc=r=48000:cl=stereo"]
    flags = "lanczos" if final else "bilinear"
    grow = f"scale={w}:{h}:force_original_aspect_ratio=increase:flags={flags}"
    # La cadence d'abord : on ne redimensionne que les images gardées
    v = f"[0:v]setpts=(PTS-STARTPTS)/{speed:g},fps={fps},"
    if seg["fit"] == "cover":
        v += f"{grow},crop={w}:{h}:(iw-ow)*{seg['crop_x']:.4f}:(ih-oh)/2"
    elif seg["fit"] == "contain":
        v += f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags={flags},pad={w}:{h}:(ow-iw)/2:(oh-ih)/2"
    else:
        sw, sh = w // 8 * 2, h // 8 * 2  # le flou se calcule en petit : 16 fois moins de travail, même résultat
        v += (f"split[a][b];[a]scale={sw}:{sh}:force_original_aspect_ratio=increase,crop={sw}:{sh},gblur=sigma={sw / 22:.1f},eq=brightness=-0.12,scale={w}:{h}[fond];"
              f"[b]scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2:flags={flags}[net];[fond][net]overlay=(W-w)/2:(H-h)/2")
    # Nombre d'images fixé dans le filtre : une image prolongée sans fin peut figer d'anciens ffmpeg (6.1, Mac Intel)
    v += f",setsar=1,tpad=stop_mode=clone:stop={frames},trim=end_frame={frames}"
    if first and seg["effect"] != "none":
        v += ",fade=t=in:st=0:d=0.35" if seg["effect"] == "fade" else ",fade=t=in:st=0:d=0.18:color=white"
    v += ",format=yuv420p[v]"
    a = "[0:a:0]" if audio else "[1:a]"
    a += "asetpts=PTS-STARTPTS,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo"
    if audio:
        a += f",atempo={speed:g},volume={seg['volume']:g}"
    a += f",apad,atrim=0:{seconds:.5f}[a]"
    return [*source, "-filter_complex", f"{v};{a}", "-map", "[v]", "-map", "[a]", "-frames:v", str(frames), "-c:v", "libx264",
            "-preset", "veryfast" if final else "ultrafast", "-crf", "14" if final else "24", "-g", str(fps), "-video_track_timescale", "90000",
            "-c:a", "pcm_s16le", str(dst)]


def final_args(spec: dict, duration: float, final: bool, music: Path | None, voice: Path | None, dst: Path) -> list[str]:
    args, graph, mix = ["-f", "concat", "-safe", "0", "-i", "plans.txt"], [], ["[plans]"]
    graph.append("[0:v]" + ("subtitles=sous-titres.ass:fontsdir=polices," if spec["captions"]["cues"] else "") + "format=yuv420p[v]")
    graph.append("[0:a]anull[plans]")
    n = 1
    if voice:
        args += ["-i", str(voice)]
        ms = round(spec["voice"]["at"] * 1000)
        duck = music is not None and spec["music"]["duck"]
        graph.append(f"[{n}:a:0]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,volume={spec['voice']['volume']:g},adelay={ms}:all=1,apad,atrim=0:{duration:.3f}"
                     + (",asplit[voix][cle]" if duck else "[voix]"))
        mix.append("[voix]")
        n += 1
    if music:
        args += ["-stream_loop", "-1", "-i", str(music)]
        start = spec["music"]["start"]
        fade = min(1.0, duration / 4)
        graph.append(f"[{n}:a:0]atrim=start={start:.3f}:duration={duration:.3f},asetpts=PTS-STARTPTS,aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,"
                     f"volume={spec['music']['volume']:g},afade=t=out:st={duration - fade:.3f}:d={fade:.3f}[musique]")
        if voice and spec["music"]["duck"]:
            graph.append("[musique][cle]sidechaincompress=threshold=0.03:ratio=6:attack=20:release=350[fond]")
            mix.append("[fond]")
        else:
            mix.append("[musique]")
    graph.append("".join(mix) + (f"amix=inputs={len(mix)}:duration=first:dropout_transition=0:normalize=0," if len(mix) > 1 else "") + "alimiter=limit=0.95:level=0[a]")
    return [*args, "-filter_complex", ";".join(graph), "-map", "[v]", "-map", "[a]", "-t", f"{duration:.3f}", "-c:v", "libx264",
            "-preset", "faster" if final else "veryfast", "-crf", "18" if final else "25", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-movflags", "+faststart", str(dst)]


def update(montage_id: int, **fields) -> None:
    with Session(engine) as s:
        m = s.get(Montage, montage_id)
        if m:
            for k, v in fields.items():
                setattr(m, k, v)
            s.add(m)
            s.commit()


def start(montage_id: int, quality: str) -> Montage:
    with Session(engine) as s:
        m = s.get(Montage, montage_id)
        if not m:
            raise MontageError("Montage introuvable")
        if m.status in ("pending", "processing"):
            raise MontageError("Ce montage est déjà en cours")
        problems = plan(validate(m.spec), s)["problems"]
        if problems:
            raise MontageError(" ; ".join(problems[:5]))
        m.status, m.error = "pending", None
        s.add(m)
        s.commit()
    job = runner.submit(KIND, {"montage_id": montage_id, "quality": quality})
    update(montage_id, job_id=job.id)
    with Session(engine) as s:
        return s.get(Montage, montage_id)  # type: ignore[return-value]


def _on_stop(payload: dict, status: str) -> None:
    update(int(payload["montage_id"]), status=status, error=None)


_cache_lock = threading.Lock()


def _segment(ctx: JobContext, row: dict, frames: int, first: bool, spec: dict, quality: str, tick) -> Path:
    key = fingerprint(PIPELINE, media.stamp(row["path"]), str(row["path"]), {k: v for k, v in row["seg"].items() if k not in ("id", "duration")}, frames, first, spec["fps"], quality)
    dst = CACHE / f"{key}.mov"
    if dst.is_file():
        dst.touch()
        return dst
    part = CACHE / f"{key}.{ctx.job_id}.part.mov"
    try:
        media.run_ffmpeg(segment_args(row, frames, first, spec["fps"], _size(quality), quality == "final", part), ctx.cancel_event, tick)
        part.replace(dst)
    finally:
        part.unlink(missing_ok=True)
    return dst


def clean_cache(limit: int = CACHE_LIMIT) -> None:
    """Garde les plans les plus récents, dans la limite prévue."""
    if not CACHE.is_dir():
        return
    with _cache_lock:
        files = sorted((p for p in CACHE.iterdir() if p.is_file()), key=lambda p: p.stat().st_mtime, reverse=True)
        total = 0
        for p in files:
            total += p.stat().st_size
            # Un plan utilisé il y a moins d'une heure peut servir à un montage en cours
            if (total > limit or ".part." in p.name) and time.time() - p.stat().st_mtime > 3600:
                p.unlink(missing_ok=True)


@handler(KIND, on_stop=_on_stop)
def render_montage(ctx: JobContext) -> dict:
    mid, quality = int(ctx.payload["montage_id"]), ctx.payload["quality"]
    with Session(engine) as s:
        m = s.get(Montage, mid)
        if not m:
            return {"skipped": "montage supprimé"}
        snap = SimpleNamespace(**m.model_dump())
        spec = validate(m.spec)
        todo = plan(spec, s)
        music = _find(s, "asset", spec["music"]["asset_id"])[0] if spec["music"] else None
        voice = _find(s, "asset", spec["voice"]["asset_id"])[0] if spec["voice"] else None
    update(mid, status="processing", error=None)
    try:
        if todo["problems"]:
            raise MontageError(" ; ".join(todo["problems"][:5]))
        ffmpeg.ensure_runs()
        CACHE.mkdir(parents=True, exist_ok=True)
        final, fps = quality == "final", spec["fps"]
        total = sum(r["base"] for r in todo["rows"])
        done, files = 0, []
        for i, row in enumerate(todo["rows"], 1):
            ctx.check()
            label = f"Plan {i} sur {len(todo['rows'])}"

            def tick(sec: float, before=done) -> None:
                ctx.progress(0.6 * (before + sec * fps) / total, label)

            ctx.progress(0.6 * done / total, label)
            loops, rest = divmod(row["frames"], row["base"])
            files.append(_segment(ctx, row, row["base"], True, spec, quality, tick))
            if loops > 1:  # une boucle réutilise le même fichier, sans rien recalculer
                files += [_segment(ctx, row, row["base"], False, spec, quality, None)] * (loops - 1)
            if rest:
                files.append(_segment(ctx, row, rest, False, spec, quality, None))
            done += row["base"]
        duration = todo["duration"]
        out_dir = MEDIA_DIR / "montages"
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = f"{slugify(snap.title, 50)}{'' if final else '_apercu'}_{mid}"
        video, thumb = out_dir / f"{stem}.mp4", out_dir / f"{stem}.jpg"
        with tempfile.TemporaryDirectory(dir=TMP_DIR) as tmp:
            t = Path(tmp)
            # Chemins relatifs à ce dossier : aucun caractère spécial à échapper dans les filtres
            (t / "plans.txt").write_text("".join("file '{}'\n".format(f.resolve().as_posix().replace("'", r"'\''")) for f in files), encoding="utf-8")
            if spec["captions"]["cues"]:
                (t / "sous-titres.ass").write_text(ass_file(spec["captions"], duration), encoding="utf-8")
                shutil.copytree(FONTS, t / "polices", ignore=shutil.ignore_patterns("*.txt"))
            result = t / "montage.mp4"
            media.run_ffmpeg(final_args(spec, duration, final, music, voice, result), ctx.cancel_event,
                             lambda sec: ctx.progress(0.6 + 0.37 * min(1, sec / duration), "Assemblage"), cwd=str(t))
            shutil.move(result, video)
        ffmpeg.thumbnail(video, thumb, at=min(1.0, duration / 3))
        old = [p for p in (media.media_file(snap.file_path), media.media_file(snap.thumb_path)) if p and p not in (video.resolve(), thumb.resolve())]
        with Session(engine) as s:
            alive = s.get(Montage, mid) is not None
        if not alive:
            old += [video, thumb]
        for p in old:
            p.unlink(missing_ok=True)
        update(mid, status="ready", quality=quality, file_path=video.relative_to(MEDIA_DIR).as_posix(), thumb_path=thumb.relative_to(MEDIA_DIR).as_posix(),
               rendered_key=fingerprint(spec), updated_at=utcnow())
        clean_cache()
        return {"montage_id": mid, "file": video.name}
    except Exception as exc:
        if not ctx.cancel_event.is_set():
            update(mid, status="error", error=str(exc)[:2000])
        raise


def delete(montage_id: int) -> None:
    with Session(engine) as s:
        m = s.get(Montage, montage_id)
        if not m:
            return
        if m.job_id and m.status in ("pending", "processing"):
            runner.cancel(m.job_id)
        files = [media.media_file(m.file_path), media.media_file(m.thumb_path)]
        s.delete(m)
        s.commit()
    for p in files:
        if p:
            p.unlink(missing_ok=True)
