export interface CurrencyDTO {
  gp: number;
  sp: number;
  cp: number;
  text: string;
}

export interface SaveSummaryDTO {
  name: string;
  level: number;
  race_name: string;
  race_th: string;
  class_name: string;
  class_th: string;
  subclass_name: string;
  summary_line: string;
  location_name: string;
  day: number;
  period_th: string;
  hp_current: number;
  hp_max: number;
  ac: number;
  currency: CurrencyDTO;
  saved_at_epoch: number;
  saved_at_label: string;
  has_pending_narration: boolean;
  pending_narration_status: string | null;
}

export interface CheckpointDTO {
  index: number;
  version: string;
  summary: SaveSummaryDTO;
  status: string;
  last_event: string;
}

export interface SavesListResponse {
  saves: SaveSummaryDTO[];
  total: number;
}

export interface ShellPlayerDTO {
  name: string;
  level: number;
  race_name: string;
  race_th: string;
  class_name: string;
  class_th: string;
  subclass_name: string;
  background_name: string;
  hp_current: number;
  hp_max: number;
  hp_temp: number;
  ac: number;
  xp_current: number;
  xp_next: number | null;
  currency: CurrencyDTO;
  has_spells: boolean;
}

export interface ShellContextFlagsDTO {
  has_spells: boolean;
  can_access_town_services: boolean;
  has_shops: boolean;
  has_notice_board: boolean;
  is_combat_active: boolean;
  combat_lock_reason: string | null;
  turn_pending?: boolean;
  is_captive: boolean;
  captive_reason: 'crime' | 'combat' | null;
  captive_lock_reason: string | null;
  is_wanted: boolean;
  bounty: number;
  pending_level_up_choices: number;
  party_count?: number;
  has_pending_narration: boolean;
  pending_narration_status: string | null;
}

export interface GameSessionDTO {
  active: boolean;
  character_name: string | null;
  player: ShellPlayerDTO | null;
  location_name: string;
  room_description: string;
  day: number;
  period_th: string;
  weather?: string;
  weather_th?: string;
  context_flags: ShellContextFlagsDTO;
}

export interface EngineStatusDTO {
  configured_engine: string;
  active_engine: string;
  active_model: string;
  api_key_configured: boolean;
  ollama_reachable: boolean | null;
  ollama_models: string[];
  ready: boolean;
  status_label: string;
}

// ── Phase 2: Character Creation DTOs ────────────────────────────────────────

export interface RaceOptionDTO {
  id: string;
  name: string;
  label_th: string;
  display_label: string;
  stat_bonuses: Record<string, number>;
  trait: string;
  trait_description: string;
  speed: number;
  size: string;
}

export interface BackgroundOptionDTO {
  id: string;
  name: string;
  skill_proficiencies: string[];
  background_hook: string;
  starting_gold: number;
  starting_gold_text: string;
  starting_currency: CurrencyDTO;
  equipment_note: string;
}

export interface SubclassOptionDTO {
  id: string;
  name: string;
  description: string;
  bonus_spells: string[];
}

export interface FightingStyleOptionDTO {
  id: string;
  name: string;
  description: string;
  label: string;
}

export interface SpellOptionDTO {
  id: string;
  name: string;
  level: number;
  type: string;
  description: string;
  is_subclass_bonus: boolean;
}

export interface ClassOptionDTO {
  id: string;
  name: string;
  label_th: string;
  display_label: string;
  hit_die: number;
  primary_stat: string;
  proficient_saves: string[];
  armor_proficiencies: string[];
  armor_proficiencies_th: string;
  weapon_proficiencies: string[];
  proficient_skills_choose: number;
  proficient_skills_options: string[];
  subclass_heading: string;
  default_subclass: string | null;
  subclasses: SubclassOptionDTO[];
  fighting_styles: FightingStyleOptionDTO[];
  default_fighting_style: string | null;
  level_1_feature: string;
  spellcasting: boolean;
  cantrips_known_catalog: number;
  cantrip_choose_count: number;
  cantrip_options: SpellOptionDTO[];
  default_cantrips: string[];
  level1_spells_readonly: SpellOptionDTO[];
  recommended_priority: string[];
}

export interface PointBuyMetaDTO {
  budget: number;
  min_stat: number;
  max_stat: number;
  costs: Record<string, number>;
  stat_names: string[];
}

export interface CampaignToneOptionDTO {
  id: string;
  name: string;
}

export interface CreationCatalogResponse {
  races: RaceOptionDTO[];
  backgrounds: BackgroundOptionDTO[];
  classes: ClassOptionDTO[];
  point_buy: PointBuyMetaDTO;
  campaign_tones: CampaignToneOptionDTO[];
}

export interface StatBreakdownDTO {
  stat: string;
  base: number;
  cost: number;
  racial_bonus: number;
  final: number;
  modifier: number;
  modifier_text: string;
  label_th?: string;
  description_th?: string;
}

export interface SkillChoiceOptionDTO {
  skill: string;
  locked_by_background: boolean;
  selectable: boolean;
  granted_by: string | null;
  ability?: string;
  label_th?: string;
  description_th?: string;
}

export interface SkillSelectionMetaDTO {
  choose_count: number;
  background_name: string;
  background_skills: string[];
  options: SkillChoiceOptionDTO[];
  default_chosen_skills: string[];
}

export interface SpellCreationMetaDTO {
  has_spells: boolean;
  cantrips_known_catalog: number;
  cantrip_choose_count: number;
  cantrip_options: SpellOptionDTO[];
  default_cantrips: string[];
  level1_spells_readonly: SpellOptionDTO[];
  level1_slots_max: number;
}

export interface CharacterPreviewRequest {
  name?: string;
  race_id?: string | null;
  class_id?: string | null;
  background_id?: string | null;
  subclass_id?: string | null;
  fighting_style_id?: string | null;
  base_stats?: Record<string, number> | null;
  chosen_skills?: string[] | null;
  chosen_cantrips?: string[] | null;
}

export interface CharacterPreviewResponse {
  has_class: boolean;
  race_display: string;
  class_display: string;
  subclass_name: string;
  background_name: string;
  speed: number | null;
  hp_max: number | null;
  ac: number | null;
  ac_breakdown: string;
  proficiency_bonus: number;
  starting_currency: CurrencyDTO;
  point_buy_spent: number;
  point_buy_remaining: number;
  point_buy_valid: boolean;
  point_buy_error: string | null;
  stats: StatBreakdownDTO[];
  skill_options: SkillSelectionMetaDTO | null;
  skills_valid: boolean;
  skills_error: string | null;
  spell_options: SpellCreationMetaDTO | null;
  cantrips_valid: boolean;
  cantrips_error: string | null;
  fighting_style_info: FightingStyleOptionDTO | null;
  starting_equipment_names: string[];
}

export interface CreateCharacterRequest {
  name: string;
  race_id: string;
  class_id: string;
  background_id: string;
  subclass_id?: string | null;
  fighting_style_id?: string | null;
  base_stats: Record<string, number>;
  chosen_skills: string[];
  chosen_cantrips: string[];
  campaign_tone?: string;
  opening_scenario?: string | null;
}

// ── Phase 3: Scene, Check Lifecycle, SSE, & 4-Tab Drawer DTOs ──────────────

export interface NarrativeEntryDTO {
  role: string;
  content: string;
}

export interface SceneNpcSummaryDTO {
  id: string;
  name: string;
  role: string;
  attitude: number;
  has_secret: boolean;
  is_companion?: boolean;
}

export interface ChoiceCheckPreviewDTO {
  skill: string;
  skill_name: string;
  skill_label_th: string;
  stat: string;
  difficulty: string;
  dc: number;
  modifier: number;
  proficiency: number;
  total_modifier: number;
  chance_pct: number;
  has_advantage: boolean;
  dc_adjustment?: number;
  dc_adjustment_reason?: string | null;
}

export interface SceneChoiceDTO {
  advice: string;
  index: number;
  text: string;
  requires_check: boolean;
  check: ChoiceCheckPreviewDTO | null;
}

export interface PendingNarrationDTO {
  user_input: string;
  roll_result: string | null;
  round_result: string | null;
  auto_narrate?: boolean;
  label_th?: string | null;
}

export interface PendingStateExtractionDTO {
  user_input: string;
  narrative: string;
}

export interface CheckBonusOptionDTO {
  id: string;
  label: string;
  description: string;
  kind: 'bonus_dice' | 'advantage';
  value: string;
  remaining?: number | null;
  max_charges?: number | null;
}

export interface PendingCheckResultDTO {
  action: string;
  roller_id?: string | null;
  roller_name?: string | null;
  skill: string | null;
  stat: string;
  dc: number;
  roll: number;
  previous_roll: number | null;
  modifier: number;
  proficiency: number;
  bonus: number;
  bardic_bonus?: number;
  guidance_bonus?: number;
  other_bonus?: number;
  stat_total_modifier?: number;
  dc_adjustment?: number;
  dc_adjustment_reason?: string | null;
  total: number;
  success: boolean;
  critical: boolean;
  fumble: boolean;
  nat_badge: string | null;
  can_reroll: boolean;
  rerolled: boolean;
  inspiration_current: number;
  inspiration_max: number;
}

export interface DrawerAbilityDTO {
  stat: string;
  score: number;
  modifier: number;
  modifier_text: string;
  label_th: string;
  description_th: string;
}

export interface DrawerClassResourceDTO {
  id: string;
  label_th: string;
  current: number;
  max: number;
  recharge_th: string;
}

export interface FactionRepDTO {
  id: string;
  name_th: string;
  score: number;
  standing_th: string;
}

export interface DrawerCharacterDTO {
  name: string;
  level: number;
  race_display: string;
  class_display: string;
  subclass_name: string;
  fighting_style_name: string;
  background_name: string;
  hp_current: number;
  hp_max: number;
  hp_temp: number;
  ac: number;
  xp_current: number;
  xp_next: number | null;
  inspiration_current: number;
  inspiration_max: number;
  speed: number;
  proficiency_bonus: number;
  abilities: DrawerAbilityDTO[];
  proficient_skills: string[];
  active_conditions: string[];
  class_resources?: DrawerClassResourceDTO[];
  factions?: FactionRepDTO[];
}

export interface DrawerItemDTO {
  comparison: string;
  item_id: string;
  name: string;
  type: string;
  slot: string | null;
  quantity: number;
  equipped: boolean;
  identified: boolean;
  cursed: boolean;
  cannot_unequip: boolean;
  curse_lock_reason: string | null;
  description: string;
  sell_price_text: string | null;
  can_equip: boolean;
  can_unequip: boolean;
  can_use: boolean;
  use_disabled_reason: string | null;
  can_identify: boolean;
  can_sell: boolean;
  can_drop: boolean;
  drop_disabled_reason: string | null;
}

export interface DrawerInventoryDTO {
  currency: CurrencyDTO;
  rations_count: number;
  items: DrawerItemDTO[];
  can_visit_shop: boolean;
  can_sell_here: boolean;
}

export interface QuestObjectiveDTO {
  description: string;
  done: boolean;
}

export interface DrawerQuestDTO {
  deadline?: string;
  id: string;
  title: string;
  category: string;
  status: string;
  description: string;
  reward_text: string | null;
  location_name: string | null;
  objectives: QuestObjectiveDTO[];
}

export interface DrawerQuestsDTO {
  quests: DrawerQuestDTO[];
  can_visit_board: boolean;
}

export interface SpellSlotLevelDTO {
  level: number;
  current: number;
  max: number;
}

export interface DrawerSpellDTO {
  id: string;
  name: string;
  level: number;
  type: string;
  target_type: string;
  description: string;
  concentration: boolean;
  castable_out_of_combat: boolean;
  cast_disabled_reason: string | null;
  available_slot_levels: number[];
}

export interface DrawerSpellsDTO {
  has_spells: boolean;
  concentration_spell_id: string | null;
  concentration_spell_name: string | null;
  slots: SpellSlotLevelDTO[];
  cantrips: DrawerSpellDTO[];
  leveled_spells: DrawerSpellDTO[];
}

export interface CompanionBondPerkDTO {
  id: string;
  tier: string;
  name: string;
  description: string;
}

export interface CompanionAttackDTO {
  name: string;
  attack_bonus: number;
  damage: string;
  damage_type: string;
}

export interface CompanionEquippedSlotDTO {
  slot: string;
  slot_label_th: string;
  item_id: string;
  item_name: string;
  item_type: string;
}

export interface CompanionGiveableItemDTO {
  item_id: string;
  name: string;
  slot: string;
  slot_label_th: string;
  quantity: number;
}

export type PartyStoryAction = 'accept' | 'friendship' | 'romance';

export interface PartyCompanionDTO {
  story?: {
    stage: 'locked' | 'offer' | 'travel' | 'camp' | 'done';
    title: string;
    text: string;
    relationship: 'companions' | 'friendship' | 'romance';
    invitation: string;
    temperament: string;
    can_romance: boolean;
  } | null;
  id: string;
  name: string;
  role: string;
  class_name: string;
  level: number;
  extra_attacks?: number;
  stats: Record<string, number>;
  attacks: CompanionAttackDTO[];
  equipped_items?: CompanionEquippedSlotDTO[];
  secret: string | null;
  secret_unlock_approval: number;
  hp_current: number;
  hp_max: number;
  ac: number;
  approval: number;
  approval_label_th: string;
  persona_seed: string;
  memories?: string[];
  bond_perk: CompanionBondPerkDTO | null;
  can_dismiss: boolean;
  dismiss_disabled_reason: string | null;
}

export interface DrawerPartyDTO {
  companions: PartyCompanionDTO[];
  max_companions: number;
  active_perks: CompanionBondPerkDTO[];
  giveable_gear?: CompanionGiveableItemDTO[];
}

export interface ChronicleChapterDTO {
  id: string;
  turn_start: number;
  turn_end: number;
  summary: string;
  key_facts: string[];
}

export interface CodexNpcDTO {
  id: string;
  name: string;
  role: string;
  attitude: number;
  is_companion: boolean;
  secret_unlocked: boolean;
  secret: string | null;
}

export interface CodexClueDTO {
  id: string;
  title: string;
  text: string;
  source: string;
}

export interface DrawerCodexDTO {
  archived_facts: string[];
  grand_summary: string;
  chapters: ChronicleChapterDTO[];
  total_turns: number;
  unsummarized_turns: number;
  known_npcs: CodexNpcDTO[];
  world_clues: CodexClueDTO[];
}

export interface SceneStateDTO {
  goals: string[];
  recent_events: string[];
  schedule?: string[];
  world_news?: string[];
  due_today?: string[];
  patrol_note?: string;
  observations?: string[];
  exit_labels?: string[];
  session: GameSessionDTO;
  is_safe_location: boolean;
  location_type_th: string;
  room_description: string;
  recap_text: string | null;
  narrative_log: NarrativeEntryDTO[];
  choices: SceneChoiceDTO[];
  suggestions_status: string;
  suggestions_notice: string | null;
  npcs_in_room: SceneNpcSummaryDTO[];
  other_npcs_in_area?: SceneNpcSummaryDTO[];
  pending_narration: PendingNarrationDTO | null;
  pending_state_extraction: PendingStateExtractionDTO | null;
  pending_check: PendingCheckResultDTO | null;
  drawer_character: DrawerCharacterDTO | null;
  drawer_party?: DrawerPartyDTO | null;
  drawer_inventory: DrawerInventoryDTO | null;
  drawer_quests: DrawerQuestsDTO | null;
  drawer_spells: DrawerSpellsDTO | null;
  drawer_codex?: DrawerCodexDTO | null;
  undo_available?: boolean;
  undo_depth?: number;
  undo_last_action?: string | null;
  last_trap_message?: string | null;
}

export interface AskDmHistoryItem {
  role: 'user' | 'assistant';
  content: string;
}

export interface AskDmResponse {
  ok: boolean;
  answer: string;
  engine: string;
  model: string;
}

export interface SceneUndoResponse {
  ok: boolean;
  message: string;
  restored_action: string | null;
  state: SceneStateDTO;
}

export interface CheckRollerOptionDTO {
  id: string;
  name: string;
  class_name: string;
  modifier: number;
  proficiency: number;
  total_modifier: number;
  chance_pct: number;
  is_player: boolean;
  note_th?: string | null;
}

export interface PrepareCheckResponse {
  requires_check: boolean;
  action_text: string;
  check: ChoiceCheckPreviewDTO | null;
  bonus_options: CheckBonusOptionDTO[];
  roller_options?: CheckRollerOptionDTO[];
  inspiration_current: number;
  inspiration_max: number;
}

export interface BeginCheckRequest {
  action_text: string;
  stat: string;
  difficulty: string;
  skill?: string | null;
  advantage?: boolean;
  bonus_dice?: string | null;
  bonus_ids?: string[];
  dc_adjustment?: number;
  dc_adjustment_reason?: string | null;
  roller_id?: string;
}

export interface DrawerActionResponse {
  ok: boolean;
  message: string;
  state: SceneStateDTO;
}

// ── Phase 4: Combat (/combat), Death Save (D10), and 3 Defeat Outcomes (D1) ──

export interface CombatConditionDTO {
  id: string;
  label_th: string;
  duration: number | null;
}

export interface TurnOrderChipDTO {
  id: string;
  name: string;
  side: 'player' | 'ally' | 'enemy' | string;
  is_current: boolean;
  is_downed: boolean;
  initiative: number;
}

export interface CombatEnemyDTO {
  id: string;
  name: string;
  hp_current: number;
  hp_max: number;
  ac: number;
  downed: boolean;
  has_high_ground: boolean;
  conditions: CombatConditionDTO[];
  challenge_rating?: number | null;
  is_boss?: boolean;
  phase2_active?: boolean;
  temp_hp?: number;
}

export interface CombatAllyDTO {
  id: string;
  name: string;
  class_name?: string;
  level?: number;
  hp_current: number;
  hp_max: number;
  ac: number;
  downed: boolean;
  has_high_ground: boolean;
  actions_remaining?: number;
  movement_ft?: number;
  can_heal?: boolean;
  heals_remaining?: number;
  primary_attack_label?: string;
  class_skill_name?: string;
  class_skill_desc_th?: string;
  class_skill_remaining?: number;
  class_skill_max?: number;
  class_skill_needs_enemy?: boolean;
  conditions: CombatConditionDTO[];
}

export interface ActionEconomyDTO {
  actions_remaining: number;
  actions_max: number;
  bonus_remaining: number;
  bonus_max: number;
  reaction_remaining: number;
  movement_ft: number;
}

export interface CombatWeaponOptionDTO {
  index: number;
  name: string;
  attack_bonus: number;
  damage: string;
  damage_type: string;
  ranged: boolean;
  weapon_action_name: string;
  weapon_action_desc: string;
}

export interface CombatAttackModifiersDTO {
  can_divine_smite: boolean;
  can_reckless_attack: boolean;
  has_extra_attack: boolean;
  superiority_dice_current: number;
  superiority_dice_max: number;
  maneuvers: { id: string; name: string; desc: string }[];
  can_defensive_flourish: boolean;
  bardic_inspiration_current: number;
  bardic_die: string;
}

export interface CombatClassAbilityDTO {
  id: string;
  name: string;
  description_th: string;
  action_cost: 'action' | 'bonus_action' | 'free' | string;
  charges_current: number | null;
  charges_max: number | null;
  needs_enemy_target: boolean;
  available: boolean;
  disabled_reason: string | null;
}

export interface CombatConsumableDTO {
  item_id: string;
  name: string;
  quantity: number;
  description_th: string;
  action_cost: string;
  available: boolean;
  disabled_reason: string | null;
}

export interface CombatSpellOptionDTO {
  touch_walk_ft?: Record<string, number> | null;
  spell_id: string;
  name: string;
  level: number;
  action_cost: 'action' | 'bonus_action' | 'reaction' | string;
  target_mode: 'aoe_enemies' | 'self_or_ally' | 'single_enemy' | 'self' | 'all_allies' | string;
  summary: string;
  description_th: string;
  concentration: boolean;
  available_slot_levels: number[];
  default_slot_level: number;
  available: boolean;
  disabled_reason: string | null;
}

export interface CombatRollDetailDTO {
  text: string;
  category: string;
}

export interface CombatRoundSummaryDTO {
  round_num: number;
  paragraph: string;
  details: CombatRollDetailDTO[];
}

export interface DeathSaveRollDTO {
  roll: number;
  dc: number;
  success: boolean;
  critical: boolean;
  fumble: boolean;
  stabilized: boolean;
  exhausted: boolean;
  message_th: string;
}

export interface DeathSaveStateDTO {
  active: boolean;
  success_count: number;
  fail_count: number;
  stabilized: boolean;
  last_roll: DeathSaveRollDTO | null;
}

export interface CombatVictoryDTO {
  xp_gained: number;
  gold_looted: number;
  items_looted: string[];
  leveled_up: boolean;
  new_level: number;
  pacifist_victory: boolean;
  summary_th: string;
}

export interface CombatDefeatDTO {
  outcome: 'robbed_and_left' | 'captured' | 'rescued_by_npc' | string;
  title_th: string;
  summary_th: string;
  gold_lost: number;
  items_lost: string[];
  hp_after: number;
  hp_max: number;
  relocated_to_id: string | null;
  relocated_to_name: string | null;
  status: string;
}

export interface BattlemapPropDTO {
  id: string;
  kind: string;
  name: string;
  description: string;
  x: number;
  y: number;
  interactive: boolean;
  used: boolean;
}

export interface BattlemapSurfaceTileDTO {
  x: number;
  y: number;
  surface_type: string;
}

export interface BattlemapEntityDTO {
  id: string;
  name: string;
  side: 'player' | 'ally' | 'enemy' | string;
  x: number;
  y: number;
  hp_current: number;
  hp_max: number;
  ac: number;
  downed: boolean;
  has_high_ground: boolean;
  initials: string;
}

export interface BattlemapReachableTileDTO {
  x: number;
  y: number;
  cost_ft: number;
}

export interface BattlemapDTO {
  width: number;
  height: number;
  tile_feet: number;
  biome: string;
  biome_label_th: string;
  terrain: string[][];
  surfaces: BattlemapSurfaceTileDTO[];
  props: BattlemapPropDTO[];
  entities: BattlemapEntityDTO[];
  reachable_tiles: BattlemapReachableTileDTO[];
  companion_reachable?: Record<string, BattlemapReachableTileDTO[]>;
  player_movement_remaining_ft: number;
  player_movement_max_ft: number;
}

export interface BattleChoice {
  radius_ft?: number | null;
  friendly?: string[];
  cliff?: boolean;
  key: string;
  label: string;
  hint: string;
  cost: string;
  walk: number;
  target_id?: string | null;
  chance?: number | null;
  distance?: number | null;
  x?: number | null;
  y?: number | null;
}

export interface BattleGuide {
  encounter_id: string;
  summary: string;
  location: string;
  cues: string[];
  nearest_id: string | null;
  options: BattleChoice[];
}

export interface CombatStateDTO {
  guide?: BattleGuide | null;
  active: boolean;
  round: number;
  turn_order: TurnOrderChipDTO[];
  player_name: string;
  player_hp_current: number;
  player_hp_max: number;
  player_hp_temp: number;
  player_ac: number;
  player_conditions: CombatConditionDTO[];
  player_concentration: string | null;
  action_economy: ActionEconomyDTO;
  enemies: CombatEnemyDTO[];
  allies: CombatAllyDTO[];
  weapons: CombatWeaponOptionDTO[];
  weapon_actions_available: boolean;
  attack_modifiers: CombatAttackModifiersDTO;
  class_abilities: CombatClassAbilityDTO[];
  consumables: CombatConsumableDTO[];
  spells: CombatSpellOptionDTO[];
  has_spells: boolean;
  room_surface: string | null;
  room_surface_duration: number;
  smoke_active: boolean;
  room_hazards: string[];
  pending_actions_summary: string[];
  round_summary: CombatRoundSummaryDTO | null;
  death_save: DeathSaveStateDTO;
  battlemap?: BattlemapDTO | null;
  session: GameSessionDTO;
}

export interface CombatActionRequest {
  action_type: 'attack' | 'weapon_action' | 'shove' | 'class_ability' | 'item' | 'spell' | 'tactic';
  tactic_id?: string;
  target_id?: string | null;
  adjacent_target_id?: string | null;
  weapon_index?: number;
  shove_type?: 'push' | 'prone';
  class_action_id?: string | null;
  item_id?: string | null;
  spell_id?: string | null;
  upcast_level?: number | null;
  use_divine_smite?: boolean;
  use_reckless_attack?: boolean;
  maneuver?: string | null;
  use_flourish?: boolean;
}

export interface CombatLastRollDTO {
  opposed?: boolean;
  label: string;
  raw_roll: number;
  modifier: number;
  total: number;
  target_number: number;
  target_label: string;
  success: boolean;
  critical: boolean;
  fumble: boolean;
  damage: number;
  damage_type: string;
}

export interface CombatActionResponse {
  ok: boolean;
  message_th: string;
  combat_ended: boolean;
  outcome: 'player_victory' | 'player_defeat' | null;
  combat: CombatStateDTO | null;
  victory: CombatVictoryDTO | null;
  defeat: CombatDefeatDTO | null;
  death_save_roll: DeathSaveRollDTO | null;
  last_roll?: CombatLastRollDTO | null;
  state: SceneStateDTO;
}

// ── Phase 5: NPC / Pickpocket / Town / Travel / Rest / Settings DTOs ───────

export interface PickpocketTargetItemDTO {
  item_id: string;
  name: string;
  quantity: number;
  value_gold: number;
  dc: number;
  chance_pct: number;
  risk_bounty_gp: number;
}

export interface NpcDetailDTO {
  memories: string[];
  id: string;
  name: string;
  role: string;
  attitude: number;
  attitude_text: string;
  has_secret: boolean;
  secret_threshold: number;
  secret_progress: number;
  secret_unlocked: boolean;
  secret_text: string | null;
  is_companion: boolean;
  companion_approval: number | null;
  can_recruit?: boolean;
  recruit_disabled_reason?: string | null;
  can_dismiss?: boolean;
  dismiss_disabled_reason?: string | null;
  passive_perception: number;
  pickpocket_targets: PickpocketTargetItemDTO[];
  can_pickpocket: boolean;
  pickpocket_disabled_reason: string | null;
}

export interface NpcPartyActionResponse {
  ok: boolean;
  message_th: string;
  npc: NpcDetailDTO;
  state: SceneStateDTO;
}

export interface NpcPageStateDTO {
  npc: NpcDetailDTO;
  npcs_in_room: SceneNpcSummaryDTO[];
  other_npcs_in_area?: SceneNpcSummaryDTO[];
  location_name: string;
  dialogue_log: NarrativeEntryDTO[];
  choices: SceneChoiceDTO[];
  suggestions_status: string;
  suggestions_notice: string | null;
  session: GameSessionDTO;
}

export interface PickpocketResponse {
  ok: boolean;
  success: boolean;
  roll: number;
  modifier: number;
  total: number;
  dc: number;
  critical: boolean;
  fumble: boolean;
  item_stolen_name: string | null;
  is_wanted: boolean;
  bounty: number;
  bounty_added: number;
  guard_confrontation: boolean;
  message_th: string;
  npc: NpcDetailDTO;
  state: SceneStateDTO;
}

export interface ShopItemDTO {
  type: string;
  comparison: string;
  stock: number;
  item_id: string;
  name: string;
  description_th: string;
  price: CurrencyDTO;
  can_afford: boolean;
  shortage_text: string | null;
  is_secret: boolean;
}

export interface SellableItemDTO {
  item_id: string;
  name: string;
  quantity: number;
  sell_price: CurrencyDTO;
}

export interface ShopDTO {
  market_note: string;
  id: string;
  name: string;
  description: string;
  is_open: boolean;
  open_periods_th: string[];
  closed_reason: string | null;
  items_for_sale: ShopItemDTO[];
  sellable_items: SellableItemDTO[];
  can_haggle_today?: boolean;
  haggle_discount_pct?: number;
  secret_unlocked?: boolean;
  guild_discount_active?: boolean;
}

export interface NoticeBoardCardDTO {
  advice: string[];
  outcome: string;
  deadline?: string;
  id: string;
  type: string;
  type_label_th: string;
  title: string;
  description: string;
  status: string;
  status_label_th: string;
  reward_gold: number | null;
  reward_xp: number | null;
  reward_text: string | null;
  pacifist_bonus_text: string | null;
  location_name: string | null;
  can_accept: boolean;
  can_complete: boolean;
  complete_label_th: string | null;
}

export interface TownStateDTO {
  patrol_note?: string;
  can_patrol?: boolean;
  accessible: boolean;
  unavailable_reason: string | null;
  location_name: string;
  period_th: string;
  currency: CurrencyDTO;
  shops: ShopDTO[];
  has_notice_board: boolean;
  notice_board: NoticeBoardCardDTO[];
  has_active_mediation: boolean;
  session: GameSessionDTO;
}

export interface TownActionResponse {
  ok: boolean;
  message_th: string;
  town: TownStateDTO;
  state: SceneStateDTO;
}

export interface TravelExitDTO {
  encounter: {
    id: string;
    title: string;
    text: string;
    assist: string;
    trade: string;
    advice: string[];
  } | null;
  direction: string;
  direction_th: string;
  room_id: string;
  room_name: string;
  room_type: string;
  room_type_th: string;
  is_safe: boolean;
  is_cleared: boolean;
  is_visited: boolean;
  meal_note: string;
  requires_confirm: boolean;
}

export interface VisitedAreaDTO {
  room_id: string;
  room_name: string;
  room_type_th: string;
  is_current: boolean;
  is_safe: boolean;
  is_cleared: boolean;
}

export interface WorldMapNodeDTO {
  room_id: string;
  name: string;
  room_type: string;
  room_type_th: string;
  visibility: 'visited' | 'adjacent' | 'rumored' | string;
  is_current: boolean;
  is_safe: boolean;
  is_cleared: boolean;
  is_dynamic: boolean;
  has_quest: boolean;
  quest_titles: string[];
  direction_from_current: string | null;
  gx: number;
  gy: number;
  x: number;
  y: number;
}

export interface WorldMapEdgeDTO {
  from_room_id: string;
  to_room_id: string;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  is_direct_from_current: boolean;
  direction_from_current: string | null;
  is_explored: boolean;
}

export interface WorldMapDTO {
  current_room_id: string;
  width: number;
  height: number;
  grid_cols: number;
  grid_rows: number;
  nodes: WorldMapNodeDTO[];
  edges: WorldMapEdgeDTO[];
}

export interface TravelStateDTO {
  arrival_th: string;
  can_travel: boolean;
  locked_reason: string | null;
  current_room_id: string;
  current_room_name: string;
  current_room_type_th: string;
  day: number;
  period_th: string;
  exits: TravelExitDTO[];
  visited_areas: VisitedAreaDTO[];
  world_map?: WorldMapDTO | null;
  session: GameSessionDTO;
}

export interface TravelMoveResponse {
  ok: boolean;
  message_th: string;
  destination_name: string;
  combat_started: boolean;
  last_trap_message?: string | null;
  travel: TravelStateDTO;
  state: SceneStateDTO;
}

export interface RestOptionDTO {
  kind: 'short' | 'long' | string;
  title_th: string;
  rule_duration_th: string;
  time_summary_th: string;
  effects_th: string[];
  ambush_risk_pct: number;
  ambush_warning_th: string | null;
  recommended: boolean;
  available: boolean;
  disabled_reason: string | null;
}

export interface CampDialogueDTO {
  companion_id: string;
  companion_name: string;
  topic: string;
  statement: string;
  options: Record<string, string>;
}

export interface RestCampCompanionDTO {
  invitation?: string;
  talked_today?: boolean;
  id: string;
  name: string;
  role: string;
  approval: number;
  approval_label_th: string;
  camp_dialogue_pending: boolean;
  secret_unlocked: boolean;
  personal_quest_title: string | null;
  active_dialogue: CampDialogueDTO | null;
}

export interface CampTalkResponse {
  ok: boolean;
  dialogue: CampDialogueDTO;
  preview: RestPreviewDTO;
}

export interface CampRespondResponse {
  ok: boolean;
  message_th: string;
  approval_change: number;
  new_approval: number;
  secret_unlocked: boolean;
  personal_quest_unlocked: boolean;
  personal_quest_title: string | null;
  preview: RestPreviewDTO;
  state: SceneStateDTO;
}

export interface RestPreviewDTO {
  camp: {
    rations: number;
    stews: number;
    needed: number;
    guards: {id: string; name: string; reduction: number}[];
    ingredients: {id: string; name: string; quantity: number}[];
    can_forage: boolean;
  };
  due_today?: string[];
  patrol_note?: string;
  can_rest: boolean;
  locked_reason: string | null;
  location_name: string;
  location_badge_th: string;
  is_town: boolean;
  is_safe: boolean;
  day: number;
  period: string;
  period_th: string;
  step_index: number;
  steps_per_period: number;
  short_rest_after_period: string;
  short_rest_after_step: number;
  has_spells: boolean;
  hp_current: number;
  hp_max: number;
  short_rest: RestOptionDTO;
  long_rest: RestOptionDTO;
  camp_companions?: RestCampCompanionDTO[];
  session: GameSessionDTO;
}

export interface RestActionResponse {
  ok: boolean;
  message_th: string;
  ambushed: boolean;
  preview: RestPreviewDTO;
  state: SceneStateDTO;
}

export interface OpenAICompatPresetDTO {
  id: string;
  label: string;
  base_url: string;
  models: string[];
}

export interface LlmSettingsDTO {
  configured_engine: string;
  active_engine: string;
  ready: boolean;
  status_label: string;
  ollama_model: string;
  ollama_reachable: boolean;
  ollama_models: string[];
  gemini_model: string;
  gemini_models: string[];
  gemini_has_api_key: boolean;
  gemini_cooldown_seconds: number;
  gemini_disabled_reason: string | null;
  groq_model: string;
  groq_models: string[];
  groq_has_api_key: boolean;
  groq_cooldown_seconds: number;
  groq_disabled_reason: string | null;
  openai_compat_preset: string;
  openai_compat_base_url: string;
  openai_compat_model: string;
  openai_compat_models: string[];
  openai_compat_has_api_key: boolean;
  openai_compat_cooldown_seconds: number;
  openai_compat_disabled_reason: string | null;
  openai_compat_presets: OpenAICompatPresetDTO[];
  single_pass_enabled: boolean;
  auto_failover: boolean;
  failover_order: string[];
  content_mode: 'standard' | 'mature';
  thai_language_strict: boolean;
}

export interface UpdateLlmSettingsRequest {
  engine: string;
  model?: string | null;
  api_key?: string | null;
  base_url?: string | null;
  preset?: string | null;
  single_pass_enabled?: boolean | null;
  auto_failover?: boolean | null;
  failover_order?: string[] | null;
  content_mode?: 'standard' | 'mature' | null;
  thai_language_strict?: boolean | null;
}

export interface TestLlmResponse {
  ok: boolean;
  engine: string;
  model: string;
  message_th: string;
  latency_ms: number;
}

export interface LlmConsoleMessageDTO {
  role: 'user' | 'assistant';
  content: string;
}

export interface LlmConsoleRequest {
  prompt: string;
  history: LlmConsoleMessageDTO[];
  use_game_prompt: boolean;
  custom_system_prompt?: string | null;
  engine?: string | null;
  model?: string | null;
  base_url?: string | null;
  content_mode?: 'standard' | 'mature' | null;
  thai_language_strict?: boolean | null;
}

export interface LlmConsoleResponse {
  ok: boolean;
  engine: string;
  model: string;
  reply: string;
  error_th: string | null;
  latency_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  system_prompt_preview: string;
}

export interface DebugCheckRequest {
  stat: string;
  difficulty: string;
  skill?: string | null;
  advantage?: boolean;
}

export interface DebugCheckResponse {
  stat: string;
  skill: string | null;
  dc: number;
  roll: number;
  modifier: number;
  proficiency: number;
  total: number;
  success: boolean;
  critical: boolean;
  fumble: boolean;
  nat_badge: string | null;
}

// ── Phase 6: Prison / Captivity (D9) & Level Up (D4) DTOs ───────────────────

export interface PrisonConfiscatedItemDTO {
  id: string;
  name: string;
  stolen: boolean;
}

export interface PrisonPendingRerollDTO {
  stat: string;
  dc: number;
  modifier: number;
  original_roll: number;
  original_total: number;
  inspiration_available: number;
}

export interface PrisonRollResultDTO {
  label_th: string;
  step: string | null;
  raw_roll: number;
  modifier: number;
  total: number;
  dc: number;
  success: boolean;
  critical: boolean;
  fumble: boolean;
  reroll_die: number | null;
  final_die: number | null;
}

export interface PrisonStateDTO {
  mode: 'crime_cell' | 'combat_captive' | 'wanted_guards' | 'none';
  location_name: string;
  prison_days_left: number;
  bounty: number;
  bounty_text: string;
  can_afford_bounty: boolean;
  player_currency: CurrencyDTO;
  confiscated_items: PrisonConfiscatedItemDTO[];
  has_stolen_items: boolean;
  can_pay_bounty: boolean;
  lockpick_soh_chance: number;
  lockpick_stealth_chance: number;
  escape_dex_chance: number;
  persuade_cha_chance: number;
  inspiration_current: number;
  pending_escape_reroll: PrisonPendingRerollDTO | null;
  session: GameSessionDTO;
}

export interface PrisonActionResponse {
  ok: boolean;
  action: string;
  freed: boolean;
  imprisoned: boolean;
  message_th: string;
  roll: PrisonRollResultDTO | null;
  prison: PrisonStateDTO;
  state: SceneStateDTO;
}

export interface LevelUpStatOptionDTO {
  stat: string;
  label_th: string;
  current: number;
  modifier: number;
  can_add_1: boolean;
  can_add_2: boolean;
}

export interface FeatOptionDTO {
  id: string;
  name: string;
  description_th: string;
  already_owned: boolean;
}

export interface LevelUpSpellOptionDTO {
  id: string;
  name: string;
  level: number;
  spell_type: string;
  action_cost: string;
  description: string;
}

export interface LevelUpStatusDTO {
  level: number;
  hp_current: number;
  hp_max: number;
  proficiency_bonus: number;
  subclass_name: string;
  class_features: string[];
  known_spells: string[];
  pending_choices: number;
  pending_spell_picks?: number;
  pending_cantrip_picks?: number;
  pending_spell_swaps?: number;
  max_spell_level?: number;
  available_cantrips?: LevelUpSpellOptionDTO[];
  available_spells?: LevelUpSpellOptionDTO[];
  swappable_known_spells?: LevelUpSpellOptionDTO[];
  stats: LevelUpStatOptionDTO[];
  feats: FeatOptionDTO[];
  owned_feats: string[];
  session: GameSessionDTO;
}

export interface LevelUpChoiceRequest {
  choice_type: 'asi' | 'feat';
  feat_id?: string | null;
  stat_1?: string | null;
  stat_2?: string | null;
}

export interface LevelUpChoiceResponse {
  ok: boolean;
  message_th: string;
  levelup: LevelUpStatusDTO;
  state: SceneStateDTO;
}

export interface SseErrorInfo {
  type: string;
  message: string;
  engine: string;
  retryable: boolean;
  stage?: 'narration' | 'state_update';
}

export type SceneSseEvent =
  | { type: 'status'; status: 'loading_model' | 'narrating' | 'long_wait' | 'updating_state'; elapsed_s: number; engine?: string; model?: string }
  | { type: 'chunk'; text: string }
  | { type: 'stopped'; partial_narrative: string; state: SceneStateDTO }
  | { type: 'error'; error_info: SseErrorInfo; state: SceneStateDTO }
  | { type: 'done'; suggestions: SceneChoiceDTO[]; suggestions_status: string; suggestions_notice: string | null; state: SceneStateDTO };

async function consumeSseStream(
  url: string,
  body: unknown,
  onEvent: (ev: SceneSseEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal,
  });
  if (!res.ok || !res.body) {
    let detail = `HTTP ${res.status}`;
    try {
      const errBody = await res.json();
      if (errBody && typeof errBody.detail === 'string') {
        detail = errBody.detail;
      }
    } catch {
      // ignore
    }
    throw new Error(detail);
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';

  let terminal = false;
  const consume = (block: string) => {
    const data = block.split(/\r?\n/).filter(line => line.startsWith('data:'))
      .map(line => line.slice(5).trimStart()).join('\n');
    if (!data.trim() || terminal) return;
    const event = JSON.parse(data) as SceneSseEvent;
    onEvent(event);
    terminal = ['done', 'error', 'stopped'].includes(event.type);
  };
  try {
    while (!terminal) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const blocks = buffer.split(/\r?\n\r?\n/);
      buffer = blocks.pop() ?? '';
      for (const block of blocks) consume(block);
      if (done) {
        consume(buffer);
        if (!terminal && !signal?.aborted) throw new Error('การเชื่อมต่อสิ้นสุดก่อนรับผลลัพธ์ครบ');
        break;
      }
    }
  } finally {
    await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  });
  if (!res.ok) {
    let detail = `HTTP ${res.status}`;
    try {
      const errBody = await res.json();
      if (errBody && typeof errBody.detail === 'string') {
        detail = errBody.detail;
      }
    } catch {
      // ignore non-json error body
    }
    throw new Error(detail);
  }
  return res.json() as Promise<T>;
}

export const apiClient = {
  listSaves: () => requestJson<SavesListResponse>('/api/saves'),
  listBackups: () => requestJson<CheckpointDTO[]>('/api/saves/backups'),
  restoreSave: ({ summary, index, version }: CheckpointDTO) =>
    requestJson<GameSessionDTO>('/api/saves/' + encodeURIComponent(summary.name) + '/restore', {
      method: 'POST', body: JSON.stringify({ index, version }),
    }),
  loadSave: (name: string) =>
    requestJson<GameSessionDTO>(`/api/saves/${encodeURIComponent(name)}/load`, { method: 'POST' }),
  deleteSave: (name: string) =>
    requestJson<{ deleted: boolean; name: string }>(`/api/saves/${encodeURIComponent(name)}`, {
      method: 'DELETE',
    }),
  saveCurrent: () =>
    requestJson<{ saved: boolean; character_name: string }>('/api/saves/save-current', {
      method: 'POST',
    }),
  getSession: () => requestJson<GameSessionDTO>('/api/session'),
  closeSession: () => requestJson<GameSessionDTO>('/api/session/close', { method: 'POST' }),
  getEngineStatus: () => requestJson<EngineStatusDTO>('/api/engine/status'),
  resetRecommendedEngine: () =>
    requestJson<EngineStatusDTO>('/api/engine/reset-recommended', { method: 'POST' }),
  getCreationCatalog: () => requestJson<CreationCatalogResponse>('/api/catalogs/creation'),
  previewCharacter: (req: CharacterPreviewRequest) =>
    requestJson<CharacterPreviewResponse>('/api/characters/preview', {
      method: 'POST',
      body: JSON.stringify(req),
    }),
  createCharacter: (req: CreateCharacterRequest) =>
    requestJson<GameSessionDTO>('/api/characters', {
      method: 'POST',
      body: JSON.stringify(req),
    }),
  getSceneState: () => requestJson<SceneStateDTO>('/api/state'),
  prepareCheck: (action_text: string, is_freeform = false) =>
    requestJson<PrepareCheckResponse>('/api/scene/check/prepare', {
      method: 'POST',
      body: JSON.stringify({ action_text, is_freeform }),
    }),
  beginCheck: (req: BeginCheckRequest) =>
    requestJson<PendingCheckResultDTO>('/api/scene/check/begin', {
      method: 'POST',
      body: JSON.stringify(req),
    }),
  rerollCheck: () =>
    requestJson<PendingCheckResultDTO>('/api/scene/check/reroll', { method: 'POST' }),
  confirmCheck: () =>
    requestJson<SceneStateDTO>('/api/scene/check/confirm', { method: 'POST' }),
  streamSceneAction: (
    user_input: string,
    use_pending_narration: boolean,
    onEvent: (ev: SceneSseEvent) => void,
    signal?: AbortSignal,
  ) => consumeSseStream('/api/scene/action', { user_input, use_pending_narration }, onEvent, signal),
  streamSceneRetry: (onEvent: (ev: SceneSseEvent) => void, signal?: AbortSignal) =>
    consumeSseStream('/api/scene/retry', undefined, onEvent, signal),
  stopSceneStream: () => requestJson<{ stopped: boolean }>('/api/scene/stop', { method: 'POST' }),
  retryStateExtraction: () =>
    requestJson<DrawerActionResponse>('/api/scene/retry-state', { method: 'POST' }),
  askDmOoc: (question: string, history: AskDmHistoryItem[]) =>
    requestJson<AskDmResponse>('/api/scene/ask-dm', {
      method: 'POST',
      body: JSON.stringify({ question, history }),
    }),
  undoSceneTurn: () =>
    requestJson<SceneUndoResponse>('/api/scene/undo', { method: 'POST' }),
  summarizeChronicleNow: () =>
    requestJson<DrawerActionResponse>('/api/chronicle/summarize', { method: 'POST' }),
  equipItem: (item_id: string) =>
    requestJson<DrawerActionResponse>('/api/inventory/equip', {
      method: 'POST',
      body: JSON.stringify({ item_id }),
    }),
  unequipItem: (item_id: string) =>
    requestJson<DrawerActionResponse>('/api/inventory/unequip', {
      method: 'POST',
      body: JSON.stringify({ item_id }),
    }),
  useItem: (item_id: string) =>
    requestJson<DrawerActionResponse>('/api/inventory/use', {
      method: 'POST',
      body: JSON.stringify({ item_id }),
    }),
  dropItem: (item_id: string, quantity = 1) =>
    requestJson<DrawerActionResponse>('/api/inventory/drop', {
      method: 'POST',
      body: JSON.stringify({ item_id, quantity }),
    }),
  identifyItem: (item_id: string) =>
    requestJson<DrawerActionResponse>('/api/inventory/identify', {
      method: 'POST',
      body: JSON.stringify({ item_id }),
    }),
  castSpell: (spell_id: string, upcast_level?: number, target_id?: string) =>
    requestJson<DrawerActionResponse>('/api/spells/cast', {
      method: 'POST',
      body: JSON.stringify({ spell_id, upcast_level, target_id }),
    }),
  dropConcentration: () =>
    requestJson<DrawerActionResponse>('/api/spells/drop-concentration', { method: 'POST' }),
  choosePartyStory: (companion_id: string, action: PartyStoryAction) =>
    requestJson<DrawerActionResponse>('/api/party/story', {
      method: 'POST',
      body: JSON.stringify({ companion_id, action }),
    }),
  dismissPartyCompanion: (npc_id: string) =>
    requestJson<DrawerActionResponse>('/api/party/dismiss', {
      method: 'POST',
      body: JSON.stringify({ npc_id }),
    }),
  equipCompanionItem: (companion_id: string, item_id: string) =>
    requestJson<DrawerActionResponse>('/api/party/equip', {
      method: 'POST',
      body: JSON.stringify({ companion_id, item_id }),
    }),
  unequipCompanionItem: (companion_id: string, slot: string) =>
    requestJson<DrawerActionResponse>('/api/party/unequip', {
      method: 'POST',
      body: JSON.stringify({ companion_id, slot }),
    }),
  battleGuide: (encounter_id: string, round: number, target_id: string | null, question = '') =>
    requestJson<{text: string; choice: string | null}>('/api/combat/guide', {
      method: 'POST', body: JSON.stringify({ encounter_id, round, target_id, question }),
    }),
  getCombatState: () => requestJson<CombatStateDTO>('/api/combat'),
  performCombatAction: (req: CombatActionRequest) =>
    requestJson<CombatActionResponse>('/api/combat/action', {
      method: 'POST',
      body: JSON.stringify(req),
    }),
  performCompanionCombatAction: (
    companion_id: string,
    action_type: 'attack' | 'heal' | 'defend' | 'class_skill' | 'revive_player',
    target_id?: string | null,
    revive_method?: 'potion' | 'help',
  ) =>
    requestJson<CombatActionResponse>('/api/combat/companion-action', {
      method: 'POST',
      body: JSON.stringify({ companion_id, action_type, revive_method, target_id: target_id ?? null }),
    }),
  moveCombat: (x: number, y: number, actor_id = 'player') =>
    requestJson<CombatActionResponse>('/api/combat/move', {
      method: 'POST',
      body: JSON.stringify({ x, y, actor_id }),
    }),
  endCombatTurn: () =>
    requestJson<CombatActionResponse>('/api/combat/end-turn', { method: 'POST' }),
  rollDeathSave: () =>
    requestJson<CombatActionResponse>('/api/combat/death-save', { method: 'POST' }),
  getNpcPage: (npcId: string) =>
    requestJson<NpcPageStateDTO>(`/api/npcs/${encodeURIComponent(npcId)}`),
  streamNpcTalk: (
    npcId: string,
    message: string,
    onEvent: (ev: SceneSseEvent) => void,
    signal?: AbortSignal,
  ) =>
    consumeSseStream(
      `/api/npcs/${encodeURIComponent(npcId)}/talk`,
      { message },
      onEvent,
      signal,
    ),
  pickpocketNpc: (npcId: string, item_id: string) =>
    requestJson<PickpocketResponse>(`/api/npcs/${encodeURIComponent(npcId)}/pickpocket`, {
      method: 'POST',
      body: JSON.stringify({ item_id }),
    }),
  recruitNpc: (npcId: string) =>
    requestJson<NpcPartyActionResponse>(`/api/npcs/${encodeURIComponent(npcId)}/recruit`, {
      method: 'POST',
    }),
  dismissNpc: (npcId: string) =>
    requestJson<NpcPartyActionResponse>(`/api/npcs/${encodeURIComponent(npcId)}/dismiss`, {
      method: 'POST',
    }),
  getTownState: () => requestJson<TownStateDTO>('/api/town'),
  buyShopItem: (shopId: string, item_id: string) =>
    requestJson<TownActionResponse>(`/api/town/shops/${encodeURIComponent(shopId)}/buy`, {
      method: 'POST',
      body: JSON.stringify({ item_id }),
    }),
  sellShopItem: (shopId: string, item_id: string) =>
    requestJson<TownActionResponse>(`/api/town/shops/${encodeURIComponent(shopId)}/sell`, {
      method: 'POST',
      body: JSON.stringify({ item_id }),
    }),
  haggleShop: (shopId: string, skill: 'Persuasion' | 'Deception' | 'Intimidation') =>
    requestJson<TownActionResponse>(`/api/town/shops/${encodeURIComponent(shopId)}/haggle`, {
      method: 'POST',
      body: JSON.stringify({ skill }),
    }),
  requestMediationQuest: () =>
    requestJson<TownActionResponse>('/api/town/board/mediation', { method: 'POST' }),
  aiRefreshBoard: () =>
    requestJson<TownActionResponse>('/api/town/board/ai-refresh', { method: 'POST' }),
  dispatchPatrol: (location: 'forest_edge' | 'old_bridge') =>
    requestJson<TownActionResponse>('/api/town/patrol/' + location, { method: 'POST' }),
  acceptBoardQuest: (questId: string) =>
    requestJson<TownActionResponse>(`/api/town/board/${encodeURIComponent(questId)}/accept`, {
      method: 'POST',
    }),
  completeBoardQuest: (questId: string, ending: 'claim' | 'donate' = 'claim') =>
    requestJson<TownActionResponse>(`/api/town/board/${encodeURIComponent(questId)}/complete?ending=${ending}`, {
      method: 'POST',
    }),
  getTravelState: () => requestJson<TravelStateDTO>('/api/travel'),
  moveTravel: (direction: string, event_id = '', choice = 'pass') =>
    requestJson<TravelMoveResponse>('/api/travel/move', {
      method: 'POST',
      body: JSON.stringify({ direction, event_id, choice }),
    }),
  getRestPreview: () => requestJson<RestPreviewDTO>('/api/rest/preview'),
  forage: () => requestJson<RestActionResponse>('/api/rest/forage', { method: 'POST' }),
  cook: (first: string, second: string) =>
    requestJson<RestActionResponse>('/api/rest/cook?' + new URLSearchParams({first, second}), { method: 'POST' }),
  takeShortRest: (watch = '') => requestJson<RestActionResponse>('/api/rest/short?watch_id=' + encodeURIComponent(watch), { method: 'POST' }),
  takeLongRest: (watch = '') => requestJson<RestActionResponse>('/api/rest/long?watch_id=' + encodeURIComponent(watch), { method: 'POST' }),
  startCampTalk: (companion_id: string) =>
    requestJson<CampTalkResponse>('/api/rest/camp-talk', {
      method: 'POST',
      body: JSON.stringify({ companion_id }),
    }),
  respondCampTalk: (companion_id: string, response_type: 'comfort' | 'agree' | 'neutral' | 'disagree') =>
    requestJson<CampRespondResponse>('/api/rest/camp-respond', {
      method: 'POST',
      body: JSON.stringify({ companion_id, response_type }),
    }),
  getLlmSettings: () => requestJson<LlmSettingsDTO>('/api/settings/llm'),
  updateLlmSettings: (req: UpdateLlmSettingsRequest) =>
    requestJson<LlmSettingsDTO>('/api/settings/llm', {
      method: 'PUT',
      body: JSON.stringify(req),
    }),
  testLlmConnection: () =>
    requestJson<TestLlmResponse>('/api/settings/llm/test', { method: 'POST' }),
  runLlmConsole: (req: LlmConsoleRequest) =>
    requestJson<LlmConsoleResponse>('/api/settings/llm/console', {
      method: 'POST',
      body: JSON.stringify(req),
    }),
  runDebugCheck: (req: DebugCheckRequest) =>
    requestJson<DebugCheckResponse>('/api/debug/check', {
      method: 'POST',
      body: JSON.stringify(req),
    }),
  getPrisonState: () => requestJson<PrisonStateDTO>('/api/prison'),
  servePrisonTime: () =>
    requestJson<PrisonActionResponse>('/api/prison/serve', { method: 'POST' }),
  attemptLockpickEscape: () =>
    requestJson<PrisonActionResponse>('/api/prison/lockpick', { method: 'POST' }),
  attemptCaptiveEscape: () =>
    requestJson<PrisonActionResponse>('/api/prison/escape', { method: 'POST' }),
  rerollCaptiveEscape: () =>
    requestJson<PrisonActionResponse>('/api/prison/escape/reroll', { method: 'POST' }),
  persuadeGuards: () =>
    requestJson<PrisonActionResponse>('/api/prison/guard-persuade', { method: 'POST' }),
  payBounty: () =>
    requestJson<PrisonActionResponse>('/api/prison/pay-bounty', { method: 'POST' }),
  getLevelUpStatus: () => requestJson<LevelUpStatusDTO>('/api/levelup'),
  applyLevelUpChoice: (req: LevelUpChoiceRequest) =>
    requestJson<LevelUpChoiceResponse>('/api/levelup/apply', {
      method: 'POST',
      body: JSON.stringify(req),
    }),
  learnLevelUpSpell: (spell_id: string, is_cantrip = false) =>
    requestJson<LevelUpChoiceResponse>('/api/levelup/learn-spell', {
      method: 'POST',
      body: JSON.stringify({ spell_id, is_cantrip }),
    }),
  swapLevelUpSpell: (forget_spell_id: string, learn_spell_id: string) =>
    requestJson<LevelUpChoiceResponse>('/api/levelup/swap-spell', {
      method: 'POST',
      body: JSON.stringify({ forget_spell_id, learn_spell_id }),
    }),
};
