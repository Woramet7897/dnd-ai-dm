"""
api/schemas.py — Pydantic v2 data transfer models for Phase 1B & Phase 2 (saves, shell state, engine status, character creation).
"""

from typing import Dict, List, Literal, Optional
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


class CheckpointDTO(BaseModel):
    index: int
    version: str
    summary: SaveSummaryDTO
    status: str
    last_event: str


class RestoreRequest(BaseModel):
    index: int
    version: str = Field(min_length=64, max_length=64)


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
    turn_pending: bool = False
    has_spells: bool = False
    can_access_town_services: bool = False
    has_shops: bool = False
    has_notice_board: bool = False
    is_combat_active: bool = False
    combat_lock_reason: Optional[str] = None
    is_captive: bool = False
    captive_reason: Optional[str] = None
    captive_lock_reason: Optional[str] = None
    is_wanted: bool = False
    bounty: int = 0
    pending_level_up_choices: int = 0
    party_count: int = 0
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
    weather: str = "clear"
    weather_th: str = "แจ่มใส"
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
    opening_scenario: Optional[str] = None


# ── Phase 3: Main Scene, Check Flow, SSE, and 4-Tab Drawer DTOs ────────────


class NarrativeEntryDTO(BaseModel):
    role: str
    content: str


class SceneNpcSummaryDTO(BaseModel):
    id: str
    name: str
    role: str = ""
    attitude: int = 0
    has_secret: bool = False
    is_companion: bool = False


class ChoiceCheckPreviewDTO(BaseModel):
    skill: str
    skill_name: str
    skill_label_th: str = ""
    stat: str
    difficulty: str
    dc: int
    modifier: int
    proficiency: int
    total_modifier: int
    chance_pct: int
    has_advantage: bool = False
    dc_adjustment: int = 0
    dc_adjustment_reason: Optional[str] = None


class SceneChoiceDTO(BaseModel):
    advice: str = ""
    index: int
    text: str
    requires_check: bool = False
    check: Optional[ChoiceCheckPreviewDTO] = None


class PendingNarrationDTO(BaseModel):
    user_input: str = ""
    roll_result: Optional[str] = None
    round_result: Optional[str] = None
    auto_narrate: bool = False
    label_th: Optional[str] = None


class PendingStateExtractionDTO(BaseModel):
    user_input: str = ""
    narrative: str = ""


class CheckBonusOptionDTO(BaseModel):
    id: str
    label: str
    description: str = ""
    kind: str  # "bonus_dice" | "advantage"
    value: str
    remaining: Optional[int] = None
    max_charges: Optional[int] = None


class PendingCheckResultDTO(BaseModel):
    action: str = ""
    roller_id: Optional[str] = None
    roller_name: Optional[str] = None
    skill: Optional[str] = None
    stat: str = "STR"
    dc: int = 10
    roll: int = 1
    previous_roll: Optional[int] = None
    modifier: int = 0
    proficiency: int = 0
    bonus: int = 0
    bardic_bonus: int = 0
    guidance_bonus: int = 0
    other_bonus: int = 0
    stat_total_modifier: int = 0
    dc_adjustment: int = 0
    dc_adjustment_reason: Optional[str] = None
    total: int = 1
    success: bool = False
    critical: bool = False
    fumble: bool = False
    nat_badge: Optional[str] = None
    can_reroll: bool = False
    rerolled: bool = False
    inspiration_current: int = 0
    inspiration_max: int = 4


class DrawerAbilityDTO(BaseModel):
    stat: str
    score: int
    modifier: int
    modifier_text: str
    label_th: str = ""
    description_th: str = ""


class DrawerClassResourceDTO(BaseModel):
    id: str
    label_th: str
    current: int
    max: int
    recharge_th: str = ""


class FactionRepDTO(BaseModel):
    id: str
    name_th: str
    score: int = 0
    standing_th: str = "เป็นกลาง"


class DrawerCharacterDTO(BaseModel):
    name: str
    level: int = 1
    race_display: str = ""
    class_display: str = ""
    subclass_name: str = ""
    fighting_style_name: str = ""
    background_name: str = ""
    hp_current: int = 10
    hp_max: int = 10
    hp_temp: int = 0
    ac: int = 10
    xp_current: int = 0
    xp_next: Optional[int] = 300
    inspiration_current: int = 0
    inspiration_max: int = 4
    speed: int = 30
    proficiency_bonus: int = 2
    abilities: List[DrawerAbilityDTO] = Field(default_factory=list)
    proficient_skills: List[str] = Field(default_factory=list)
    active_conditions: List[str] = Field(default_factory=list)
    class_resources: List[DrawerClassResourceDTO] = Field(default_factory=list)
    factions: List[FactionRepDTO] = Field(default_factory=list)


class DrawerItemDTO(BaseModel):
    comparison: str = ""
    item_id: str
    name: str
    type: str = "misc"
    slot: Optional[str] = None
    quantity: int = 1
    equipped: bool = False
    identified: bool = True
    cursed: bool = False
    cannot_unequip: bool = False
    curse_lock_reason: Optional[str] = None
    description: str = ""
    sell_price_text: Optional[str] = None
    can_equip: bool = False
    can_unequip: bool = False
    can_use: bool = False
    use_disabled_reason: Optional[str] = None
    can_identify: bool = False
    can_sell: bool = False
    can_drop: bool = True
    drop_disabled_reason: Optional[str] = None


class DrawerInventoryDTO(BaseModel):
    currency: CurrencyDTO = Field(default_factory=CurrencyDTO)
    rations_count: int = 0
    items: List[DrawerItemDTO] = Field(default_factory=list)
    can_visit_shop: bool = False
    can_sell_here: bool = False


class QuestObjectiveDTO(BaseModel):
    description: str = ""
    done: bool = False


class DrawerQuestDTO(BaseModel):
    deadline: str = ""
    id: str
    title: str
    category: str = "side"
    status: str = "active"
    description: str = ""
    reward_text: Optional[str] = None
    location_name: Optional[str] = None
    objectives: List[QuestObjectiveDTO] = Field(default_factory=list)


class DrawerQuestsDTO(BaseModel):
    quests: List[DrawerQuestDTO] = Field(default_factory=list)
    can_visit_board: bool = False


class SpellSlotLevelDTO(BaseModel):
    level: int
    current: int
    max: int


class DrawerSpellDTO(BaseModel):
    id: str
    name: str
    level: int = 0
    type: str = ""
    target_type: str = ""
    description: str = ""
    concentration: bool = False
    castable_out_of_combat: bool = False
    cast_disabled_reason: Optional[str] = None
    available_slot_levels: List[int] = Field(default_factory=list)


class DrawerSpellsDTO(BaseModel):
    has_spells: bool = False
    concentration_spell_id: Optional[str] = None
    concentration_spell_name: Optional[str] = None
    slots: List[SpellSlotLevelDTO] = Field(default_factory=list)
    cantrips: List[DrawerSpellDTO] = Field(default_factory=list)
    leveled_spells: List[DrawerSpellDTO] = Field(default_factory=list)


class CompanionBondPerkDTO(BaseModel):
    id: str
    tier: str = ""
    name: str = ""
    description: str = ""


class CompanionAttackDTO(BaseModel):
    name: str
    attack_bonus: int = 0
    damage: str = ""
    damage_type: str = ""


class CompanionEquippedSlotDTO(BaseModel):
    slot: str
    slot_label_th: str
    item_id: str
    item_name: str
    item_type: str = ""


class CompanionGiveableItemDTO(BaseModel):
    item_id: str
    name: str
    slot: str
    slot_label_th: str
    quantity: int = 1


class PartyStoryDTO(BaseModel):
    stage: str
    title: str
    text: str
    relationship: str
    invitation: str
    temperament: str
    can_romance: bool


class PartyStoryRequest(BaseModel):
    companion_id: str
    action: Literal["accept", "friendship", "romance"]


class PartyCompanionDTO(BaseModel):
    story: Optional[PartyStoryDTO] = None
    id: str
    name: str
    role: str = ""
    class_name: str = ""
    level: int = 1
    extra_attacks: int = 1
    stats: Dict[str, int] = Field(default_factory=dict)
    attacks: List[CompanionAttackDTO] = Field(default_factory=list)
    equipped_items: List[CompanionEquippedSlotDTO] = Field(default_factory=list)
    secret: Optional[str] = None
    secret_unlock_approval: int = 65
    hp_current: int = 10
    hp_max: int = 10
    ac: int = 10
    approval: int = 50
    approval_label_th: str = "เป็นกลาง"
    persona_seed: str = ""
    memories: List[str] = Field(default_factory=list)
    bond_perk: Optional[CompanionBondPerkDTO] = None
    can_dismiss: bool = True
    dismiss_disabled_reason: Optional[str] = None


class DrawerPartyDTO(BaseModel):
    companions: List[PartyCompanionDTO] = Field(default_factory=list)
    max_companions: int = 3
    active_perks: List[CompanionBondPerkDTO] = Field(default_factory=list)
    giveable_gear: List[CompanionGiveableItemDTO] = Field(default_factory=list)


class PartyDismissRequest(BaseModel):
    npc_id: str


class PartyEquipRequest(BaseModel):
    companion_id: str
    item_id: str


class PartyUnequipRequest(BaseModel):
    companion_id: str
    slot: str


class ChronicleChapterDTO(BaseModel):
    id: str
    turn_start: int = 1
    turn_end: int = 1
    summary: str = ""
    key_facts: List[str] = Field(default_factory=list)


class CodexNpcDTO(BaseModel):
    id: str
    name: str
    role: str = ""
    attitude: int = 0
    is_companion: bool = False
    secret_unlocked: bool = False
    secret: Optional[str] = None


class CodexClueDTO(BaseModel):
    id: str
    title: str
    text: str
    source: str = "event"


class DrawerCodexDTO(BaseModel):
    archived_facts: List[str] = Field(default_factory=list)
    grand_summary: str = ""
    chapters: List[ChronicleChapterDTO] = Field(default_factory=list)
    total_turns: int = 0
    unsummarized_turns: int = 0
    known_npcs: List[CodexNpcDTO] = Field(default_factory=list)
    world_clues: List[CodexClueDTO] = Field(default_factory=list)


class SceneStateDTO(BaseModel):
    goals: List[str] = Field(default_factory=list)
    recent_events: List[str] = Field(default_factory=list)
    schedule: List[str] = Field(default_factory=list)
    world_news: List[str] = Field(default_factory=list)
    due_today: List[str] = Field(default_factory=list)
    patrol_note: str = ""
    observations: List[str] = Field(default_factory=list)
    exit_labels: List[str] = Field(default_factory=list)
    session: GameSessionDTO
    is_safe_location: bool = True
    location_type_th: str = "เมือง"
    room_description: str = ""
    recap_text: Optional[str] = None
    narrative_log: List[NarrativeEntryDTO] = Field(default_factory=list)
    choices: List[SceneChoiceDTO] = Field(default_factory=list)
    suggestions_status: str = "ok"
    suggestions_notice: Optional[str] = None
    npcs_in_room: List[SceneNpcSummaryDTO] = Field(default_factory=list)
    other_npcs_in_area: List[SceneNpcSummaryDTO] = Field(default_factory=list)
    pending_narration: Optional[PendingNarrationDTO] = None
    pending_state_extraction: Optional[PendingStateExtractionDTO] = None
    pending_check: Optional[PendingCheckResultDTO] = None
    drawer_character: Optional[DrawerCharacterDTO] = None
    drawer_party: Optional[DrawerPartyDTO] = None
    drawer_inventory: Optional[DrawerInventoryDTO] = None
    drawer_quests: Optional[DrawerQuestsDTO] = None
    drawer_spells: Optional[DrawerSpellsDTO] = None
    drawer_codex: Optional[DrawerCodexDTO] = None
    undo_available: bool = False
    undo_depth: int = 0
    undo_last_action: Optional[str] = None
    last_trap_message: Optional[str] = None


class AskDmHistoryItem(BaseModel):
    role: str = "user"
    content: str = ""


class AskDmRequest(BaseModel):
    question: str
    history: List[AskDmHistoryItem] = Field(default_factory=list)


class AskDmResponse(BaseModel):
    ok: bool = True
    answer: str
    engine: str = ""
    model: str = ""


class SceneUndoResponse(BaseModel):
    ok: bool = True
    message: str
    restored_action: Optional[str] = None
    state: SceneStateDTO


class SceneActionRequest(BaseModel):
    user_input: str
    use_pending_narration: bool = False


class PrepareCheckRequest(BaseModel):
    action_text: str
    is_freeform: bool = False


class CheckRollerOptionDTO(BaseModel):
    id: str
    name: str
    class_name: str = ""
    modifier: int = 0
    proficiency: int = 0
    total_modifier: int = 0
    chance_pct: int = 0
    is_player: bool = False
    note_th: Optional[str] = None


class PrepareCheckResponse(BaseModel):
    requires_check: bool = False
    action_text: str
    check: Optional[ChoiceCheckPreviewDTO] = None
    bonus_options: List[CheckBonusOptionDTO] = Field(default_factory=list)
    roller_options: List[CheckRollerOptionDTO] = Field(default_factory=list)
    inspiration_current: int = 0
    inspiration_max: int = 4


class BeginCheckRequest(BaseModel):
    action_text: str
    stat: str
    difficulty: str = "medium"
    skill: Optional[str] = None
    advantage: bool = False
    bonus_dice: Optional[str] = None
    bonus_ids: List[str] = Field(default_factory=list)
    dc_adjustment: int = 0
    dc_adjustment_reason: Optional[str] = None
    roller_id: str = "player"


class InventoryItemRequest(BaseModel):
    item_id: str
    quantity: int = 1


class CastSpellRequest(BaseModel):
    target_id: Optional[str] = None
    spell_id: str
    upcast_level: Optional[int] = None


class DrawerActionResponse(BaseModel):
    ok: bool = True
    message: str = ""
    state: SceneStateDTO


# ── Phase 4: Combat (/combat), Death Save (D10), and 3 Defeat Outcomes (D1) ──


class CombatConditionDTO(BaseModel):
    id: str
    label_th: str
    duration: Optional[int] = None


class TurnOrderChipDTO(BaseModel):
    id: str
    name: str
    side: str  # "player" | "ally" | "enemy"
    is_current: bool = False
    is_downed: bool = False
    initiative: int = 0


class CombatEnemyDTO(BaseModel):
    id: str
    name: str
    hp_current: int = 0
    hp_max: int = 1
    ac: int = 10
    downed: bool = False
    has_high_ground: bool = False
    conditions: List[CombatConditionDTO] = Field(default_factory=list)
    challenge_rating: Optional[float] = None
    is_boss: bool = False
    phase2_active: bool = False
    temp_hp: int = 0


class CombatAllyDTO(BaseModel):
    id: str
    name: str
    class_name: str = ""
    level: int = 1
    hp_current: int = 0
    hp_max: int = 1
    ac: int = 10
    downed: bool = False
    has_high_ground: bool = False
    actions_remaining: int = 1
    movement_ft: int = 30
    can_heal: bool = False
    heals_remaining: int = 0
    primary_attack_label: str = ""
    class_skill_name: str = ""
    class_skill_desc_th: str = ""
    class_skill_remaining: int = 0
    class_skill_max: int = 0
    class_skill_needs_enemy: bool = True
    conditions: List[CombatConditionDTO] = Field(default_factory=list)


class ActionEconomyDTO(BaseModel):
    actions_remaining: int = 1
    actions_max: int = 1
    bonus_remaining: int = 1
    bonus_max: int = 1
    reaction_remaining: int = 1
    movement_ft: int = 30


class CombatWeaponOptionDTO(BaseModel):
    index: int
    name: str
    attack_bonus: int = 0
    damage: str = "1d4"
    damage_type: str = "bludgeoning"
    ranged: bool = False
    weapon_action_name: str = ""
    weapon_action_desc: str = ""


class CombatAttackModifiersDTO(BaseModel):
    can_divine_smite: bool = False
    can_reckless_attack: bool = False
    has_extra_attack: bool = False
    superiority_dice_current: int = 0
    superiority_dice_max: int = 0
    maneuvers: List[Dict[str, str]] = Field(default_factory=list)
    can_defensive_flourish: bool = False
    bardic_inspiration_current: int = 0
    bardic_die: str = "1d6"


class CombatClassAbilityDTO(BaseModel):
    id: str
    name: str
    description_th: str
    action_cost: str  # "action" | "bonus_action" | "free"
    charges_current: Optional[int] = None
    charges_max: Optional[int] = None
    needs_enemy_target: bool = False
    available: bool = True
    disabled_reason: Optional[str] = None


class CombatConsumableDTO(BaseModel):
    item_id: str
    name: str
    quantity: int = 1
    description_th: str = ""
    action_cost: str = "bonus_action"
    available: bool = True
    disabled_reason: Optional[str] = None


class CombatSpellOptionDTO(BaseModel):
    touch_walk_ft: Optional[Dict[str, int]] = None
    spell_id: str
    name: str
    level: int = 0
    action_cost: str = "action"  # "action" | "bonus_action" | "reaction"
    target_mode: str = "single_enemy"  # "aoe_enemies" | "self_or_ally" | "single_enemy" | "self" | "all_allies"
    summary: str = ""
    description_th: str = ""
    concentration: bool = False
    available_slot_levels: List[int] = Field(default_factory=list)
    default_slot_level: int = 0
    available: bool = True
    disabled_reason: Optional[str] = None


class CombatRollDetailDTO(BaseModel):
    text: str
    category: str = "info"


class CombatRoundSummaryDTO(BaseModel):
    round_num: int
    paragraph: str
    details: List[CombatRollDetailDTO] = Field(default_factory=list)


class DeathSaveRollDTO(BaseModel):
    roll: int
    dc: int = 10
    success: bool = False
    critical: bool = False
    fumble: bool = False
    stabilized: bool = False
    exhausted: bool = False
    message_th: str = ""


class DeathSaveStateDTO(BaseModel):
    active: bool = False
    success_count: int = 0
    fail_count: int = 0
    stabilized: bool = False
    last_roll: Optional[DeathSaveRollDTO] = None


class CombatVictoryDTO(BaseModel):
    xp_gained: int = 0
    gold_looted: int = 0
    items_looted: List[str] = Field(default_factory=list)
    leveled_up: bool = False
    new_level: int = 1
    pacifist_victory: bool = False
    summary_th: str = ""


class CombatDefeatDTO(BaseModel):
    outcome: str  # "robbed_and_left" | "captured" | "rescued_by_npc"
    title_th: str
    summary_th: str
    gold_lost: int = 0
    items_lost: List[str] = Field(default_factory=list)
    hp_after: int = 1
    hp_max: int = 10
    relocated_to_id: Optional[str] = None
    relocated_to_name: Optional[str] = None
    status: str = "normal"


class BattlemapPropDTO(BaseModel):
    id: str
    kind: str
    name: str
    description: str = ""
    x: int
    y: int
    interactive: bool = False
    used: bool = False


class BattlemapSurfaceTileDTO(BaseModel):
    x: int
    y: int
    surface_type: str


class BattlemapEntityDTO(BaseModel):
    id: str
    name: str
    side: str  # "player" | "ally" | "enemy"
    x: int
    y: int
    hp_current: int = 0
    hp_max: int = 1
    ac: int = 10
    downed: bool = False
    has_high_ground: bool = False
    initials: str = "?"


class BattlemapReachableTileDTO(BaseModel):
    x: int
    y: int
    cost_ft: int


class BattlemapDTO(BaseModel):
    width: int = 10
    height: int = 8
    tile_feet: int = 5
    biome: str = "dungeon"
    biome_label_th: str = "โถงดันเจี้ยน"
    terrain: List[List[str]] = Field(default_factory=list)
    surfaces: List[BattlemapSurfaceTileDTO] = Field(default_factory=list)
    props: List[BattlemapPropDTO] = Field(default_factory=list)
    entities: List[BattlemapEntityDTO] = Field(default_factory=list)
    reachable_tiles: List[BattlemapReachableTileDTO] = Field(default_factory=list)
    companion_reachable: Dict[str, List[BattlemapReachableTileDTO]] = Field(default_factory=dict)
    player_movement_remaining_ft: int = 30
    player_movement_max_ft: int = 30


class CombatMoveRequest(BaseModel):
    x: int
    y: int
    actor_id: str = "player"


class CompanionCombatActionRequest(BaseModel):
    revive_method: Optional[Literal["help", "potion"]] = None
    companion_id: str
    action_type: str  # "attack" | "heal" | "defend" | "class_skill" | "revive_player"
    target_id: Optional[str] = None


class BattleChoiceDTO(BaseModel):
    radius_ft: Optional[int] = None
    friendly: List[str] = Field(default_factory=list)
    cliff: bool = False
    key: str
    label: str
    hint: str
    cost: str
    target_id: Optional[str] = None
    walk: int = 0
    distance: Optional[int] = None
    chance: Optional[int] = None
    x: Optional[int] = None
    y: Optional[int] = None


class BattleGuideDTO(BaseModel):
    encounter_id: str
    location: str
    summary: str
    cues: List[str]
    nearest_id: Optional[str] = None
    options: List[BattleChoiceDTO]


class BattleDMRequest(BaseModel):
    question: str = Field("", max_length=400)
    target_id: Optional[str] = None
    encounter_id: str
    round: int


class BattleDMResponse(BaseModel):
    text: str
    choice: Optional[str] = None


class CombatStateDTO(BaseModel):
    guide: Optional[BattleGuideDTO] = None
    active: bool = False
    round: int = 1
    turn_order: List[TurnOrderChipDTO] = Field(default_factory=list)
    player_name: str = ""
    player_hp_current: int = 0
    player_hp_max: int = 10
    player_hp_temp: int = 0
    player_ac: int = 10
    player_conditions: List[CombatConditionDTO] = Field(default_factory=list)
    player_concentration: Optional[str] = None
    action_economy: ActionEconomyDTO = Field(default_factory=ActionEconomyDTO)
    enemies: List[CombatEnemyDTO] = Field(default_factory=list)
    allies: List[CombatAllyDTO] = Field(default_factory=list)
    weapons: List[CombatWeaponOptionDTO] = Field(default_factory=list)
    weapon_actions_available: bool = True
    attack_modifiers: CombatAttackModifiersDTO = Field(default_factory=CombatAttackModifiersDTO)
    class_abilities: List[CombatClassAbilityDTO] = Field(default_factory=list)
    consumables: List[CombatConsumableDTO] = Field(default_factory=list)
    spells: List[CombatSpellOptionDTO] = Field(default_factory=list)
    has_spells: bool = False
    room_surface: Optional[str] = None
    room_surface_duration: int = 0
    smoke_active: bool = False
    room_hazards: List[str] = Field(default_factory=list)
    pending_actions_summary: List[str] = Field(default_factory=list)
    round_summary: Optional[CombatRoundSummaryDTO] = None
    death_save: DeathSaveStateDTO = Field(default_factory=DeathSaveStateDTO)
    battlemap: Optional[BattlemapDTO] = None
    session: GameSessionDTO


class CombatActionRequest(BaseModel):
    tactic_id: str = Field("", max_length=150)
    action_type: str  # "attack" | "weapon_action" | "shove" | "class_ability" | "item" | "spell" | "tactic"
    target_id: Optional[str] = None
    adjacent_target_id: Optional[str] = None
    weapon_index: int = 0
    shove_type: str = "push"  # "push" | "prone"
    class_action_id: Optional[str] = None
    item_id: Optional[str] = None
    spell_id: Optional[str] = None
    upcast_level: Optional[int] = None
    use_divine_smite: bool = False
    use_reckless_attack: bool = False
    maneuver: Optional[str] = None
    use_flourish: bool = False


class CombatLastRollDTO(BaseModel):
    opposed: bool = False
    label: str
    raw_roll: int
    modifier: int = 0
    total: int = 0
    target_number: int = 10
    target_label: str = "AC"
    success: bool = False
    critical: bool = False
    fumble: bool = False
    damage: int = 0
    damage_type: str = ""


class CombatActionResponse(BaseModel):
    ok: bool = True
    message_th: str = ""
    combat_ended: bool = False
    outcome: Optional[str] = None  # "player_victory" | "player_defeat" | None
    combat: Optional[CombatStateDTO] = None
    victory: Optional[CombatVictoryDTO] = None
    defeat: Optional[CombatDefeatDTO] = None
    death_save_roll: Optional[DeathSaveRollDTO] = None
    last_roll: Optional[CombatLastRollDTO] = None
    state: SceneStateDTO


# ── Phase 5: Full Pages (/npc/:id, Pickpocket, /town, /travel, /rest, /settings) ──


class PickpocketTargetItemDTO(BaseModel):
    item_id: str
    name: str
    quantity: int = 1
    value_gold: int = 0
    dc: int = 13
    chance_pct: int = 50
    risk_bounty_gp: int = 20


class NpcDetailDTO(BaseModel):
    memories: List[str] = Field(default_factory=list)
    id: str
    name: str
    role: str = ""
    attitude: int = 0
    attitude_text: str = "ความสัมพันธ์ +0"
    has_secret: bool = False
    secret_threshold: int = 15
    secret_progress: int = 0
    secret_unlocked: bool = False
    secret_text: Optional[str] = None
    is_companion: bool = False
    companion_approval: Optional[int] = None
    can_recruit: bool = False
    recruit_disabled_reason: Optional[str] = None
    can_dismiss: bool = False
    dismiss_disabled_reason: Optional[str] = None
    passive_perception: int = 13
    pickpocket_targets: List[PickpocketTargetItemDTO] = Field(default_factory=list)
    can_pickpocket: bool = False
    pickpocket_disabled_reason: Optional[str] = None


class NpcPartyActionResponse(BaseModel):
    ok: bool = True
    message_th: str = ""
    npc: NpcDetailDTO
    state: SceneStateDTO


class NpcPageStateDTO(BaseModel):
    npc: NpcDetailDTO
    npcs_in_room: List[SceneNpcSummaryDTO] = Field(default_factory=list)
    other_npcs_in_area: List[SceneNpcSummaryDTO] = Field(default_factory=list)
    location_name: str = ""
    dialogue_log: List[NarrativeEntryDTO] = Field(default_factory=list)
    choices: List[SceneChoiceDTO] = Field(default_factory=list)
    suggestions_status: str = "ok"
    suggestions_notice: Optional[str] = None
    session: GameSessionDTO


class NpcTalkRequest(BaseModel):
    message: str


class PickpocketRequest(BaseModel):
    item_id: str


class PickpocketResponse(BaseModel):
    ok: bool = True
    success: bool = False
    roll: int = 1
    modifier: int = 0
    total: int = 1
    dc: int = 13
    critical: bool = False
    fumble: bool = False
    item_stolen_name: Optional[str] = None
    is_wanted: bool = False
    bounty: int = 0
    bounty_added: int = 0
    guard_confrontation: bool = False
    message_th: str = ""
    npc: NpcDetailDTO
    state: SceneStateDTO


class ShopItemDTO(BaseModel):
    type: str = 'other'
    comparison: str = ""
    stock: int
    item_id: str
    name: str
    description_th: str = ""
    price: CurrencyDTO
    can_afford: bool = True
    shortage_text: Optional[str] = None
    is_secret: bool = False


class SellableItemDTO(BaseModel):
    item_id: str
    name: str
    quantity: int = 1
    sell_price: CurrencyDTO


class ShopDTO(BaseModel):
    market_note: str
    id: str
    name: str
    description: str = ""
    is_open: bool = True
    open_periods_th: List[str] = Field(default_factory=list)
    closed_reason: Optional[str] = None
    items_for_sale: List[ShopItemDTO] = Field(default_factory=list)
    sellable_items: List[SellableItemDTO] = Field(default_factory=list)
    can_haggle_today: bool = True
    haggle_discount_pct: int = 0
    secret_unlocked: bool = False
    guild_discount_active: bool = False


class NoticeBoardCardDTO(BaseModel):
    advice: List[str] = Field(default_factory=list)
    outcome: str = ""
    deadline: str = ""
    id: str
    type: str
    type_label_th: str
    title: str
    description: str = ""
    status: str = "available"
    status_label_th: str = "รับได้"
    reward_gold: Optional[int] = None
    reward_xp: Optional[int] = None
    reward_text: Optional[str] = None
    pacifist_bonus_text: Optional[str] = None
    location_name: Optional[str] = None
    can_accept: bool = False
    can_complete: bool = False
    complete_label_th: Optional[str] = None


class TownStateDTO(BaseModel):
    patrol_note: str = ""
    can_patrol: bool = False
    accessible: bool = False
    unavailable_reason: Optional[str] = None
    location_name: str = ""
    period_th: str = ""
    currency: CurrencyDTO = Field(default_factory=CurrencyDTO)
    shops: List[ShopDTO] = Field(default_factory=list)
    has_notice_board: bool = False
    notice_board: List[NoticeBoardCardDTO] = Field(default_factory=list)
    has_active_mediation: bool = False
    session: GameSessionDTO


class TownShopTradeRequest(BaseModel):
    item_id: str


class TownHaggleRequest(BaseModel):
    skill: str = "Persuasion"


class TownActionResponse(BaseModel):
    ok: bool = True
    message_th: str = ""
    town: TownStateDTO
    state: SceneStateDTO


class RoadEventDTO(BaseModel):
    id: str
    title: str
    text: str
    assist: str
    trade: str
    advice: List[str]


class TravelExitDTO(BaseModel):
    encounter: Optional[RoadEventDTO] = None
    direction: str
    direction_th: str
    room_id: str
    room_name: str
    room_type: str = "wilderness"
    room_type_th: str = "ป่า / กลางแจ้ง"
    is_safe: bool = False
    is_cleared: bool = False
    is_visited: bool = False
    meal_note: str = ""
    requires_confirm: bool = False


class VisitedAreaDTO(BaseModel):
    room_id: str
    room_name: str
    room_type_th: str = ""
    is_current: bool = False
    is_safe: bool = False
    is_cleared: bool = False


class WorldMapNodeDTO(BaseModel):
    room_id: str
    name: str
    room_type: str = "wilderness"
    room_type_th: str = ""
    visibility: str = "visited"  # "visited" | "adjacent" | "rumored"
    is_current: bool = False
    is_safe: bool = False
    is_cleared: bool = False
    is_dynamic: bool = False
    has_quest: bool = False
    quest_titles: List[str] = Field(default_factory=list)
    direction_from_current: Optional[str] = None
    gx: int = 0
    gy: int = 0
    x: int = 0
    y: int = 0


class WorldMapEdgeDTO(BaseModel):
    from_room_id: str
    to_room_id: str
    x1: int = 0
    y1: int = 0
    x2: int = 0
    y2: int = 0
    is_direct_from_current: bool = False
    direction_from_current: Optional[str] = None
    is_explored: bool = False


class WorldMapDTO(BaseModel):
    current_room_id: str = ""
    width: int = 360
    height: int = 220
    grid_cols: int = 1
    grid_rows: int = 1
    nodes: List[WorldMapNodeDTO] = Field(default_factory=list)
    edges: List[WorldMapEdgeDTO] = Field(default_factory=list)


class TravelStateDTO(BaseModel):
    arrival_th: str = ''
    can_travel: bool = True
    locked_reason: Optional[str] = None
    current_room_id: str = ""
    current_room_name: str = ""
    current_room_type_th: str = ""
    day: int = 1
    period_th: str = ""
    exits: List[TravelExitDTO] = Field(default_factory=list)
    visited_areas: List[VisitedAreaDTO] = Field(default_factory=list)
    world_map: Optional[WorldMapDTO] = None
    session: GameSessionDTO


class TravelMoveRequest(BaseModel):
    event_id: str = ""
    choice: str = "pass"
    direction: str


class TravelMoveResponse(BaseModel):
    ok: bool = True
    message_th: str = ""
    destination_name: str = ""
    combat_started: bool = False
    last_trap_message: Optional[str] = None
    travel: TravelStateDTO
    state: SceneStateDTO


class RestOptionDTO(BaseModel):
    kind: str  # "short" | "long"
    title_th: str
    rule_duration_th: str
    time_summary_th: str
    effects_th: List[str] = Field(default_factory=list)
    ambush_risk_pct: int = 0
    ambush_warning_th: Optional[str] = None
    recommended: bool = True
    available: bool = True
    disabled_reason: Optional[str] = None


class CampDialogueDTO(BaseModel):
    companion_id: str
    companion_name: str
    topic: str = "คุยรอบกองไฟ"
    statement: str = ""
    options: Dict[str, str] = Field(default_factory=dict)


class RestCampCompanionDTO(BaseModel):
    invitation: str = ""
    talked_today: bool = False
    id: str
    name: str
    role: str = ""
    approval: int = 50
    approval_label_th: str = "เป็นกลาง"
    camp_dialogue_pending: bool = False
    secret_unlocked: bool = False
    personal_quest_title: Optional[str] = None
    active_dialogue: Optional[CampDialogueDTO] = None


class CampTalkRequest(BaseModel):
    companion_id: str


class CampTalkResponse(BaseModel):
    ok: bool = True
    dialogue: CampDialogueDTO
    preview: "RestPreviewDTO"


class CampRespondRequest(BaseModel):
    companion_id: str
    response_type: str  # "comfort" | "agree" | "neutral" | "disagree"


class CampRespondResponse(BaseModel):
    ok: bool = True
    message_th: str = ""
    approval_change: int = 0
    new_approval: int = 50
    secret_unlocked: bool = False
    personal_quest_unlocked: bool = False
    personal_quest_title: Optional[str] = None
    preview: "RestPreviewDTO"
    state: SceneStateDTO


class CampGuardDTO(BaseModel):
    id: str
    name: str
    reduction: int


class IngredientDTO(BaseModel):
    id: str
    name: str
    quantity: int


class CampPlanDTO(BaseModel):
    rations: int
    stews: int
    needed: int
    guards: List[CampGuardDTO]
    ingredients: List[IngredientDTO]
    can_forage: bool


class RestPreviewDTO(BaseModel):
    camp: CampPlanDTO
    due_today: List[str] = Field(default_factory=list)
    patrol_note: str = ""
    can_rest: bool = True
    locked_reason: Optional[str] = None
    location_name: str = ""
    location_badge_th: str = ""
    is_town: bool = True
    is_safe: bool = True
    day: int = 1
    period: str = "morning"
    period_th: str = ""
    step_index: int = 0
    steps_per_period: int = 4
    short_rest_after_period: str = "morning"
    short_rest_after_step: int = 1
    has_spells: bool = False
    hp_current: int = 10
    hp_max: int = 10
    short_rest: RestOptionDTO
    long_rest: RestOptionDTO
    camp_companions: List[RestCampCompanionDTO] = Field(default_factory=list)
    session: GameSessionDTO


class RestActionResponse(BaseModel):
    ok: bool = True
    message_th: str = ""
    ambushed: bool = False
    preview: RestPreviewDTO
    state: SceneStateDTO


class OpenAICompatPresetDTO(BaseModel):
    id: str
    label: str
    base_url: str
    models: List[str] = Field(default_factory=list)


class LlmSettingsDTO(BaseModel):
    configured_engine: str
    active_engine: str
    ready: bool = False
    status_label: str = ""
    ollama_model: str = ""
    ollama_reachable: bool = False
    ollama_models: List[str] = Field(default_factory=list)
    gemini_model: str = ""
    gemini_models: List[str] = Field(default_factory=list)
    gemini_has_api_key: bool = False
    gemini_cooldown_seconds: int = 0
    gemini_disabled_reason: Optional[str] = None
    groq_model: str = ""
    groq_models: List[str] = Field(default_factory=list)
    groq_has_api_key: bool = False
    groq_cooldown_seconds: int = 0
    groq_disabled_reason: Optional[str] = None
    openai_compat_preset: str = "openrouter"
    openai_compat_base_url: str = "https://openrouter.ai/api/v1"
    openai_compat_model: str = "deepseek/deepseek-chat-v3-0324:free"
    openai_compat_models: List[str] = Field(default_factory=list)
    openai_compat_has_api_key: bool = False
    openai_compat_cooldown_seconds: int = 0
    openai_compat_disabled_reason: Optional[str] = None
    openai_compat_presets: List[OpenAICompatPresetDTO] = Field(default_factory=list)
    single_pass_enabled: bool = True
    auto_failover: bool = True
    failover_order: List[str] = Field(default_factory=lambda: ["openai_compat", "groq", "gemini", "ollama"])
    content_mode: str = "standard"
    thai_language_strict: bool = True


class UpdateLlmSettingsRequest(BaseModel):
    engine: str
    model: Optional[str] = None
    api_key: Optional[str] = None
    base_url: Optional[str] = None
    preset: Optional[str] = None
    single_pass_enabled: Optional[bool] = None
    auto_failover: Optional[bool] = None
    failover_order: Optional[List[str]] = None
    content_mode: Optional[str] = None
    thai_language_strict: Optional[bool] = None


class TestLlmResponse(BaseModel):
    ok: bool = False
    engine: str
    model: str
    message_th: str
    latency_ms: int = 0


class LlmConsoleMessageDTO(BaseModel):
    role: str
    content: str


class LlmConsoleRequest(BaseModel):
    prompt: str
    history: List[LlmConsoleMessageDTO] = Field(default_factory=list)
    use_game_prompt: bool = True
    custom_system_prompt: Optional[str] = None
    engine: Optional[str] = None
    model: Optional[str] = None
    base_url: Optional[str] = None
    content_mode: Optional[str] = None
    thai_language_strict: Optional[bool] = None


class LlmConsoleResponse(BaseModel):
    ok: bool = False
    engine: str
    model: str
    reply: str = ""
    error_th: Optional[str] = None
    latency_ms: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    system_prompt_preview: str = ""


class DebugCheckRequest(BaseModel):
    stat: str = "STR"
    difficulty: str = "medium"
    skill: Optional[str] = None
    advantage: bool = False


class DebugCheckResponse(BaseModel):
    stat: str
    skill: Optional[str] = None
    dc: int
    roll: int
    modifier: int
    proficiency: int = 0
    total: int
    success: bool
    critical: bool = False
    fumble: bool = False
    nat_badge: Optional[str] = None


# ── Phase 6: Prison / Captivity (D9) & Level Up (D4) DTOs ───────────────────


class PrisonConfiscatedItemDTO(BaseModel):
    id: str
    name: str
    stolen: bool = False


class PrisonPendingRerollDTO(BaseModel):
    stat: str = "DEX"
    dc: int = 15
    modifier: int = 0
    original_roll: int = 1
    original_total: int = 1
    inspiration_available: int = 0


class PrisonRollResultDTO(BaseModel):
    label_th: str
    step: Optional[str] = None
    raw_roll: int
    modifier: int
    total: int
    dc: int
    success: bool
    critical: bool = False
    fumble: bool = False
    reroll_die: Optional[int] = None
    final_die: Optional[int] = None


class PrisonStateDTO(BaseModel):
    mode: str = "none"  # "crime_cell" | "combat_captive" | "wanted_guards" | "none"
    location_name: str = ""
    prison_days_left: int = 0
    bounty: int = 0
    bounty_text: str = "0 G"
    can_afford_bounty: bool = False
    player_currency: CurrencyDTO = Field(default_factory=CurrencyDTO)
    confiscated_items: List[PrisonConfiscatedItemDTO] = Field(default_factory=list)
    has_stolen_items: bool = False
    can_pay_bounty: bool = False
    lockpick_soh_chance: int = 0
    lockpick_stealth_chance: int = 0
    escape_dex_chance: int = 0
    persuade_cha_chance: int = 0
    inspiration_current: int = 0
    pending_escape_reroll: Optional[PrisonPendingRerollDTO] = None
    session: GameSessionDTO


class PrisonActionResponse(BaseModel):
    ok: bool = True
    action: str
    freed: bool = False
    imprisoned: bool = False
    message_th: str
    roll: Optional[PrisonRollResultDTO] = None
    prison: PrisonStateDTO
    state: SceneStateDTO


class LevelUpStatOptionDTO(BaseModel):
    stat: str
    label_th: str
    current: int
    modifier: int
    can_add_1: bool
    can_add_2: bool


class FeatOptionDTO(BaseModel):
    id: str
    name: str
    description_th: str
    already_owned: bool = False


class LevelUpSpellOptionDTO(BaseModel):
    id: str
    name: str
    level: int
    spell_type: str = ""
    action_cost: str = "action"
    description: str = ""


class LevelUpStatusDTO(BaseModel):
    level: int
    hp_current: int
    hp_max: int
    proficiency_bonus: int
    subclass_name: str = ""
    class_features: List[str] = Field(default_factory=list)
    known_spells: List[str] = Field(default_factory=list)
    pending_choices: int = 0
    pending_spell_picks: int = 0
    pending_cantrip_picks: int = 0
    pending_spell_swaps: int = 0
    max_spell_level: int = 0
    available_cantrips: List[LevelUpSpellOptionDTO] = Field(default_factory=list)
    available_spells: List[LevelUpSpellOptionDTO] = Field(default_factory=list)
    swappable_known_spells: List[LevelUpSpellOptionDTO] = Field(default_factory=list)
    stats: List[LevelUpStatOptionDTO] = Field(default_factory=list)
    feats: List[FeatOptionDTO] = Field(default_factory=list)
    owned_feats: List[str] = Field(default_factory=list)
    session: GameSessionDTO


class LevelUpChoiceRequest(BaseModel):
    choice_type: str  # "asi" | "feat"
    feat_id: Optional[str] = None
    stat_1: Optional[str] = None
    stat_2: Optional[str] = None


class LearnSpellRequest(BaseModel):
    spell_id: str
    is_cantrip: bool = False


class SwapSpellRequest(BaseModel):
    forget_spell_id: str
    learn_spell_id: str


class LevelUpChoiceResponse(BaseModel):
    ok: bool = True
    message_th: str
    levelup: LevelUpStatusDTO
    state: SceneStateDTO
