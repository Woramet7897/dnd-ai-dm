"""
api/session_store.py — Thread-safe in-memory active game session store for single-player local play.
"""

import copy
import threading
from typing import Any, Dict, List, Optional, Tuple

import state_manager

MAX_UNDO_DEPTH = 5


def safe_deepcopy_world(world_state: Dict[str, Any]) -> Dict[str, Any]:
    """Deep-copy world_state safely without tripping circular player_combatant._player_state refs."""
    cs = world_state.get("combat_state") if isinstance(world_state, dict) else None
    player_c = cs.get("player_combatant") if isinstance(cs, dict) else None
    saved_ref = player_c.pop("_player_state", None) if isinstance(player_c, dict) else None
    try:
        return copy.deepcopy(world_state)
    finally:
        if isinstance(player_c, dict) and saved_ref is not None:
            player_c["_player_state"] = saved_ref


class SessionStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._character_name: Optional[str] = None
        self._player_state: Optional[Dict[str, Any]] = None
        self._world_state: Optional[Dict[str, Any]] = None
        self._undo_stack: List[Tuple[Dict[str, Any], Dict[str, Any], str]] = []

    def set_session(
        self,
        character_name: str,
        player_state: Dict[str, Any],
        world_state: Dict[str, Any],
    ) -> None:
        with self._lock:
            self._character_name = character_name
            self._player_state = player_state
            self._world_state = world_state
            self._undo_stack.clear()

    def get_session(self) -> Tuple[Optional[str], Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
        with self._lock:
            return self._character_name, self._player_state, self._world_state

    def clear_session(self) -> None:
        with self._lock:
            self._character_name = None
            self._player_state = None
            self._world_state = None
            self._undo_stack.clear()

    def push_undo_snapshot(self, label: str = "") -> int:
        with self._lock:
            if self._player_state is None or self._world_state is None:
                return len(self._undo_stack)
            p_copy = copy.deepcopy(self._player_state)
            w_copy = safe_deepcopy_world(self._world_state)
            self._undo_stack.append((p_copy, w_copy, str(label or "").strip()[:80]))
            if len(self._undo_stack) > MAX_UNDO_DEPTH:
                self._undo_stack = self._undo_stack[-MAX_UNDO_DEPTH:]
            return len(self._undo_stack)

    def undo_depth(self, character_name: Optional[str] = None) -> int:
        with self._lock:
            if character_name is not None and character_name != self._character_name:
                return 0
            return len(self._undo_stack)

    def peek_undo_label(self, character_name: Optional[str] = None) -> Optional[str]:
        with self._lock:
            if character_name is not None and character_name != self._character_name:
                return None
            if not self._undo_stack:
                return None
            return self._undo_stack[-1][2] or None

    def pop_undo_snapshot(self) -> Optional[Tuple[str, Dict[str, Any], Dict[str, Any], str]]:
        with self._lock:
            if not self._character_name or not self._undo_stack:
                return None
            p_copy, w_copy, label = self._undo_stack.pop()
            self._player_state = p_copy
            self._world_state = w_copy
            return self._character_name, p_copy, w_copy, label

    def save_current(self) -> Optional[str]:
        with self._lock:
            if not self._character_name or self._player_state is None or self._world_state is None:
                return None
            state_manager.save_character(self._character_name, self._player_state)
            state_manager.save_world(self._character_name, self._world_state)
            return self._character_name


session_store = SessionStore()
