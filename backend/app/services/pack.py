"""Sauvegarde du studio : styles, textes et scènes dans un seul fichier, pour les retrouver sur un autre PC."""
import io
import json
import zipfile
from pathlib import Path

from pydantic import ValidationError
from sqlmodel import Session, select

from ..config import TMP_DIR
from ..models import Asset, Example, Scene, Style, Text
from . import assets, examples, media, scene_spec, styles

FORMAT = "clipdeck-studio"
MAX_FILE = 300 * 1024**2
MAX_ROWS = 5000


class PackError(ValueError):
    pass


def _models_of(spec: dict) -> set[int]:
    return {o["asset_id"] for o in spec.get("objects") or [] if isinstance(o, dict) and isinstance(o.get("asset_id"), int)}


def export(s: Session) -> bytes:
    scenes = s.exec(select(Scene).order_by(Scene.id)).all()
    wanted = set().union(*(_models_of(x.spec) for x in scenes)) if scenes else set()
    rows = [a for a in (s.get(Asset, i) for i in sorted(wanted)) if a and media.media_file(a.file_path)]
    exs = s.exec(select(Example).where(Example.status == "ready").order_by(Example.id)).all()
    data = {
        "format": FORMAT, "version": 1,
        "styles": [{"id": x.id, "name": x.name, "sheet": x.sheet} for x in s.exec(select(Style).order_by(Style.id)).all()],
        "examples": [{k: getattr(e, k) for k in ("id", "style_id", "url", "title", "author", "duration", "transcript", "analysis")} for e in exs],
        "texts": [{k: getattr(t, k) for k in ("style_id", "kind", "title", "body", "status", "origin")} for t in s.exec(select(Text).order_by(Text.id)).all()],
        "scenes": [{"name": x.name, "spec": x.spec, "origin": x.origin, "style_id": x.style_id} for x in scenes],
        "models": [{"id": a.id, "name": a.name} for a in rows],
    }
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("studio.json", json.dumps(data, ensure_ascii=False))
        for a in rows:
            z.write(media.media_file(a.file_path), f"modeles/{a.id}.glb")  # type: ignore[arg-type]
        for e in exs:
            p = examples.sheet_file(e)
            if p:
                z.write(p, f"exemples/{e.id}.jpg")
    return buf.getvalue()


def _member(z: zipfile.ZipFile, name: str) -> bytes | None:
    try:
        info = z.getinfo(name)
    except KeyError:
        return None
    if info.file_size > MAX_FILE:
        raise PackError("Fichier trop gros dans la sauvegarde")
    return z.read(info)


def load(s: Session, path: Path) -> dict:
    """Ajoute le contenu d'une sauvegarde. Rien d'existant n'est modifié ; tout ou rien en cas d'erreur."""
    try:
        with zipfile.ZipFile(path) as z:
            return _load(s, z)
    except (zipfile.BadZipFile, KeyError, TypeError, AttributeError, UnicodeDecodeError, json.JSONDecodeError, ValidationError) as exc:
        s.rollback()
        raise PackError("Ce fichier n'est pas une sauvegarde Clipdeck valide") from exc
    except (PackError, scene_spec.SceneError, styles.StyleError, assets.AssetError) as exc:
        s.rollback()
        raise PackError(str(exc)) from exc


def _load(s: Session, z: zipfile.ZipFile) -> dict:
    data = json.loads(_member(z, "studio.json") or b"{}")
    if data.get("format") != FORMAT:
        raise PackError("Ce fichier n'est pas une sauvegarde Clipdeck")
    if data.get("version") != 1:
        raise PackError("Cette sauvegarde vient d'une version plus récente de Clipdeck")
    if sum(len(data[k]) for k in ("styles", "examples", "texts", "scenes", "models")) > MAX_ROWS:
        raise PackError("Sauvegarde trop volumineuse")
    # Tout est vérifié avant la première écriture
    scenes = [(x, scene_spec.validate(x["spec"])[0]) for x in data["scenes"]]
    sheets = {x["id"]: styles.validate_sheet(x["sheet"]) if x["sheet"] else {} for x in data["styles"]}

    models: dict[int, int] = {}
    for m in data["models"]:
        raw = _member(z, f"modeles/{int(m['id'])}.glb")
        if raw is None:
            continue
        tmp = TMP_DIR / f"import-{int(m['id'])}.glb"
        tmp.write_bytes(raw)
        try:
            name = str(m["name"])
            models[m["id"]] = assets.register(s, tmp, name if name.lower().endswith(".glb") else name + ".glb").id  # type: ignore[assignment]
        finally:
            tmp.unlink(missing_ok=True)

    ids: dict[int, int] = {}
    for x in data["styles"]:
        st = Style(name=str(x["name"])[:120], sheet=sheets[x["id"]])
        s.add(st)
        s.flush()
        ids[x["id"]] = st.id  # type: ignore[assignment]
    for e in data["examples"]:
        if e["style_id"] not in ids:
            continue
        row = Example(style_id=ids[e["style_id"]], url=str(e["url"])[:2000], title=str(e["title"])[:300], author=str(e["author"])[:120], status="ready",
                      duration=float(e["duration"]) if e["duration"] else None, transcript=str(e["transcript"])[:20_000], analysis=dict(e["analysis"]))
        s.add(row)
        s.flush()
        raw = _member(z, f"exemples/{int(e['id'])}.jpg")
        if raw and raw[:3] == b"\xff\xd8\xff":
            examples.SHEETS.mkdir(parents=True, exist_ok=True)
            (examples.SHEETS / f"{row.id}.jpg").write_bytes(raw)
            row.sheet_path = f"examples/{row.id}.jpg"
            s.add(row)
    for t in data["texts"]:
        s.add(Text(style_id=ids.get(t["style_id"]), kind=t["kind"] if t["kind"] in ("script", "lyrics", "hook", "caption") else "script", title=str(t["title"])[:200],
                   body=str(t["body"])[:20_000], status="approved" if t["status"] == "approved" else "draft", origin="ai" if t["origin"] == "ai" else "manual"))
    for x, spec in scenes:
        for o in spec.get("objects") or []:
            if isinstance(o, dict) and o.get("asset_id") in models:
                o["asset_id"] = models[o["asset_id"]]
        s.add(Scene(name=str(x["name"])[:120], spec=spec, style_id=ids.get(x["style_id"]), origin=str(x["origin"])[:20]))
    s.commit()
    return {k: len(data[k]) for k in ("styles", "examples", "texts", "scenes")}
