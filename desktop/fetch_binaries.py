"""Télécharge ffmpeg, ffprobe et deno (runtime JS requis par yt-dlp pour YouTube) pour la plateforme cible.

    python fetch_binaries.py [win|mac-arm64|mac-x64|linux] [dossier]
"""
import io
import os
import platform
import shutil
import stat
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

FFMPEG = {
    "win": "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
    "linux": "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-linux64-gpl.tar.xz",
    # macOS : builds statiques signés de Martin Riedl (Intel et Apple Silicon)
    "mac-arm64": "https://ffmpeg.martin-riedl.de/redirect/latest/macos/arm64/release/{tool}.zip",
    "mac-x64": "https://ffmpeg.martin-riedl.de/redirect/latest/macos/amd64/release/{tool}.zip",
}
DENO = {
    "win": "deno-x86_64-pc-windows-msvc.zip",
    "linux": "deno-x86_64-unknown-linux-gnu.zip",
    "mac-arm64": "deno-aarch64-apple-darwin.zip",
    "mac-x64": "deno-x86_64-apple-darwin.zip",
}


def current_platform() -> str:
    if sys.platform == "win32":
        return "win"
    if sys.platform == "darwin":
        return "mac-arm64" if platform.machine() == "arm64" else "mac-x64"
    return "linux"


def fetch(url: str) -> bytes:
    print(f"  ↓ {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "clipdeck-build"})
    with urllib.request.urlopen(req, timeout=600) as r:
        return r.read()


def write_exec(dst: Path, data: bytes) -> None:
    dst.write_bytes(data)
    dst.chmod(dst.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def extract_named(archive: bytes, names: set[str], dst: Path, kind: str) -> None:
    found = set()
    if kind == "zip":
        with zipfile.ZipFile(io.BytesIO(archive)) as z:
            for info in z.infolist():
                base = Path(info.filename).name
                if base in names and not info.is_dir():
                    write_exec(dst / base, z.read(info))
                    found.add(base)
    else:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:*") as t:
            for m in t.getmembers():
                base = Path(m.name).name
                if base in names and m.isfile():
                    write_exec(dst / base, t.extractfile(m).read())  # type: ignore[union-attr]
                    found.add(base)
    missing = names - found
    if missing:
        raise SystemExit(f"Introuvable dans l'archive : {', '.join(sorted(missing))}")


def main(target: str, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    exe = ".exe" if target == "win" else ""
    print(f"Binaires pour {target} → {out}")
    if target.startswith("mac"):
        for tool in ("ffmpeg", "ffprobe"):
            extract_named(fetch(FFMPEG[target].format(tool=tool)), {tool}, out, "zip")
    else:
        url = FFMPEG[target]
        extract_named(fetch(url), {f"ffmpeg{exe}", f"ffprobe{exe}"}, out, "zip" if url.endswith(".zip") else "tar")
    deno = fetch(f"https://github.com/denoland/deno/releases/latest/download/{DENO[target]}")
    extract_named(deno, {f"deno{exe}"}, out, "zip")
    for p in sorted(out.iterdir()):
        print(f"  ✓ {p.name} ({p.stat().st_size / 1_048_576:.0f} Mo)")


if __name__ == "__main__":
    tgt = sys.argv[1] if len(sys.argv) > 1 else current_platform()
    dest = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).parent / "build" / "bin"
    if dest.exists():
        shutil.rmtree(dest)
    main(tgt, dest)
    os.sync() if hasattr(os, "sync") else None
