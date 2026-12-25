"""
api/main.py — FastAPI entrypoint for D&D 5e AI Dungeon Master (Phase 1B).
"""

import os
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

import paths
from api.routers import characters, combat, drawer, engine, levelup, npcs, prison, rest, saves, scene, settings, town, travel
from api.schemas import GameSessionDTO
from api.serializers import serialize_game_session
from api.session_store import session_store

app = FastAPI(
    title="D&D 5e AI Dungeon Master API",
    version="0.1.0",
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(saves.router)
app.include_router(engine.router)
app.include_router(characters.router)
app.include_router(scene.router)
app.include_router(drawer.router)
app.include_router(combat.router)
app.include_router(npcs.router)
app.include_router(town.router)
app.include_router(travel.router)
app.include_router(rest.router)
app.include_router(settings.router)
app.include_router(prison.router)
app.include_router(levelup.router)


@app.get("/api/session", response_model=GameSessionDTO)
def get_active_session() -> GameSessionDTO:
    char_name, player, world = session_store.get_session()
    return serialize_game_session(char_name, player, world)


@app.post("/api/session/close", response_model=GameSessionDTO)
def close_active_session() -> GameSessionDTO:
    session_store.clear_session()
    return GameSessionDTO(active=False)


# Serve built React SPA offline when frontend/dist exists
_DIST_DIR = os.path.join(paths.BASE_DIR, "frontend", "dist")
if os.path.isdir(_DIST_DIR):
    _ASSETS_DIR = os.path.join(_DIST_DIR, "assets")
    _FONTS_DIR = os.path.join(_DIST_DIR, "fonts")
    if os.path.isdir(_ASSETS_DIR):
        app.mount("/assets", StaticFiles(directory=_ASSETS_DIR), name="assets")
    if os.path.isdir(_FONTS_DIR):
        app.mount("/fonts", StaticFiles(directory=_FONTS_DIR), name="fonts")

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_spa(full_path: str):
        candidate = os.path.normpath(os.path.join(_DIST_DIR, full_path))
        if candidate.startswith(_DIST_DIR) and os.path.isfile(candidate):
            return FileResponse(candidate)
        return FileResponse(os.path.join(_DIST_DIR, "index.html"))
