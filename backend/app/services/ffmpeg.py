import subprocess
from pathlib import Path

VERTICAL_W, VERTICAL_H = 1080, 1920


class FFmpegError(RuntimeError):
    pass


def ensure_runs() -> None:
    """Message clair si ffmpeg est absent ou refuse de démarrer (système trop ancien pour ce binaire…)."""
    try:
        proc = subprocess.run(["ffmpeg", "-version"], capture_output=True, text=True, errors="replace", timeout=240)  # 1er lancement lent (antivirus)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise FFmpegError(f"L'outil de découpe vidéo (ffmpeg) ne démarre pas sur cet ordinateur : {exc}") from exc
    if proc.returncode != 0:
        detail = " ".join(proc.stderr.split())[:300]
        raise FFmpegError(f"L'outil de découpe vidéo (ffmpeg) ne démarre pas sur cet ordinateur (code {proc.returncode}). {detail}")


def _run(args: list[str]) -> None:
    proc = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], capture_output=True, text=True)
    if proc.returncode != 0:
        tail = "\n".join(proc.stderr.strip().splitlines()[-5:])
        raise FFmpegError(f"ffmpeg a échoué : {tail}")


def render(src: Path, dst: Path, aspect: str = "original", crop_x: float = 0.5) -> None:
    """Ré-encode en H.264/AAC (compatible montage) avec recadrage optionnel."""
    filters: list[str] = []
    if aspect == "9:16":
        cx = max(0.0, min(1.0, crop_x))
        filters.append(f"crop=trunc(ih*9/16/2)*2:ih:(iw-ow)*{cx:.3f}:0")
        filters.append(f"scale={VERTICAL_W}:{VERTICAL_H}:flags=lanczos")
    filters.append("format=yuv420p")
    _run([
        "-i", str(src),
        "-vf", ",".join(filters),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
        "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart",
        str(dst),
    ])


def thumbnail(src: Path, dst: Path, at: float = 0.5) -> None:
    _run(["-ss", f"{at:.2f}", "-i", str(src), "-frames:v", "1", "-vf", "scale=480:-2", "-q:v", "4", str(dst)])
