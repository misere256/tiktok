import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .api import batch, clips, jobs as jobs_api, projects, share, system, videos
from .config import FRONTEND_DIST, MEDIA_DIR
from .db import init_db
from .jobs import runner
from .services import share as share_service
from .services import batch as _batch_handlers, clips as _clip_handlers  # noqa: F401  (enregistre les handlers)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    share_service.cleanup_tmp()
    runner.start()
    yield
    runner.shutdown()


app = FastAPI(title="Clipdeck", version="0.1.0", lifespan=lifespan)

for module in (projects, videos, clips, batch, share, system, jobs_api):
    app.include_router(module.router, prefix="/api")


@app.get("/api/health")
def health():
    return {"ok": True}


class ClientLog(BaseModel):
    level: str = Field("error", max_length=10)
    message: str = Field(max_length=4000)
    ua: str = Field("", max_length=400)


_client_log = logging.getLogger("clipdeck.interface")


@app.post("/api/client-log", include_in_schema=False)
def client_log(entry: ClientLog):
    """Erreurs de l'interface (diagnostic de démarrage) recopiées dans le journal de l'app."""
    _client_log.warning("%s | %s", entry.message, entry.ua)
    return {"ok": True}


app.mount("/media", StaticFiles(directory=MEDIA_DIR), name="media")

# En prod, le frontend compilé est servi par la même app
if FRONTEND_DIST.is_dir():
    dist = FRONTEND_DIST.resolve()

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(404)
        target = (dist / full_path).resolve()
        if full_path and target.is_file() and target.is_relative_to(dist):
            return FileResponse(target)
        # index.html jamais mis en cache : une mise à jour de l'app est visible tout de suite
        return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})
