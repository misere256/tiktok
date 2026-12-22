"""Extraction automatique des pics de revisionnage sur plusieurs vidéos."""
from ..jobs import JobContext, handler
from ..providers import ProviderError, get_provider
from .clips import create_and_enqueue
from .moments import top_moments

MOMENTS_BATCH_KIND = "moments.batch"


@handler(MOMENTS_BATCH_KIND)
def extract_moments(ctx: JobContext) -> dict:
    p = ctx.payload
    videos: list[dict] = p["videos"]
    total = len(videos)
    created = 0
    skipped: list[dict] = []

    for i, v in enumerate(videos):
        ctx.progress(i / total, f"Analyse {i + 1}/{total} : {v.get('title') or v['id']}")
        try:
            details = get_provider(v["provider"]).get(v["id"])
        except ProviderError as exc:
            skipped.append({"id": v["id"], "title": v.get("title", ""), "reason": str(exc)})
            continue

        moments = top_moments(details.heatmap, details.duration, max_moments=int(p.get("max_moments", 3)))
        if not moments:
            skipped.append({"id": v["id"], "title": details.title, "reason": "Pas de données de revisionnage"})
            continue

        for rank, m in enumerate(moments, 1):
            create_and_enqueue(
                {
                    "project_id": p.get("project_id"),
                    "provider": details.provider,
                    "source_id": details.id,
                    "source_url": details.url,
                    "source_title": details.title,
                    "source_channel": details.channel,
                    "start": m.start,
                    "end": m.end,
                    "aspect": p.get("aspect", "original"),
                    "crop_x": 0.5,
                    "label": f"Pic {rank}",
                    "origin": "heatmap",
                }
            )
            created += 1

    message = f"{created} extrait(s) en file"
    if skipped:
        message += f" · {len(skipped)} vidéo(s) sans données"
    return {"created": created, "skipped": skipped, "message": message}
