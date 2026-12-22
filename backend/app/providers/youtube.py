import re
import threading
import time
from pathlib import Path
from typing import Any

import yt_dlp
from yt_dlp.utils import DownloadError, download_range_func

from ..config import MAX_HEIGHT
from .base import Chapter, HeatPoint, ProgressCb, ProviderError, VideoDetails, VideoProvider, VideoSummary

_ID_RE = re.compile(
    r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/|embed/|live/|v/)|youtu\.be/)([A-Za-z0-9_-]{11})"
)
_CACHE_TTL = 3600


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
        self._lock = threading.Lock()

    @staticmethod
    def _ydl(**opts: Any) -> yt_dlp.YoutubeDL:
        base = {"quiet": True, "no_warnings": True, "noplaylist": True, "noprogress": True}
        return yt_dlp.YoutubeDL({**base, **opts})

    def parse_url(self, text: str) -> str | None:
        m = _ID_RE.search(text.strip())
        return m.group(1) if m else None

    def search(self, query: str, limit: int = 20) -> list[VideoSummary]:
        try:
            with self._ydl(extract_flat="in_playlist") as ydl:
                info = ydl.extract_info(f"ytsearch{limit}:{query}", download=False)
        except DownloadError as exc:
            raise ProviderError(_clean_error(exc)) from exc
        results: list[VideoSummary] = []
        for e in (info or {}).get("entries") or []:
            if not e or not e.get("id") or len(e["id"]) != 11:
                continue  # ignore chaînes / playlists
            results.append(
                VideoSummary(
                    provider=self.name,
                    id=e["id"],
                    url=_watch_url(e["id"]),
                    title=e.get("title") or "",
                    channel=e.get("channel") or e.get("uploader") or "",
                    duration=e.get("duration"),
                    thumbnail=_thumb(e["id"]),
                    view_count=e.get("view_count"),
                )
            )
        return results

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
        return details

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
