"""
api/schemas.py — Pydantic v2 data transfer models for Phase 1B (saves, shell state, lightweight engine status).
"""

from typing import List, Optional
from pydantic import BaseModel, Field


class CurrencyDTO(BaseModel):
    gp: int = 0
    sp: int = 0
    cp: int = 0
    text: str = "0 G"


class SaveSummaryDTO(BaseModel):
    name: str
    level: int = 1
    race_name: str = ""
    race_th: str = ""
    class_name: str = ""
    class_th: str = ""
    subclass_name: str = ""
    summary_line: str = ""
    location_name: str = ""
    day: int = 1
    period_th: str = ""
    hp_current: int = 10
    hp_max: int = 10
    ac: int = 10
    currency: CurrencyDTO = Field(default_factory=CurrencyDTO)
    saved_at_epoch: float = 0.0
    saved_at_label: str = ""
    has_pending_narration: bool = False
    pending_narration_status: Optional[str] = None


class SavesListResponse(BaseModel):
    saves: List[SaveSummaryDTO]
    total: int


class ShellPlayerDTO(BaseModel):
    name: str
    level: int = 1
    race_name: str = ""
    race_th: str = ""
    class_name: str = ""
    class_th: str = ""
    subclass_name: str = ""
    background_name: str = ""
    hp_current: int = 10
    hp_max: int = 10
    hp_temp: int = 0
    ac: int = 10
    xp_current: int = 0
    xp_next: Optional[int] = 300
    currency: CurrencyDTO = Field(default_factory=CurrencyDTO)
    has_spells: bool = False


class ShellContextFlagsDTO(BaseModel):
    has_spells: bool = False
    can_access_town_services: bool = False
    has_shops: bool = False
    has_notice_board: bool = False
    is_combat_active: bool = False
    combat_lock_reason: Optional[str] = None
    has_pending_narration: bool = False
    pending_narration_status: Optional[str] = None


class GameSessionDTO(BaseModel):
    active: bool = False
    character_name: Optional[str] = None
    player: Optional[ShellPlayerDTO] = None
    location_name: str = ""
    room_description: str = ""
    day: int = 1
    period_th: str = ""
    context_flags: ShellContextFlagsDTO = Field(default_factory=ShellContextFlagsDTO)


class DeleteSaveResponse(BaseModel):
    deleted: bool
    name: str


class SaveCurrentResponse(BaseModel):
    saved: bool
    character_name: Optional[str] = None


class EngineStatusDTO(BaseModel):
    configured_engine: str
    active_engine: str
    active_model: str
    api_key_configured: bool = False
    ollama_reachable: Optional[bool] = None
    ollama_models: List[str] = Field(default_factory=list)
    ready: bool
    status_label: str
    dev_shell_preview_enabled: bool = False
