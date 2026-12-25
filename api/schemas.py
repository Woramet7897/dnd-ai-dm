"""
api/schemas.py — Pydantic v2 data transfer models for Phase 1B & Phase 2 (saves, shell state, engine status, character creation).
"""

from typing import Dict, List, Optional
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


# ── Phase 2: 5-Step Character Creation DTOs ─────────────────────────────────


class RaceOptionDTO(BaseModel):
    id: str
    name: str
    label_th: str
    display_label: str
    stat_bonuses: Dict[str, int] = Field(default_factory=dict)
    trait: str = ""
    trait_description: str = ""
    speed: int = 30
    size: str = "Medium"


class BackgroundOptionDTO(BaseModel):
    id: str
    name: str
    skill_proficiencies: List[str] = Field(default_factory=list)
    background_hook: str = ""
    starting_gold: int = 0
    starting_gold_text: str = "0 G"
    starting_currency: CurrencyDTO = Field(default_factory=CurrencyDTO)
    equipment_note: str = ""


class SubclassOptionDTO(BaseModel):
    id: str
    name: str
    description: str = ""
    bonus_spells: List[str] = Field(default_factory=list)


class FightingStyleOptionDTO(BaseModel):
    id: str
    name: str
    description: str = ""
    label: str = ""


class SpellOptionDTO(BaseModel):
    id: str
    name: str
    level: int = 0
    type: str = ""
    description: str = ""
    is_subclass_bonus: bool = False


class ClassOptionDTO(BaseModel):
    id: str
    name: str
    label_th: str
    display_label: str
    hit_die: int = 8
    primary_stat: str = "STR"
    proficient_saves: List[str] = Field(default_factory=list)
    armor_proficiencies: List[str] = Field(default_factory=list)
    armor_proficiencies_th: str = ""
    weapon_proficiencies: List[str] = Field(default_factory=list)
    proficient_skills_choose: int = 2
    proficient_skills_options: List[str] = Field(default_factory=list)
    subclass_heading: str = "สายย่อย"
    default_subclass: Optional[str] = None
    subclasses: List[SubclassOptionDTO] = Field(default_factory=list)
    fighting_styles: List[FightingStyleOptionDTO] = Field(default_factory=list)
    default_fighting_style: Optional[str] = None
    level_1_feature: str = ""
    spellcasting: bool = False
    cantrips_known_catalog: int = 0
    cantrip_choose_count: int = 0
    cantrip_options: List[SpellOptionDTO] = Field(default_factory=list)
    default_cantrips: List[str] = Field(default_factory=list)
    level1_spells_readonly: List[SpellOptionDTO] = Field(default_factory=list)
    recommended_priority: List[str] = Field(default_factory=list)


class PointBuyMetaDTO(BaseModel):
    budget: int = 27
    min_stat: int = 8
    max_stat: int = 15
    costs: Dict[str, int] = Field(default_factory=dict)
    stat_names: List[str] = Field(default_factory=list)


class CampaignToneOptionDTO(BaseModel):
    id: str
    name: str


class CreationCatalogResponse(BaseModel):
    races: List[RaceOptionDTO] = Field(default_factory=list)
    backgrounds: List[BackgroundOptionDTO] = Field(default_factory=list)
    classes: List[ClassOptionDTO] = Field(default_factory=list)
    point_buy: PointBuyMetaDTO = Field(default_factory=PointBuyMetaDTO)
    campaign_tones: List[CampaignToneOptionDTO] = Field(default_factory=list)


class StatBreakdownDTO(BaseModel):
    stat: str
    base: int
    cost: int
    racial_bonus: int
    final: int
    modifier: int
    modifier_text: str
    label_th: str = ""
    description_th: str = ""


class SkillChoiceOptionDTO(BaseModel):
    skill: str
    locked_by_background: bool = False
    selectable: bool = True
    granted_by: Optional[str] = None
    ability: str = ""
    label_th: str = ""
    description_th: str = ""


class SkillSelectionMetaDTO(BaseModel):
    choose_count: int = 2
    background_name: str = ""
    background_skills: List[str] = Field(default_factory=list)
    options: List[SkillChoiceOptionDTO] = Field(default_factory=list)
    default_chosen_skills: List[str] = Field(default_factory=list)


class SpellCreationMetaDTO(BaseModel):
    has_spells: bool = False
    cantrips_known_catalog: int = 0
    cantrip_choose_count: int = 0
    cantrip_options: List[SpellOptionDTO] = Field(default_factory=list)
    default_cantrips: List[str] = Field(default_factory=list)
    level1_spells_readonly: List[SpellOptionDTO] = Field(default_factory=list)
    level1_slots_max: int = 0


class CharacterPreviewRequest(BaseModel):
    name: str = ""
    race_id: Optional[str] = None
    class_id: Optional[str] = None
    background_id: Optional[str] = None
    subclass_id: Optional[str] = None
    fighting_style_id: Optional[str] = None
    base_stats: Optional[Dict[str, int]] = None
    chosen_skills: Optional[List[str]] = None
    chosen_cantrips: Optional[List[str]] = None


class CharacterPreviewResponse(BaseModel):
    has_class: bool = False
    race_display: str = ""
    class_display: str = ""
    subclass_name: str = ""
    background_name: str = ""
    speed: Optional[int] = None
    hp_max: Optional[int] = None
    ac: Optional[int] = None
    ac_breakdown: str = ""
    proficiency_bonus: int = 2
    starting_currency: CurrencyDTO = Field(default_factory=CurrencyDTO)
    point_buy_spent: int = 0
    point_buy_remaining: int = 27
    point_buy_valid: bool = True
    point_buy_error: Optional[str] = None
    stats: List[StatBreakdownDTO] = Field(default_factory=list)
    skill_options: Optional[SkillSelectionMetaDTO] = None
    skills_valid: bool = True
    skills_error: Optional[str] = None
    spell_options: Optional[SpellCreationMetaDTO] = None
    cantrips_valid: bool = True
    cantrips_error: Optional[str] = None
    fighting_style_info: Optional[FightingStyleOptionDTO] = None
    starting_equipment_names: List[str] = Field(default_factory=list)


class CreateCharacterRequest(BaseModel):
    name: str
    race_id: str
    class_id: str
    background_id: str
    subclass_id: Optional[str] = None
    fighting_style_id: Optional[str] = None
    base_stats: Dict[str, int]
    chosen_skills: List[str]
    chosen_cantrips: List[str] = Field(default_factory=list)
    campaign_tone: str = "classic"
