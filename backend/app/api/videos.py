import re

from fastapi import APIRouter, Header, HTTPException, Query
from fastapi.responses import StreamingResponse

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


@router.get("/{provider}/{video_id}/preview")
def preview(provider: str, video_id: str, range_: str = Header("bytes=0-", alias="Range")):
    """Vidéo légère relayée au lecteur de l'app : pour les vidéos dont la lecture intégrée est bloquée."""
    m = re.fullmatch(r"bytes=(\d{1,15})-(\d{0,15})", range_.strip())
    if not m or (m[2] and int(m[2]) < int(m[1])):
        raise HTTPException(416, "Plage invalide")
    wanted = int(m[2]) if m[2] else None
    try:
        source = get_provider(provider)
        c = source.preview_chunk(video_id, int(m[1]), wanted)
    except ValueError as exc:
        raise HTTPException(416, "Plage invalide") from exc
    except ProviderError as exc:
        raise HTTPException(502, str(exc)) from exc
    last = c.total - 1 if wanted is None else min(wanted, c.total - 1)

    def body():
        # Toute la plage demandée est envoyée (Safari l'exige), un morceau d'avance au plus :
        # si le lecteur se déplace, il coupe la connexion et le relais s'arrête
        pos, chunk = c.start, c.data
        while chunk:
            yield chunk
            pos += len(chunk)
            if pos > last:
                return
            chunk = source.preview_chunk(video_id, pos, last).data

    return StreamingResponse(body(), 206, media_type=c.content_type, headers={
        "Accept-Ranges": "bytes", "Cache-Control": "no-store",
        "Content-Range": f"bytes {c.start}-{last}/{c.total}", "Content-Length": str(last - c.start + 1),
    })


@router.get("/{provider}/{video_id}")
def details(provider: str, video_id: str, max_moments: int = Query(6, ge=1, le=20)):
    try:
        d = get_provider(provider).get(video_id)
    except ProviderError as exc:
        raise HTTPException(502, str(exc)) from exc
    moments = top_moments(d.heatmap, d.duration, max_moments=max_moments)
    return {**d.model_dump(), "moments": [m.model_dump() for m in moments]}
