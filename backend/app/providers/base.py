from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, Field


class ProviderError(Exception):
    """Erreur lisible renvoyée à l'utilisateur."""


class VideoSummary(BaseModel):
    provider: str
    id: str
    url: str
    title: str = ""
    channel: str = ""
    duration: float | None = None
    thumbnail: str = ""
    view_count: int | None = None
    upload_date: str | None = None


class HeatPoint(BaseModel):
    start_time: float
    end_time: float
    value: float


class Chapter(BaseModel):
    start_time: float
    end_time: float
    title: str = ""


class VideoDetails(VideoSummary):
    description: str = ""
    embeddable: bool = True
    chapters: list[Chapter] = Field(default_factory=list)
    heatmap: list[HeatPoint] = Field(default_factory=list)


ProgressCb = Callable[[float], None]


class VideoProvider(ABC):
    name: str
    label: str

    @abstractmethod
    def parse_url(self, text: str) -> str | None:
        """Renvoie l'id de la vidéo si `text` est une URL de cette source."""

    @abstractmethod
    def search(self, query: str, limit: int = 20) -> list[VideoSummary]: ...

    @abstractmethod
    def get(self, video_id: str) -> VideoDetails: ...

    @abstractmethod
    def download_section(
        self, video_id: str, start: float, end: float, out_dir: Path, progress: ProgressCb | None = None
    ) -> Path:
        """Télécharge uniquement [start, end] et renvoie le chemin du fichier."""
