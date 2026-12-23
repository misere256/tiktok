"""Fichiers importés : musiques, voix, images, vidéos, modèles 3D."""
import json
import struct
import subprocess
import uuid
from pathlib import Path

from sqlmodel import Session

from ..config import MEDIA_DIR
from ..models import Asset
from . import media
from .clips import slugify

KINDS = {
    "audio": {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"},
    "image": {".png", ".jpg", ".jpeg", ".webp"},
    "video": {".mp4", ".mov", ".webm", ".mkv"},
    "model": {".glb"},
}
MAX_BYTES = 1024**3


class AssetError(ValueError):
    pass


def kind_of(name: str) -> tuple[str, str]:
    ext = Path(name).suffix.lower()
    for kind, exts in KINDS.items():
        if ext in exts:
            return kind, ext
    raise AssetError("Format non pris en charge. Audio : mp3, wav, m4a, ogg, flac. Image : png, jpg, webp. Vidéo : mp4, mov, webm. 3D : glb.")


def check_glb(path: Path) -> None:
    """Un .glb doit tout contenir : on refuse ceux qui pointent vers d'autres fichiers."""
    with path.open("rb") as fh:
        head = fh.read(20)
        if len(head) < 20 or head[:4] != b"glTF":
            raise AssetError("Ce fichier n'est pas un modèle .glb valide")
        size, kind = struct.unpack("<I4s", head[12:20])
        if kind != b"JSON" or size > 100_000_000:
            raise AssetError("Ce fichier n'est pas un modèle .glb valide")
        try:
            doc = json.loads(fh.read(size))
        except ValueError as exc:
            raise AssetError("Ce modèle .glb est abîmé") from exc
    for item in (doc.get("buffers") or []) + (doc.get("images") or []):
        uri = item.get("uri")
        if uri and not uri.startswith("data:"):
            raise AssetError("Ce modèle dépend d'autres fichiers : exporte-le en un seul fichier .glb")
    if not doc.get("meshes"):
        raise AssetError("Ce modèle ne contient aucune forme 3D")
    compressed = {"KHR_draco_mesh_compression", "EXT_meshopt_compression", "KHR_texture_basisu"} & set(doc.get("extensionsRequired") or [])
    if compressed:
        raise AssetError("Ce modèle est compressé d'une façon non prise en charge : exporte-le sans compression (ni Draco, ni Meshopt)")


def register(s: Session, tmp: Path, name: str) -> Asset:
    """Vérifie un fichier reçu puis le range dans la bibliothèque."""
    kind, ext = kind_of(name)
    duration = None
    if kind == "model":
        check_glb(tmp)
    else:
        try:
            info = media.probe(tmp)
        except (RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
            raise AssetError("Fichier illisible ou abîmé") from exc
        if kind == "audio" and not info["has_audio"]:
            raise AssetError("Ce fichier ne contient pas de son")
        if kind in ("video", "image") and not info["width"]:
            raise AssetError("Ce fichier ne contient pas d'image")
        duration = info["duration"] if kind != "image" else None
    folder = MEDIA_DIR / "fichiers"
    folder.mkdir(parents=True, exist_ok=True)
    dst = folder / f"{slugify(Path(name).stem, 50)}_{uuid.uuid4().hex[:8]}{ext}"
    tmp.replace(dst)
    a = Asset(kind=kind, name=Path(name).name[:200], file_path=dst.relative_to(MEDIA_DIR).as_posix(), duration=duration)
    s.add(a)
    s.commit()
    s.refresh(a)
    return a
