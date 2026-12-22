"""Registre des sources vidéo. Ajouter une source = créer une classe VideoProvider et l'enregistrer ici."""
from .base import ProviderError, VideoProvider
from .youtube import YouTubeProvider

_providers: dict[str, VideoProvider] = {}


def register(provider: VideoProvider) -> None:
    _providers[provider.name] = provider


def get_provider(name: str) -> VideoProvider:
    try:
        return _providers[name]
    except KeyError as exc:
        raise ProviderError(f"Source inconnue : {name}") from exc


def list_providers() -> list[dict[str, str]]:
    return [{"name": p.name, "label": p.label} for p in _providers.values()]


register(YouTubeProvider())

__all__ = ["ProviderError", "VideoProvider", "get_provider", "list_providers", "register"]
