"""Trouve Blender sur la machine et vérifie sa version. L'app fonctionne sans, avec le rendu rapide."""
import glob
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from . import settings
from .proc import background

MIN_VERSION = (3, 6)
_lock = threading.Lock()
_versions: dict[tuple[str, float], str | None] = {}


def _candidates() -> list[str]:
    found = [os.environ.get("BLENDER", ""), shutil.which("blender") or ""]
    if sys.platform == "win32":
        for base in {os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramW6432", r"C:\Program Files")}:
            found += sorted(glob.glob(os.path.join(base, "Blender Foundation", "Blender*", "blender.exe")), key=_version_key, reverse=True)
        found.append(r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe")
    elif sys.platform == "darwin":
        for base in ("/Applications", str(Path.home() / "Applications")):
            found += sorted(glob.glob(f"{base}/Blender*.app/Contents/MacOS/Blender"), reverse=True)
    return [f for f in found if f]


def _version_key(path: str) -> tuple[int, ...]:
    return tuple(int(n) for n in re.findall(r"\d+", Path(path).parent.name))


def version_of(path: str) -> str | None:
    """Version si ce programme est bien Blender, sinon None. Résultat gardé tant que le fichier ne change pas."""
    try:
        key = (path, os.stat(path).st_mtime)
    except OSError:
        return None
    with _lock:
        if key not in _versions:
            try:
                out = subprocess.run([path, "--version"], capture_output=True, text=True, errors="replace", timeout=90, stdin=subprocess.DEVNULL, **background()).stdout
                m = re.search(r"^Blender (\d+\.\d+(?:\.\d+)?)", out, re.M)
                _versions[key] = m[1] if m else None
            except (OSError, subprocess.TimeoutExpired):
                return None
        return _versions[key]


def resolve(path: str) -> str:
    """Accepte aussi le dossier d'installation ou l'application Mac."""
    p = Path(path.strip().strip('"')).expanduser()
    for inner in ("Contents/MacOS/Blender", "blender.exe", "blender"):
        if p.is_dir() and (p / inner).is_file():
            return str(p / inner)
    return str(p)


def locate() -> dict:
    """{path, version, ok, error}"""
    chosen = settings.load().get("blender_path")
    for path in [chosen] if chosen else _candidates():
        version = version_of(path)
        if version:
            ok = tuple(int(x) for x in version.split(".")[:2]) >= MIN_VERSION
            return {"path": path, "version": version, "ok": ok, "custom": bool(chosen),
                    "error": None if ok else f"Blender {version} est trop ancien : installe la version 4.2 ou plus récente."}
    return {"path": chosen, "version": None, "ok": False, "custom": bool(chosen),
            "error": "Blender ne répond pas à cet emplacement." if chosen else None}
