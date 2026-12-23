"""Fiche de style : la recette d'un type de vidéo. C'est elle, et jamais les exemples, qui sert à créer."""
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlmodel import Session, select

from ..models import Example, Style, Text, utcnow
from .originality import Source, check


class StyleError(ValueError):
    pass


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Beat(_Base):
    name: str = Field(max_length=80, description="ex. accroche, montée, chute")
    seconds: float = Field(gt=0, le=600)
    role: str = Field("", max_length=600, description="ce qui s'y passe et pourquoi ça marche")


Line = Field("", max_length=1500)


class Sheet(_Base):
    summary: str = Field("", max_length=1500, description="l'idée du style en deux ou trois phrases")
    audience: str = Line
    hook: str = Field("", max_length=1500, description="comment les 3 premières secondes accrochent")
    voice: str = Field("", max_length=1500, description="façon de parler : ton, adresse, longueur des phrases, tics, argot")
    vocabulary: list[str] = Field(default_factory=list, max_length=60, description="mots et tournures courtes typiques")
    structure: list[Beat] = Field(default_factory=list, max_length=20)
    rhythm: str = Field("", max_length=1500, description="durée des plans, vitesse, moments de pause")
    average_shot: float | None = Field(None, gt=0, le=600, description="durée moyenne d'un plan en secondes")
    palette: list[str] = Field(default_factory=list, max_length=8, description="couleurs #rrggbb")
    visual: str = Field("", max_length=1500, description="cadres, caméra, lumière, matières, effets")
    captions: str = Field("", max_length=1500, description="sous-titres : police, place, mots mis en valeur")
    sound: str = Line
    strengths: list[str] = Field(default_factory=list, max_length=15, description="points forts à garder absolument")
    avoid: list[str] = Field(default_factory=list, max_length=15)


def validate_sheet(raw: dict[str, Any]) -> dict:
    try:
        sheet = Sheet.model_validate(raw).model_dump(mode="json")
    except ValidationError as exc:
        raise StyleError(" ; ".join(f"{'.'.join(map(str, e['loc']))} : {e['msg']}" for e in exc.errors()[:8])) from exc
    for c in sheet["palette"]:
        if len(c) != 7 or c[0] != "#" or any(x not in "0123456789abcdefABCDEF" for x in c[1:]):
            raise StyleError(f"palette : couleur attendue au format #rrggbb, reçu {c}")
    return sheet


def sheet_text(sheet: dict) -> str:
    parts: list[str] = []
    for v in sheet.values():
        if isinstance(v, str):
            parts.append(v)
        elif isinstance(v, list):
            parts += [x if isinstance(x, str) else f"{x['name']}. {x['role']}" for x in v]
    return "\n".join(parts)


def example_sources(s: Session, style_id: int | None) -> list[Source]:
    q = select(Example).where(Example.transcript != "")
    if style_id is not None:
        q = q.where(Example.style_id == style_id)
    return [Source(f"exemple « {e.title or e.id} »", e.transcript) for e in s.exec(q).all()]


def copied_from_examples(s: Session, style_id: int, sheet: dict) -> dict:
    """Une fiche ne doit pas contenir de phrases des exemples : elles finiraient dans les créations."""
    return check(sheet_text(sheet), example_sources(s, style_id))


def check_text(s: Session, body: str, text_id: int | None = None) -> dict:
    """Compare à TOUS les exemples et aux 300 dernières créations (une déclinaison du même texte est exclue)."""
    sources = example_sources(s, None)
    others = s.exec(select(Text).order_by(Text.id.desc()).limit(300)).all()
    sources += [Source(f"ton texte « {t.title or t.id} »", t.body) for t in others if t.id != text_id and t.body]
    return check(body, sources)


def save_sheet(s: Session, style: Style, sheet: dict) -> Style:
    style.sheet, style.updated_at = validate_sheet(sheet), utcnow()
    s.add(style)
    s.commit()
    s.refresh(style)
    return style
