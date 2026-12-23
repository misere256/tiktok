import re
import secrets
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import yt_dlp
from yt_dlp.utils import DownloadError, download_range_func
from yt_dlp.utils.networking import std_headers

from ..config import MAX_HEIGHT
from .base import (
    Chapter,
    CursorExpired,
    HeatPoint,
    PreviewChunk,
    ProgressCb,
    ProviderError,
    SearchPage,
    VideoDetails,
    VideoProvider,
    VideoSummary,
)

_ID_RE = re.compile(
    r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|embed/|live/|v/)|youtu\.be/)([A-Za-z0-9_-]{11})"
)
_CACHE_TTL = 3600
_VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
# Aperçu : morceaux de 1 Mo (environ 30 s de vidéo), pour que les sauts dans la vidéo restent rapides
_PREVIEW_CHUNK = 1 << 20
# Recherches paginées : un curseur inutilisé est fermé après 15 min ; 40 recherches ouvertes au plus
_CURSOR_TTL = 900
_MAX_CURSORS = 40


class _SearchCursor:
    def __init__(self, ydl: yt_dlp.YoutubeDL, entries) -> None:
        self.ydl = ydl  # garde la session yt-dlp ouverte pour les pages suivantes
        self.entries = entries
        self.lock = threading.Lock()
        self.seen: set[str] = set()
        self.buffer: list[VideoSummary] = []  # résultats lus d'avance, pas encore envoyés
        self.used = time.time()
        self.done = False


def _thumb(video_id: str) -> str:
    return f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"


def _watch_url(video_id: str) -> str:
    return f"https://www.youtube.com/watch?v={video_id}"


def _clean_error(exc: Exception) -> str:
    msg = str(exc)
    msg = re.sub(r"\x1b\[[0-9;]*m", "", msg)
    return msg.replace("ERROR: ", "").strip()


class YouTubeProvider(VideoProvider):
    name = "youtube"
    label = "YouTube"

    def __init__(self) -> None:
        self._cache: dict[str, tuple[float, VideoDetails]] = {}
        self._cursors: dict[str, _SearchCursor] = {}
        self._streams: dict[str, tuple[float, str | None]] = {}  # adresse du flux d'aperçu par vidéo
        self._lock = threading.Lock()

    @staticmethod
    def _ydl(**opts: Any) -> yt_dlp.YoutubeDL:
        base = {"quiet": True, "no_warnings": True, "noplaylist": True, "noprogress": True}
        return yt_dlp.YoutubeDL({**base, **opts})

    def parse_url(self, text: str) -> str | None:
        m = _ID_RE.search(text.strip())
        return m.group(1) if m else None

    def search(self, query: str, cursor: str | None = None, limit: int = 24) -> SearchPage:
        """Recherche paginée. YouTube renvoie ses résultats par pages successives : la première page ouvre
        un curseur (le générateur yt-dlp, gardé en mémoire), chaque page suivante continue là où la précédente
        s'est arrêtée. Rien n'est rechargé depuis le début, et seule la page demandée est téléchargée."""
        self._purge_cursors()
        if cursor:
            with self._lock:
                cur = self._cursors.get(cursor)
            if cur is None:
                raise CursorExpired("La suite de cette recherche a expiré : relance la recherche.")
        else:
            ydl = self._ydl(extract_flat="in_playlist")
            try:
                info = ydl.extract_info(f"ytsearchall:{query}", download=False, process=False)
            except DownloadError as exc:
                ydl.close()
                raise ProviderError(_clean_error(exc)) from exc
            cursor = secrets.token_urlsafe(12)
            cur = _SearchCursor(ydl, iter((info or {}).get("entries") or []))
            with self._lock:
                self._cursors[cursor] = cur

        with cur.lock:
            cur.used = time.time()
            try:
                self._fill(cur, limit)
            except DownloadError as exc:
                if not cur.buffer:
                    raise ProviderError(_clean_error(exc)) from exc
                # sinon on renvoie ce qu'on a ; la page suivante réessaiera
            items, cur.buffer = cur.buffer[:limit], cur.buffer[limit:]
            done = cur.done and not cur.buffer
        if done:
            self._drop_cursor(cursor)
            return SearchPage(items=items, next_cursor=None)
        # Prépare la page suivante pendant que l'utilisateur regarde celle-ci : « Charger plus » est instantané
        threading.Thread(target=self._prefetch, args=(cur, limit), name="search-prefetch", daemon=True).start()
        return SearchPage(items=items, next_cursor=cursor)

    def _fill(self, cur: "_SearchCursor", n: int) -> None:
        """Lit la suite des résultats YouTube jusqu'à avoir `n` vidéos en réserve (appelé sous cur.lock)."""
        while len(cur.buffer) < n and not cur.done:
            try:
                e = next(cur.entries)
            except StopIteration:
                cur.done = True
                break
            vid = (e or {}).get("id")
            if not vid or len(vid) != 11 or vid in cur.seen:
                continue  # chaînes, playlists, doublons
            cur.seen.add(vid)
            cur.buffer.append(self._summary(e))

    def _prefetch(self, cur: "_SearchCursor", n: int) -> None:
        with cur.lock:
            try:
                self._fill(cur, n)
            except Exception:  # réseau : la demande suivante réessaiera
                pass

    def _summary(self, e: dict[str, Any]) -> VideoSummary:
        return VideoSummary(
            provider=self.name,
            id=e["id"],
            url=_watch_url(e["id"]),
            title=e.get("title") or "",
            channel=e.get("channel") or e.get("uploader") or "",
            duration=e.get("duration"),
            thumbnail=_thumb(e["id"]),
            view_count=e.get("view_count"),
        )

    def _drop_cursor(self, token: str) -> None:
        with self._lock:
            cur = self._cursors.pop(token, None)
        if cur:
            cur.ydl.close()

    def _purge_cursors(self) -> None:
        now = time.time()
        with self._lock:
            stale = [t for t, c in self._cursors.items() if now - c.used > _CURSOR_TTL]
            # Au-delà de la limite, on ferme les plus anciens
            extra = sorted(self._cursors, key=lambda t: self._cursors[t].used)[: max(0, len(self._cursors) - _MAX_CURSORS)]
        for t in {*stale, *extra}:
            self._drop_cursor(t)

    def get(self, video_id: str) -> VideoDetails:
        with self._lock:
            hit = self._cache.get(video_id)
            if hit and time.time() - hit[0] < _CACHE_TTL:
                return hit[1]
        try:
            with self._ydl(skip_download=True) as ydl:
                info = ydl.extract_info(_watch_url(video_id), download=False, process=False)
        except DownloadError as exc:
            raise ProviderError(_clean_error(exc)) from exc

        duration = float(info.get("duration") or 0)
        # Sans post-traitement yt-dlp, end_time vaut souvent la durée totale : on prend le début du chapitre suivant
        raw = sorted(info.get("chapters") or [], key=lambda c: c.get("start_time", 0))
        chapters = [
            Chapter(
                start_time=float(c.get("start_time", 0)),
                end_time=float(raw[i + 1].get("start_time", duration)) if i + 1 < len(raw) else duration,
                title=c.get("title", ""),
            )
            for i, c in enumerate(raw)
        ]
        heatmap = [
            HeatPoint(start_time=h["start_time"], end_time=h["end_time"], value=h["value"])
            for h in info.get("heatmap") or []
            if "start_time" in h and "value" in h
        ]
        details = VideoDetails(
            provider=self.name,
            id=video_id,
            url=_watch_url(video_id),
            title=info.get("title") or "",
            channel=info.get("channel") or info.get("uploader") or "",
            duration=duration or None,
            thumbnail=_thumb(video_id),
            view_count=info.get("view_count"),
            upload_date=info.get("upload_date"),
            description=info.get("description") or "",
            embeddable=info.get("playable_in_embed") is not False,
            chapters=chapters,
            heatmap=heatmap,
        )
        with self._lock:
            self._cache[video_id] = (time.time(), details)
            self._streams[video_id] = (time.time(), self._preview_url(info))
            for old in sorted(self._streams, key=lambda k: self._streams[k][0])[:-200]:
                del self._streams[old]
        return details

    @staticmethod
    def _preview_url(info: dict[str, Any]) -> str | None:
        """Flux unique H.264 + AAC (360p), lisible par tous les navigateurs et dans lequel on peut se déplacer."""
        ok = [
            f for f in info.get("formats") or []
            if str(f.get("vcodec") or "").startswith("avc1") and str(f.get("acodec") or "").startswith("mp4a")
            and str(f.get("url") or "").startswith("https://") and "m3u8" not in str(f.get("protocol") or "")
        ]
        return max(ok, key=lambda f: f.get("height") or 0)["url"] if ok else None

    def _stream(self, video_id: str, refresh: bool = False) -> str:
        with self._lock:
            hit = self._streams.get(video_id)
            if refresh or not hit or time.time() - hit[0] > _CACHE_TTL * 4:
                hit = None
                self._cache.pop(video_id, None)
        if not hit:
            self.get(video_id)
            with self._lock:
                hit = self._streams.get(video_id)
        if not hit or not hit[1]:
            raise ProviderError("YouTube ne propose pas de version lisible pour l'aperçu")
        return hit[1]

    def preview_chunk(self, video_id: str, start: int, end: int | None) -> PreviewChunk:
        if not _VIDEO_ID.fullmatch(video_id):
            raise ProviderError("Vidéo inconnue")
        last = start + _PREVIEW_CHUNK - 1
        if end is not None:
            last = min(last, end)
        for attempt in (0, 1):
            req = urllib.request.Request(self._stream(video_id, refresh=attempt > 0), headers={**std_headers, "Accept-Encoding": "identity", "Range": f"bytes={start}-{last}"})
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    m = re.fullmatch(r"bytes (\d+)-\d+/(\d+)", r.headers.get("Content-Range") or "")
                    if not m:
                        raise ProviderError("Réponse inattendue de YouTube")
                    return PreviewChunk(data=r.read(), start=int(m[1]), total=int(m[2]))
            except urllib.error.HTTPError as exc:
                if exc.code == 416:
                    raise ValueError("hors limites") from exc
                if attempt:  # adresse expirée : une seule nouvelle tentative avec une adresse neuve
                    raise ProviderError(f"YouTube refuse l'aperçu (HTTP {exc.code})") from exc
            except OSError as exc:
                if attempt:
                    raise ProviderError(f"Aperçu interrompu : {exc}") from exc
        raise AssertionError("inatteignable")

    def download_section(
        self, video_id: str, start: float, end: float, out_dir: Path, progress: ProgressCb | None = None
    ) -> Path:
        def hook(d: dict[str, Any]) -> None:
            if not progress or d.get("status") != "downloading":
                return
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                progress(min(1.0, d.get("downloaded_bytes", 0) / total))

        h = MAX_HEIGHT
        opts = {
            # Privilégie H.264/AAC (compatible avec tous les logiciels de montage)
            "format": (
                f"bv*[vcodec^=avc1][height<={h}]+ba[acodec^=mp4a]/"
                f"bv*[height<={h}]+ba/b[height<={h}]/b"
            ),
            "outtmpl": str(out_dir / "source.%(ext)s"),
            "download_ranges": download_range_func(None, [(start, end)]),
            "force_keyframes_at_cuts": True,
            "merge_output_format": "mp4",
            "progress_hooks": [hook],
        }
        try:
            with self._ydl(**opts) as ydl:
                ydl.download([_watch_url(video_id)])
        except DownloadError as exc:
            raise ProviderError(_clean_error(exc)) from exc

        files = [p for p in out_dir.glob("source.*") if p.suffix not in (".part", ".ytdl")]
        if not files:
            raise ProviderError("Téléchargement terminé mais aucun fichier trouvé")
        return max(files, key=lambda p: p.stat().st_size)
