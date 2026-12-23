from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlmodel import Session, select
from starlette.concurrency import run_in_threadpool

from ..config import TMP_DIR
from ..db import engine, get_session
from ..jobs import runner
from ..models import Example, Montage, Scene, Style, Text, utcnow
from ..services import assets, examples, styles
from .uploads import receive

router = APIRouter(prefix="/styles", tags=["styles"])


class StyleIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class StylePatch(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=120)
    sheet: dict | None = None


class ExampleIn(BaseModel):
    url: str = Field(min_length=4, max_length=2000)


class ExamplePatch(BaseModel):
    transcript: str = Field(max_length=20_000)


def example_out(e: Example) -> dict:
    return {**e.model_dump(exclude={"sheet_path"}), "sheet_url": f"/api/styles/examples/{e.id}/sheet?v={e.job_id}" if e.sheet_path and e.status == "ready" else None}


def _out(st: Style, count: int) -> dict:
    return {**st.model_dump(), "example_count": count}


def _get(s: Session, style_id: int) -> Style:
    st = s.get(Style, style_id)
    if not st:
        raise HTTPException(404, "Style introuvable")
    return st


def _count(s: Session, style_id: int) -> int:
    return len(s.exec(select(Example.id).where(Example.style_id == style_id)).all())


@router.get("")
def list_styles(s: Session = Depends(get_session)):
    counts: dict[int, int] = {}
    for sid in s.exec(select(Example.style_id)).all():
        counts[sid] = counts.get(sid, 0) + 1
    return [_out(x, counts.get(x.id, 0)) for x in s.exec(select(Style).order_by(Style.id.desc())).all()]


@router.post("")
def create_style(body: StyleIn, s: Session = Depends(get_session)):
    st = Style(name=body.name.strip() or "Style")
    s.add(st)
    s.commit()
    s.refresh(st)
    return _out(st, 0)


@router.get("/{style_id}")
def get_style(style_id: int, s: Session = Depends(get_session)):
    st = _get(s, style_id)
    rows = s.exec(select(Example).where(Example.style_id == style_id).order_by(Example.id)).all()
    return {**_out(st, len(rows)), "examples": [example_out(e) for e in rows]}


@router.patch("/{style_id}")
def update_style(style_id: int, body: StylePatch, s: Session = Depends(get_session)):
    st = _get(s, style_id)
    if body.name:
        st.name = body.name.strip() or st.name
    report = None
    if body.sheet is not None:
        try:
            st.sheet = styles.validate_sheet(body.sheet)
        except styles.StyleError as exc:
            raise HTTPException(422, str(exc)) from exc
        report = styles.copied_from_examples(s, style_id, st.sheet)
    st.updated_at = utcnow()
    s.add(st)
    s.commit()
    s.refresh(st)
    return {**_out(st, _count(s, style_id)), "copied": report["matches"] if report else []}


@router.delete("/{style_id}")
def delete_style(style_id: int, s: Session = Depends(get_session)):
    st = _get(s, style_id)
    for e in s.exec(select(Example).where(Example.style_id == style_id)).all():
        _drop(e)
        s.delete(e)
    # Les créations restent, simplement détachées du style
    for model in (Text, Scene, Montage):
        for row in s.exec(select(model).where(model.style_id == style_id)).all():
            row.style_id = None
            s.add(row)
    s.flush()
    s.delete(st)
    s.commit()
    return {"ok": True}


def _drop(e: Example) -> None:
    if e.job_id and e.status in ("pending", "processing"):
        runner.cancel(e.job_id)
    examples.remove_files(e)


@router.post("/{style_id}/examples")
def add_example(style_id: int, body: ExampleIn, s: Session = Depends(get_session)):
    _get(s, style_id)
    try:
        url = examples.check_url(body.url)
    except examples.ExampleError as exc:
        raise HTTPException(422, str(exc)) from exc
    if s.exec(select(Example).where(Example.style_id == style_id, Example.url == url)).first():
        raise HTTPException(409, "Cet exemple est déjà dans ce style")
    return _add(s, Example(style_id=style_id, url=url))


def _add(s: Session, e: Example, upload: str | None = None) -> dict:
    s.add(e)
    s.commit()
    examples.enqueue(e.id, upload)  # type: ignore[arg-type]
    s.refresh(e)
    return example_out(e)


@router.put("/{style_id}/examples/file")
async def upload_example(style_id: int, name: str, request: Request):
    try:
        kind, ext = assets.kind_of(name)
    except assets.AssetError as exc:
        raise HTTPException(422, str(exc)) from exc
    if kind != "video":
        raise HTTPException(422, "Ajoute une vidéo (mp4, mov ou webm)")
    tmp = await receive(request, assets.MAX_BYTES, ext)

    def save() -> dict:
        with Session(engine) as s:
            _get(s, style_id)
            return _add(s, Example(style_id=style_id, title=Path(name).stem[:200]), tmp.relative_to(TMP_DIR).as_posix())

    try:
        return await run_in_threadpool(save)
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise


def _example(s: Session, example_id: int) -> Example:
    e = s.get(Example, example_id)
    if not e:
        raise HTTPException(404, "Exemple introuvable")
    return e


@router.get("/examples/{example_id}/sheet")
def example_sheet(example_id: int, s: Session = Depends(get_session)):
    path = examples.sheet_file(_example(s, example_id))
    if not path:
        raise HTTPException(404, "Planche absente")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.patch("/examples/{example_id}")
def update_example(example_id: int, body: ExamplePatch, s: Session = Depends(get_session)):
    e = _example(s, example_id)
    e.transcript = body.transcript.strip()
    s.add(e)
    s.commit()
    s.refresh(e)
    return example_out(e)


@router.post("/examples/{example_id}/retry")
def retry_example(example_id: int, s: Session = Depends(get_session)):
    e = _example(s, example_id)
    if e.status in ("pending", "processing"):
        raise HTTPException(409, "Analyse déjà en cours")
    if not e.url:
        raise HTTPException(422, "Ajoute à nouveau le fichier de cette vidéo")
    examples.enqueue(example_id)
    s.refresh(e)
    return example_out(e)


@router.delete("/examples/{example_id}")
def delete_example(example_id: int, s: Session = Depends(get_session)):
    e = _example(s, example_id)
    _drop(e)
    s.delete(e)
    s.commit()
    return {"ok": True}
