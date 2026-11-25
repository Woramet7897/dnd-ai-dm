"""
api/session_store.py — Thread-safe in-memory active game session store for single-player local play.
"""

import threading
from typing import Any, Dict, Optional, Tuple

import state_manager


class SessionStore:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._character_name: Optional[str] = None
        self._player_state: Optional[Dict[str, Any]] = None
        self._world_state: Optional[Dict[str, Any]] = None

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

    def get_session(self) -> Tuple[Optional[str], Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
        with self._lock:
            return self._character_name, self._player_state, self._world_state

    def clear_session(self) -> None:
        with self._lock:
            self._character_name = None
            self._player_state = None
            self._world_state = None

    def save_current(self) -> Optional[str]:
        with self._lock:
            if not self._character_name or self._player_state is None or self._world_state is None:
                return None
            state_manager.save_character(self._character_name, self._player_state)
            state_manager.save_world(self._character_name, self._world_state)
            return self._character_name


session_store = SessionStore()
