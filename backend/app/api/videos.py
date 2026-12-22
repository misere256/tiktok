from fastapi import APIRouter, HTTPException, Query

from ..providers import ProviderError, get_provider, list_providers
from ..providers.base import CursorExpired, SearchPage, VideoSummary
from ..services.moments import top_moments

router = APIRouter(prefix="/videos", tags=["videos"])


@router.get("/providers")
def providers():
    return list_providers()


@router.get("/search", response_model=SearchPage)
def search(
    q: str = Query(min_length=1),
    provider: str = "youtube",
    cursor: str | None = Query(None, max_length=64),
    limit: int = Query(24, ge=1, le=50),
):
    """Une page de résultats ; passer `next_cursor` en `cursor` pour la suite."""
    try:
        p = get_provider(provider)
        video_id = None if cursor else p.parse_url(q)
        if video_id:  # URL collée directement
            d = p.get(video_id)
            return SearchPage(items=[VideoSummary(**d.model_dump(include=set(VideoSummary.model_fields)))])
        return p.search(q, cursor=cursor, limit=limit)
    except CursorExpired as exc:
        raise HTTPException(410, str(exc)) from exc
    except ProviderError as exc:
        raise HTTPException(502, str(exc)) from exc


@router.get("/{provider}/{video_id}")
def details(provider: str, video_id: str, max_moments: int = Query(6, ge=1, le=20)):
    try:
        d = get_provider(provider).get(video_id)
    except ProviderError as exc:
        raise HTTPException(502, str(exc)) from exc
    moments = top_moments(d.heatmap, d.duration, max_moments=max_moments)
    return {**d.model_dump(), "moments": [m.model_dump() for m in moments]}
