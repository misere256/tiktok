"""Réglages du studio et connexion à Claude. Réservé au PC : jamais accessible depuis le téléphone."""
from datetime import datetime

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlmodel import Session, select
from starlette.concurrency import run_in_threadpool

from ..config import DATA_DIR, DESKTOP, MEDIA_DIR
from ..db import engine, get_session
from ..models import AiRun
from ..services import ai_api, ai_tools, blender, connect, pack, settings, skills
from .remote import _local_page_only
from .system import open_folder
from .uploads import receive

router = APIRouter(tags=["studio"], dependencies=[Depends(_local_page_only)])


@router.get("/studio/blender")
def blender_status():
    return blender.locate()


class BlenderIn(BaseModel):
    path: str | None = Field(None, max_length=1000)


@router.put("/studio/blender")
def set_blender(body: BlenderIn):
    if not (body.path or "").strip():
        settings.save(blender_path=None)
        return blender.locate()
    path = blender.resolve(body.path)
    if not blender.version_of(path):
        raise HTTPException(422, "Ce programme n'est pas Blender, ou il ne démarre pas")
    settings.save(blender_path=path)
    return blender.locate()


def _deliver(name: str, data: bytes, folder, media_type: str) -> Response | dict:
    """App installée : fichier écrit puis montré dans son dossier. Navigateur : téléchargement classique."""
    if not DESKTOP:
        return Response(data, media_type=media_type, headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(data)
    open_folder(folder, path)
    return {"path": str(path)}


@router.post("/studio/export")
def export_pack(s: Session = Depends(get_session)):
    return _deliver(f"clipdeck-studio-{datetime.now():%Y-%m-%d-%Hh%M}.zip", pack.export(s), MEDIA_DIR / "sauvegardes", "application/zip")


@router.put("/studio/import")
async def import_pack(request: Request):
    tmp = await receive(request, 2 * 1024**3, ".zip")

    def work() -> dict:
        with Session(engine) as s:
            return pack.load(s, tmp)

    try:
        return await run_in_threadpool(work)
    except pack.PackError as exc:
        raise HTTPException(422, str(exc)) from exc
    finally:
        tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------- Claude


@router.get("/ai/status")
def status(s: Session = Depends(get_session)):
    cfg = ai_api.config()
    key = cfg["key"]
    return {
        "has_key": bool(key), "key_hint": f"…{key[-4:]}" if key else None, "model": cfg["model"], "models": ai_api.MODELS, "cap": cfg["cap"],
        "spent": round(ai_api.spent(s), 4), "claude_seen": connect.last_seen(), "skills": [skills.meta(t) for t in skills.TOPICS], "tools": len(ai_tools.TOOLS),
    }


class AiConfigIn(BaseModel):
    key: str | None = Field(None, max_length=300)
    model: str | None = None
    cap: float | None = Field(None, ge=0, le=1000)


@router.put("/ai/config")
def configure(body: AiConfigIn, s: Session = Depends(get_session)):
    if body.model and body.model not in {m["id"] for m in ai_api.MODELS}:
        raise HTTPException(422, "Modèle inconnu")
    if body.key:
        key = body.key.strip()
        if not key.startswith("sk-ant-") or not key.isascii() or any(c.isspace() for c in key):
            raise HTTPException(422, "Une clé API Claude commence par « sk-ant- »")
        try:
            ai_api.verify(key, body.model or ai_api.config()["model"])
        except ai_api.AiError as exc:
            raise HTTPException(422, str(exc)) from exc
        ai_api.configure(key=key)
    ai_api.configure(model=body.model, cap=body.cap)
    return status(s)


@router.delete("/ai/key")
def forget_key(s: Session = Depends(get_session)):
    ai_api.configure(key="")
    return status(s)


class RunIn(BaseModel):
    task: str = Field(pattern="^(style|texts|scene|montage)$")
    brief: str = Field("", max_length=5000)
    style_id: int | None = None
    project_id: int | None = None
    scene_id: int | None = None
    montage_id: int | None = None
    kind: str | None = Field(None, pattern="^(script|lyrics|hook|caption)$")
    count: int = Field(1, ge=1, le=10)


@router.post("/ai/prompt")
def prompt(body: RunIn, s: Session = Depends(get_session)):
    """Texte à coller dans Claude Desktop quand aucune clé n'est enregistrée."""
    try:
        text = ai_api.instructions(body.task, body.model_dump(), s)
    except ai_api.AiError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"text": f"Dans Clipdeck, lis d'abord la méthode (get_guide, topic « {ai_api.TASKS[body.task]['guides'][0]} »).\n{text}"}


@router.post("/ai/runs")
def start_run(body: RunIn):
    try:
        return ai_api.submit(body.task, body.model_dump(exclude={"task"}, exclude_none=True))
    except ai_api.AiError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/ai/runs")
def runs(limit: int = 20, s: Session = Depends(get_session)):
    return s.exec(select(AiRun).order_by(AiRun.id.desc()).limit(min(limit, 100))).all()


@router.get("/ai/runs/{run_id}")
def get_run(run_id: int, s: Session = Depends(get_session)):
    r = s.get(AiRun, run_id)
    if not r:
        raise HTTPException(404, "Demande introuvable")
    return r


def _local_url(request: Request) -> str:
    return f"http://127.0.0.1:{request.url.port or 80}"


@router.post("/ai/extension")
def extension(request: Request):
    return _deliver("clipdeck.mcpb", connect.bundle(_local_url(request)), DATA_DIR / "claude", "application/octet-stream")


@router.post("/ai/skills/{topic}")
def skill(topic: str):
    if topic not in skills.TOPICS:
        raise HTTPException(404, "Skill inconnu")
    return _deliver(f"{skills.TOPICS[topic]}.zip", skills.archive(topic), DATA_DIR / "claude", "application/zip")


def _token(x_clipdeck_token: str | None = Header(None)) -> None:
    if not connect.check(x_clipdeck_token):
        raise HTTPException(401, "Extension non reconnue")


@router.get("/ai/tools", dependencies=[Depends(_token)])
def tools():
    return {"tools": ai_tools.catalog()}


class CallIn(BaseModel):
    arguments: dict = Field(default_factory=dict)


@router.post("/ai/tools/{name}", dependencies=[Depends(_token)])
def call_tool(name: str, body: CallIn):
    return ai_tools.call(name, body.arguments)
