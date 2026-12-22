"""Détection des « moments les plus revus » à partir de la heatmap YouTube."""
from pydantic import BaseModel

from ..providers.base import HeatPoint


class Moment(BaseModel):
    start: float
    end: float
    peak: float  # instant du pic
    score: float  # 0..1, intensité relative


def top_moments(
    heatmap: list[HeatPoint],
    duration: float | None,
    max_moments: int = 6,
    min_len: float = 6.0,
    max_len: float = 20.0,
    pad: float = 1.0,
    keep_ratio: float = 0.75,
    min_score: float = 0.35,
) -> list[Moment]:
    if not heatmap:
        return []
    segs = sorted(heatmap, key=lambda h: h.start_time)
    vals = [s.value for s in segs]
    n = len(segs)
    total = duration or segs[-1].end_time

    # Pics locaux, du plus fort au plus faible. On ignore le tout début
    # (beaucoup de gens démarrent la vidéo, ce n'est pas un vrai « moment »).
    peaks = [
        i
        for i in range(1, n)
        if vals[i] >= vals[i - 1] and (i == n - 1 or vals[i] >= vals[i + 1]) and vals[i] >= min_score
    ]
    peaks.sort(key=lambda i: vals[i], reverse=True)

    chosen: list[Moment] = []
    for i in peaks:
        threshold = vals[i] * keep_ratio
        lo = hi = i
        while lo > 0 and vals[lo - 1] >= threshold:
            lo -= 1
        while hi < n - 1 and vals[hi + 1] >= threshold:
            hi += 1
        start = segs[lo].start_time - pad
        end = segs[hi].end_time + pad
        peak_t = (segs[i].start_time + segs[i].end_time) / 2

        length = end - start
        if length < min_len:
            extra = (min_len - length) / 2
            start, end = start - extra, end + extra
        elif length > max_len:
            start, end = peak_t - max_len / 2, peak_t + max_len / 2
        start, end = max(0.0, start), min(total, end)

        if any(start < m.end and end > m.start for m in chosen):
            continue
        chosen.append(Moment(start=round(start, 2), end=round(end, 2), peak=round(peak_t, 2), score=round(vals[i], 3)))
        if len(chosen) >= max_moments:
            break
    return chosen
