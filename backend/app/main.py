import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

from app.api import credits as credits_api
from app.api import admin as admin_api
from app.api import team, ui
from app.api import visits as visits_api
from app.api.routes import open_router, router
from app.auth import websocket_user
from app.config import get_settings
from app.credits import CreditsPaused
from app.voice.live_proxy import voice_session

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")



@asynccontextmanager
async def lifespan(_: FastAPI):
    from app import events

    if get_settings().event_bus_enabled:
        await events.start()  # share live events with the other Cloud Run instances
    yield
    await events.stop()
    from app.agent.checkpoint import close_checkpointer  # conversation memory's connection pool

    await close_checkpointer()


app = FastAPI(title="KaamAI", lifespan=lifespan)
if get_settings().auth_mode in ("simple", "both") and get_settings().auth_secret == "dev-only-change-me":
    logging.getLogger("kaamai").warning("AUTH_SECRET is the development placeholder: set a long random value.")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().cors_origins.split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.exception_handler(CreditsPaused)
async def credits_paused(_, e: CreditsPaused) -> JSONResponse:
    return JSONResponse({"detail": str(e), "credits_paused": True}, status_code=402)


app.include_router(open_router)
app.include_router(router)
app.include_router(ui.router)
app.include_router(team.router)
app.include_router(credits_api.router)
app.include_router(admin_api.router)
app.include_router(visits_api.router)


@app.websocket("/ws/voice")
async def ws_voice(ws: WebSocket, greet: bool = True, resume: str | None = None) -> None:
    user = await websocket_user(ws)  # from ?token=; an employee_id in the URL is ignored
    if user is None:
        await ws.close(code=4401, reason="Please sign in.")
        return
    await voice_session(ws, user, greet=greet, resume=resume)


# Serve the built frontend when present (single Cloud Run service option). Any page path
# (/login, /employee/stock, /manager/money...) returns the app, which routes itself.
_dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if _dist.is_dir():
    class HashedAssets(StaticFiles):
        """Built files have a content hash in their name, so browsers may keep them for a year."""

        async def get_response(self, path: str, scope: Scope):
            resp = await super().get_response(path, scope)
            if resp.status_code == 200:
                resp.headers["Cache-Control"] = "public, max-age=31536000, immutable"
            return resp

    app.mount("/assets", HashedAssets(directory=_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str) -> FileResponse:
        if path.startswith(("api/", "ws/")):
            raise HTTPException(404)
        file = (_dist / path).resolve()
        if path and file.is_file() and _dist.resolve() in file.parents:
            return FileResponse(file)  # favicon, pcm-recorder.js, ...
        return FileResponse(_dist / "index.html", headers={"Cache-Control": "no-cache"})
