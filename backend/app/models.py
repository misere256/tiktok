"""Modèle de données générique : rien ici n'est spécifique à une niche.

Project    = une vidéo en préparation (champs libres dans `data`)
Clip       = un extrait vidéo issu d'une source (provider)
Job        = une tâche de fond générique (export, plus tard transcription, etc.)
"""
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, Column
from sqlmodel import Field, SQLModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Project(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    title: str
    status: str = "idea"
    notes: str = ""
    data: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utcnow)


class Clip(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    project_id: int | None = Field(default=None, foreign_key="project.id", index=True)

    # Source
    provider: str
    source_id: str
    source_url: str
    source_title: str = ""
    source_channel: str = ""

    # Découpe
    start: float
    end: float
    aspect: str = "original"  # original | 9:16
    crop_x: float = 0.5  # position horizontale du recadrage (0 = gauche, 1 = droite)

    # Métadonnées
    label: str = ""
    tags: list[str] = Field(default_factory=list, sa_column=Column(JSON))
    origin: str = "manual"  # manual | heatmap | chapter | ...

    # Résultat
    status: str = "pending"  # pending | processing | ready | error
    error: str | None = None
    file_path: str | None = None  # relatif à MEDIA_DIR
    thumb_path: str | None = None
    job_id: int | None = None
    created_at: datetime = Field(default_factory=utcnow)


class Job(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    kind: str = Field(index=True)
    status: str = Field(default="queued", index=True)  # queued | running | done | error
    progress: float = 0.0
    message: str = ""
    payload: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    result: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


# ---------------------------------------------------------------- Studio : styles, textes, 3D, montage


class Style(SQLModel, table=True):
    """Fiche de style : ce qui fait marcher un type de vidéo, décrit sans recopier les exemples."""

    id: int | None = Field(default=None, primary_key=True)
    name: str
    sheet: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Example(SQLModel, table=True):
    """Vidéo d'exemple d'un style. Seule son analyse est conservée, jamais la vidéo."""

    id: int | None = Field(default=None, primary_key=True)
    style_id: int = Field(foreign_key="style.id", index=True)
    url: str = ""
    title: str = ""
    author: str = ""
    duration: float | None = None
    transcript: str = ""
    analysis: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    sheet_path: str | None = None  # planche d'images, relative à DATA_DIR
    status: str = "pending"  # pending | processing | ready | error
    error: str | None = None
    job_id: int | None = None
    created_at: datetime = Field(default_factory=utcnow)


class Text(SQLModel, table=True):
    """Script, paroles, accroche ou légende."""

    id: int | None = Field(default=None, primary_key=True)
    project_id: int | None = Field(default=None, index=True)
    style_id: int | None = Field(default=None, index=True)
    kind: str = "script"  # script | lyrics | hook | caption
    title: str = ""
    body: str = ""
    status: str = "draft"  # draft | approved
    origin: str = "manual"  # manual | ai
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Asset(SQLModel, table=True):
    """Fichier apporté par l'utilisateur : musique, voix, image, vidéo ou modèle 3D (.glb)."""

    id: int | None = Field(default=None, primary_key=True)
    kind: str = Field(index=True)  # audio | image | video | model
    name: str
    file_path: str  # relatif à MEDIA_DIR
    duration: float | None = None
    created_at: datetime = Field(default_factory=utcnow)


class Scene(SQLModel, table=True):
    """Scène 3D décrite par des données (voir services/scene_spec.py), jamais par du code."""

    id: int | None = Field(default=None, primary_key=True)
    project_id: int | None = Field(default=None, index=True)
    style_id: int | None = None
    name: str
    spec: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    origin: str = "manual"  # manual | ai | template
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class Render(SQLModel, table=True):
    """Vidéo produite à partir d'une scène."""

    id: int | None = Field(default=None, primary_key=True)
    scene_id: int | None = Field(default=None, index=True)
    name: str = ""
    engine: str = "eevee"  # eevee | cycles | web
    quality: str = "draft"  # draft | final
    spec: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))  # scène figée au lancement
    cache_key: str = Field(default="", index=True)
    status: str = "pending"  # pending | recording | processing | ready | error | cancelled
    error: str | None = None
    file_path: str | None = None  # relatif à MEDIA_DIR
    thumb_path: str | None = None
    duration: float | None = None
    seconds: float | None = None  # temps de calcul
    job_id: int | None = None
    created_at: datetime = Field(default_factory=utcnow)


class Montage(SQLModel, table=True):
    """Vidéo assemblée, puis suivie jusqu'à sa publication (faite par l'utilisateur)."""

    id: int | None = Field(default=None, primary_key=True)
    project_id: int | None = Field(default=None, index=True)
    style_id: int | None = None
    title: str
    spec: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    origin: str = "manual"
    # Rendu
    status: str = "draft"  # draft | pending | processing | ready | error | cancelled
    quality: str | None = None  # qualité du fichier actuel : draft | final
    rendered_key: str = ""  # empreinte du montage rendu : dit si le fichier est à jour
    error: str | None = None
    file_path: str | None = None
    thumb_path: str | None = None
    job_id: int | None = None
    # Publication
    review: str = "todo"  # todo | approved | published
    caption: str = ""
    published_url: str = ""
    stats: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    created_at: datetime = Field(default_factory=utcnow)
    updated_at: datetime = Field(default_factory=utcnow)


class AiRun(SQLModel, table=True):
    """Une demande faite à Claude avec la clé API (historique et coût)."""

    id: int | None = Field(default=None, primary_key=True)
    task: str
    request: dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSON))
    model: str = ""
    status: str = "pending"  # pending | running | done | error | cancelled
    answer: str = ""
    error: str | None = None
    created_items: list[dict[str, Any]] = Field(default_factory=list, sa_column=Column(JSON))
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float = 0.0  # dollars
    job_id: int | None = None
    created_at: datetime = Field(default_factory=utcnow)
