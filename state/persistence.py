"""
state/persistence.py — Atomic JSON save/load and rolling backup rotation.
"""

import json
import os
import tempfile
from typing import Any, Dict


def _save_path(character_name: str) -> str:
    import state_manager
    return os.path.join(state_manager.SAVES_DIR, f"{character_name}.json")


def _world_save_path(character_name: str) -> str:
    import state_manager
    return os.path.join(state_manager.WORLD_SAVES_DIR, f"{character_name}_world.json")


def _backup_dir(character_name: str) -> str:
    import state_manager
    return os.path.join(state_manager.BACKUP_DIR, character_name)


def load_character(character_name: str) -> Dict[str, Any]:
    """
    Load a character save. Raises ValueError on schema version mismatch
    rather than crashing obscurely (spec Section 5a).
    """
    import state_manager
    path = _save_path(character_name)
    if not os.path.exists(path):
        raise FileNotFoundError(f"No save found for '{character_name}' at {path}")
    with open(path, "r", encoding="utf-8") as f:
        state = json.load(f)
    version = state.get("schema_version")
    if version != state_manager.SUPPORTED_SCHEMA_VERSION:
        raise ValueError(
            f"Save file schema_version={version} is not supported. "
            f"This engine requires schema_version={state_manager.SUPPORTED_SCHEMA_VERSION}. "
            f"Do not try to load old saves — the format changed."
        )
    return state


def load_world(character_name: str) -> Dict[str, Any]:
    """Load world state. Raises ValueError on schema version mismatch."""
    import state_manager
    path = _world_save_path(character_name)
    if not os.path.exists(path):
        raise FileNotFoundError(f"No world save found for '{character_name}' at {path}")
    with open(path, "r", encoding="utf-8") as f:
        world = json.load(f)
    version = world.get("schema_version")
    if version != state_manager.SUPPORTED_SCHEMA_VERSION:
        raise ValueError(
            f"World save schema_version={version} not supported. "
            f"Requires schema_version={state_manager.SUPPORTED_SCHEMA_VERSION}."
        )
    import combat_manager
    combat_manager.rebind_combat_party(world)
    return world


def _atomic_write(path: str, data: Dict[str, Any]):
    """Write JSON atomically using a temp file + os.replace() (spec Section 5c)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    dir_ = os.path.dirname(os.path.abspath(path))
    fd, tmp_path = tempfile.mkstemp(dir=dir_, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, path)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


def _rotate_backup(character_name: str, state: Dict[str, Any]):
    """Keep last MAX_BACKUPS autosaves in save_backups/<name>/ (spec Section 5d)."""
    import state_manager
    max_backups = state_manager.MAX_BACKUPS
    backup_dir = _backup_dir(character_name)
    os.makedirs(backup_dir, exist_ok=True)
    for i in range(max_backups - 1, 0, -1):
        src = os.path.join(backup_dir, f"backup_{i}.json")
        dst = os.path.join(backup_dir, f"backup_{i + 1}.json")
        if os.path.exists(src):
            if i + 1 > max_backups:
                os.unlink(src)
            else:
                os.replace(src, dst)
    _atomic_write(os.path.join(backup_dir, "backup_1.json"), state)


def save_character(character_name: str, state: Dict[str, Any]):
    """Atomic save + rolling backup rotation."""
    _rotate_backup(character_name, state)
    _atomic_write(_save_path(character_name), state)


def save_world(character_name: str, world: Dict[str, Any]):
    """Atomic world save (no backup rotation — backup covers char sheet only)."""
    _atomic_write(_world_save_path(character_name), world)


PENDING_NARRATION_STATUS_TEXT = "การกระทำล่าสุดยังไม่ได้เล่า"


def load_game_session(character_name: str) -> Dict[str, Any]:
    """
    Load character + world state for the FastAPI/React game session without calling any LLM.

    Guarantees (Bug #2, Bug #4, Rule #5):
    - Backfills/normalizes player['background'] so it is never None or 'None'.
    - Ensures currency dict exists on player.
    - Never calls LLM on load and never injects 'Loaded save for ...' as DM prose.
    - When narrative_log is empty (or contains only legacy 'Loaded save for ...' entries),
      seeds initial scene text from the current room's description in dungeon_data / dynamic_rooms.
    - Surfaces pending_narration status ('การกระทำล่าสุดยังไม่ได้เล่า') if present.
    """
    import character_creator
    import dungeon_manager
    import state_manager

    player = load_character(character_name)
    from state.progression import clamp_spell_picks, normalize_pact_slots
    normalize_pact_slots(player)
    clamp_spell_picks(player)
    world = load_world(character_name)

    state_manager._ensure_currency(player)
    player["background"] = character_creator.resolve_character_background(player)

    room = dungeon_manager.get_current_room(world) or {}
    room_name = room.get("name", world.get("current_location", ""))
    room_desc = str(room.get("description") or "").strip()

    raw_log = world.get("narrative_log")
    cleaned_log = []
    if isinstance(raw_log, list):
        for entry in raw_log:
            if not isinstance(entry, dict):
                continue
            content = str(entry.get("content") or "").strip()
            if content.startswith("Loaded save for "):
                continue
            cleaned_log.append(dict(entry))

    if not cleaned_log and room_desc:
        cleaned_log.append({
            "role": "assistant",
            "kind": "room_description",
            "content": room_desc,
        })

    world["narrative_log"] = cleaned_log

    pending = world.get("pending_narration")
    has_pending = isinstance(pending, dict) and bool(
        pending.get("user_input") or pending.get("roll_result") or pending.get("round_result")
    )

    return {
        "character_name": character_name,
        "player": player,
        "world": world,
        "room": room,
        "room_name": room_name,
        "room_description": room_desc,
        "narrative_log": cleaned_log,
        "action_suggestions": list(world.get("action_suggestions") or []),
        "has_pending_narration": has_pending,
        "pending_narration": pending if has_pending else None,
        "pending_narration_status": PENDING_NARRATION_STATUS_TEXT if has_pending else None,
    }
