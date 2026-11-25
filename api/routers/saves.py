"""
api/routers/saves.py — List, load, save-current, and delete character saves without calling any LLM.
"""

import json
import os
import re
from typing import List

from fastapi import APIRouter, HTTPException

import state_manager
from api.schemas import (
    DeleteSaveResponse,
    GameSessionDTO,
    SaveCurrentResponse,
    SavesListResponse,
    SaveSummaryDTO,
)
from api.serializers import serialize_game_session, serialize_save_summary
from api.session_store import session_store

router = APIRouter(prefix="/api/saves", tags=["saves"])

_SAFE_SAVE_NAME_RE = re.compile(r"^[^/\\:*?\"<>|\x00-\x1f]{1,80}$")


def _validate_save_name(name: str) -> str:
    cleaned = (name or "").strip()
    if not cleaned or cleaned in (".", "..") or not _SAFE_SAVE_NAME_RE.match(cleaned):
        raise HTTPException(status_code=400, detail="ชื่อไฟล์เซฟไม่ถูกต้อง")
    return cleaned


@router.get("", response_model=SavesListResponse)
def list_saves() -> SavesListResponse:
    saves_dir = state_manager.SAVES_DIR
    summaries: List[SaveSummaryDTO] = []

    if os.path.isdir(saves_dir):
        for fname in os.listdir(saves_dir):
            if not fname.endswith(".json"):
                continue
            char_name = fname[:-5]
            c_path = os.path.join(saves_dir, fname)
            if not os.path.isfile(c_path):
                continue
            try:
                with open(c_path, "r", encoding="utf-8") as f:
                    player = json.load(f)
                if not isinstance(player, dict) or player.get("schema_version") != state_manager.SUPPORTED_SCHEMA_VERSION:
                    continue
                mtime = os.path.getmtime(c_path)
                w_path = os.path.join(state_manager.WORLD_SAVES_DIR, f"{char_name}_world.json")
                world = None
                if os.path.isfile(w_path):
                    mtime = max(mtime, os.path.getmtime(w_path))
                    with open(w_path, "r", encoding="utf-8") as wf:
                        world = json.load(wf)
                summaries.append(serialize_save_summary(char_name, player, world, mtime_epoch=mtime))
            except Exception:
                continue

    summaries.sort(key=lambda s: s.saved_at_epoch, reverse=True)
    return SavesListResponse(saves=summaries, total=len(summaries))


@router.post("/{name}/load", response_model=GameSessionDTO)
def load_save(name: str) -> GameSessionDTO:
    safe_name = _validate_save_name(name)
    try:
        loaded = state_manager.load_game_session(safe_name)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=f"ไม่พบเซฟ '{safe_name}'") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    session_store.set_session(safe_name, loaded["player"], loaded["world"])
    return serialize_game_session(safe_name, loaded["player"], loaded["world"])


@router.post("/save-current", response_model=SaveCurrentResponse)
def save_current_session() -> SaveCurrentResponse:
    saved_name = session_store.save_current()
    if not saved_name:
        raise HTTPException(status_code=400, detail="ยังไม่มีเซสชันตัวละครที่เปิดอยู่")
    return SaveCurrentResponse(saved=True, character_name=saved_name)


@router.delete("/{name}", response_model=DeleteSaveResponse)
def delete_save(name: str) -> DeleteSaveResponse:
    safe_name = _validate_save_name(name)
    c_path = os.path.join(state_manager.SAVES_DIR, f"{safe_name}.json")
    w_path = os.path.join(state_manager.WORLD_SAVES_DIR, f"{safe_name}_world.json")

    if not os.path.exists(c_path) and not os.path.exists(w_path):
        raise HTTPException(status_code=404, detail=f"ไม่พบเซฟ '{safe_name}'")

    if os.path.isfile(c_path):
        os.unlink(c_path)
    if os.path.isfile(w_path):
        os.unlink(w_path)

    cur_name, _, _ = session_store.get_session()
    if cur_name == safe_name:
        session_store.clear_session()

    return DeleteSaveResponse(deleted=True, name=safe_name)
