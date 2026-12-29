"""
state/persistence.py — Atomic JSON save/load and rolling backup rotation.
"""

from contextlib import contextmanager
import hashlib
import json
import os
import tempfile
from threading import RLock

_PAIR_LOCK = RLock()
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


def _rotate_backup(character_name: str, state: Dict[str, Any], prefix="backup"):
    """Keep last MAX_BACKUPS autosaves in save_backups/<name>/ (spec Section 5d)."""
    import state_manager
    max_backups = state_manager.MAX_BACKUPS
    backup_dir = _backup_dir(character_name)
    os.makedirs(backup_dir, exist_ok=True)
    if prefix == "pair":
        # An interrupted scene needs its latest phase, not three slots for
        # request, extraction and commit. Keep the two preceding complete saves.
        latest = os.path.join(backup_dir, "pair_1.json")
        try:
            with open(latest, encoding="utf8") as src:
                previous = json.load(src)
        except (FileNotFoundError, ValueError):
            previous = None
        if isinstance(previous, dict) and previous.get("character_name") == character_name:
            prior_world = previous.get("world")
            if isinstance(prior_world, dict) and (
                prior_world.get("pending_check") or prior_world.get("pending_narration")
                or prior_world.get("pending_state_extraction")
            ):
                _atomic_write(latest, state)
                return
    for i in range(max_backups - 1, 0, -1):
        src = os.path.join(backup_dir, f"{prefix}_{i}.json")
        dst = os.path.join(backup_dir, f"{prefix}_{i + 1}.json")
        if os.path.exists(src):
            if i + 1 > max_backups:
                os.unlink(src)
            else:
                os.replace(src, dst)
    _atomic_write(os.path.join(backup_dir, f"{prefix}_1.json"), state)


def save_game_pair(character_name, player, world):
    """A single JSON snapshot remains recoverable if either primary write fails."""
    import state_manager
    cs = world.get("combat_state") or {}
    actor = cs.get("player_combatant") or {}
    if "_player_state" in actor:
        public = {k: v for k, v in actor.items() if k != "_player_state"}
        world = dict(world, combat_state=dict(cs, player_combatant=public))
    with _PAIR_LOCK:
        state_manager.save_character(character_name, player, paired_world=world)
        state_manager.save_world(character_name, world)


def load_backup_pair(character_name, index=1):
    """Read a matched pair without replacing the active game or primary files."""
    return _read_pair(character_name, index)[0]


def _read_pair(character_name, index):
    import state_manager
    if not isinstance(index, int) or not 1 <= index <= state_manager.MAX_BACKUPS:
        raise ValueError("Invalid backup index")
    with _PAIR_LOCK, open(os.path.join(_backup_dir(character_name), f"pair_{index}.json"), "rb") as f:
        raw = f.read()
        stamp = os.fstat(f.fileno()).st_mtime
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("character_name") != character_name or any(
        not isinstance(data.get(k), dict) or data[k].get("schema_version") != state_manager.SUPPORTED_SCHEMA_VERSION
        for k in ("player", "world")
    ):
        raise ValueError("Invalid backup pair")
    import combat_manager
    combat_manager.rebind_combat_party(data["world"])
    return data, hashlib.sha256(raw).hexdigest(), stamp


def save_character(character_name: str, state: Dict[str, Any], *, paired_world=None):
    """Atomic save + rolling backup rotation."""
    if paired_world is not None:
        _rotate_backup(character_name, dict(character_name=character_name, player=state, world=paired_world), "pair")
    _rotate_backup(character_name, state)
    _atomic_write(_save_path(character_name), state)


def save_world(character_name: str, world: Dict[str, Any]):
    """Atomic standalone world write. Use save_game_pair for a session checkpoint."""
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
    with _PAIR_LOCK:
        return _prepare_session(character_name, load_character(character_name), load_world(character_name))


def _prepare_session(character_name, player, world):
    import character_creator
    import dungeon_manager
    import state_manager
    from state.progression import clamp_spell_picks, normalize_pact_slots
    normalize_pact_slots(player)
    clamp_spell_picks(player)
    from state.companions import provision_story_party
    provision_story_party(world)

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


def read_checkpoint(name, index):
    """Return a matched snapshot and identify its contents across slot rotation."""
    data, version, stamp = _read_pair(name, index)
    if not data["player"].get("name") or not data["world"].get("current_location"):
        raise ValueError("Incomplete checkpoint")
    return data, version, stamp


class CheckpointChanged(ValueError):
    pass


@contextmanager
def restore_checkpoint(name, index, version):
    """Fork a save into an unused slot. Keep the character's in-game name."""
    with _PAIR_LOCK:
        data, current, _ = read_checkpoint(name, index)
        if current != version:
            raise CheckpointChanged("Checkpoint rotated")
        for number in range(1, 10001):
            suffix = f" (กู้คืน {number})"
            slot = name[:80 - len(suffix)] + suffix
            if not any(os.path.lexists(path) for path in (
                _save_path(slot), _world_save_path(slot), _backup_dir(slot)
            )):
                break
        else:
            raise ValueError("No free save slot")
        loaded = _prepare_session(slot, data["player"], data["world"])
        # Let the caller validate its view before persisting the new slot.
        yield loaded
        save_game_pair(slot, loaded["player"], loaded["world"])
