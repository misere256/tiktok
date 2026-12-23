"""Télécharge ffmpeg, ffprobe et deno (runtime JS requis par yt-dlp pour YouTube) pour la plateforme cible.

    python fetch_binaries.py [win|mac-arm64|mac-x64|linux] [dossier]
"""
import gzip
import hashlib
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

import macho

FFMPEG = {
    "win": "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
    "linux": "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-linux64-gpl.tar.xz",
    # Mac Apple Silicon : builds statiques signés de Martin Riedl
    "mac-arm64": "https://ffmpeg.martin-riedl.de/redirect/latest/macos/arm64/release/{tool}.zip",
}
# Mac Intel : versions figées. Les plus récentes exigent macOS 12 et ne démarrent pas sur les vieux Mac
# (« ffmpeg is not installed »). Celles-ci n'utilisent que des fonctions présentes dans macOS 10.15.
MAC_X64 = {
    "ffmpeg": ("https://github.com/eugeneware/ffmpeg-static/releases/download/b6.1.1/ffmpeg-darwin-x64.gz",
               "929b375c1182d956c51f7ac25e0b2b0411fb01f6f407aa15c9758efeb4242106"),
    "ffprobe": ("https://github.com/eugeneware/ffmpeg-static/releases/download/b6.1.1/ffprobe-darwin-x64.gz",
                "d4da574d6e2e197bd259b47d69cf262df9e312af24ad960444f6d806d3d4c186"),
    "deno": ("https://github.com/denoland/deno/releases/download/v2.7.14/deno-x86_64-apple-darwin.zip",
             "c89149513bf8e82ab5b351dac544f8c0cada90753bd2f576f46325fb67997ae1"),
}
DENO = {
    "win": "deno-x86_64-pc-windows-msvc.zip",
    "linux": "deno-x86_64-unknown-linux-gnu.zip",
    "mac-arm64": "deno-aarch64-apple-darwin.zip",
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
    if target == "mac-x64":
        for tool, (url, sha256) in MAC_X64.items():
            data = fetch(url)
            if hashlib.sha256(data).hexdigest() != sha256:
                raise SystemExit(f"Empreinte inattendue : {url}")
            if url.endswith(".gz"):
                write_exec(out / tool, gzip.decompress(data))
            else:
                extract_named(data, {tool}, out, "zip")
    elif target.startswith("mac"):
        for tool in ("ffmpeg", "ffprobe"):
            extract_named(fetch(FFMPEG[target].format(tool=tool)), {tool}, out, "zip")
    else:
        url = FFMPEG[target]
        extract_named(fetch(url), {f"ffmpeg{exe}", f"ffprobe{exe}"}, out, "zip" if url.endswith(".zip") else "tar")
    if target in DENO:
        deno = fetch(f"https://github.com/denoland/deno/releases/latest/download/{DENO[target]}")
        extract_named(deno, {f"deno{exe}"}, out, "zip")
    if target.startswith("mac"):
        macho.check(out, "x86_64" if target == "mac-x64" else "arm64")
    for p in sorted(out.iterdir()):
        print(f"  ✓ {p.name} ({p.stat().st_size / 1_048_576:.0f} Mo)")


if __name__ == "__main__":
    tgt = sys.argv[1] if len(sys.argv) > 1 else current_platform()
    dest = Path(sys.argv[2]) if len(sys.argv) > 2 else Path(__file__).parent / "build" / "bin"
    if dest.exists():
        shutil.rmtree(dest)
    main(tgt, dest)
    os.sync() if hasattr(os, "sync") else None
