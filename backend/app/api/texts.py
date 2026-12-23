from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlmodel import Session, select

from ..db import get_session
from ..models import Text, utcnow
from ..services.styles import check_text

router = APIRouter(prefix="/texts", tags=["texts"])
Kind = Literal["script", "lyrics", "hook", "caption"]


class TextIn(BaseModel):
    kind: Kind = "script"
    title: str = Field("", max_length=200)
    body: str = Field("", max_length=20_000)
    project_id: int | None = None
    style_id: int | None = None


class TextPatch(BaseModel):
    kind: Kind | None = None
    title: str | None = Field(None, max_length=200)
    body: str | None = Field(None, max_length=20_000)
    status: Literal["draft", "approved"] | None = None
    project_id: int | None = None
    style_id: int | None = None


class CheckIn(BaseModel):
    body: str = Field(max_length=20_000)
    text_id: int | None = None


def _get(s: Session, text_id: int) -> Text:
    t = s.get(Text, text_id)
    if not t:
        raise HTTPException(404, "Texte introuvable")
    return t


@router.get("")
def list_texts(s: Session = Depends(get_session)):
    return s.exec(select(Text).order_by(Text.updated_at.desc())).all()


@router.post("")
def create_text(body: TextIn, s: Session = Depends(get_session)):
    t = Text(**body.model_dump())
    s.add(t)
    s.commit()
    s.refresh(t)
    return t


@router.post("/check")
def check(body: CheckIn, s: Session = Depends(get_session)):
    """Originalité d'un texte. Pour l'utilisateur c'est un avertissement ; pour Claude, un refus."""
    return check_text(s, body.body, body.text_id)


@router.patch("/{text_id}")
def update_text(text_id: int, body: TextPatch, s: Session = Depends(get_session)):
    t = _get(s, text_id)
    changes = body.model_dump(exclude_unset=True)
    for k, v in changes.items():
        if v is not None or k in ("project_id", "style_id"):
            setattr(t, k, v)
    t.updated_at = utcnow()
    s.add(t)
    s.commit()
    s.refresh(t)
    return t


@router.delete("/{text_id}")
def delete_text(text_id: int, s: Session = Depends(get_session)):
    s.delete(_get(s, text_id))
    s.commit()
    return {"ok": True}
