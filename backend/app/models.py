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
