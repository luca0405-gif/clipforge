"""ClipForge – App-Einstieg: FastAPI + Job-Manager + ausgelieferte Web-UI."""
from __future__ import annotations

import logging
import os
import webbrowser
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .api.dashboard import frame_policy
from .api.dashboard import router as dashboard_router
from .api.routes import router
from .api.tiktok_routes import router as tiktok_router
from .core.config import get_settings
from .core.errors import ClipError
from .db.session import get_engine
from .feedback.stats import stats_refresher
from .jobs.handlers import register_all
from .jobs.manager import manager
from .live.recorder import live_manager
from .live.watcher import watcher
from .system.cleanup import janitor

log = logging.getLogger("clipforge")


def _frontend_dist() -> Path | None:
    env = os.environ.get("CLIPFORGE_FRONTEND_DIST")
    candidates = [Path(env)] if env else []
    candidates.append(Path(__file__).resolve().parents[2] / "frontend" / "dist")
    for c in candidates:
        if (c / "index.html").exists():
            return c
    return None


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_settings()
    get_engine()
    if not manager.handlers:
        register_all(manager)
    await manager.start()
    if not os.environ.get("CLIPFORGE_NO_BACKGROUND"):
        watcher.start()
        stats_refresher.start()
        janitor.start()
    yield
    await watcher.stop()
    await stats_refresher.stop()
    await janitor.stop()
    await manager.stop()
    live_manager.stop_all()


def create_app() -> FastAPI:
    app = FastAPI(title="ClipForge", version="0.1.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                       allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(ClipError)
    async def clip_error(_: Request, exc: ClipError) -> JSONResponse:
        return JSONResponse(status_code=exc.status, content={"error": exc.to_dict()})

    @app.exception_handler(Exception)
    async def unknown_error(_: Request, exc: Exception) -> JSONResponse:
        log.exception("Unerwarteter Fehler")
        return JSONResponse(status_code=500, content={"error": {"code": "INTERNAL", "message": str(exc),
                                                                "hint": "", "detail": ""}})

    app.include_router(router)
    app.include_router(tiktok_router)
    app.include_router(dashboard_router)

    dist = _frontend_dist()
    if dist:
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str):
            f = dist / path
            # no-cache: sonst zeigt der Browser, vor allem im Dashboard, nach einem Update noch stundenlang die alte Oberfläche
            headers = {"Content-Security-Policy": frame_policy(), "Cache-Control": "no-cache"}
            if path and f.is_file() and dist in f.resolve().parents:
                return FileResponse(f, headers=headers)
            return FileResponse(dist / "index.html", headers=headers)
    return app


app = create_app()


def already_running(host: str, port: int) -> bool | None:
    """True: ClipForge antwortet schon auf dem Port. False: Port frei. None: Port von etwas anderem belegt."""
    import json
    import socket
    import urllib.request

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.5)
        if sock.connect_ex((host, port)) != 0:
            return False
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/api/ping", timeout=2) as r:
            return json.loads(r.read()).get("app") == "clipforge"
    except Exception:  # noqa: BLE001
        return None


def run() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    s = get_settings()
    url = f"http://{s.host}:{s.port}"
    state = already_running(s.host, s.port)
    if state:
        # Zweiter Start (z. B. Doppelklick): keinen zweiten Server samt Job-Verwaltung starten, nur Browser öffnen
        log.info("ClipForge läuft bereits auf %s – öffne nur den Browser.", url)
        if not os.environ.get("CLIPFORGE_NO_BROWSER"):
            webbrowser.open(url)
        return
    if state is None:
        raise SystemExit(f"Port {s.port} ist von einem anderen Programm belegt. Dieses Programm beenden oder in "
                         f"den Einstellungen einen anderen Port setzen (CLIPFORGE_PORT).")
    if not os.environ.get("CLIPFORGE_NO_BROWSER"):
        import threading

        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    log.info("ClipForge läuft auf %s – Daten in %s", url, s.data_dir)
    uvicorn.run(app, host=s.host, port=s.port, log_level="warning")


if __name__ == "__main__":
    run()
