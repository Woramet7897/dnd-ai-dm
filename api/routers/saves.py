"""
api/routers/saves.py — List, load, save-current, and delete character saves without calling any LLM.
"""

import json
import os
import re
from typing import List

from fastapi import APIRouter, HTTPException

import state_manager
from state.persistence import CheckpointChanged, read_checkpoint, restore_checkpoint
from api.schemas import (
    CheckpointDTO,
    RestoreRequest,
    DeleteSaveResponse,
    GameSessionDTO,
    SaveCurrentResponse,
    SavesListResponse,
    SaveSummaryDTO,
)
from api.serializers import serialize_game_session, serialize_save_summary, serialize_scene_state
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
                summary = serialize_save_summary(char_name, player, world, mtime_epoch=mtime)
                summary.name = char_name  # A restored slot keeps its original in-game name.
                summaries.append(summary)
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


@router.get("/backups", response_model=List[CheckpointDTO])
def list_backups():
    """Include backups even if the primary file is missing or unreadable."""
    root = state_manager.BACKUP_DIR
    rows = []
    if not os.path.isdir(root):
        return rows
    with os.scandir(root) as folders:
        for folder in folders:
            if not folder.is_dir(follow_symlinks=False) or not _SAFE_SAVE_NAME_RE.fullmatch(folder.name):
                continue
            for index in range(1, state_manager.MAX_BACKUPS + 1):
                try:
                    data, version, stamp = read_checkpoint(folder.name, index)
                    world = data["world"]
                    summary = serialize_save_summary(folder.name, data["player"], world, stamp)
                    summary.name = folder.name
                    last = next((e.get("content") for e in reversed(world.get("narrative_log") or [])
                                 if isinstance(e, dict) and e.get("role") == "assistant"), "")
                    status = ("รออัปเดตสถานะ" if world.get("pending_state_extraction") else
                              "รอเล่าเรื่อง" if summary.has_pending_narration else
                              "รอยืนยันผลทอย" if world.get("pending_check") else
                              "ต่อสู้" if (world.get("combat_state") or {}).get("status") == "active" else
                              "พร้อมเล่น")
                    rows.append(CheckpointDTO(index=index, version=version, summary=summary,
                                              status=status, last_event=str(last or "")[:120]))
                except (OSError, ValueError, KeyError, AttributeError, TypeError, OverflowError):
                    continue
    return sorted(rows, key=lambda item: item.summary.saved_at_epoch, reverse=True)


@router.post("/{name}/restore", response_model=GameSessionDTO)
def restore_save(name: str, req: RestoreRequest):
    safe = _validate_save_name(name)
    try:
        with restore_checkpoint(safe, req.index, req.version) as loaded:
            slot, player, world = loaded["character_name"], loaded["player"], loaded["world"]
            session = serialize_game_session(slot, player, world)
            serialize_scene_state(slot, player, world)
    except (CheckpointChanged, FileNotFoundError) as exc:
        raise HTTPException(409, "รายการสำรองเปลี่ยนแล้ว กรุณาเปิดรายการอีกครั้ง") from exc
    except (ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise HTTPException(400, "ข้อมูลสำรองไม่สมบูรณ์ กรุณาเลือกจุดอื่น") from exc
    except OSError as exc:
        raise HTTPException(500, "สร้างเซฟใหม่ไม่สำเร็จ กรุณาตรวจสอบพื้นที่จัดเก็บ") from exc
    session_store.set_session(slot, player, world)
    return session
