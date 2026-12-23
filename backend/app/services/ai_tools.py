"""Outils donnés à Claude : un seul registre pour l'extension (Claude Desktop) et pour le mode clé API.

Règles : rien ne supprime, rien ne publie, rien ne lance de rendu final. Ces trois gestes restent à l'utilisateur.
"""
import base64
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlmodel import Session, select

from ..config import DATA_DIR
from ..db import engine
from ..models import Asset, Clip, Example, Montage, Project, Render, Scene, Style, Text, utcnow
from ..providers import get_provider
from ..providers.base import ProviderError
from . import assets as asset_service, clips as clip_service, examples, media, montage, renders, scene_spec, skills, styles
from .ffmpeg import FFmpegError
from .moments import top_moments

log = logging.getLogger("clipdeck.ai")


class ToolError(ValueError):
    """Message renvoyé à Claude, qui peut corriger et réessayer."""


class _In(BaseModel):
    model_config = ConfigDict(extra="forbid")


@dataclass
class Tool:
    name: str
    title: str
    description: str
    model: type[_In]
    fn: Callable[[Any, Session], Any]
    read_only: bool

    def schema(self) -> dict:
        return _clean(self.model.model_json_schema())

    def public(self) -> dict:
        return {"name": self.name, "title": self.title, "description": self.description, "inputSchema": self.schema(),
                "annotations": {"title": self.title, "readOnlyHint": self.read_only, "destructiveHint": False, "openWorldHint": False}}


def _clean(node: Any) -> Any:
    """Retire les titres générés par pydantic : du bruit payé à chaque appel."""
    if isinstance(node, dict):
        return {k: (({n: _clean(p) for n, p in v.items()}) if k == "properties" else _clean(v)) for k, v in node.items() if not (k == "title" and isinstance(v, str))}
    if isinstance(node, list):
        return [_clean(x) for x in node]
    return node


TOOLS: dict[str, Tool] = {}


def tool(name: str, title: str, description: str, model: type[_In], read_only: bool = False):
    def deco(fn):
        TOOLS[name] = Tool(name, title, description, model, fn, read_only)
        return fn

    return deco


@dataclass
class Result:
    data: Any
    image: bytes | None = None  # JPEG


def call(name: str, arguments: dict[str, Any] | None) -> dict:
    """{content:[…], isError} au format MCP. N'échoue jamais : l'erreur est un résultat lisible."""
    t = TOOLS.get(name)
    if not t:
        return _error(f"Outil inconnu : {name}")
    try:
        args = t.model.model_validate(arguments or {})
        with Session(engine) as s:
            out = t.fn(args, s)
        result = out if isinstance(out, Result) else Result(out)
        content: list[dict] = [{"type": "text", "text": json.dumps(result.data, ensure_ascii=False, default=str)}]
        if result.image:
            content.append({"type": "image", "data": base64.b64encode(result.image).decode(), "mimeType": "image/jpeg"})
        return {"content": content, "isError": False}
    except ValidationError as exc:
        return _error(" ; ".join(f"{'.'.join(map(str, e['loc']))} : {e['msg']}" for e in exc.errors()[:8]))
    except (ToolError, scene_spec.SceneError, styles.StyleError, montage.MontageError, renders.RenderError, examples.ExampleError, asset_service.AssetError, ProviderError, FFmpegError) as exc:
        return _error(str(exc))
    except Exception:
        log.exception("Outil %s en échec", name)
        return _error("Erreur interne de Clipdeck (détails dans clipdeck.log)")


def _error(message: str) -> dict:
    return {"content": [{"type": "text", "text": message}], "isError": True}


def _get(s: Session, model, ident: int, what: str):
    row = s.get(model, ident)
    if row is None:
        raise ToolError(f"{what} introuvable : {ident}")
    return row


def _check_refs(s: Session, project_id: int | None, style_id: int | None) -> None:
    if project_id is not None:
        _get(s, Project, project_id, "Projet")
    if style_id is not None:
        _get(s, Style, style_id, "Style")


def _wait(s: Session, row, seconds: float, busy: tuple[str, ...]):
    """Attend la fin d'un travail sans que Claude ait à redemander toutes les secondes."""
    end = time.monotonic() + seconds
    while row.status in busy and time.monotonic() < end:
        time.sleep(1)
        s.expire_all()
        s.refresh(row)
    return row


Wait = Field(0, ge=0, le=45, description="attend jusqu'à ce nombre de secondes que le travail se termine")


class Empty(_In):
    pass


# ---------------------------------------------------------------- Méthode et projets


class GuideIn(_In):
    topic: Literal["style", "texts", "3d", "montage"]


@tool("get_guide", "Lire la méthode", "Méthode de travail et format exact attendus par Clipdeck. À lire AVANT de créer un style, un texte, une scène 3D ou un montage.", GuideIn, True)
def _guide(a: GuideIn, s: Session):
    return {"guide": skills.body(a.topic)}


@tool("list_projects", "Voir les projets", "Projets de l'utilisateur.", Empty, True)
def _projects(a, s: Session):
    return [{"id": p.id, "title": p.title, "status": p.status, "notes": p.notes[:500]} for p in s.exec(select(Project).order_by(Project.id.desc()).limit(100)).all()]


class ProjectIn(_In):
    title: str = Field(min_length=1, max_length=200)
    notes: str = Field("", max_length=5000)


@tool("create_project", "Créer un projet", "Crée un projet qui regroupera extraits, textes, scènes et montages.", ProjectIn)
def _new_project(a: ProjectIn, s: Session):
    p = Project(title=a.title, notes=a.notes)
    s.add(p)
    s.commit()
    return {"id": p.id, "title": p.title}


# ---------------------------------------------------------------- Styles


@tool("list_styles", "Voir les styles", "Styles enregistrés.", Empty, True)
def _styles(a, s: Session):
    counts: dict[int, int] = {}
    for sid in s.exec(select(Example.style_id)).all():
        counts[sid] = counts.get(sid, 0) + 1
    return [{"id": x.id, "name": x.name, "summary": x.sheet.get("summary", ""), "analysed": bool(x.sheet.get("hook")), "examples": counts.get(x.id, 0)}
            for x in s.exec(select(Style).order_by(Style.id.desc())).all()]


class StyleRef(_In):
    style_id: int


@tool("get_style", "Lire un style", "Fiche complète d'un style : la seule source de style à utiliser pour créer.", StyleRef, True)
def _style(a: StyleRef, s: Session):
    st = _get(s, Style, a.style_id, "Style")
    rows = s.exec(select(Example).where(Example.style_id == st.id)).all()
    return {"id": st.id, "name": st.name, "sheet": st.sheet, "examples": [{"id": e.id, "status": e.status, "duration": e.duration, "has_transcript": bool(e.transcript)} for e in rows]}


class SaveStyleIn(_In):
    style_id: int | None = Field(None, description="absent = nouveau style")
    name: str | None = Field(None, min_length=1, max_length=120)
    sheet: styles.Sheet | None = None


@tool("save_style", "Enregistrer un style", "Crée un style ou met à jour sa fiche. La fiche envoyée remplace l'ancienne. Refusée si elle contient des phrases des exemples.", SaveStyleIn)
def _save_style(a: SaveStyleIn, s: Session):
    if a.style_id is None:
        if not a.name:
            raise ToolError("name est nécessaire pour créer un style")
        st = Style(name=a.name)
    else:
        st = _get(s, Style, a.style_id, "Style")
        st.name = a.name or st.name
    if a.sheet is not None:
        sheet = styles.validate_sheet(a.sheet.model_dump())
        report = styles.copied_from_examples(s, a.style_id, sheet) if a.style_id else {"ok": True}
        if not report["ok"]:
            raise ToolError("La fiche reprend des passages des exemples. Décris la règle, sans citer. Passages : " + json.dumps(report["matches"], ensure_ascii=False))
        st.sheet = sheet
    st.updated_at = utcnow()
    s.add(st)
    s.commit()
    return {"id": st.id, "name": st.name, "saved": True}


class ImportExampleIn(_In):
    style_id: int
    url: str = Field(max_length=2000, description="lien TikTok, YouTube ou Instagram")


@tool("import_example", "Ajouter un exemple", "Ajoute une vidéo d'exemple à un style et lance son analyse (environ une minute).", ImportExampleIn)
def _import_example(a: ImportExampleIn, s: Session):
    _get(s, Style, a.style_id, "Style")
    e = Example(style_id=a.style_id, url=examples.check_url(a.url))
    s.add(e)
    s.commit()
    eid = e.id
    examples.enqueue(eid)
    return {"example_id": eid, "status": "pending"}


class ExampleRef(_In):
    example_id: int
    wait_seconds: float = Wait


@tool("get_example", "Analyser un exemple", "Transcription, mesures et planche d'images d'un exemple. Uniquement pour remplir une fiche de style, jamais pour écrire.", ExampleRef, True)
def _example(a: ExampleRef, s: Session):
    e = _wait(s, _get(s, Example, a.example_id, "Exemple"), a.wait_seconds, ("pending", "processing"))
    data = {k: getattr(e, k) for k in ("id", "style_id", "title", "author", "duration", "status", "error", "transcript", "analysis")}
    path = examples.sheet_file(e)
    return Result(data, path.read_bytes() if path and e.status == "ready" else None)


# ---------------------------------------------------------------- Textes


class ListTextsIn(_In):
    project_id: int | None = None
    style_id: int | None = None


@tool("list_texts", "Voir les textes", "Textes déjà écrits (les 100 plus récents).", ListTextsIn, True)
def _texts(a: ListTextsIn, s: Session):
    q = select(Text)
    if a.project_id is not None:
        q = q.where(Text.project_id == a.project_id)
    if a.style_id is not None:
        q = q.where(Text.style_id == a.style_id)
    return [{"id": t.id, "kind": t.kind, "title": t.title, "status": t.status, "start": t.body[:160]} for t in s.exec(q.order_by(Text.id.desc()).limit(100)).all()]


class TextRef(_In):
    text_id: int


@tool("get_text", "Lire un texte", "Texte complet.", TextRef, True)
def _text(a: TextRef, s: Session):
    return _get(s, Text, a.text_id, "Texte").model_dump(mode="json")


class SaveTextIn(_In):
    text_id: int | None = Field(None, description="absent = nouveau texte")
    kind: Literal["script", "lyrics", "hook", "caption"] = "script"
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=20_000)
    project_id: int | None = None
    style_id: int | None = None


@tool("save_text", "Enregistrer un texte", "Enregistre un brouillon de texte. Refusé s'il est trop proche d'un exemple ou d'une création passée : change alors l'idée, pas seulement les mots.", SaveTextIn)
def _save_text(a: SaveTextIn, s: Session):
    _check_refs(s, a.project_id, a.style_id)
    report = styles.check_text(s, a.body, a.text_id)
    if not report["ok"]:
        raise ToolError("Texte trop proche de contenus existants, non enregistré : " + json.dumps(report["matches"], ensure_ascii=False))
    t = _get(s, Text, a.text_id, "Texte") if a.text_id else Text(origin="ai")
    if t.status == "approved":
        raise ToolError("Ce texte est validé par l'utilisateur : crée une nouvelle version au lieu de le modifier")
    for k, v in a.model_dump(exclude={"text_id"}, exclude_unset=True).items():
        setattr(t, k, v)
    t.updated_at = utcnow()
    s.add(t)
    s.commit()
    return {"id": t.id, "saved": True, "originality": report["score"]}


# ---------------------------------------------------------------- Fichiers, extraits, recherche


class AssetsIn(_In):
    kind: Literal["audio", "image", "video", "model"] | None = None


@tool("list_assets", "Voir les fichiers", "Musiques, voix, images, vidéos et modèles 3D importés par l'utilisateur.", AssetsIn, True)
def _assets(a: AssetsIn, s: Session):
    q = select(Asset).where(Asset.kind == a.kind) if a.kind else select(Asset)
    return [{"id": x.id, "kind": x.kind, "name": x.name, "duration": x.duration} for x in s.exec(q.order_by(Asset.id.desc()).limit(200)).all()]


class ClipsIn(_In):
    project_id: int | None = None


@tool("list_clips", "Voir les extraits", "Extraits vidéo découpés (les 150 plus récents).", ClipsIn, True)
def _clips(a: ClipsIn, s: Session):
    q = select(Clip).where(Clip.project_id == a.project_id) if a.project_id is not None else select(Clip)
    return [{"id": c.id, "title": c.source_title, "label": c.label, "duration": round(c.end - c.start, 2), "aspect": c.aspect, "status": c.status, "project_id": c.project_id}
            for c in s.exec(q.order_by(Clip.id.desc()).limit(150)).all()]


class SearchIn(_In):
    query: str = Field(min_length=1, max_length=200)
    limit: int = Field(10, ge=1, le=24)


@tool("search_videos", "Chercher une vidéo", "Recherche sur YouTube.", SearchIn, True)
def _search(a: SearchIn, s: Session):
    page = get_provider("youtube").search(a.query, limit=a.limit)
    return [{"id": v.id, "title": v.title, "channel": v.channel, "duration": v.duration, "views": v.view_count} for v in page.items]


class VideoIn(_In):
    video_id: str = Field(max_length=40)


@tool("get_video_moments", "Voir les moments forts", "Passages les plus revus d'une vidéo YouTube, et ses chapitres.", VideoIn, True)
def _moments(a: VideoIn, s: Session):
    d = get_provider("youtube").get(a.video_id)
    return {"id": d.id, "title": d.title, "channel": d.channel, "duration": d.duration, "moments": [m.model_dump() for m in top_moments(d.heatmap, d.duration)],
            "chapters": [c.model_dump() for c in d.chapters][:60]}


class CreateClipIn(_In):
    video_id: str = Field(max_length=40)
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    vertical: bool = Field(True, description="recadré en 9:16")
    crop_x: float = Field(0.5, ge=0, le=1)
    label: str = Field("", max_length=120)
    project_id: int | None = None


@tool("create_clip", "Découper un extrait", "Télécharge un court passage d'une vidéo YouTube (120 secondes au maximum).", CreateClipIn)
def _create_clip(a: CreateClipIn, s: Session):
    _check_refs(s, a.project_id, None)
    if not 0.2 <= a.end - a.start <= 120:
        raise ToolError("La durée doit être comprise entre 0,2 et 120 secondes")
    d = get_provider("youtube").get(a.video_id)
    if d.duration and a.end > d.duration + 1:
        raise ToolError(f"La vidéo ne dure que {d.duration} secondes")
    c = clip_service.create_and_enqueue({
        "project_id": a.project_id, "provider": "youtube", "source_id": d.id, "source_url": d.url, "source_title": d.title, "source_channel": d.channel,
        "start": a.start, "end": a.end, "aspect": "9:16" if a.vertical else "original", "crop_x": a.crop_x, "label": a.label, "origin": "ai"})
    return {"id": c.id, "status": c.status}


# ---------------------------------------------------------------- 3D


@tool("list_scenes", "Voir les scènes 3D", "Scènes et modèles 3D disponibles. Les modèles fournis ont un identifiant « template:nom ».", Empty, True)
def _scenes(a, s: Session):
    from .scene_templates import TEMPLATES

    rows = [{"id": x.id, "name": x.name, "duration": x.spec.get("duration"), "origin": x.origin} for x in s.exec(select(Scene).order_by(Scene.id.desc()).limit(100)).all()]
    return {"scenes": rows, "templates": [{"id": f"template:{k}", "name": t["name"], "description": t["description"]} for k, t in TEMPLATES.items()]}


class SceneRef(_In):
    scene_id: int | str = Field(description="numéro d'une scène, ou « template:nom »")


@tool("get_scene", "Lire une scène 3D", "Description JSON complète d'une scène ou d'un modèle.", SceneRef, True)
def _scene(a: SceneRef, s: Session):
    from .scene_templates import TEMPLATES

    ident = str(a.scene_id)
    if ident.startswith("template:"):
        t = TEMPLATES.get(ident[9:])
        if not t:
            raise ToolError(f"Modèle inconnu : {ident}")
        return {"id": ident, "name": t["name"], "spec": t["spec"]}
    if not ident.isdigit():
        raise ToolError("scene_id doit être un numéro ou « template:nom »")
    x = _get(s, Scene, int(ident), "Scène")
    return {"id": x.id, "name": x.name, "spec": x.spec, "project_id": x.project_id, "style_id": x.style_id}


class SaveSceneIn(_In):
    scene_id: int | None = Field(None, description="absent = nouvelle scène")
    name: str = Field(min_length=1, max_length=120)
    spec: dict[str, Any] = Field(description="scène au format décrit par get_guide topic « 3d »")
    project_id: int | None = None
    style_id: int | None = None


@tool("save_scene", "Enregistrer une scène 3D", "Vérifie puis enregistre une scène 3D. En cas d'erreur, le champ fautif est indiqué.", SaveSceneIn)
def _save_scene(a: SaveSceneIn, s: Session):
    _check_refs(s, a.project_id, a.style_id)
    stored, resolved = scene_spec.validate(a.spec)
    renders._models(resolved, s)
    x = _get(s, Scene, a.scene_id, "Scène") if a.scene_id else Scene(name=a.name, origin="ai")
    x.name, x.spec, x.updated_at = a.name, stored, utcnow()
    for k in ("project_id", "style_id"):
        if k in a.model_fields_set:
            setattr(x, k, getattr(a, k))
    s.add(x)
    s.commit()
    return {"id": x.id, "saved": True, "warnings": scene_spec.warnings(resolved)}


class StartRenderIn(_In):
    scene_id: int


@tool("start_render", "Lancer un aperçu 3D", "Lance un aperçu basse définition d'une scène avec Blender. Le rendu final est réservé à l'utilisateur, dans l'app.", StartRenderIn)
def _start_render(a: StartRenderIn, s: Session):
    r = renders.start(a.scene_id, "draft", "eevee")
    return {"render_id": r.id, "status": r.status}


@tool("list_renders", "Voir les rendus 3D", "Vidéos 3D déjà rendues, utilisables dans un montage.", Empty, True)
def _renders(a, s: Session):
    return [{"id": r.id, "scene_id": r.scene_id, "name": r.name, "quality": r.quality, "status": r.status, "duration": r.duration}
            for r in s.exec(select(Render).order_by(Render.id.desc()).limit(100)).all()]


def _sheet(kind: str, row, duration: float | None) -> bytes | None:
    """Planche d'images d'une vidéo produite, fabriquée une seule fois."""
    video = media.media_file(row.file_path)
    if not video or row.status != "ready":
        return None
    dst = DATA_DIR / "tmp" / "planches" / f"{kind}_{row.id}_{video.stat().st_mtime_ns}.jpg"
    if not dst.is_file():
        for old in dst.parent.glob(f"{kind}_{row.id}_*.jpg") if dst.parent.is_dir() else ():
            old.unlink(missing_ok=True)
        media.contact_sheet(video, dst, duration or media.probe(video)["duration"] or 1)
    return dst.read_bytes()


class RenderRef(_In):
    render_id: int
    wait_seconds: float = Wait


@tool("get_render", "Regarder un rendu 3D", "État d'un rendu et, s'il est prêt, planche de 12 images dans l'ordre.", RenderRef, True)
def _render(a: RenderRef, s: Session):
    r = _wait(s, _get(s, Render, a.render_id, "Rendu"), a.wait_seconds, ("pending", "processing"))
    data = {k: getattr(r, k) for k in ("id", "scene_id", "name", "quality", "engine", "status", "error", "duration", "seconds")}
    return Result(data, _sheet("rendu", r, r.duration))


# ---------------------------------------------------------------- Montage


@tool("list_montages", "Voir les montages", "Montages existants.", Empty, True)
def _montages(a, s: Session):
    return [{"id": m.id, "title": m.title, "status": m.status, "quality": m.quality, "review": m.review, "project_id": m.project_id, "stats": m.stats}
            for m in s.exec(select(Montage).order_by(Montage.id.desc()).limit(100)).all()]


class SaveMontageIn(_In):
    montage_id: int | None = Field(None, description="absent = nouveau montage")
    title: str = Field(min_length=1, max_length=200)
    spec: montage.MontageSpec
    caption: str | None = Field(None, max_length=4000, description="légende TikTok, avec ses hashtags")
    project_id: int | None = None
    style_id: int | None = None


@tool("save_montage", "Enregistrer un montage", "Vérifie et enregistre un montage. Répond avec sa durée et les problèmes éventuels.", SaveMontageIn)
def _save_montage(a: SaveMontageIn, s: Session):
    _check_refs(s, a.project_id, a.style_id)
    spec = montage.validate(a.spec.model_dump())
    m = _get(s, Montage, a.montage_id, "Montage") if a.montage_id else Montage(title=a.title, origin="ai")
    if m.review != "todo":
        raise ToolError("Ce montage est validé par l'utilisateur : crée une nouvelle version au lieu de le modifier")
    m.title, m.spec, m.updated_at = a.title, spec, utcnow()
    for k in ("project_id", "style_id", "caption"):
        if getattr(a, k) is not None:
            setattr(m, k, getattr(a, k))
    s.add(m)
    s.commit()
    p = montage.plan(spec, s)
    return {"id": m.id, "saved": True, "duration": p["duration"], "problems": p["problems"], "segments_at": [r["at"] if r else None for r in p["rows"]]}


class MontageRef(_In):
    montage_id: int
    wait_seconds: float = Wait


class PreviewIn(_In):
    montage_id: int


@tool("start_montage_preview", "Lancer un aperçu du montage", "Fabrique un aperçu du montage. La version finale est réservée à l'utilisateur.", PreviewIn)
def _preview_montage(a: PreviewIn, s: Session):
    m = montage.start(a.montage_id, "draft")
    return {"montage_id": m.id, "status": m.status}


@tool("get_montage", "Regarder un montage", "Contenu et état d'un montage et, s'il est prêt, planche de 12 images dans l'ordre.", MontageRef, True)
def _montage(a: MontageRef, s: Session):
    m = _wait(s, _get(s, Montage, a.montage_id, "Montage"), a.wait_seconds, ("pending", "processing"))
    data = {k: getattr(m, k) for k in ("id", "title", "status", "quality", "error", "spec", "caption", "review", "project_id", "style_id", "stats")}
    data["up_to_date"] = m.rendered_key == scene_spec.fingerprint(m.spec)
    return Result(data, _sheet("montage", m, None))


class CaptionsIn(_In):
    text: str = Field(min_length=1, max_length=20_000)
    start: float = Field(0, ge=0)
    end: float = Field(gt=0)
    words_per_cue: int = Field(4, ge=1, le=10)


@tool("make_captions", "Découper des sous-titres", "Répartit un texte en sous-titres sur une durée, à placer ensuite dans captions.cues.", CaptionsIn, True)
def _captions(a: CaptionsIn, s: Session):
    if a.end <= a.start:
        raise ToolError("end doit être après start")
    return montage.cues_from_text(a.text, a.start, a.end, a.words_per_cue)


def catalog() -> list[dict]:
    return [t.public() for t in TOOLS.values()]
