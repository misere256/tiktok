from abc import ABC, abstractmethod
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, Field


class ProviderError(Exception):
    """Erreur lisible renvoyée à l'utilisateur."""


class CursorExpired(ProviderError):
    """La suite d'une recherche n'est plus disponible (trop ancienne) : relancer la recherche."""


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


class SearchPage(BaseModel):
    items: list[VideoSummary]
    # À renvoyer pour obtenir la suite ; None quand il n'y a plus de résultats
    next_cursor: str | None = None


class VideoDetails(VideoSummary):
    description: str = ""
    embeddable: bool = True
    chapters: list[Chapter] = Field(default_factory=list)
    heatmap: list[HeatPoint] = Field(default_factory=list)


class PreviewChunk(BaseModel):
    data: bytes
    start: int
    total: int
    content_type: str = "video/mp4"


ProgressCb = Callable[[float], None]


class VideoProvider(ABC):
    name: str
    label: str

    @abstractmethod
    def parse_url(self, text: str) -> str | None:
        """Renvoie l'id de la vidéo si `text` est une URL de cette source."""

    @abstractmethod
    def search(self, query: str, cursor: str | None = None, limit: int = 24) -> "SearchPage":
        """Une page de résultats. `cursor` vient de la page précédente (None = première page)."""

    @abstractmethod
    def get(self, video_id: str) -> VideoDetails: ...

    def preview_chunk(self, video_id: str, start: int, end: int | None) -> "PreviewChunk":
        """Morceau d'une version légère (image + son), pour l'aperçu quand le lecteur de la source est bloqué."""
        raise ProviderError("Aperçu non disponible pour cette source")

    @abstractmethod
    def download_section(
        self, video_id: str, start: float, end: float, out_dir: Path, progress: ProgressCb | None = None
    ) -> Path:
        """Télécharge uniquement [start, end] et renvoie le chemin du fichier."""
