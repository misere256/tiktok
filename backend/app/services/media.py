"""Outils communs aux fichiers du studio : durée, planche d'images, chemins, empreintes."""
import json
import subprocess
import threading
from pathlib import Path

from ..config import DATA_DIR, MEDIA_DIR
from . import proc
from .ffmpeg import FFmpegError


def inside(root: Path, rel: str | None) -> Path | None:
    """Chemin d'un fichier existant de `root`, ou None."""
    if not rel:
        return None
    p = (root / rel).resolve()
    return p if p.is_file() and p.is_relative_to(root.resolve()) else None


def media_file(rel: str | None) -> Path | None:
    return inside(MEDIA_DIR, rel)


def data_file(rel: str | None) -> Path | None:
    return inside(DATA_DIR, rel)


def stamp(path: Path) -> list:
    st = path.stat()
    return [path.name, st.st_size, st.st_mtime_ns]


def run_ffmpeg(args: list[str], cancel: threading.Event | None = None, on_time=None, cwd: str | None = None) -> None:
    """ffmpeg en priorité basse, avec avancement (secondes traitées) et arrêt possible."""

    def line(text: str) -> None:
        if on_time and text.startswith("out_time_us=") and text[12:].isdigit():
            on_time(int(text[12:]) / 1e6)

    code, tail = proc.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostats", "-progress", "pipe:1", "-y", *args], cancel, line, cwd)
    if code != 0:
        errors = [x for x in tail.splitlines() if "=" not in x.split(" ")[0]]
        raise FFmpegError("ffmpeg a échoué : " + "\n".join(errors[-5:]))


def probe(path: Path) -> dict:
    """{duration, width, height, has_audio, has_video, fps}"""
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height,avg_frame_rate,disposition:stream_side_data=rotation",
                        "-of", "json", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240)
    if r.returncode != 0:
        raise FFmpegError(f"Fichier illisible : {path.name}")
    data = json.loads(r.stdout or "{}")
    streams = data.get("streams", [])
    # La pochette d'un mp3 est vue comme une vidéo par ffprobe
    video = next((s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")), None)
    num, _, den = str((video or {}).get("avg_frame_rate") or "0/1").partition("/")
    try:
        duration = float(data.get("format", {}).get("duration"))
    except (TypeError, ValueError):
        duration = None
    return {
        "duration": duration,
        "width": (video or {}).get("width"),
        "height": (video or {}).get("height"),
        "has_video": video is not None,
        "has_audio": any(s.get("codec_type") == "audio" for s in streams),
        "fps": float(num) / float(den) if float(den or 0) else 0,
    }


def contact_sheet(src: Path, dst: Path, duration: float, cols: int = 4, rows: int = 3, cancel: threading.Event | None = None) -> None:
    """Planche d'images régulièrement espacées : permet à Claude de « voir » une vidéo à faible coût."""
    n = cols * rows
    step = max(duration, 0.1) / n
    dst.parent.mkdir(parents=True, exist_ok=True)
    run_ffmpeg(["-i", str(src), "-an", "-vf",
                f"fps=1/{step:.5f}:start_time=0:round=near,scale=270:480:force_original_aspect_ratio=decrease,pad=270:480:(ow-iw)/2:(oh-ih)/2,tile={cols}x{rows}:padding=4",
                "-frames:v", "1", "-q:v", "5", str(dst)], cancel)
