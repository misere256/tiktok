"""Import d'une vidéo d'exemple : on en tire une analyse (plans, rythme, couleurs, sous-titres), puis la vidéo est effacée."""
import colorsys
import html
import json
import re
import subprocess
import tempfile
from collections import Counter
from pathlib import Path
from urllib.parse import urlparse

from sqlmodel import Session

from ..config import DATA_DIR, TMP_DIR
from ..db import engine
from ..jobs import JobContext, handler, runner
from ..models import Example
from . import ffmpeg, media

KIND = "example.import"
MAX_SECONDS = 600
HOSTS = ("tiktok.com", "youtube.com", "youtu.be", "instagram.com")
SHEETS = DATA_DIR / "examples"


class ExampleError(RuntimeError):
    pass


def check_url(url: str) -> str:
    url = url.strip()
    if "://" not in url:
        url = "https://" + url
    host = (urlparse(url).hostname or "").lower()
    if urlparse(url).scheme not in ("http", "https") or not any(host == h or host.endswith("." + h) for h in HOSTS):
        raise ExampleError("Colle le lien d'une vidéo TikTok, YouTube ou Instagram")
    return url


def _update(example_id: int, **fields) -> None:
    with Session(engine) as s:
        e = s.get(Example, example_id)
        if e:
            for k, v in fields.items():
                setattr(e, k, v)
            s.add(e)
            s.commit()


def enqueue(example_id: int, upload: str | None = None) -> None:
    _update(example_id, status="pending", error=None)
    job = runner.submit(KIND, {"example_id": example_id, "upload": upload})
    _update(example_id, job_id=job.id)


def sheet_file(e: Example) -> Path | None:
    return media.data_file(e.sheet_path)


def remove_files(e: Example) -> None:
    p = sheet_file(e)
    if p:
        p.unlink(missing_ok=True)


# ---------------------------------------------------------------- Lecture des sous-titres

def parse_subtitles(raw: str) -> str:
    """Texte seul d'un sous-titre VTT, SRT ou json3, sans répétitions."""
    raw = raw.lstrip("\ufeff")
    if raw.lstrip().startswith("{"):
        try:
            events = json.loads(raw).get("events", [])
        except ValueError:
            return ""
        lines = ["".join(s.get("utf8", "") for s in e.get("segs") or []) for e in events]
    else:
        lines = []
        for block in re.split(r"\n\s*\n", raw.replace("\r\n", "\n")):
            rows = block.split("\n")
            at = next((i for i, r in enumerate(rows) if "-->" in r), None)
            if at is not None:
                lines += rows[at + 1 :]
    out: list[str] = []
    for line in lines:
        line = " ".join(html.unescape(re.sub(r"<[^>]+>", "", line)).split())
        if line and (not out or out[-1] != line):
            out.append(line)
    return "\n".join(out)[:20_000]


def _subtitles(ydl, info: dict) -> str:
    lang = (info.get("language") or "fr").split("-")[0].lower()
    for group in ("subtitles", "automatic_captions"):
        tracks = {k: v for k, v in (info.get(group) or {}).items() if k != "live_chat"}
        # Langue d'origine d'abord : les traductions automatiques fausseraient la façon de parler
        names = sorted(tracks, key=lambda k: (not k.endswith("-orig"), not k.lower().startswith(lang), k))
        for name in names[:1]:
            for ext in ("vtt", "srt", "json3"):
                track = next((t for t in tracks[name] if t.get("ext") == ext), None)
                if not track:
                    continue
                try:
                    raw = track.get("data") or ydl.urlopen(track["url"]).read().decode("utf-8", "replace")
                    text = parse_subtitles(raw)
                except Exception:  # noqa: BLE001 — un sous-titre absent n'empêche pas l'analyse
                    continue
                if text:
                    return text
    return ""


# ---------------------------------------------------------------- Mesures

def find_cuts(path: Path, cancel=None) -> list[float]:
    cuts: list[float] = []

    def line(text: str) -> None:
        m = re.search(r"pts_time:\s*([\d.]+)", text)
        if m:
            cuts.append(round(float(m[1]), 2))

    from . import proc

    code, tail = proc.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-an",
                           "-vf", "scale=160:-2,select='gt(scene,0.3)',metadata=print:file=-", "-f", "null", "-"], cancel, line)
    if code != 0:
        raise ffmpeg.FFmpegError(f"Lecture de la vidéo impossible : {tail[-300:]}")
    # Deux détections très proches (fondu, flash) sont le même changement de plan
    out: list[float] = []
    for c in sorted(set(cuts)):
        if c > 0.15 and (not out or c - out[-1] > 0.2):
            out.append(c)
    return out


def palette(path: Path, duration: float, count: int = 6) -> list[dict]:
    """Couleurs dominantes, avec leur part de l'image."""
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-an", "-vf", f"fps={min(4, 40 / max(duration, 1)):.4f},scale=24:42", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                       capture_output=True, timeout=240)
    pixels = r.stdout
    buckets: Counter = Counter()
    sums: dict[tuple, list[int]] = {}
    for i in range(0, len(pixels) - 2, 3):
        rgb = pixels[i], pixels[i + 1], pixels[i + 2]
        key = tuple(c >> 5 for c in rgb)
        buckets[key] += 1
        acc = sums.setdefault(key, [0, 0, 0])
        for j in range(3):
            acc[j] += rgb[j]
    total = sum(buckets.values()) or 1
    out: list[dict] = []
    # Une teinte vive compte plus qu'un gris : c'est elle qu'on retient d'un style
    def weight(item):
        key, n = item
        sat = colorsys.rgb_to_hsv(*(k / 7 for k in key))[1]
        return n * (1 + 2 * sat)

    for key, n in sorted(buckets.items(), key=weight, reverse=True):
        rgb = [round(x / n) for x in sums[key]]
        if all(sum(abs(a - b) for a, b in zip(rgb, o["_"])) > 60 for o in out):
            out.append({"hex": "#%02x%02x%02x" % tuple(rgb), "share": round(n / total, 3), "_": rgb})
        if len(out) >= count:
            break
    return [{"hex": o["hex"], "share": o["share"]} for o in out]


def measure(path: Path, duration: float, cancel=None) -> dict:
    cuts = find_cuts(path, cancel)
    shots = [round(b - a, 2) for a, b in zip([0.0, *cuts], [*cuts, duration])]
    info = media.probe(path)
    return {
        "cuts": cuts[:300],
        "shots": len(shots),
        "average_shot": round(duration / len(shots), 2),
        "first_cut": cuts[0] if cuts else None,
        "cuts_per_10s": round(len(cuts) / max(duration, 0.1) * 10, 1),
        "palette": palette(path, duration),
        "vertical": bool(info["height"] and info["width"] and info["height"] > info["width"]),
        "has_audio": info["has_audio"],
    }


def _on_stop(payload: dict, _status: str) -> None:
    _update(int(payload["example_id"]), status="error", error="Arrêté")


@handler(KIND, on_stop=_on_stop)
def import_example(ctx: JobContext) -> dict:
    eid = int(ctx.payload["example_id"])
    with Session(engine) as s:
        e = s.get(Example, eid)
        if not e:
            return {"skipped": "exemple supprimé"}
        url, transcript = e.url, e.transcript
    _update(eid, status="processing", error=None)
    upload = ctx.payload.get("upload")
    source = media.inside(TMP_DIR, upload) if upload else None
    try:
        ffmpeg.ensure_runs()
        fields: dict = {}
        with tempfile.TemporaryDirectory(dir=TMP_DIR) as tmp:
            if source is None:
                if not url:
                    raise ExampleError("Fichier perdu : ajoute à nouveau cette vidéo")
                source, fields = _download(ctx, url, Path(tmp))
            info = media.probe(source)
            if not info["has_video"] or not info["duration"]:
                raise ExampleError("Ce fichier n'est pas une vidéo lisible")
            if info["duration"] > MAX_SECONDS:
                raise ExampleError(f"Vidéo trop longue pour un exemple (max {MAX_SECONDS // 60} min)")
            ctx.progress(0.6, "Analyse des plans et des couleurs")
            analysis = measure(source, info["duration"], ctx.cancel_event)
            ctx.progress(0.85, "Planche d'images")
            sheet = SHEETS / f"{eid}.jpg"
            media.contact_sheet(source, sheet, info["duration"], cancel=ctx.cancel_event)
        stats = fields.pop("stats", None)
        if stats:
            analysis["stats"] = stats
        found = fields.pop("transcript", "")
        _update(eid, **fields, duration=info["duration"], analysis=analysis, transcript=transcript or found,
                sheet_path=sheet.relative_to(DATA_DIR).as_posix(), status="ready")
        if upload:
            (TMP_DIR / upload).unlink(missing_ok=True)
        return {"example_id": eid}
    except Exception as exc:
        if not ctx.cancel_event.is_set():
            _update(eid, status="error", error=str(exc)[:2000])
        raise


def _download(ctx: JobContext, url: str, tmp: Path) -> tuple[Path, dict]:
    import yt_dlp

    def hook(d: dict) -> None:
        ctx.check()
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        if d.get("status") == "downloading" and total:
            ctx.progress(0.1 + 0.45 * d.get("downloaded_bytes", 0) / total, "Téléchargement de l'exemple")

    def too_long(info, *, incomplete=False):
        if (info.get("duration") or 0) > MAX_SECONDS:
            return f"Vidéo trop longue pour un exemple (max {MAX_SECONDS // 60} min)"
        return None

    ctx.progress(0.05, "Lecture de la page")
    opts = {
        "quiet": True, "no_warnings": True, "noplaylist": True, "playlist_items": "1", "outtmpl": str(tmp / "exemple.%(ext)s"),
        # Petite définition : largement suffisante pour l'analyse, et rapide
        "format": "best[height<=960][ext=mp4]/bv*[height<=720]+ba/best", "merge_output_format": "mp4",
        "progress_hooks": [hook], "match_filter": too_long,
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            if info.get("entries"):
                info = next(iter(info["entries"]), None) or {}
            transcript = _subtitles(ydl, info)
    except yt_dlp.utils.DownloadError as exc:
        raise ExampleError(re.sub(r"\x1b\[[\d;]*m|^ERROR:\s*", "", str(exc))[:500]) from exc
    path = next((p for p in tmp.iterdir() if p.stem == "exemple" and p.suffix not in (".part", ".ytdl")), None)
    if not path:
        raise ExampleError(f"Vidéo refusée (elle doit durer moins de {MAX_SECONDS // 60} min)")
    return path, {
        "title": (info.get("title") or "")[:300], "author": (info.get("uploader") or info.get("channel") or "")[:120],
        "transcript": transcript,
        "stats": {k: info[k] for k in ("view_count", "like_count", "comment_count", "repost_count") if info.get(k) is not None},
    }
