"""
api/serializers.py — Clean display serializers converting engine dicts into UI-ready DTOs.

Rules enforced:
- Unified G / S / C currency formatting everywhere (never 'GP').
- Never leak raw catalog IDs ('town_riverside', 'innkeeper_mira') to UI labels.
- Never render 'None' for missing background.
"""

import datetime
import json
import os
from typing import Any, Dict, List, Optional, Tuple

from rules import CLASS_PRIORITY, bardic_die, inspired_die, resolve_spell, spell_action_cost, spell_target_mode
import character_creator
import check_manager
import combat_manager
import dungeon_manager
from dungeon import calendar_events as calendar
import paths
import state_manager
from api.activity import activity_lock
from state.gear_preview import comparison
from state.continuity import open_goals, recent_events
from state.social import advise_scene, memories, relief_advice
from dungeon.road import encounter
from api.schemas import (
    ActionEconomyDTO,
    BattlemapDTO,
    BattlemapEntityDTO,
    BattlemapPropDTO,
    BattlemapReachableTileDTO,
    BattlemapSurfaceTileDTO,
    CampDialogueDTO,
    WorldMapDTO,
    BackgroundOptionDTO,
    CampaignToneOptionDTO,
    CharacterPreviewRequest,
    CharacterPreviewResponse,
    CheckBonusOptionDTO,
    CheckRollerOptionDTO,
    ChoiceCheckPreviewDTO,
    ChronicleChapterDTO,
    ClassOptionDTO,
    CodexClueDTO,
    CodexNpcDTO,
    CombatAllyDTO,
    CombatAttackModifiersDTO,
    CombatClassAbilityDTO,
    CombatConditionDTO,
    CombatConsumableDTO,
    CombatDefeatDTO,
    CombatEnemyDTO,
    CombatRollDetailDTO,
    CombatRoundSummaryDTO,
    CombatSpellOptionDTO,
    CombatStateDTO,
    CombatVictoryDTO,
    CombatWeaponOptionDTO,
    CompanionBondPerkDTO,
    CreationCatalogResponse,
    CurrencyDTO,
    DeathSaveRollDTO,
    DeathSaveStateDTO,
    DrawerAbilityDTO,
    DrawerCharacterDTO,
    DrawerClassResourceDTO,
    DrawerCodexDTO,
    DrawerInventoryDTO,
    DrawerItemDTO,
    DrawerPartyDTO,
    DrawerQuestDTO,
    DrawerQuestsDTO,
    DrawerSpellDTO,
    DrawerSpellsDTO,
    FactionRepDTO,
    FeatOptionDTO,
    FightingStyleOptionDTO,
    GameSessionDTO,
    LevelUpSpellOptionDTO,
    LevelUpStatOptionDTO,
    LevelUpStatusDTO,
    NarrativeEntryDTO,
    NoticeBoardCardDTO,
    NpcDetailDTO,
    NpcPageStateDTO,
    PartyCompanionDTO,
    CompanionAttackDTO,
    CompanionEquippedSlotDTO,
    CompanionGiveableItemDTO,
    PendingCheckResultDTO,
    PendingNarrationDTO,
    PendingStateExtractionDTO,
    PickpocketTargetItemDTO,
    PointBuyMetaDTO,
    PrisonConfiscatedItemDTO,
    PrisonPendingRerollDTO,
    PrisonStateDTO,
    QuestObjectiveDTO,
    RaceOptionDTO,
    RestCampCompanionDTO,
    RestOptionDTO,
    RestPreviewDTO,
    SaveSummaryDTO,
    SceneChoiceDTO,
    SceneNpcSummaryDTO,
    SceneStateDTO,
    SellableItemDTO,
    ShellContextFlagsDTO,
    ShellPlayerDTO,
    ShopDTO,
    ShopItemDTO,
    SkillChoiceOptionDTO,
    SkillSelectionMetaDTO,
    SpellCreationMetaDTO,
    SpellOptionDTO,
    SpellSlotLevelDTO,
    StatBreakdownDTO,
    SubclassOptionDTO,
    TownStateDTO,
    TravelExitDTO,
    TravelStateDTO,
    TurnOrderChipDTO,
    VisitedAreaDTO,
)

RACE_LABELS_TH: Dict[str, str] = {
    "human": "มนุษย์",
    "elf": "เอลฟ์",
    "dwarf": "คนแคระ",
    "halfling": "ฮาล์ฟลิง",
    "tiefling": "ทีฟลิง",
    "half_orc": "ฮาล์ฟออร์ค",
    "dragonborn": "ดราก้อนบอร์น",
}

CLASS_LABELS_TH: Dict[str, str] = {
    "fighter": "นักรบ",
    "wizard": "จอมเวท",
    "rogue": "จอมโจร",
    "cleric": "นักบวช",
    "bard": "กวี",
    "paladin": "พาลาดิน",
    "barbarian": "คนเถื่อน",
    "warlock": "วอร์ล็อก",
    "druid": "ดรูอิด",
    "sorcerer": "ซอร์เซอเรอร์",
    "ranger": "เรนเจอร์",
    "monk": "นักพรต",
}

COMBAT_LOCK_REASON_TH = "ใช้งานไม่ได้ขณะต่อสู้"
CAPTIVE_LOCK_REASON_TH = "ใช้งานไม่ได้ขณะถูกขัง"


def _norm_key(val: Any) -> str:
    if not val:
        return ""
    return str(val).strip().lower().replace("-", "_").replace(" ", "_")


def format_gsc(gp: int, sp: int = 0, cp: int = 0, compact_zero_sub: bool = True) -> str:
    """Format currency strictly using unified G / S / C notation (no GP/SP/CP)."""
    parts = []
    if gp > 0 or (sp == 0 and cp == 0):
        parts.append(f"{gp} G")
    if sp > 0 or (not compact_zero_sub and (gp > 0 or cp > 0)):
        if sp > 0:
            parts.append(f"{sp} S")
    if cp > 0:
        parts.append(f"{cp} C")
    return " ".join(parts) if parts else "0 G"


def serialize_currency(player: Optional[Dict[str, Any]]) -> CurrencyDTO:
    if not isinstance(player, dict):
        return CurrencyDTO(gp=0, sp=0, cp=0, text="0 G")
    # Use the transaction rules (including legacy gold) without mutating a GET caller.
    purse = player.copy()
    if isinstance(player.get("currency"), dict):
        purse["currency"] = player["currency"].copy()
    coins = state_manager._ensure_currency(purse)
    gp, sp, cp = (int(coins[key] or 0) for key in ("gp", "sp", "cp"))
    return CurrencyDTO(gp=gp, sp=sp, cp=cp, text=format_gsc(gp, sp, cp))


def format_relative_save_time(mtime_epoch: float, now: Optional[datetime.datetime] = None) -> str:
    """Format file modification timestamp into concise Thai relative time matching Set 1 Start page."""
    if mtime_epoch <= 0:
        return ""
    dt = datetime.datetime.fromtimestamp(mtime_epoch)
    ref = now or datetime.datetime.now()
    day_diff = (ref.date() - dt.date()).days
    hm = dt.strftime("%H:%M")
    if day_diff <= 0:
        return f"บันทึกล่าสุด วันนี้ {hm}"
    if day_diff == 1:
        return f"เมื่อวาน {hm}"
    return f"{day_diff} วันก่อน"


def compute_room_service_flags(room: Optional[Dict[str, Any]]) -> Dict[str, bool]:
    """Check whether current room provides shops and/or a notice board (town services)."""
    if not isinstance(room, dict):
        return {"has_shops": False, "has_notice_board": False, "can_access_town_services": False}
    has_shops = bool(room.get("shops"))
    room_id = str(room.get("id") or "")
    npcs = room.get("npcs") or []
    has_board = bool(
        room_id in ("town_riverside", "tavern", "drunken_dragon_tavern")
        or room.get("notice_board") is not None
        or "innkeeper_mira" in npcs
    )
    is_town = (room.get("type") == "town") or has_shops or has_board
    return {
        "has_shops": has_shops,
        "has_notice_board": has_board,
        "can_access_town_services": bool(is_town and (has_shops or has_board)),
    }


def serialize_save_summary(
    name: str,
    player: Dict[str, Any],
    world: Optional[Dict[str, Any]],
    mtime_epoch: float = 0.0,
) -> SaveSummaryDTO:
    level = int(player.get("level", 1) or 1)
    race_raw = str(player.get("race") or "")
    cls_raw = str(player.get("class") or player.get("class_name") or "")
    race_th = RACE_LABELS_TH.get(_norm_key(race_raw), race_raw)
    cls_th = CLASS_LABELS_TH.get(_norm_key(cls_raw), cls_raw)
    sub_name = str(player.get("subclass_name") or "")

    room = dungeon_manager.get_current_room(world) if isinstance(world, dict) else None
    loc_name = (
        room.get("name")
        if isinstance(room, dict) and room.get("name")
        else str((world or {}).get("current_location") or "Unknown").replace("_", " ").title()
    )

    gt = (world or {}).get("game_time") if isinstance(world, dict) else {}
    if not isinstance(gt, dict):
        gt = {}
    day = int(gt.get("day", 1) or 1)
    period = str(gt.get("period", "morning") or "morning")
    period_th = state_manager.PERIOD_LABELS_TH.get(period, period)

    hp_dict = player.get("hp") if isinstance(player.get("hp"), dict) else {}
    hp_cur = int(hp_dict.get("current", 10) or 0)
    hp_max = int(hp_dict.get("max", 10) or 10)
    ac = int(player.get("ac", 10) or 10)

    pending = (world or {}).get("pending_narration") if isinstance(world, dict) else None
    has_pending = isinstance(pending, dict) and bool(
        pending.get("user_input") or pending.get("roll_result") or pending.get("round_result")
    )

    summary_parts = [f"Lv.{level}"]
    if race_th:
        summary_parts.append(race_th)
    if cls_th:
        summary_parts.append(cls_th)
    char_part = " ".join(summary_parts)
    summary_line = f"{char_part} · {loc_name} · วันที่ {day}"

    return SaveSummaryDTO(
        name=str(player.get("name") or name),
        level=level,
        race_name=race_raw,
        race_th=race_th,
        class_name=cls_raw,
        class_th=cls_th,
        subclass_name=sub_name,
        summary_line=summary_line,
        location_name=loc_name,
        day=day,
        period_th=period_th,
        hp_current=hp_cur,
        hp_max=hp_max,
        ac=ac,
        currency=serialize_currency(player),
        saved_at_epoch=mtime_epoch,
        saved_at_label=format_relative_save_time(mtime_epoch),
        has_pending_narration=has_pending,
        pending_narration_status=state_manager.PENDING_NARRATION_STATUS_TEXT if has_pending else None,
    )


def serialize_game_session(
    character_name: Optional[str],
    player: Optional[Dict[str, Any]],
    world: Optional[Dict[str, Any]],
) -> GameSessionDTO:
    if not character_name or not isinstance(player, dict) or not isinstance(world, dict):
        return GameSessionDTO(active=False)

    level = int(player.get("level", 1) or 1)
    race_raw = str(player.get("race") or "")
    cls_raw = str(player.get("class") or player.get("class_name") or "")
    race_th = RACE_LABELS_TH.get(_norm_key(race_raw), race_raw)
    cls_th = CLASS_LABELS_TH.get(_norm_key(cls_raw), cls_raw)
    sub_name = str(player.get("subclass_name") or "")
    bg_name = character_creator.resolve_character_background(player)

    hp_dict = player.get("hp") if isinstance(player.get("hp"), dict) else {}
    hp_cur = int(hp_dict.get("current", 10) or 0)
    hp_max = int(hp_dict.get("max", 10) or 10)
    hp_temp = int(hp_dict.get("temp", 0) or 0)
    ac = int(player.get("ac", 10) or 10)
    xp_cur = int(player.get("xp_current", 0) or 0)
    xp_next = state_manager.LEVEL_THRESHOLDS.get(level + 1)

    spells_flag = state_manager.has_spells(player)

    room = dungeon_manager.get_current_room(world) or {}
    loc_name = room.get("name") or str(world.get("current_location") or "").replace("_", " ").title()
    room_desc = str(room.get("description") or "").strip()

    gt = world.get("game_time") if isinstance(world.get("game_time"), dict) else {}
    day = int(gt.get("day", 1) or 1)
    period = str(gt.get("period", "morning") or "morning")
    period_th = state_manager.PERIOD_LABELS_TH.get(period, period)

    svc = compute_room_service_flags(room)
    cs = world.get("combat_state")
    combat_active = isinstance(cs, dict) and cs.get("status") == "active"

    crime_st = player.get("crime_state") if isinstance(player.get("crime_state"), dict) else {}
    is_captive = (
        player.get("status") == "captive"
        or bool(crime_st.get("imprisoned"))
        or bool(world.get("is_imprisoned"))
    )
    if is_captive:
        raw_reason = str(player.get("captivity_reason") or "").strip().lower()
        if raw_reason == "crime" or bool(crime_st.get("imprisoned")) or bool(world.get("is_imprisoned")):
            captive_reason: Optional[str] = "crime"
        else:
            captive_reason = "combat"
    else:
        captive_reason = None

    bounty = max(0, int(player.get("bounty", 0) or 0))
    is_wanted = bool(player.get("is_wanted", False)) and not is_captive
    pending_lvl = (
        max(0, int(player.get("pending_level_up_choices", 0) or 0))
        + max(0, int(player.get("pending_spell_picks", 0) or 0))
        + max(0, int(player.get("pending_cantrip_picks", 0) or 0))
    )

    pending = world.get("pending_narration")
    has_pending = isinstance(pending, dict) and bool(
        pending.get("user_input") or pending.get("roll_result") or pending.get("round_result")
    )

    player_dto = ShellPlayerDTO(
        name=str(player.get("name") or character_name),
        level=level,
        race_name=race_raw,
        race_th=race_th,
        class_name=cls_raw,
        class_th=cls_th,
        subclass_name=sub_name,
        background_name=bg_name,
        hp_current=hp_cur,
        hp_max=hp_max,
        hp_temp=hp_temp,
        ac=ac,
        xp_current=xp_cur,
        xp_next=xp_next,
        currency=serialize_currency(player),
        has_spells=spells_flag,
    )

    flags_dto = ShellContextFlagsDTO(
        turn_pending=bool(world.get("pending_state_extraction") or world.get("pending_narration") or world.get("pending_check")),
        has_spells=spells_flag,
        can_access_town_services=svc["can_access_town_services"],
        has_shops=svc["has_shops"],
        has_notice_board=svc["has_notice_board"],
        is_combat_active=combat_active,
        combat_lock_reason=COMBAT_LOCK_REASON_TH if combat_active else None,
        is_captive=is_captive,
        captive_reason=captive_reason,
        captive_lock_reason=CAPTIVE_LOCK_REASON_TH if is_captive else None,
        is_wanted=is_wanted,
        bounty=bounty,
        pending_level_up_choices=pending_lvl,
        party_count=len((world.get("party") or {}).get("companions") or []),
        has_pending_narration=has_pending,
        pending_narration_status=state_manager.PENDING_NARRATION_STATUS_TEXT if has_pending else None,
    )

    w_info = dungeon_manager.get_current_weather(world)
    return GameSessionDTO(
        active=True,
        character_name=character_name,
        player=player_dto,
        location_name=loc_name,
        room_description=room_desc,
        day=day,
        period_th=period_th,
        weather=w_info["id"],
        weather_th=w_info["label_th"],
        context_flags=flags_dto,
    )


# ── Phase 2: Character Creation Serializers ─────────────────────────────────

SUBCLASS_HEADINGS_TH: Dict[str, str] = {
    "fighter": "สายย่อย (Martial Archetype)",
    "wizard": "สำนักเวท (Arcane Tradition)",
    "rogue": "สายย่อยจอมโจร (Roguish Archetype)",
    "bard": "วิทยาลัยกวี (Bard College)",
    "cleric": "นิกายศักดิ์สิทธิ์ (Divine Domain)",
    "paladin": "คำสัตย์สาบาน (Sacred Oath)",
    "barbarian": "วิถีคนเถื่อน (Primal Path)",
    "warlock": "ผู้อุปถัมภ์พันธสัญญา (Otherworldly Patron)",
    "druid": "วงเวทธรรมชาติ (Druid Circle)",
    "sorcerer": "สายเลือดเวท (Sorcerous Origin)",
    "ranger": "สายย่อยพรานป่า (Ranger Archetype)",
    "monk": "วิถีนักพรต (Monastic Tradition)",
}

ARMOR_PROF_LABELS_TH: Dict[str, str] = {
    "light": "เบา",
    "medium": "กลาง",
    "heavy": "หนัก",
    "shields": "โล่",
}


DEFAULT_CAMPAIGN_TONES: List[CampaignToneOptionDTO] = [
    CampaignToneOptionDTO(id="classic", name="แฟนตาซีคลาสสิก (Classic Fantasy)"),
    CampaignToneOptionDTO(id="grimdark", name="ดาร์กแฟนตาซี (Grimdark)"),
    CampaignToneOptionDTO(id="political", name="การเมืองและเล่ห์เหลี่ยม (Political Intrigue)"),
]

RACE_TRAIT_DESC_TH: Dict[str, str] = {
    "human": "ได้รับความชำนาญ (Proficiency) ในทักษะเพิ่มเติม 1 อย่างตามต้องการ",
    "elf": "ได้เปรียบ (Advantage) ในการทอยต้านทานการถูกเสน่ห์สะกด และเวทมนตร์ไม่สามารถทำให้หลับได้",
    "dwarf": "ได้เปรียบ (Advantage) ในการทอยต้านทานพิษ และต้านทานความเสียหายจากพิษ (Poison)",
    "halfling": "เมื่อทอยได้ 1 ในการโจมตี ทดสอบทักษะ หรือทอยป้องกัน สามารถทอยเต๋าใหม่และใช้ผลใหม่ได้",
    "tiefling": "มีความต้านทานต่อความเสียหายจากไฟ (Fire)",
    "half_orc": "เมื่อเลือดลดเหลือ 0 แต่ไม่ตายทันที จะฟื้นค้างที่ 1 HP แทน (ใช้ได้ 1 ครั้งต่อการพักยาว)",
    "dragonborn": "เลือกสายพันธุ์มังกรได้ 1 ชนิด รับความต้านทานธาตุนั้น และใช้ท่าลมหายใจมังกรได้ 1 ครั้งต่อการพักสั้น",
}

BACKGROUND_DESC_TH: Dict[str, str] = {
    "acolyte": "ผู้รับใช้วิหารและพิธีกรรมศักดิ์สิทธิ์ · อุปกรณ์: สัญลักษณ์ศักดิ์สิทธิ์, ตำราสวด, ธูปหอม, เสื้อคลุมพิธี",
    "criminal": "อดีตสายลับหรือโจรในโลกใต้ดิน · อุปกรณ์: ชะแลงงัดแงะ, เสื้อผ้าสีเข้ม, ถุงเข็มขัด",
    "entertainer": "นักแสดงและนักดนตรีพเนจร · อุปกรณ์: เครื่องดนตรี, ชุดการแสดง, ถุงเข็มขัด",
    "folk_hero": "คนธรรมดาสามัญผู้มีชะตายิ่งใหญ่ · อุปกรณ์: เครื่องมือช่าง, พลั่ว, หม้อเหล็ก, เสื้อผ้าสามัญ",
    "noble": "ชนชั้นสูงผู้สละชีวิตสะดวกสบายออกผจญภัย · อุปกรณ์: เสื้อผ้าหรู, แหวนตราประจำตระกูล, เอกสารสายเลือด, ถุงเงิน",
    "sage": "นักปราชญ์ผู้ศึกษาความลับแห่งหอสมุดและจักรวาล · อุปกรณ์: หมึก, ปากกาขนนก, มีดพก, สมุดบันทึก, เสื้อผ้าสามัญ",
    "soldier": "ทหารผ่านศึกผู้คุ้นเคยกับสนามรบและวินัย · อุปกรณ์: เครื่องหมายยศ, ของที่ระลึกจากศึก, ชุดลูกเต๋า, เสื้อผ้าสามัญ",
}

SPELL_DESC_TH: Dict[str, str] = {
    "vicious_mockery": "พ่นคำสบประมาทแฝงเวท ศัตรูรับ 1d4 ความเสียหายจิต (Psychic) และเสียเปรียบ (Disadvantage) ในการโจมตีครั้งถัดไป",
    "eldritch_blast": "ยิงลำแสงพลังลี้ลับ สร้าง 1d10 ความเสียหายพลัง (Force) (ยิง 2 ลำแสงที่ Lv.5)",
    "fire_bolt": "ขว้างลูกไฟระยะไกล สร้าง 1d10 ความเสียหายไฟ (Fire) และจุดไฟบนพื้นน้ำมันได้",
    "ray_of_frost": "ยิงลำแสงน้ำแข็ง สร้าง 1d8 ความเสียหายความเย็น (Cold) และลดความเร็วศัตรู",
    "shocking_grasp": "ปล่อยสายฟ้าช็อตเป้าหมาย สร้าง 1d8 ความเสียหายสายฟ้า (Lightning), ทำให้มึนงง และช็อตผิวน้ำได้",
    "sacred_flame": "เปลวแสงศักดิ์สิทธิ์ตกใส่เป้าหมาย ทอยต้านทาน DEX ไม่ผ่านรับ 1d8 ความเสียหายแสง (Radiant)",
    "mage_hand": "เรียกมือวิญญาณล่องหนมาหยิบจับสิ่งของหรือเปิดประตูจากระยะไกล",
    "light": "แตะวัตถุเพื่อให้เปล่งแสงสว่างรอบตัวในรัศมี 20 ฟุต",
    "minor_illusion": "สร้างภาพลวงตาเบี่ยงเบนความสนใจ ทำให้เข้าสถานะซ่อนตัว (ได้เปรียบในการโจมตีครั้งถัดไป)",
    "guidance": "[Bonus Action, สมาธิ] อวยพรสหายให้ได้โบนัส +1d4 ในการทดสอบทักษะและการเจรจา",
    "friends": "[Bonus Action, สมาธิ] เสริมเสน่ห์ชั่วคราว ได้เปรียบ (Advantage) ในการทอยบทสนทนาสาย CHA ทั้งหมด",
    "thaumaturgy": "[Bonus Action] เสียงก้องกังวานและดวงตาเรืองแสง ได้เปรียบในการทอย Intimidation และ Performance",
    "healing_word": "[Bonus Action] ฟื้นฟู HP ให้สหายในระยะสายตา 1d4 + โบนัสเวท",
    "cure_wounds": "สัมผัสสหายเพื่อฟื้นฟู HP 1d8 + โบนัสเวท",
    "magic_missile": "ยิงศรเวท 3 ดอก โดนเป้าหมายแน่นอน (ดอกละ 1d4+1 ความเสียหาย Force; +1 ดอกต่อระดับอัปคาสต์)",
    "shield_spell": "[Reaction] สร้างเกราะเวทล่องหน เพิ่ม +5 AC นาน 2 รอบ",
    "shield": "[Reaction] สร้างเกราะเวทล่องหน เพิ่ม +5 AC นาน 2 รอบ",
    "detect_magic": "รับรู้การมีอยู่ของพลังเวทมนตร์รอบตัวในรัศมี 30 ฟุต",
    "bless": "[สมาธิ] อวยพรทั้งปาร์ตี้ เพิ่ม +1d4 ให้ทุกการทอยโจมตีและทอยป้องกันนาน 5 รอบ",
    "divine_favor": "[Bonus Action, สมาธิ] เคลือบอาวุธด้วยแสงศักดิ์สิทธิ์ สร้างความเสียหายแสงเพิ่ม +1d4",
    "thunderous_smite": "[Bonus Action] ฟาดอาวุธพร้อมเสียงฟ้าร้อง สร้าง 2d6 Thunder และทอย STR ไม่ผ่านจะล้ม (Prone)",
    "hex": "[Bonus Action, สมาธิ] สาปศัตรู สร้าง 1d6 Necrotic และโจมตีเป้าหมายนั้นได้ดาเมจเพิ่ม +1d6 Necrotic",
    "hellish_rebuke": "[Reaction] โต้กลับด้วยเปลวเพลิงนรก 2d10 ความเสียหายไฟ (ทอย DEX ลดครึ่งหนึ่ง)",
    "armor_of_agathys": "คลุมกายด้วยเกราะน้ำแข็ง รับ +5 HP ชั่วคราว (+5 ต่อระดับอัปคาสต์), +1 AC และสะท้อนความเย็น 5",
    "arms_of_hadar": "[หมู่] หนวดเงามืดพุ่งโจมตีศัตรูรอบตัว 2d6 Necrotic และทำให้มึนงง (Dazed)",
    "burning_hands": "[หมู่] พ่นเปลวไฟแผดเผาศัตรูทั้งหมดด้านหน้า 3d6 ความเสียหายไฟ (ทอย DEX ลดครึ่งหนึ่ง)",
    "inflict_wounds": "สัมผัสโจมตีระยะประชิด สร้างความเสียหายมืด (Necrotic) รุนแรงถึง 3d10",
    "sleep": "ทำให้เป้าหมายหลับใหล 2 รอบ ข้ามเทิร์น เมื่อโจมตีโดนจากระยะไม่เกิน 5 ฟุตจะติดคริติคอล",
    "thunderwave": "[หมู่] ปล่อยคลื่นกระแทกเสียงฟ้าร้อง 2d8 Thunder (ทอย CON ไม่ผ่านจะล้ม Prone)",
    "guiding_bolt": "ยิงลำแสงศักดิ์สิทธิ์ 4d6 Radiant และทำให้การโจมตีครั้งถัดไปใส่เป้าหมายได้เปรียบ (Advantage)",
    "charm_person": "[สมาธิ] พยายามสะกดใจมนุษย์ ทอย WIS ไม่ผ่านจะติดเสน่ห์และมึนงงนาน 3 รอบ",
    "shield_of_faith": "[Bonus Action, สมาธิ] ห้อมล้อมสหายด้วยม่านแสงศักดิ์สิทธิ์ เพิ่ม +2 AC นาน 5 รอบ",
    "command": "ออกคำสั่งสั้นหนึ่งคำ บังคับเป้าหมายทอย WIS ไม่ผ่านต้องล้มหมอบ (Prone) นาน 2 รอบ",
    "speak_with_animals": "[Bonus Action] สื่อสารกับสัตว์ในฉากได้เพื่อสืบหาเบาะแสและความลับ",
    "speak_with_dead": "ปลุกวิญญาณของศพให้ตอบคำถามเกี่ยวกับชีวิต ผู้สังหาร หรือสมบัติที่ซ่อนอยู่",
    "detect_thoughts": "[Bonus Action, สมาธิ] อ่านความคิดผิวเผินของ NPC ได้เปรียบในการทอย Insight และบทสนทนา",
    "disguise_self": "แปลงโฉมรูปลักษณ์ เสียง และเสื้อผ้า ได้เปรียบในการทอย Deception",
    "hunters_mark": "[Bonus Action, สมาธิ] หมายหัวเหยื่อ ทุกการโจมตีด้วยอาวุธสร้างความเสียหายเพิ่ม +1d6",
    "entangle": "[หมู่, สมาธิ] เถาวัลย์พุ่งขึ้นรัดตรึงศัตรู 1d6 Bludgeoning ทำให้ติดสถานะ Restrained (โจมตีใส่ได้เปรียบ)",
    "scorching_ray": "ยิงลำแสงไฟ 3 เส้น (ทอยโจมตีแยกกัน เส้นละ 2d6 ความเสียหายไฟ)",
    "misty_step": "[Bonus Action] วาร์ปผ่านหมอกสีเงินไปยังพื้นที่สูง (+2 โจมตีไกล และ +2 AC)",
    "shatter": "[หมู่] ระเบิดคลื่นเสียงกัมปนาท 3d8 Thunder (ทอย CON ลดครึ่งหนึ่ง)",
    "hold_person": "[สมาธิ] ทำให้ศัตรูเป็นอัมพาต (Held) ข้ามเทิร์น เมื่อโจมตีโดนจากระยะไม่เกิน 5 ฟุตจะติดคริติคอล",
    "spiritual_weapon": "[Bonus Action] สร้างอาวุธวิญญาณลอยโจมตีศัตรู 1d8+3 Force",
    "invisibility": "[สมาธิ] ล่องหน! ได้เปรียบในการโจมตีครั้งถัดไป และศัตรูเสียเปรียบเมื่อโจมตีคุณ",
    "mirror_image": "สร้างร่างแยกมายา 3 ร่าง เพิ่ม +3 AC นาน 3 รอบโดยไม่ต้องใช้สมาธิ",
    "prayer_of_healing": "[รักษาหมู่] ฟื้นฟู HP ให้สหายสูงสุด 6 คน 2d8 + โบนัสเวท",
    "fireball": "[หมู่ Lv.3] ระเบิดลูกไฟขนาดใหญ่ สร้าง 8d6 ความเสียหายไฟแก่ศัตรูทั้งหมด",
    "lightning_bolt": "[หมู่ Lv.3] ยิงสายฟ้าเป็นเส้นตรง สร้าง 8d6 ความเสียหายสายฟ้าแก่ศัตรูทั้งหมด",
    "spirit_guardians": "[หมู่ Lv.3, สมาธิ] อัญเชิญวิญญาณทูตสวรรค์ สร้าง 3d8 Radiant และลดความเร็วศัตรูทั้งหมด",
    "haste": "[Lv.3, สมาธิ] เร่งความเร็ว เพิ่ม +2 AC และรับ Action พิเศษเพิ่มอีก 1 ครั้งต่อเทิร์น",
    "mass_healing_word": "[Bonus Action, รักษาหมู่] ฟื้นฟู HP 1d4+4 ให้คุณและสหายทั้งหมดพร้อมกัน",
    "remove_curse": "สัมผัสเพื่อลบล้างคำสาปทั้งหมดที่ติดอยู่กับสิ่งมีชีวิตหรือไอเทม",
    "lesser_restoration": "[Bonus Action] ฟื้นฟู 1d6+3 HP พร้อมรักษาพิษหรือสถานะผิดปกติ",
    "silence": "[หมู่, สมาธิ] สร้างโดมแห่งความเงียบ ทำให้ศัตรูสายเวทติดสถานะ Dazed (2d4 Thunder)",
    "magic_weapon": "[Bonus Action, สมาธิ] เสริมพลังเวทให้อาวุธ เพิ่ม +1d4 ดาเมจและ +1 AC",
    "revivify": "ฟื้นพลังชีวิตให้สหายที่ล้มลงหรือบาดเจ็บสาหัส (3d8+4 HP)",
    "hypnotic_pattern": "[หมู่ Lv.3, สมาธิ] แสงสีหมุนวนทำให้ศัตรูที่ทอย WIS ไม่ผ่านติดสถานะมึนงงหมดสติ (Stunned)",
    "hunger_of_hadar": "[หมู่ Lv.3, สมาธิ] เปิดประตูสู่ความมืดแห่งอวกาศ สร้าง 4d6 Cold และลดความเร็วศัตรูทั้งหมด",
    "counterspell": "[Reaction] ขัดขวางเวทศัตรูและสร้างเกราะป้องกัน +4 AC นาน 2 รอบ",
}


ABILITY_INFO_TH: Dict[str, tuple[str, str]] = {
    "STR": ("พละกำลัง", "ใช้โจมตีอาวุธระยะประชิด, ผลักศัตรู (Shove) และทักษะ Athletics"),
    "DEX": ("ความคล่องแคล่ว", "ใช้เพิ่ม AC, ลำดับเทิร์น (Initiative), อาวุธเบา/ธนู, ซ่อนตัว และล้วงกระเป๋า"),
    "CON": ("ความอึด", "ใช้คำนวณ HP สูงสุด, รักษาสมาธิเวท (Concentration) และต้านทานพิษ/ความเหนื่อยล้า"),
    "INT": ("สติปัญญา", "ใช้สืบสวน หาเบาะแส ความรู้เวทมนตร์ ประวัติศาสตร์ และเป็นค่าพลังเวทของ Wizard"),
    "WIS": ("ปัญญาญาณ", "ใช้สังเกตกับดัก (Perception), อ่านใจ (Insight), เอาตัวรอด และเป็นค่าพลังเวทของ Cleric/Druid/Ranger"),
    "CHA": ("เสน่ห์", "ใช้เจรจา โน้มน้าว หลอกลวง ข่มขู่ ต่อรองราคา และเป็นค่าพลังเวทของ Bard/Paladin/Sorcerer/Warlock"),
}

SKILL_INFO_TH: Dict[str, tuple[str, str, str]] = {
    "Acrobatics": ("DEX", "กายกรรม", "ทรงตัว กระโดดหลบสิ่งกีดขวาง และต้านทานการถูกผลักล้ม"),
    "Animal Handling": ("WIS", "ดูแลสัตว์", "ปลอบสัตว์ให้สงบ ควบคุมสัตว์พาหนะ และอ่านท่าทีสัตว์ป่า"),
    "Arcana": ("INT", "เวทมนตร์ศาสตร์", "วิเคราะห์คาถา อักขระโบราณ สัญลักษณ์เวท และตรวจสอบไอเทมต้องคำสาป"),
    "Athletics": ("STR", "กรีฑา", "ปีนป่าย ว่ายน้ำ พังประตู และใช้ผลักศัตรู (Shove) ในการต่อสู้"),
    "Deception": ("CHA", "หลอกลวง", "โกหก ปั้นเรื่อง ปลอมตัว และเบี่ยงเบนความสนใจในบทสนทนา"),
    "History": ("INT", "ประวัติศาสตร์", "จดจำตำนาน อาณาจักร เหตุการณ์ในอดีต และตระกูลสำคัญ"),
    "Insight": ("WIS", "อ่านใจ", "จับพิรุธ อ่านเจตนาและอารมณ์ที่ซ่อนอยู่ของ NPC ระหว่างคุย"),
    "Intimidation": ("CHA", "ข่มขู่", "กดดัน ขู่ขวัญคู่สนทนาหรือศัตรูให้ยอมจำนนหรือเปิดเผยข้อมูล"),
    "Investigation": ("INT", "สืบสวน", "ตรวจหาช่องลับ เบาะแส กลไกกับดัก และเชื่อมโยงหลักฐาน"),
    "Medicine": ("WIS", "การแพทย์", "ปฐมพยาบาล ประเมินบาดแผล โรคภัย และตรวจหาสาเหตุการตาย"),
    "Nature": ("INT", "ธรรมชาติวิทยา", "รู้จักพืชสมุนไพร สัตว์ประหลาด ภูมิอากาศ และระบบนิเวศ"),
    "Perception": ("WIS", "การสังเกต", "มองเห็นหรือได้ยินศัตรูที่ซ่อนตัว กับดัก และสิ่งผิดปกติรอบฉาก"),
    "Performance": ("CHA", "การแสดง", "ร้องเพลง เล่นดนตรี เล่าเรื่อง และดึงดูดความสนใจผู้คน"),
    "Persuasion": ("CHA", "โน้มน้าว", "เจรจาต่อรองราคา เกลี้ยกล่อม NPC ขอลดความขัดแย้ง และเกลี้ยกล่อมยาม"),
    "Religion": ("INT", "ศาสนา", "เข้าใจพิธีกรรม เทพเจ้า ลัทธิ และสิ่งมีชีวิตอันเดดหรือปีศาจ"),
    "Sleight of Hand": ("DEX", "มือไว", "ล้วงกระเป๋า สะเดาะกุญแจหนีคุก และซ่อนของชิ้นเล็กไม่ให้ถูกจับได้"),
    "Stealth": ("DEX", "ลอบเร้น", "ย่องเงียบ ซ่อนตัวจากศัตรู หลบหนียาม และเปิดฉากโจมตีจากเงามืด"),
    "Survival": ("WIS", "เอาตัวรอด", "แกะรอย หาเส้นทางในป่า หาเสบียง และทำอาหารรอบกองไฟ"),
}


def format_class_display(cls_raw: str) -> str:
    """Format class name strictly per UI_SPEC §9.11: '{class_th} ({class_en})' e.g. 'นักรบ (Fighter)'."""
    raw = str(cls_raw or "").strip()
    if not raw:
        return ""
    cls_th = CLASS_LABELS_TH.get(_norm_key(raw), raw)
    if cls_th and cls_th != raw:
        return f"{cls_th} ({raw})"
    return raw


def format_race_display(race_raw: str) -> str:
    raw = str(race_raw or "").strip()
    if not raw:
        return ""
    race_th = RACE_LABELS_TH.get(_norm_key(raw), raw)
    if race_th and race_th != raw:
        return f"{race_th} ({raw})"
    return raw


def _format_armor_prof_th(profs: List[str]) -> str:
    if not profs:
        return "ไม่ใส่เกราะ"
    return ", ".join(ARMOR_PROF_LABELS_TH.get(str(p).lower(), str(p)) for p in profs)


def _format_mod(mod: int) -> str:
    if mod >= 0:
        return f"+{mod}"
    return str(mod)


def _item_display_name(item_id: str, item_catalog: Dict[str, Any]) -> str:
    entry = item_catalog.get(item_id)
    if isinstance(entry, dict) and entry.get("name"):
        return str(entry["name"])
    return item_id.replace("_", " ").title()


def build_ac_breakdown(
    class_id: str,
    final_stats: Dict[str, int],
    fighting_style: Optional[str] = None,
) -> str:
    """Build human-readable AC derivation matching character_creator.compute_ac()."""
    classes = character_creator._load_catalog("classes_catalog.json")
    item_catalog = character_creator._load_catalog("item_catalog.json")
    norm_cls = _norm_key(class_id)
    cls = classes.get(norm_cls, {})
    starting_gear = cls.get("starting_equipment", [])

    dex_mod = character_creator.get_modifier(final_stats.get("DEX", 10))
    con_mod = character_creator.get_modifier(final_stats.get("CON", 10))
    wis_mod = character_creator.get_modifier(final_stats.get("WIS", 10))

    parts: List[str] = []
    has_armor = False

    if "chain_mail" in starting_gear:
        parts.append(f"{_item_display_name('chain_mail', item_catalog)} 16")
        has_armor = True
    elif "scale_mail" in starting_gear:
        parts.append(f"{_item_display_name('scale_mail', item_catalog)} 14")
        has_armor = True
    elif "studded_leather" in starting_gear:
        parts.append(f"{_item_display_name('studded_leather', item_catalog)} 12 + DEX {_format_mod(dex_mod)}")
        has_armor = True
    elif "leather_armor" in starting_gear:
        parts.append(f"{_item_display_name('leather_armor', item_catalog)} 11 + DEX {_format_mod(dex_mod)}")
        has_armor = True
    elif norm_cls == "barbarian":
        parts.append(f"Unarmored Defense 10 + DEX {_format_mod(dex_mod)} + CON +{max(0, con_mod)}")
    elif norm_cls == "monk":
        parts.append(f"Unarmored Defense 10 + DEX {_format_mod(dex_mod)} + WIS +{max(0, wis_mod)}")
    elif norm_cls == "sorcerer":
        parts.append(f"Draconic Resilience 13 + DEX {_format_mod(dex_mod)}")
    else:
        parts.append(f"พื้นฐาน 10 + DEX {_format_mod(dex_mod)}")

    if "shield" in starting_gear:
        parts.append("โล่ +2")

    norm_fs = _norm_key(fighting_style)
    if norm_fs == "defence" and has_armor:
        fs_meta = character_creator.get_fighting_style_info(norm_cls, norm_fs)
        fs_name = fs_meta["name"] if fs_meta else "Defence"
        parts.append(f"{fs_name} +1")

    return " + ".join(parts)


def _spell_dto(
    spell_id: str,
    spell_catalog: Dict[str, Any],
    is_subclass_bonus: bool = False,
) -> SpellOptionDTO:
    sp = spell_catalog.get(spell_id) or {}
    return SpellOptionDTO(
        id=spell_id,
        name=str(sp.get("name") or spell_id.replace("_", " ").title()),
        level=int(sp.get("level", 0) or 0),
        type=str(sp.get("type") or ""),
        description=SPELL_DESC_TH.get(spell_id, str(sp.get("description") or "")),
        is_subclass_bonus=is_subclass_bonus,
    )


def build_spell_creation_meta(
    class_id: str,
    subclass_id: Optional[str] = None,
) -> SpellCreationMetaDTO:
    """
    Build spell creation rules per D6:
    - Level 1 spells are read-only from classes_catalog level_1_spells_known (+ subclass bonus_spells).
    - Cantrips use cap min(cantrips_known, len(cantrip_pool)) so Druid/Sorcerer never deadlock.
    """
    classes = character_creator._load_catalog("classes_catalog.json")
    spell_catalog = character_creator._load_catalog("spell_catalog.json")
    norm_cls = _norm_key(class_id)
    cls = classes.get(norm_cls, {})
    cls_name = str(cls.get("name") or class_id)

    has_spellcasting = bool(cls.get("spellcasting"))
    sub_id = _norm_key(subclass_id) or _norm_key(cls.get("default_subclass"))
    subclasses = cls.get("subclasses") or {}
    sub_info = subclasses.get(sub_id, {}) if sub_id else {}
    bonus_spells = [str(s) for s in (sub_info.get("bonus_spells") or [])]

    if not has_spellcasting and not bonus_spells:
        return SpellCreationMetaDTO(has_spells=False)

    # Collect cantrip pool from spell_catalog class tag + catalog defaults
    cantrip_ids: List[str] = []
    seen_cantrips = set()

    def _add_cantrip(sid: str) -> None:
        if sid in seen_cantrips:
            return
        sp = spell_catalog.get(sid)
        if isinstance(sp, dict) and int(sp.get("level", 1) or 0) == 0:
            seen_cantrips.add(sid)
            cantrip_ids.append(sid)

    for sid in cls.get("default_cantrips") or []:
        _add_cantrip(str(sid))
    for sid in cls.get("level_1_spells_known") or []:
        _add_cantrip(str(sid))
    for sid, sp in spell_catalog.items():
        if not isinstance(sp, dict) or int(sp.get("level", 1) or 0) != 0:
            continue
        cls_tags = [str(c).strip().lower() for c in (sp.get("class") or [])]
        if norm_cls in cls_tags or cls_name.lower() in cls_tags:
            _add_cantrip(sid)

    cantrips_known_cat = int(cls.get("cantrips_known") or 0)
    choose_count = min(cantrips_known_cat, len(cantrip_ids)) if cantrips_known_cat > 0 else 0

    default_cantrips: List[str] = []
    for sid in list(cls.get("default_cantrips") or []) + list(cls.get("level_1_spells_known") or []) + cantrip_ids:
        if sid in seen_cantrips and sid not in default_cantrips:
            default_cantrips.append(sid)
        if len(default_cantrips) >= choose_count:
            break

    # Collect read-only Level 1+ spells from class defaults + subclass bonus spells
    lv1_options: List[SpellOptionDTO] = []
    seen_lv1 = set()
    for sid in cls.get("level_1_spells_known") or []:
        sp = spell_catalog.get(sid)
        if isinstance(sp, dict) and int(sp.get("level", 0) or 0) >= 1 and sid not in seen_lv1:
            seen_lv1.add(sid)
            lv1_options.append(_spell_dto(sid, spell_catalog, is_subclass_bonus=False))
    for sid in bonus_spells:
        if sid not in seen_lv1:
            sp = spell_catalog.get(sid)
            if isinstance(sp, dict):
                seen_lv1.add(sid)
                lv1_options.append(_spell_dto(sid, spell_catalog, is_subclass_bonus=True))

    slots_lv1 = cls.get("spell_slots_level_1") or {}
    lv1_slots_max = int((slots_lv1.get("1") or {}).get("max", 0) or 0)

    return SpellCreationMetaDTO(
        has_spells=bool(cantrip_ids or lv1_options or lv1_slots_max > 0),
        cantrips_known_catalog=cantrips_known_cat,
        cantrip_choose_count=choose_count,
        cantrip_options=[_spell_dto(sid, spell_catalog) for sid in cantrip_ids],
        default_cantrips=default_cantrips,
        level1_spells_readonly=lv1_options,
        level1_slots_max=lv1_slots_max,
    )


def validate_cantrip_selection(
    spell_meta: SpellCreationMetaDTO,
    chosen_cantrips: List[str],
) -> tuple[bool, Optional[str]]:
    if not spell_meta.has_spells or spell_meta.cantrip_choose_count <= 0:
        return True, None
    allowed = {c.id for c in spell_meta.cantrip_options}
    seen = set()
    for sid in chosen_cantrips:
        if sid in seen:
            return False, f"เลือก Cantrip '{sid}' ซ้ำกันไม่ได้"
        seen.add(sid)
        if sid not in allowed:
            return False, f"Cantrip '{sid}' ไม่อยู่ในรายการของคลาสนี้"
    if len(chosen_cantrips) != spell_meta.cantrip_choose_count:
        return (
            False,
            f"กรุณาเลือก Cantrip ให้ครบ {spell_meta.cantrip_choose_count} บท (เลือกไว้ {len(chosen_cantrips)})",
        )
    return True, None


def build_creation_catalog() -> CreationCatalogResponse:
    races_cat = character_creator._load_catalog("races_catalog.json")
    classes_cat = character_creator._load_catalog("classes_catalog.json")
    bgs_list = character_creator.get_available_backgrounds()

    races: List[RaceOptionDTO] = []
    for race_id, rdata in races_cat.items():
        if not isinstance(rdata, dict):
            continue
        rname = str(rdata.get("name") or race_id.replace("_", " ").title())
        races.append(
            RaceOptionDTO(
                id=race_id,
                name=rname,
                label_th=RACE_LABELS_TH.get(_norm_key(race_id), rname),
                display_label=format_race_display(rname),
                stat_bonuses={k: int(v) for k, v in (rdata.get("stat_bonuses") or {}).items()},
                trait=str(rdata.get("trait") or ""),
                trait_description=RACE_TRAIT_DESC_TH.get(
                    race_id, str(rdata.get("trait_description") or "")
                ),
                speed=int(rdata.get("speed", 30) or 30),
                size=str(rdata.get("size") or "Medium"),
            )
        )

    backgrounds: List[BackgroundOptionDTO] = []
    for bg in bgs_list:
        sg = int(bg.get("starting_gold", 0) or 0)
        start_cur = CurrencyDTO(gp=sg, sp=5, cp=30, text=format_gsc(sg, 5, 30))
        backgrounds.append(
            BackgroundOptionDTO(
                id=bg["id"],
                name=bg["name"],
                skill_proficiencies=list(bg.get("skill_proficiencies") or []),
                background_hook=str(bg.get("background_hook") or ""),
                starting_gold=sg,
                starting_gold_text=start_cur.text,
                starting_currency=start_cur,
                equipment_note=BACKGROUND_DESC_TH.get(
                    bg["id"], str(bg.get("equipment_note") or "")
                ),
            )
        )

    classes: List[ClassOptionDTO] = []
    for cls_id, cdata in classes_cat.items():
        if not isinstance(cdata, dict):
            continue
        cname = str(cdata.get("name") or cls_id.replace("_", " ").title())
        default_sub = cdata.get("default_subclass")
        subs: List[SubclassOptionDTO] = []
        for sub_id, sdata in (cdata.get("subclasses") or {}).items():
            if not isinstance(sdata, dict):
                continue
            subs.append(
                SubclassOptionDTO(
                    id=sub_id,
                    name=str(sdata.get("name") or sub_id.replace("_", " ").title()),
                    description=str(sdata.get("description") or ""),
                    bonus_spells=[str(s) for s in (sdata.get("bonus_spells") or [])],
                )
            )
        fs_list = [
            FightingStyleOptionDTO(**fs)
            for fs in character_creator.get_class_fighting_styles(cls_id)
        ]
        default_fs: Optional[str] = None
        if fs_list:
            if cls_id in ("fighter", "paladin"):
                default_fs = "dueling" if any(f.id == "dueling" for f in fs_list) else fs_list[0].id
            elif cls_id == "ranger":
                default_fs = "archery" if any(f.id == "archery" for f in fs_list) else fs_list[0].id
            else:
                default_fs = fs_list[0].id

        spell_meta = build_spell_creation_meta(cls_id, default_sub)
        armor_profs = [str(a) for a in (cdata.get("armor_proficiencies") or [])]

        classes.append(
            ClassOptionDTO(
                id=cls_id,
                name=cname,
                label_th=CLASS_LABELS_TH.get(_norm_key(cls_id), cname),
                display_label=format_class_display(cname),
                hit_die=int(cdata.get("hit_die", 8) or 8),
                primary_stat=str(cdata.get("primary_stat") or "STR"),
                proficient_saves=[str(s) for s in (cdata.get("proficient_saves") or [])],
                armor_proficiencies=armor_profs,
                armor_proficiencies_th=_format_armor_prof_th(armor_profs),
                weapon_proficiencies=[str(w) for w in (cdata.get("weapon_proficiencies") or [])],
                proficient_skills_choose=int(cdata.get("proficient_skills_choose", 2) or 2),
                proficient_skills_options=[str(s) for s in (cdata.get("proficient_skills_options") or [])],
                subclass_heading=SUBCLASS_HEADINGS_TH.get(cls_id, "สายย่อย"),
                default_subclass=default_sub,
                subclasses=subs,
                fighting_styles=fs_list,
                default_fighting_style=default_fs,
                level_1_feature=str(cdata.get("level_1_feature") or ""),
                spellcasting=bool(cdata.get("spellcasting")),
                cantrips_known_catalog=spell_meta.cantrips_known_catalog,
                cantrip_choose_count=spell_meta.cantrip_choose_count,
                cantrip_options=spell_meta.cantrip_options,
                default_cantrips=spell_meta.default_cantrips,
                level1_spells_readonly=spell_meta.level1_spells_readonly,
                recommended_priority=list(CLASS_PRIORITY.get(cls_id, character_creator.STAT_NAMES)),
            )
        )

    pb_meta = PointBuyMetaDTO(
        budget=character_creator.POINT_BUY_BUDGET,
        min_stat=8,
        max_stat=15,
        costs={str(k): int(v) for k, v in character_creator.POINT_BUY_COST.items()},
        stat_names=list(character_creator.STAT_NAMES),
    )

    return CreationCatalogResponse(
        races=races,
        backgrounds=backgrounds,
        classes=classes,
        point_buy=pb_meta,
        campaign_tones=DEFAULT_CAMPAIGN_TONES,
    )


def build_character_preview(req: CharacterPreviewRequest) -> CharacterPreviewResponse:
    """Compute live character preview strictly via character_creator rules (no LLM, no JS math)."""
    races_cat = character_creator._load_catalog("races_catalog.json")
    classes_cat = character_creator._load_catalog("classes_catalog.json")
    bgs_cat = character_creator._load_catalog("backgrounds_catalog.json")
    item_catalog = character_creator._load_catalog("item_catalog.json")

    race_id = _norm_key(req.race_id)
    class_id = _norm_key(req.class_id)
    bg_id = _norm_key(req.background_id)

    race_data = races_cat.get(race_id) if race_id else None
    cls_data = classes_cat.get(class_id) if class_id else None
    bg_data = bgs_cat.get(bg_id) if bg_id else None

    speed: Optional[int] = int(race_data.get("speed", 30)) if isinstance(race_data, dict) else None
    race_display = format_race_display(race_data.get("name", "")) if isinstance(race_data, dict) else ""
    bg_name = str(bg_data.get("name", "")) if isinstance(bg_data, dict) else ""
    if isinstance(bg_data, dict):
        starting_gold = int(bg_data.get("starting_gold", 0) or 0)
        starting_currency = CurrencyDTO(
            gp=starting_gold,
            sp=5,
            cp=30,
            text=format_gsc(starting_gold, 5, 30),
        )
    else:
        starting_currency = CurrencyDTO(gp=0, sp=0, cp=0, text="0 G")

    # Normalize base stats safely
    raw_stats = req.base_stats if isinstance(req.base_stats, dict) else {}
    base_stats: Dict[str, int] = {
        s: int(raw_stats.get(s, 8)) for s in character_creator.STAT_NAMES
    }
    pb_valid, pb_err = character_creator.validate_point_buy(base_stats)
    pb_spent = sum(character_creator.POINT_BUY_COST.get(base_stats[s], 0) for s in character_creator.STAT_NAMES)
    pb_remaining = character_creator.POINT_BUY_BUDGET - pb_spent

    racial_bonuses = (race_data.get("stat_bonuses") or {}) if isinstance(race_data, dict) else {}
    stat_rows: List[StatBreakdownDTO] = []
    final_stats: Dict[str, int] = {}
    for s in character_creator.STAT_NAMES:
        base_v = base_stats[s]
        bonus_v = int(racial_bonuses.get(s, 0) or 0)
        final_v = base_v + bonus_v
        final_stats[s] = final_v
        mod = character_creator.get_modifier(final_v)
        ab_label, ab_desc = ABILITY_INFO_TH.get(s, ("", ""))
        stat_rows.append(
            StatBreakdownDTO(
                stat=s,
                base=base_v,
                cost=character_creator.POINT_BUY_COST.get(base_v, 0),
                racial_bonus=bonus_v,
                final=final_v,
                modifier=mod,
                modifier_text=_format_mod(mod),
                label_th=ab_label,
                description_th=ab_desc,
            )
        )

    # Step 1 (no class selected yet): omit class/HP/AC
    if not isinstance(cls_data, dict):
        return CharacterPreviewResponse(
            has_class=False,
            race_display=race_display,
            class_display="",
            subclass_name="",
            background_name=bg_name,
            speed=speed,
            hp_max=None,
            ac=None,
            ac_breakdown="",
            proficiency_bonus=character_creator.PROFICIENCY_BY_LEVEL[1],
            starting_currency=starting_currency,
            point_buy_spent=pb_spent,
            point_buy_remaining=pb_remaining,
            point_buy_valid=pb_valid,
            point_buy_error=pb_err,
            stats=stat_rows,
            skill_options=None,
            skills_valid=True,
            skills_error=None,
            spell_options=None,
            cantrips_valid=True,
            cantrips_error=None,
            fighting_style_info=None,
            starting_equipment_names=[],
        )

    cls_name = str(cls_data.get("name") or class_id)
    class_display = format_class_display(cls_name)
    sub_id = _norm_key(req.subclass_id) or _norm_key(cls_data.get("default_subclass"))
    sub_info = (cls_data.get("subclasses") or {}).get(sub_id, {}) if sub_id else {}
    subclass_name = str(sub_info.get("name") or "")

    # Fighting style info (only if class has fighting styles)
    fs_meta_raw = None
    fs_id = _norm_key(req.fighting_style_id) if req.fighting_style_id else None
    cls_styles = character_creator.get_class_fighting_styles(class_id)
    if cls_styles:
        if not fs_id:
            if class_id in ("fighter", "paladin"):
                fs_id = "dueling"
            elif class_id == "ranger":
                fs_id = "archery"
            else:
                fs_id = cls_styles[0]["id"]
        fs_meta_raw = character_creator.get_fighting_style_info(class_id, fs_id)
    fs_dto = FightingStyleOptionDTO(**fs_meta_raw) if fs_meta_raw else None

    # Skill options & validation
    skill_meta_raw = character_creator.get_skill_selection_options(class_id, bg_id)
    enriched_skill_opts: List[SkillChoiceOptionDTO] = []
    for o in skill_meta_raw["options"]:
        sk_ab, sk_label_th, sk_desc_th = SKILL_INFO_TH.get(o["skill"], ("", "", ""))
        enriched_skill_opts.append(
            SkillChoiceOptionDTO(
                **o,
                ability=sk_ab,
                label_th=sk_label_th,
                description_th=sk_desc_th,
            )
        )
    skill_opts_dto = SkillSelectionMetaDTO(
        choose_count=skill_meta_raw["choose_count"],
        background_name=skill_meta_raw["background_name"],
        background_skills=skill_meta_raw["background_skills"],
        options=enriched_skill_opts,
        default_chosen_skills=skill_meta_raw["default_chosen_skills"],
    )
    if req.chosen_skills is not None:
        skills_valid, skills_error = character_creator.validate_skill_selection(
            class_id, bg_id, req.chosen_skills
        )
    else:
        skills_valid, skills_error = True, None

    # Spell options & cantrip validation
    spell_opts_dto = build_spell_creation_meta(class_id, sub_id)
    if req.chosen_cantrips is not None:
        cantrips_valid, cantrips_error = validate_cantrip_selection(spell_opts_dto, req.chosen_cantrips)
    else:
        cantrips_valid, cantrips_error = True, None

    # Derive exact HP / AC through character_creator.derive_stats
    preview_sheet = character_creator.derive_stats(
        name=(req.name or "Preview").strip() or "Preview",
        race_id=race_id or "human",
        class_id=class_id,
        background_id=bg_id or "folk_hero",
        base_stats=base_stats,
        campaign_tone="classic",
        subclass=sub_id or None,
        fighting_style=fs_id,
        chosen_skills=None,
        chosen_spells=None,
        strict_skills=False,
    )
    ac_breakdown = build_ac_breakdown(class_id, final_stats, fs_id)
    eq_names = [
        _item_display_name(iid, item_catalog)
        for iid in (cls_data.get("starting_equipment") or [])
    ]

    return CharacterPreviewResponse(
        has_class=True,
        race_display=race_display,
        class_display=class_display,
        subclass_name=subclass_name,
        background_name=bg_name,
        speed=speed,
        hp_max=int(preview_sheet["hp"]["max"]),
        ac=int(preview_sheet["ac"]),
        ac_breakdown=ac_breakdown,
        proficiency_bonus=int(preview_sheet["proficiency_bonus"]),
        starting_currency=starting_currency,
        point_buy_spent=pb_spent,
        point_buy_remaining=pb_remaining,
        point_buy_valid=pb_valid,
        point_buy_error=pb_err,
        stats=stat_rows,
        skill_options=skill_opts_dto,
        skills_valid=skills_valid,
        skills_error=skills_error,
        spell_options=spell_opts_dto,
        cantrips_valid=cantrips_valid,
        cantrips_error=cantrips_error,
        fighting_style_info=fs_dto,
        starting_equipment_names=eq_names,
    )


# ── Phase 3: Main Scene, RollModal, and 4-Tab Drawer Serializers ────────────

LOCATION_TYPE_LABELS_TH: Dict[str, str] = {
    "town": "เมือง",
    "wilderness": "ป่า / กลางแจ้ง",
    "dungeon": "ดันเจี้ยน",
}

CURSE_LOCK_REASON_TH = "ถอดและทิ้งไม่ได้ เพราะถูกสาปไว้"
COMBAT_USE_ITEM_REASON_TH = "ใช้ได้ที่เมนูไอเทมในการต่อสู้"
COMBAT_ONLY_SPELL_REASON_TH = "ใช้ในการต่อสู้"
SUGGESTIONS_EMPTY_NOTICE_TH = "ไม่มีตัวเลือกแนะนำ พิมพ์เองได้"

ITEM_DESC_TH: Dict[str, str] = {
    "trail_rations": "อาหารแห้งสำหรับ 1–2 คนต่อมื้อ ใช้เมื่อเปลี่ยนช่วงเวลาหรือพักยาวนอกเมือง",
    "rations": "เสบียงสำหรับ 1–2 คนต่อมื้อ ใช้เมื่อเปลี่ยนช่วงเวลาหรือพักยาวนอกเมือง",
    "healing_potion": "ขวดยาของเหลวสีแดง ช่วยฟื้นฟู HP เมื่อดื่ม",
    "greater_healing_potion": "ยารักษาสูตรเข้มข้น ฟื้นฟู HP ได้มากกว่าปกติ",
    "cloak_of_protection": "ผ้าคลุมระยิบระยับที่ช่วยเบี่ยงเบนอันตราย (+1 AC และทอยป้องกัน)",
    "longsword": "ดาบยาวเหล็กกล้ามาตรฐาน สมดุลดี",
    "greataxe": "ขวานศึกสองมือขนาดมหึมา ฟันทะลุเกราะได้อย่างรุนแรง",
    "greatsword": "ดาบใหญ่สองมือยอดนิยมของนักรบแนวหน้า",
    "warhammer": "ค้อนศึกเหล็กกล้า ออกแบบมาเพื่อทุบทำลายเกราะ",
    "rapier": "ดาบแทงเรียวยาวคล่องตัว เหมาะกับนักสู้สายว่องไว (Finesse)",
    "shortsword": "ดาบสั้นที่รวดเร็วและสมดุล (Finesse)",
    "dagger": "มีดสั้นเหมาะสำหรับโจมตีระยะประชิดหรือขว้าง (Finesse)",
    "dart": "ลูกดอกเหล็กปลายแหลมน้ำหนักเบาสำหรับโจมตีระยะไกล",
    "leather_armor": "เกราะหนังฟอกอ่อน น้ำหนักเบา คล่องตัวสูง",
    "studded_leather": "เกราะหนังหนาเสริมหมุดเหล็ก ป้องกันได้ดีขึ้น",
    "chain_mail": "เกราะโซ่เหล็กถักทอ ป้องกันการโจมตีได้อย่างมั่นคง",
    "scale_mail": "เกราะเกล็ดเหล็กซ้อนทับบนฐานหนัง แข็งแรงและยืดหยุ่น",
    "shield": "โล่ไม้หรือโล่เหล็ก ช่วยเพิ่ม +2 AC",
    "torch": "คบเพลิงจุดได้นาน 1 ชั่วโมง ส่องสว่างรัศมี 20 ฟุต",
    "rope": "เชือกป่านยาว 50 ฟุต อเนกประสงค์สำหรับปีนป่ายและมัดสิ่งของ",
    "thieves_tools": "ชุดเครื่องมือสะเดาะกุญแจและงัดแงะสำหรับจอมโจร (+2 Sleight of Hand)",
    "lute": "เครื่องดนตรีสายฝีมือประณีตคู่ใจกวี",
    "component_pouch": "ถุงเข็มขัดบรรจุวัตถุดิบสำหรับร่ายเวทมนตร์",
    "mace": "คทาเหล็กติดแฉก อาวุธประจำกายของนักบวช",
    "handaxe": "ขวานมือน้ำหนักเบา เหมาะทั้งตัดไม้และต่อสู้ระยะประชิด",
    "quarterstaff": "พลองไม้เรียบง่ายคู่ใจนักเดินทางและจอมเวท",
    "shortbow": "ธนูสั้นโค้ง เหมาะสำหรับล่าสัตว์และยิงระยะไกล",
    "quiver": "กระบอกหนังใส่ลูกธนูจำนวน 20 ดอก",
    "spellbook": "ตำราหนังจดบันทึกสูตรคาถาและอักขระเวท",
    "holy_symbol": "ตราศักดิ์สิทธิ์สำหรับส่งผ่านพลังเวทสายเทพ",
    "cursed_ring_of_burden": "แหวนต้องคำสาปที่หนักอึ้ง ลดทอนพลังป้องกันของผู้สวมใส่",
    "cursed_berserker_axe": "ขวานต้องคำสาปแห่งความคลั่งที่ปฏิเสธจะหลุดจากมือผู้ถือ",
    "raw_food": "วัตถุดิบอาหารสด เน่าเสียใน 5 วันหากไม่ปรุงหรือกิน",
    "raw_meat": "เนื้อสัตว์สด เน่าเสียใน 5 วันหากไม่ปรุงหรือกิน",
    "wild_vegetables": "พืชหัว ผักป่า และเห็ดสด เน่าเสียใน 5 วันหากไม่ปรุง",
    "rotten_food": "อาหารเน่าเสีย หากนำไปทำอาหารต้องทอย CON DC 13 กันพิษ",
    "hearty_stew": "เลี้ยงทั้งทีมได้ 1 มื้อ ใช้ก่อนเสบียงแห้งเมื่ออยู่นอกเมือง",
    "herbs": "สมุนไพรแห้งกลิ่นหอม ใช้ปรุงยาและรักษาอาการบาดเจ็บ",
    "antitoxin": "ยาขวดเล็กช่วยรักษาสถานะติดพิษ (Poisoned)",
    "potion_of_invisibility": "ยาทำให้ล่องหนนาน 10 รอบ หรือจนกว่าจะโจมตี",
    "potion_of_speed": "น้ำยาเร่งปฏิกิริยา เพิ่ม +2 AC และความว่องไว",
    "boots_of_elvenkind": "รองเท้าหนังนุ่มช่วยซ่อนเสียงฝีเท้าอย่างหมดจด",
    "ring_of_protection": "แหวนเงินเวทมนตร์ เพิ่ม +1 AC และ +1 ทอยป้องกันทั้งหมด",
    "silvered_dagger": "มีดสั้นเคลือบเงินบริสุทธิ์ มีประสิทธิภาพต่ออสูรเหนือธรรมชาติ",
    "silvered_longsword": "ดาบยาวเคลือบเงินวาววับ ฟันทะลุหนังสัตว์ประหลาดเหนือธรรมชาติได้",
}

_NPC_CATALOG_CACHE: Optional[Dict[str, Any]] = None


def _load_npc_catalog() -> Dict[str, Any]:
    global _NPC_CATALOG_CACHE
    if _NPC_CATALOG_CACHE is None:
        npc_path = os.path.join(paths.CATALOG_DIR, "npc_catalog.json")
        if os.path.isfile(npc_path):
            try:
                with open(npc_path, "r", encoding="utf-8") as fh:
                    _NPC_CATALOG_CACHE = json.load(fh)
            except Exception:
                _NPC_CATALOG_CACHE = {}
        else:
            _NPC_CATALOG_CACHE = {}
    return _NPC_CATALOG_CACHE


def is_spell_castable_out_of_combat(spell: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
    """
    D17: Classify out-of-combat castable spells strictly from spell metadata:
    type in ('heal', 'buff', 'utility') AND target_type not an enemy target.
    """
    if not isinstance(spell, dict):
        return False, COMBAT_ONLY_SPELL_REASON_TH
    s_type = str(spell.get("type") or "").strip().lower()
    target_type = str(spell.get("target_type") or "").strip().lower()
    if s_type in ("heal", "buff", "utility") and target_type not in (
        "single_enemy",
        "aoe_enemies",
        "enemy",
    ):
        return True, None
    return False, COMBAT_ONLY_SPELL_REASON_TH


def build_nat_badge(critical: bool, fumble: bool) -> Optional[str]:
    """D11: Special label wording for natural 20 / natural 1 skill checks."""
    if critical:
        return "Natural 20 · ผ่านอัตโนมัติ"
    if fumble:
        return "Natural 1 · พลาดอัตโนมัติ"
    return None


def _resolve_race_speed(player: Dict[str, Any]) -> int:
    return combat_manager.player_speed_ft(player)


def _build_check_preview_dto(
    check_spec: Dict[str, Any],
    player: Dict[str, Any],
) -> ChoiceCheckPreviewDTO:
    skill_id = str(check_spec.get("skill") or "")
    skill_name = str(check_spec.get("skill_name") or skill_id.replace("_", " ").title())
    _, label_th, _ = SKILL_INFO_TH.get(skill_name, ("", check_spec.get("skill_thai", ""), ""))
    stat = str(check_spec.get("stat") or "STR")
    dc = int(check_spec.get("dc", 13) or 13)
    mod = int(check_spec.get("modifier", 0) or 0)
    prof = int(check_spec.get("proficiency", 0) or 0)
    total_mod = int(check_spec.get("total_modifier", mod + prof) or 0)

    cond_set = {
        (c.get("condition") or c.get("name")) if isinstance(c, dict) else str(c)
        for c in (player.get("active_conditions") or [])
    }
    is_social = (stat == "CHA") or (
        skill_name.lower()
        in ("persuasion", "deception", "intimidation", "performance", "insight", "animal handling")
    )
    has_adv = is_social and any(
        sc in cond_set for sc in ("friends_advantage", "thaumaturgy", "detect_thoughts", "disguised")
    )
    chance = int(state_manager.calculate_check_success_chance(total_mod, dc, has_advantage=has_adv))

    return ChoiceCheckPreviewDTO(
        skill=skill_id,
        skill_name=skill_name,
        skill_label_th=label_th or skill_name,
        stat=stat,
        difficulty=str(check_spec.get("difficulty") or "medium"),
        dc=dc,
        modifier=mod,
        proficiency=prof,
        total_modifier=total_mod,
        chance_pct=chance,
        has_advantage=has_adv,
        dc_adjustment=int(check_spec.get("dc_adjustment", 0) or 0),
        dc_adjustment_reason=check_spec.get("dc_adjustment_reason"),
    )


def get_available_check_bonuses(
    player: Dict[str, Any],
    check_spec: Optional[Dict[str, Any]],
) -> List[CheckBonusOptionDTO]:
    """Return ONLY optional check buffs that the character genuinely possesses."""
    options: List[CheckBonusOptionDTO] = []
    if not isinstance(player, dict) or not isinstance(check_spec, dict):
        return options

    known = {str(s).strip().lower() for s in (player.get("known_spells") or [])}
    conds = {
        (c.get("condition") or c.get("name")) if isinstance(c, dict) else str(c)
        for c in (player.get("active_conditions") or [])
    }
    if "guidance" in known or "guidance" in conds:
        options.append(
            CheckBonusOptionDTO(
                id="guidance",
                label="Guidance (+1d4) · ไม่จำกัด",
                description="บวกเต๋า 1d4 จากคาถา Guidance (Cantrip ไม่เสียสล็อตเวท)",
                kind="bonus_dice",
                value="1d4",
            )
        )

    bi = player.get("bardic_inspiration") or (player.get("class_resources") or {}).get("bardic_inspiration")
    bi_cur = int(bi.get("current", 0) or 0) if isinstance(bi, dict) else 0
    bi_max = int(bi.get("max", 0) or 0) if isinstance(bi, dict) else 0
    if bi_cur > 0 or "bardic_inspired" in conds:
        lvl = int(player.get("level", 1) or 1)
        recharge_th = "ฟื้นเมื่อพักสั้น/ยาว" if lvl >= 5 else "ฟื้นเมื่อพักยาว"
        die = inspired_die(player)
        bi_label = (
            f"Bardic Inspiration (+{die}) · เหลือ {bi_cur}/{bi_max}"
            if bi_max > 0
            else f"Bardic Inspiration (+{die})"
        )
        options.append(
            CheckBonusOptionDTO(
                id="bardic_inspiration",
                label=bi_label,
                description=f"บวกเต๋า {die} จากแรงบันดาลใจกวี ({recharge_th})",
                kind="bonus_dice",
                value=die,
                remaining=bi_cur if bi_max > 0 else None,
                max_charges=bi_max if bi_max > 0 else None,
            )
        )

    stat = str(check_spec.get("stat") or "")
    sk_low = str(check_spec.get("skill_name") or check_spec.get("skill") or "").lower()
    is_social = (stat == "CHA") or (
        sk_low in ("persuasion", "deception", "intimidation", "performance", "insight", "animal handling")
    )
    if is_social and any(
        sc in conds or sc in known
        for sc in ("friends_advantage", "friends", "thaumaturgy", "detect_thoughts", "disguised", "disguise_self")
    ):
        options.append(
            CheckBonusOptionDTO(
                id="social_advantage",
                label="ได้เปรียบ (Advantage · ทอย 2 เลือกสูง)",
                description="จากผลเวทมนตร์สายบทสนทนาที่ตัวละครมี",
                kind="advantage",
                value="true",
            )
        )

    return options


def get_check_roller_options(
    player: Dict[str, Any],
    world: Dict[str, Any],
    check_spec: Optional[Dict[str, Any]],
    player_chance_pct: int,
    player_total_modifier: int,
) -> List[CheckRollerOptionDTO]:
    """Who can roll this check: the player plus each active party companion (with their own odds)."""
    if not isinstance(check_spec, dict) or not isinstance(world, dict):
        return []
    companions = (world.get("party") or {}).get("companions") or []
    if not companions:
        return []
    options = [
        CheckRollerOptionDTO(
            id="player",
            name=str(player.get("name") or "ผู้เล่น"),
            class_name=str(player.get("class_name") or player.get("class") or ""),
            modifier=int(check_spec.get("modifier", 0) or 0),
            proficiency=int(check_spec.get("proficiency", 0) or 0),
            total_modifier=player_total_modifier,
            chance_pct=player_chance_pct,
            is_player=True,
        )
    ]
    skill_id = str(check_spec.get("skill") or check_spec.get("skill_name") or "")
    stat = str(check_spec.get("stat") or "STR")
    dc = int(check_spec.get("dc", 13) or 13)
    for comp in companions:
        if not isinstance(comp, dict) or not comp.get("id"):
            continue
        rec = state_manager.get_companion_record(world, str(comp["id"]))
        if not rec or not isinstance(rec.get("stats"), dict) or (rec.get("hp") or {}).get("current", 1) <= 0:
            continue
        m = state_manager.companion_check_modifiers(rec, skill_id, stat, int(player.get("level", 1) or 1))
        options.append(
            CheckRollerOptionDTO(
                id=str(comp["id"]),
                name=str(rec.get("name") or comp["id"]),
                class_name=state_manager.companion_class_key(rec).title(),
                modifier=m["modifier"],
                proficiency=m["proficiency"],
                total_modifier=m["total_modifier"],
                chance_pct=int(state_manager.calculate_check_success_chance(m["total_modifier"], dc)),
                note_th=f"บัพ Guidance (+1d4) หรือ Bardic Inspiration (+{inspired_die(player)}) จากตัวคุณให้สหายได้",
            )
        )
    return options if len(options) > 1 else []


def serialize_scene_choices(
    raw_suggestions: List[str],
    player: Dict[str, Any],
) -> List[SceneChoiceDTO]:
    choices: List[SceneChoiceDTO] = []
    for idx, text in enumerate(raw_suggestions, start=1):
        clean = str(text or "").strip()
        if not clean:
            continue
        spec = check_manager.detect_action_skill_check(clean, player_state=player)
        if spec:
            choices.append(
                SceneChoiceDTO(
                    index=idx,
                    text=clean,
                    requires_check=True,
                    check=_build_check_preview_dto(spec, player),
                )
            )
        else:
            choices.append(
                SceneChoiceDTO(
                    index=idx,
                    text=clean,
                    requires_check=False,
                    check=None,
                )
            )
    return choices


def serialize_pending_check(
    pending: Optional[Dict[str, Any]],
    player: Dict[str, Any],
) -> Optional[PendingCheckResultDTO]:
    if not isinstance(pending, dict) or not isinstance(pending.get("result"), dict):
        return None
    res = pending["result"]
    insp_cur = state_manager.get_inspiration(player)
    insp_max = int(player.get("max_inspiration", state_manager.MAX_INSPIRATION) or state_manager.MAX_INSPIRATION)
    rerolled = bool(pending.get("rerolled", False))
    can_reroll = (not rerolled) and (insp_cur > 0) and (not bool(res.get("success", False)))
    crit = bool(res.get("critical", False))
    fumble = bool(res.get("fumble", False))
    return PendingCheckResultDTO(
        action=str(pending.get("action") or ""),
        roller_id=res.get("roller_id"),
        roller_name=res.get("roller_name"),
        skill=res.get("skill"),
        stat=str(res.get("stat") or "STR"),
        dc=int(res.get("dc", 10) or 10),
        roll=int(res.get("roll", 1) or 1),
        previous_roll=pending.get("previous_roll"),
        modifier=int(res.get("modifier", 0) or 0),
        proficiency=int(res.get("proficiency", 0) or 0),
        bonus=int(res.get("bonus", 0) or 0),
        bardic_bonus=int(res.get("bardic_bonus", 0) or 0),
        guidance_bonus=int(res.get("guidance_bonus", 0) or 0),
        other_bonus=int(res.get("other_bonus", 0) or 0),
        stat_total_modifier=int(res.get("modifier", 0) or 0) + int(res.get("proficiency", 0) or 0),
        dc_adjustment=int(res.get("dc_adjustment", 0) or 0),
        dc_adjustment_reason=res.get("dc_adjustment_reason"),
        total=int(res.get("total", 1) or 1),
        success=bool(res.get("success", False)),
        critical=crit,
        fumble=fumble,
        nat_badge=build_nat_badge(crit, fumble),
        can_reroll=can_reroll,
        rerolled=rerolled,
        inspiration_current=insp_cur,
        inspiration_max=insp_max,
    )


def _is_any_shop_open(room: Dict[str, Any], world: Dict[str, Any]) -> bool:
    shop_ids = room.get("shops") or []
    if not shop_ids:
        return False
    shop_cat = character_creator._load_catalog("shop_catalog.json")
    gt = world.get("game_time") if isinstance(world.get("game_time"), dict) else {}
    period = str(gt.get("period") or "morning")
    for sid in shop_ids:
        shop = shop_cat.get(sid)
        if not isinstance(shop, dict):
            continue
        open_periods = shop.get("open_periods")
        if not open_periods or period in open_periods:
            return True
    return False


def serialize_drawer_character(player: Dict[str, Any], world: Optional[Dict[str, Any]] = None) -> DrawerCharacterDTO:
    level = int(player.get("level", 1) or 1)
    stats = player.get("stats") or {}
    abilities: List[DrawerAbilityDTO] = []
    for stat_key in character_creator.STAT_NAMES:
        score = int(stats.get(stat_key, 10) or 10)
        mod = character_creator.get_modifier(score)
        label_th, desc_th = ABILITY_INFO_TH.get(stat_key, ("", ""))
        abilities.append(
            DrawerAbilityDTO(
                stat=stat_key,
                score=score,
                modifier=mod,
                modifier_text=_format_mod(mod),
                label_th=label_th,
                description_th=desc_th,
            )
        )

    hp_dict = player.get("hp") if isinstance(player.get("hp"), dict) else {}
    cond_labels: List[str] = []
    for c in player.get("active_conditions") or []:
        if isinstance(c, dict):
            cname = c.get("name") or c.get("condition")
            if cname:
                cond_labels.append(str(cname))
        elif c:
            cond_labels.append(str(c))

    fs_name = str(player.get("fighting_style_name") or "")
    if not fs_name and player.get("fighting_style"):
        fs_info = character_creator.get_fighting_style_info(
            str(player.get("class") or ""), str(player.get("fighting_style"))
        )
        fs_name = fs_info["name"] if fs_info else ""

    resource_meta: Dict[str, tuple[str, str]] = {
        "bardic_inspiration": ("Bardic Inspiration", "ฟื้นเมื่อพักสั้น/ยาว" if level >= 5 else "ฟื้นเมื่อพักยาว"),
        "second_wind": ("Second Wind", "ฟื้นเมื่อพักสั้น/ยาว"),
        "action_surge": ("Action Surge", "ฟื้นเมื่อพักสั้น/ยาว"),
        "superiority_dice": ("Superiority Dice", "ฟื้นเมื่อพักสั้น/ยาว"),
        "rage": ("Rage", "ฟื้นเมื่อพักยาว"),
        "channel_divinity": ("Channel Divinity", "ฟื้นเมื่อพักสั้น/ยาว"),
        "channel_oath": ("Channel Oath", "ฟื้นเมื่อพักสั้น/ยาว"),
        "lay_on_hands": ("Lay on Hands", "ฟื้นเมื่อพักยาว"),
        "ki_points": ("Ki Points", "ฟื้นเมื่อพักสั้น/ยาว"),
        "sorcery_points": ("Sorcery Points", "ฟื้นเมื่อพักยาว"),
    }
    class_res_dtos: List[DrawerClassResourceDTO] = []
    seen_res: set[str] = set()
    bi_top = player.get("bardic_inspiration")
    if isinstance(bi_top, dict) and int(bi_top.get("max", 0) or 0) > 0:
        lbl, rch = resource_meta["bardic_inspiration"]
        class_res_dtos.append(
            DrawerClassResourceDTO(
                id="bardic_inspiration",
                label_th=lbl,
                current=int(bi_top.get("current", 0) or 0),
                max=int(bi_top.get("max", 0) or 0),
                recharge_th=rch,
            )
        )
        seen_res.add("bardic_inspiration")
    cr_raw = player.get("class_resources") if isinstance(player.get("class_resources"), dict) else {}
    for r_id, r_val in cr_raw.items():
        if r_id in seen_res or not isinstance(r_val, dict):
            continue
        r_max = int(r_val.get("max", 0) or 0)
        if r_max <= 0:
            continue
        lbl, rch = resource_meta.get(r_id, (str(r_id).replace("_", " ").title(), ""))
        class_res_dtos.append(
            DrawerClassResourceDTO(
                id=str(r_id),
                label_th=lbl,
                current=int(r_val.get("current", 0) or 0),
                max=r_max,
                recharge_th=rch,
            )
        )
        seen_res.add(str(r_id))

    rep_map = dungeon_manager.get_faction_reputation(world)
    factions_dto = [
        FactionRepDTO(
            id=fid,
            name_th=fname,
            score=rep_map.get(fid, 0),
            standing_th=dungeon_manager.get_faction_standing_th(rep_map.get(fid, 0)),
        )
        for fid, fname in dungeon_manager.FACTIONS_META_TH.items()
    ]
    return DrawerCharacterDTO(
        name=str(player.get("name") or ""),
        level=level,
        race_display=format_race_display(str(player.get("race") or "")),
        class_display=format_class_display(str(player.get("class") or player.get("class_name") or "")),
        subclass_name=str(player.get("subclass_name") or ""),
        fighting_style_name=fs_name,
        background_name=character_creator.resolve_character_background(player),
        hp_current=int(hp_dict.get("current", 10) or 0),
        hp_max=int(hp_dict.get("max", 10) or 10),
        hp_temp=int(hp_dict.get("temp", 0) or 0),
        ac=int(player.get("ac", 10) or 10),
        xp_current=int(player.get("xp_current", 0) or 0),
        xp_next=state_manager.LEVEL_THRESHOLDS.get(level + 1),
        inspiration_current=state_manager.get_inspiration(player),
        inspiration_max=int(player.get("max_inspiration", state_manager.MAX_INSPIRATION) or state_manager.MAX_INSPIRATION),
        speed=_resolve_race_speed(player),
        proficiency_bonus=int(player.get("proficiency_bonus", 2) or 2),
        abilities=abilities,
        proficient_skills=[str(s) for s in (player.get("proficient_skills") or [])],
        active_conditions=cond_labels,
        class_resources=class_res_dtos,
        factions=factions_dto,
    )


def serialize_drawer_inventory(
    player: Dict[str, Any],
    world: Dict[str, Any],
    room: Dict[str, Any],
    combat_active: bool,
) -> DrawerInventoryDTO:
    item_cat = character_creator._load_catalog("item_catalog.json")
    gen_items = world.get("generated_items") if isinstance(world.get("generated_items"), dict) else {}
    can_sell_here = _is_any_shop_open(room, world) and not combat_active
    svc = compute_room_service_flags(room)

    items_dto: List[DrawerItemDTO] = []
    rations_total = 0

    for entry in player.get("inventory") or []:
        if not isinstance(entry, dict):
            continue
        iid = str(entry.get("item_id") or "")
        qty = int(entry.get("quantity", 1) or 1)
        if iid == "trail_rations":
            rations_total += qty

        cat_info = item_cat.get(iid) or gen_items.get(iid) or entry.get("definition") or {}
        itype = str(cat_info.get("type") or entry.get("type") or "misc")
        slot = cat_info.get("slot") or entry.get("slot")
        equipped = bool(entry.get("equipped", False))
        identified = bool(
            entry.get("identified")
            if entry.get("identified") is not None
            else cat_info.get("identified", True)
        )
        cursed = bool(
            entry.get("cursed")
            if entry.get("cursed") is not None
            else cat_info.get("cursed", False)
        )
        cannot_unequip = bool(entry.get("cannot_unequip", False))

        display_name = str(
            entry.get("name")
            if (identified and entry.get("name"))
            else (
                cat_info.get("name")
                if identified
                else entry.get("unidentified_name") or cat_info.get("unidentified_name") or "ไอเทมยังไม่ระบุตัวตน"
            )
            or iid.replace("_", " ").title()
        )
        desc = (
            ITEM_DESC_TH.get(iid, str(cat_info.get("description") or entry.get("description") or ""))
            if identified
            else str(entry.get("unidentified_description") or "ยังไม่รู้คุณสมบัติ ต้องตรวจสอบก่อน")
        )

        # Indicative base price. The selected shop applies its own multiplier.
        gain = state_manager.get_item_sell_breakdown(cat_info)
        sell_price_text = format_gsc(gain["gp"], gain["sp"], gain["cp"]) if identified else None

        can_equip = (itype in ("weapon", "wearable")) and (not equipped)
        can_unequip = equipped and (not cannot_unequip)
        is_consumable = itype in ("consumable", "food")
        can_use = is_consumable and (not combat_active)
        use_disabled_reason = COMBAT_USE_ITEM_REASON_TH if (is_consumable and combat_active) else None
        can_identify = not identified
        can_drop = not cannot_unequip
        drop_reason = CURSE_LOCK_REASON_TH if cannot_unequip else None
        curse_reason = CURSE_LOCK_REASON_TH if cannot_unequip else None

        items_dto.append(
            DrawerItemDTO(
                comparison=comparison(player, iid, cat_info, item_cat, identified=identified) if can_equip and identified else "",
                item_id=iid,
                name=display_name,
                type=itype,
                slot=str(slot) if slot else None,
                quantity=qty,
                equipped=equipped,
                identified=identified,
                cursed=cursed and identified,
                cannot_unequip=cannot_unequip,
                curse_lock_reason=curse_reason,
                description=desc,
                sell_price_text=sell_price_text,
                can_equip=can_equip,
                can_unequip=can_unequip,
                can_use=can_use,
                use_disabled_reason=use_disabled_reason,
                can_identify=can_identify,
                can_sell=can_sell_here and not (equipped or cannot_unequip or cat_info.get('cursed')),
                can_drop=can_drop,
                drop_disabled_reason=drop_reason,
            )
        )

    return DrawerInventoryDTO(
        currency=serialize_currency(player),
        rations_count=rations_total,
        items=items_dto,
        can_visit_shop=svc["has_shops"] and not combat_active,
        can_sell_here=can_sell_here,
    )


def serialize_drawer_quests(
    world: Dict[str, Any],
    room: Dict[str, Any],
    combat_active: bool,
) -> DrawerQuestsDTO:
    """D14: Display status ('active'/'completed') + objectives checklist; no pin/track."""
    svc = compute_room_service_flags(room)
    q_log = world.get("quest_log") if isinstance(world.get("quest_log"), dict) else {}
    quests: List[DrawerQuestDTO] = []

    nb_entries = (world.get("notice_board") or {}).get("entries") or []
    nb_by_id = {
        str(e.get("id")): e
        for e in nb_entries
        if isinstance(e, dict) and e.get("id")
    }

    for cat in ("main", "side"):
        for q in q_log.get(cat) or []:
            if not isinstance(q, dict):
                continue
            objs = [
                QuestObjectiveDTO(
                    description=str(o.get("description") or o.get("text") or ""),
                    done=bool(o.get("done", False)),
                )
                for o in (q.get("objectives") or [])
                if isinstance(o, dict)
            ]
            q_id = str(q.get("id") or q.get("title") or "")
            nb_ref = nb_by_id.get(q_id) or {}
            reward_parts = []
            r_gold = q.get("reward_gold")
            if not (isinstance(r_gold, (int, float)) and r_gold > 0):
                r_gold = nb_ref.get("reward_gold")
            if isinstance(r_gold, (int, float)) and r_gold > 0:
                reward_parts.append(format_gsc(int(r_gold)))
            r_xp = q.get("reward_xp")
            if not (isinstance(r_xp, (int, float)) and r_xp > 0):
                r_xp = nb_ref.get("reward_xp")
            if isinstance(r_xp, (int, float)) and r_xp > 0:
                reward_parts.append(f"{int(r_xp)} XP")
            reward_text = " · ".join(reward_parts) if reward_parts else None
            loc_id = q.get("location_id")
            loc_name = None
            if loc_id:
                loc_name = str(loc_id).replace("_", " ").title()
                target_room = dungeon_manager._get_room(str(loc_id), world)
                if isinstance(target_room, dict) and target_room.get("name"):
                    loc_name = str(target_room["name"])

            quests.append(
                DrawerQuestDTO(
                    deadline=calendar.deadline_label(q, world),
                    id=str(q.get("id") or q.get("title") or ""),
                    title=str(q.get("title") or "ภารกิจ"),
                    category=cat,
                    status=str(q.get("status") or "active"),
                    description=str(q.get("description") or ""),
                    reward_text=reward_text,
                    location_name=loc_name,
                    objectives=objs,
                )
            )

    return DrawerQuestsDTO(
        quests=quests,
        can_visit_board=svc["has_notice_board"] and not combat_active,
    )


def serialize_drawer_spells(
    player: Dict[str, Any],
    world: Dict[str, Any],
) -> DrawerSpellsDTO:
    """D17 + D18: Out-of-combat classification + available upcast slot levels."""
    has_sp = state_manager.has_spells(player)
    if not has_sp:
        return DrawerSpellsDTO(has_spells=False)

    spell_cat = state_manager.get_spell_catalog(world)
    slots_raw = player.get("spell_slots") if isinstance(player.get("spell_slots"), dict) else {}
    slots_dto: List[SpellSlotLevelDTO] = []
    available_by_lvl: Dict[int, int] = {}

    for k in sorted(slots_raw.keys(), key=lambda x: int(x) if str(x).isdigit() else 99):
        if not str(k).isdigit():
            continue
        lvl = int(k)
        s_info = slots_raw[k]
        if isinstance(s_info, dict):
            cur = int(s_info.get("current", 0) or 0)
            mx = int(s_info.get("max", 0) or 0)
            if mx > 0:
                slots_dto.append(SpellSlotLevelDTO(level=lvl, current=cur, max=mx))
                if cur > 0:
                    available_by_lvl[lvl] = cur

    cantrips: List[DrawerSpellDTO] = []
    leveled: List[DrawerSpellDTO] = []
    seen = set()

    for sid in player.get("known_spells") or []:
        if sid in seen:
            continue
        seen.add(sid)
        sp = spell_cat.get(sid) or {}
        lvl = int(sp.get("level", 0) or 0)
        castable, reason = is_spell_castable_out_of_combat(sp)
        avail_lvls = [l for l in sorted(available_by_lvl.keys()) if l >= lvl] if lvl > 0 else [0]
        if lvl > 0 and castable and not avail_lvls:
            castable = False
            reason = "สล็อตเวทหมด"

        dto = DrawerSpellDTO(
            id=str(sid),
            name=str(sp.get("name") or sid.replace("_", " ").title()),
            level=lvl,
            type=str(sp.get("type") or ""),
            target_type=str(sp.get("target_type") or ""),
            description=SPELL_DESC_TH.get(str(sid), str(sp.get("description") or "")),
            concentration=bool(sp.get("concentration", False)),
            castable_out_of_combat=castable,
            cast_disabled_reason=reason,
            available_slot_levels=avail_lvls,
        )
        if lvl == 0:
            cantrips.append(dto)
        else:
            leveled.append(dto)

    conc_id = player.get("concentration")
    conc_name = None
    if conc_id:
        conc_sp = spell_cat.get(conc_id) or {}
        conc_name = str(conc_sp.get("name") or str(conc_id).replace("_", " ").title())

    return DrawerSpellsDTO(
        has_spells=True,
        concentration_spell_id=str(conc_id) if conc_id else None,
        concentration_spell_name=conc_name,
        slots=slots_dto,
        cantrips=cantrips,
        leveled_spells=leveled,
    )


def _approval_tier_label_th(approval: int) -> str:
    if approval >= 90:
        return "คู่หูร่วมสาบาน"
    if approval >= 75:
        return "สหายรู้ใจ"
    if approval >= 60:
        return "เป็นมิตร"
    if approval >= 40:
        return "เป็นกลาง"
    return "ระแวง"


def serialize_drawer_party(player: Dict[str, Any], world: Dict[str, Any]) -> DrawerPartyDTO:
    cs = world.get("combat_state")
    combat_active = isinstance(cs, dict) and cs.get("status") == "active"
    bond_summary = state_manager.get_party_bond_bonuses(world, player)
    companions_raw = (world.get("party") or {}).get("companions") or []

    from state.journeys import story_view
    comp_dtos: List[PartyCompanionDTO] = []
    for comp in companions_raw:
        if not isinstance(comp, dict):
            continue
        cid = str(comp.get("id") or comp.get("name") or "")
        if not cid:
            continue
        app_info = state_manager.get_companion_approval(world, cid)
        approval = int(app_info.get("approval", comp.get("approval", 50)) or 0)
        approval = max(0, min(100, approval))

        hp_raw = comp.get("hp")
        if isinstance(hp_raw, dict):
            hp_cur = max(0, int(hp_raw.get("current", 10) or 0))
            hp_max = max(1, int(hp_raw.get("max", max(hp_cur, 10)) or 10))
        elif isinstance(hp_raw, (int, float)):
            hp_cur = max(0, int(hp_raw))
            hp_max = max(1, int(hp_raw))
        else:
            hp_cur, hp_max = 14, 14

        perk_raw = state_manager.get_companion_bond_perk(comp, approval)
        perk_dto = (
            CompanionBondPerkDTO(
                id=str(perk_raw.get("id") or ""),
                tier=str(perk_raw.get("tier") or ""),
                name=str(perk_raw.get("name") or ""),
                description=str(perk_raw.get("description") or ""),
            )
            if isinstance(perk_raw, dict)
            else None
        )

        gen_rec = (world.get("generated_npcs") or {}).get(cid)
        gen_rec = gen_rec if isinstance(gen_rec, dict) else {}
        role_txt = str(comp.get("role") or comp.get("class") or gen_rec.get("role") or "")
        cls_txt = str(
            comp.get("class_name") or gen_rec.get("class_name")
            or (comp.get("class") if comp.get("class_name") is None else "")
            or ""
        ).strip()
        if not cls_txt:
            from validators.entities import infer_npc_class
            cls_txt = infer_npc_class(role_txt, comp.get("name"))
        stats_src = comp.get("stats") if isinstance(comp.get("stats"), dict) else gen_rec.get("stats")
        stats_out = {
            k: int(v) for k, v in (stats_src or {}).items()
            if k in ("STR", "DEX", "CON", "INT", "WIS", "CHA") and isinstance(v, (int, float))
        }
        atk_src = comp.get("attacks") if isinstance(comp.get("attacks"), list) else gen_rec.get("attacks")
        attacks_out = [
            CompanionAttackDTO(
                name=str(a.get("name") or "Attack"),
                attack_bonus=int(a.get("attack_bonus", 0) or 0),
                damage=str(a.get("damage") or ""),
                damage_type=str(a.get("damage_type") or ""),
            )
            for a in (atk_src or []) if isinstance(a, dict)
        ]
        secret_txt = str(comp.get("secret") or gen_rec.get("secret") or "").strip()
        try:
            comp_level = int(comp.get("level") or gen_rec.get("level") or player.get("level", 1) or 1)
        except (TypeError, ValueError):
            comp_level = 1

        eq_raw = comp.get("equipment") if isinstance(comp.get("equipment"), dict) else {}
        equipped_dtos: List[CompanionEquippedSlotDTO] = []
        for slot_key in state_manager.COMPANION_EQUIP_SLOTS:
            eid = eq_raw.get(slot_key)
            if not eid:
                continue
            idata = state_manager.resolve_item(eid, world) or {}
            equipped_dtos.append(
                CompanionEquippedSlotDTO(
                    slot=slot_key,
                    slot_label_th=state_manager.COMPANION_SLOT_LABELS_TH.get(slot_key, slot_key),
                    item_id=str(eid),
                    item_name=str(idata.get("name") or eid),
                    item_type=str(idata.get("type") or ""),
                )
            )

        comp_dtos.append(
            PartyCompanionDTO(
                story=story_view(world, comp),
                id=cid,
                name=str(comp.get("name") or cid.replace("_", " ").title()),
                role=role_txt,
                class_name=cls_txt,
                level=max(1, comp_level),
                extra_attacks=max(1, int(comp.get("extra_attacks", 1) or 1)),
                stats=stats_out,
                attacks=attacks_out,
                equipped_items=equipped_dtos,
                secret=(secret_txt if secret_txt and approval >= 65 else None),
                hp_current=hp_cur,
                hp_max=hp_max,
                ac=int(comp.get("ac", 10) or 10),
                approval=approval,
                approval_label_th=_approval_tier_label_th(approval),
                persona_seed=str(comp.get("persona_seed") or ""),
                memories=(comp.get("memories") or [])[-4:],
                bond_perk=perk_dto,
                can_dismiss=not combat_active,
                dismiss_disabled_reason=COMBAT_LOCK_REASON_TH if combat_active else None,
            )
        )

    active_perks = [
        CompanionBondPerkDTO(
            id=str(p.get("id") or ""),
            tier=str(p.get("tier") or ""),
            name=str(p.get("name") or ""),
            description=str(p.get("description") or ""),
        )
        for p in (bond_summary.get("active_perks") or [])
        if isinstance(p, dict)
    ]

    giveable_dtos: List[CompanionGiveableItemDTO] = []
    for entry in (player.get("inventory") or []):
        if not isinstance(entry, dict) or entry.get("equipped") or entry.get("cursed"):
            continue
        iid = str(entry.get("item_id") or "").strip()
        if not iid:
            continue
        idata = state_manager.resolve_item(iid, world)
        if not isinstance(idata, dict):
            continue
        itype = str(idata.get("type") or "").lower()
        if itype not in ("weapon", "wearable"):
            continue
        slot_k = str(idata.get("slot") or ("main_hand" if itype == "weapon" else "chest")).lower()
        if slot_k not in state_manager.COMPANION_EQUIP_SLOTS:
            slot_k = "main_hand" if itype == "weapon" else "chest"
        giveable_dtos.append(
            CompanionGiveableItemDTO(
                item_id=iid,
                name=str(idata.get("name") or iid),
                slot=slot_k,
                slot_label_th=state_manager.COMPANION_SLOT_LABELS_TH.get(slot_k, slot_k),
                quantity=max(1, int(entry.get("quantity", 1) or 1)),
            )
        )

    return DrawerPartyDTO(
        companions=comp_dtos,
        max_companions=state_manager.MAX_PARTY_COMPANIONS,
        active_perks=active_perks,
        giveable_gear=giveable_dtos,
    )


def _serialize_scene_npcs_split(
    room: Dict[str, Any], world: Dict[str, Any]
) -> Tuple[List[SceneNpcSummaryDTO], List[SceneNpcSummaryDTO]]:
    npc_cat = _load_npc_catalog()
    gen_npcs = world.get("generated_npcs") if isinstance(world.get("generated_npcs"), dict) else {}
    rels = world.get("npc_relationships") if isinstance(world.get("npc_relationships"), dict) else {}
    companions = (world.get("party") or {}).get("companions") or []
    comp_ids = {str(c.get("id") or "") for c in companions if isinstance(c, dict) and c.get("id")}
    room_npc_ids = calendar.inhabitants(world, room)

    def _resolve_summary(raw_nid: Any) -> Optional[SceneNpcSummaryDTO]:
        resolved_id = str(raw_nid or "").strip()
        if not resolved_id:
            return None
        n_data = npc_cat.get(resolved_id) or gen_npcs.get(resolved_id)
        if not n_data:
            n_data = next((c for c in (world.get("party") or {}).get("former_companions", [])
                           if c.get("id") == resolved_id), None)
        if not isinstance(n_data, dict):
            for gk, gv in gen_npcs.items():
                if isinstance(gv, dict) and str(gv.get("name") or "") == resolved_id:
                    resolved_id = str(gk)
                    n_data = gv
                    break
        if not isinstance(n_data, dict):
            return None
        return SceneNpcSummaryDTO(
            id=resolved_id,
            name=str(n_data.get("name") or resolved_id.replace("_", " ").title()),
            role=str(n_data.get("role") or ""),
            attitude=int(rels.get(resolved_id, 0) or 0),
            has_secret=bool(n_data.get("secret")),
            is_companion=(resolved_id in comp_ids),
        )

    present: List[SceneNpcSummaryDTO] = []
    present_seen: set = set()
    # Active party companions always travel with the player and appear first in "ในฉากนี้:"
    for comp in companions:
        if not isinstance(comp, dict):
            continue
        cid = str(comp.get("id") or "")
        if not cid or cid in present_seen:
            continue
        present_seen.add(cid)
        present.append(
            SceneNpcSummaryDTO(
                id=cid,
                name=str(comp.get("name") or cid.replace("_", " ").title()),
                role=str(comp.get("role") or "สหายร่วมทาง"),
                attitude=int(rels.get(cid, 0) or 0),
                has_secret=bool(comp.get("secret")),
                is_companion=True,
            )
        )

    raw_scene_npcs = world.get("scene_npcs")
    others: List[SceneNpcSummaryDTO] = []
    others_seen: set = set()

    cur_period = str((world.get("game_time") or {}).get("period") or "morning")
    if isinstance(raw_scene_npcs, list):
        for nid in raw_scene_npcs:
            dto = _resolve_summary(nid)
            if dto is None or dto.id in present_seen or not calendar.present(world, dto.id, room.get("id")):
                continue
            present_seen.add(dto.id)
            present.append(dto)
        for nid in room_npc_ids:
            n_obj = npc_cat.get(str(nid)) or gen_npcs.get(str(nid))
            if isinstance(n_obj, dict) and not dungeon_manager.is_npc_active_at_period(n_obj, cur_period):
                continue
            dto = _resolve_summary(nid)
            if dto is None or dto.id in present_seen or dto.id in others_seen:
                continue
            others_seen.add(dto.id)
            others.append(dto)
    else:
        for nid in room_npc_ids:
            n_obj = npc_cat.get(str(nid)) or gen_npcs.get(str(nid))
            if isinstance(n_obj, dict) and not dungeon_manager.is_npc_active_at_period(n_obj, cur_period):
                continue
            dto = _resolve_summary(nid)
            if dto is None or dto.id in present_seen:
                continue
            present_seen.add(dto.id)
            present.append(dto)

    return present, others


def _serialize_room_npcs(room: Dict[str, Any], world: Dict[str, Any]) -> List[SceneNpcSummaryDTO]:
    present, _ = _serialize_scene_npcs_split(room, world)
    return present


def serialize_drawer_codex(world: Dict[str, Any]) -> DrawerCodexDTO:
    chron = state_manager.ensure_campaign_chronicle(world)
    log = [e for e in (world.get("narrative_log") or []) if isinstance(e, dict)]
    total_turns = max(0, sum(1 for e in log if e.get("role") == "user"))
    unsummarized_msgs = max(0, len(log) - int(chron.get("last_summarized_log_index", 0) or 0))
    unsummarized_turns = (unsummarized_msgs + 1) // 2

    chapters_dto = [
        ChronicleChapterDTO(
            id=str(ch.get("id") or f"ch_{idx}"),
            turn_start=int(ch.get("turn_start", 1) or 1),
            turn_end=int(ch.get("turn_end", 1) or 1),
            summary=str(ch.get("summary") or ""),
            key_facts=[str(f) for f in (ch.get("key_facts") or []) if str(f).strip()],
        )
        for idx, ch in enumerate(chron.get("chapters") or [], start=1)
        if isinstance(ch, dict)
    ]

    npc_cat = _load_npc_catalog()
    gen_npcs = world.get("generated_npcs") if isinstance(world.get("generated_npcs"), dict) else {}
    rels = world.get("npc_relationships") if isinstance(world.get("npc_relationships"), dict) else {}
    companions = (world.get("party") or {}).get("companions") or []
    comp_ids = {str(c.get("id") or "") for c in companions if isinstance(c, dict) and c.get("id")}
    comp_apps = world.get("companions_approval") if isinstance(world.get("companions_approval"), dict) else {}

    known_npcs: List[CodexNpcDTO] = []
    seen_npc: set = set()
    for nid, ndata in list(gen_npcs.items()) + [
        (k, v) for k, v in npc_cat.items() if k in rels or k in comp_ids
    ]:
        snid = str(nid)
        if snid in seen_npc or not isinstance(ndata, dict):
            continue
        seen_npc.add(snid)
        is_comp = snid in comp_ids
        att = int(rels.get(snid, 0) or 0)
        app_val = int((comp_apps.get(snid) or {}).get("approval", ndata.get("approval", 50)) or 50)
        sec_unlocked = (app_val >= 65) if is_comp else (att >= 15)
        raw_sec = str(ndata.get("secret") or "").strip()
        known_npcs.append(
            CodexNpcDTO(
                id=snid,
                name=str(ndata.get("name") or snid),
                role=str(ndata.get("role") or ""),
                attitude=att,
                is_companion=is_comp,
                secret_unlocked=bool(raw_sec and sec_unlocked),
                secret=(raw_sec if (raw_sec and sec_unlocked) else None),
            )
        )

    clues: List[CodexClueDTO] = []
    dyn_events = world.get("dynamic_world_events") if isinstance(world.get("dynamic_world_events"), dict) else {}
    for eid, ev in dyn_events.items():
        if not isinstance(ev, dict):
            continue
        txt = str(ev.get("rumor_text") or ev.get("context_line") or "").strip()
        if txt:
            clues.append(CodexClueDTO(id=str(eid), title=str(ev.get("title") or eid), text=txt, source="event"))
    nb_entries = (world.get("notice_board") or {}).get("entries") if isinstance(world.get("notice_board"), dict) else []
    for entry in (nb_entries or []):
        if isinstance(entry, dict) and entry.get("type") == "rumor":
            clues.append(
                CodexClueDTO(
                    id=str(entry.get("id") or "rumor"),
                    title=str(entry.get("title") or "ข่าวลือ"),
                    text=str(entry.get("description") or ""),
                    source="rumor",
                )
            )

    return DrawerCodexDTO(
        archived_facts=chron.get("archived_facts") or [],
        grand_summary=str(chron.get("grand_summary") or ""),
        chapters=chapters_dto,
        total_turns=total_turns,
        unsummarized_turns=unsummarized_turns,
        known_npcs=known_npcs,
        world_clues=clues,
    )


def serialize_scene_state(
    character_name: str,
    player: Dict[str, Any],
    world: Dict[str, Any],
) -> SceneStateDTO:
    session_dto = serialize_game_session(character_name, player, world)
    room = dungeon_manager.get_current_room(world) or {}
    combat_active = session_dto.context_flags.is_combat_active
    is_safe = bool(room.get("is_safe", room.get("type") == "town"))
    loc_type = str(room.get("type") or "town")
    loc_type_th = LOCATION_TYPE_LABELS_TH.get(loc_type, loc_type)
    room_desc = str(room.get("description") or "").strip()

    # §9.9: RecapBar ONLY when a real recap exists (never 'Loaded save for ...')
    raw_recap = str(world.get("session_recap") or "").strip()
    recap_text = raw_recap if raw_recap else None

    # Filter legacy 'Loaded save for ...' placeholder entries
    narrative_log: List[NarrativeEntryDTO] = []
    for entry in world.get("narrative_log") or []:
        if not isinstance(entry, dict):
            continue
        role = str(entry.get("role") or "assistant")
        content = str(entry.get("content") or "")
        if not content.strip():
            continue
        if role == "assistant" and content.strip().startswith("Loaded save for"):
            continue
        narrative_log.append(NarrativeEntryDTO(role=role, content=content))

    # D16: Use raw_suggestions / suggestions_status strictly (no padded default 3!)
    raw_suggs = list(world.get("action_suggestions") or [])
    sugg_status = str(world.get("suggestions_status") or ("ok" if raw_suggs else "missing"))
    if sugg_status == "ok" and not raw_suggs:
        sugg_status = "missing"
    choices = serialize_scene_choices(raw_suggs, player) if sugg_status == "ok" else []
    advise_scene(world, choices)
    sugg_notice = SUGGESTIONS_EMPTY_NOTICE_TH if sugg_status != "ok" else None

    pn_raw = world.get("pending_narration")
    pending_narration = (
        PendingNarrationDTO(
            user_input=str(pn_raw.get("user_input") or ""),
            roll_result=pn_raw.get("roll_result"),
            round_result=pn_raw.get("round_result"),
            auto_narrate=bool(pn_raw.get("auto_narrate", False)),
            label_th=str(pn_raw.get("label_th")) if pn_raw.get("label_th") else None,
        )
        if isinstance(pn_raw, dict)
        and (pn_raw.get("user_input") or pn_raw.get("roll_result") or pn_raw.get("round_result"))
        else None
    )

    pse_raw = world.get("pending_state_extraction")
    pending_state_ext = (
        PendingStateExtractionDTO(
            user_input=str(pse_raw.get("user_input") or ""),
            narrative=str(pse_raw.get("narrative") or ""),
        )
        if isinstance(pse_raw, dict) and pse_raw.get("narrative")
        else None
    )

    present_npcs, other_npcs = _serialize_scene_npcs_split(room, world)
    from api.session_store import session_store
    undo_depth = session_store.undo_depth(character_name)
    undo_last_action = session_store.peek_undo_label(character_name)
    trap_evt = world.get("last_trap_event")
    last_trap_msg = str(trap_evt.get("message_th")) if isinstance(trap_evt, dict) and trap_evt.get("message_th") else None
    from state.exploration import exploration_options
    return SceneStateDTO(
        schedule=calendar.timetable(world),
        due_today=calendar.urgent(world),
        world_news=(world.get("world_news") or [])[-3:],
        patrol_note=calendar.patrol_state(world)[0] if calendar.active_patrol(world) else "",
        observations=(world.get("scene_clues") or {}).get(world.get("current_location"), []),
        exit_labels=exploration_options(world, room),
        session=session_dto,
        is_safe_location=is_safe,
        location_type_th=loc_type_th,
        room_description=room_desc,
        goals=open_goals(world),
        recent_events=recent_events(world),
        recap_text=recap_text,
        narrative_log=narrative_log,
        choices=choices,
        suggestions_status=sugg_status,
        suggestions_notice=sugg_notice,
        npcs_in_room=present_npcs,
        other_npcs_in_area=other_npcs,
        pending_narration=pending_narration,
        pending_state_extraction=pending_state_ext,
        pending_check=serialize_pending_check(world.get("pending_check"), player),
        drawer_character=serialize_drawer_character(player, world),
        drawer_party=serialize_drawer_party(player, world),
        drawer_inventory=serialize_drawer_inventory(player, world, room, combat_active),
        drawer_quests=serialize_drawer_quests(world, room, combat_active),
        drawer_spells=serialize_drawer_spells(player, world),
        drawer_codex=serialize_drawer_codex(world),
        undo_available=(undo_depth > 0),
        undo_depth=undo_depth,
        undo_last_action=undo_last_action,
        last_trap_message=last_trap_msg,
    )


# ── Phase 4: Combat Serializers ────────────────────────────────────────────

CONDITION_LABELS_TH: Dict[str, str] = {
    "prone": "ล้มคว่ำ",
    "poisoned": "ติดพิษ",
    "stunned": "มึนงงหนัก",
    "restrained": "ถูกพันธนาการ",
    "frightened": "หวาดกลัว",
    "exhausted": "อ่อนล้า",
    "burning": "ลุกไหม้",
    "dazed": "มึนงง",
    "slowed": "ช้าลง",
    "held": "ถูกตรึง",
    "sleeping": "หลับใหล",
    "charmed": "หลงเสน่ห์",
    "invisible": "ล่องหน",
    "blessed": "ได้รับพร (+1d4)",
    "raging": "คลั่ง (+2 ดาเมจ)",
    "hexed": "ถูกสาป Hex",
    "hasted": "เร่งความเร็ว",
    "shielded": "เกราะเวท",
    "divine_favor": "พลังศักดิ์สิทธิ์",
    "guiding_bolt_marked": "ถูกหมายหัว",
    "bardic_inspired": "แรงบันดาลใจกวี",
    "vow_of_enmity": "คำสาบานอริ",
    "disadvantage_next_attack": "เสียเปรียบครั้งหน้า",
    "dodging": "หลบหลีก",
    "hidden": "ซ่อนตัว",
    "mirror_image": "ภาพลวงตา",
    "spirit_guardians": "วิญญาณผู้พิทักษ์",
    "armor_of_agathys": "เกราะน้ำแข็ง",
    "guidance": "Guidance (+1d4)",
    "friends_advantage": "ได้เปรียบเจรจา",
    "thaumaturgy": "Thaumaturgy",
    "speak_with_animals": "คุยกับสัตว์",
    "speak_with_dead": "คุยกับวิญญาณ",
    "detect_thoughts": "อ่านความคิด",
    "disguised": "ปลอมตัว",
}

WEAPON_ACTION_DESC_TH: Dict[str, str] = {
    "Concussive Smash": "โจมตีและบังคับ CON save (DC 8 + prof + STR) หากพลาดจะมึนงง (Dazed) 1 รอบ",
    "Hamstring": "โจมตีและทำให้เป้าหมายช้าลง (Slowed) 2 รอบ",
    "Cleave": "ฟันเป้าหมายหลักและสร้างความเสียหายเท่ากับ STR modifier ให้ศัตรูใกล้เคียงอีก 1 ตัว",
}

SURFACE_LABELS_TH: Dict[str, str] = {
    "grease": "พื้นลื่นน้ำมัน",
    "water": "พื้นน้ำเปียก",
    "fire": "เปลวไฟ",
    "electrified_water": "น้ำมีกระแสไฟฟ้า",
    "blood": "แอ่งเลือด",
}

HAZARD_LABELS_TH: Dict[str, str] = {
    "near_chasm": "ใกล้ขอบเหว",
    "acid_pool": "บ่อกรด",
}

MANEUVER_OPTIONS_TH: Dict[str, Tuple[str, str]] = {
    "menacing_attack": ("Menacing Attack", "+1d8 ดาเมจ & ทำให้หวาดกลัว"),
    "trip_attack": ("Trip Attack", "+1d8 ดาเมจ & ผลักล้มคว่ำ"),
    "precision_attack": ("Precision Attack", "+1d8 ความแม่นยำ To-Hit"),
}


def _serialize_conditions(combatant: Dict[str, Any]) -> List[CombatConditionDTO]:
    out: List[CombatConditionDTO] = []
    seen = set()
    for entry in combatant.get("active_conditions") or []:
        if isinstance(entry, dict):
            cid = str(entry.get("condition") or entry.get("name") or "").strip().lower()
            dur = entry.get("duration")
            dur_val = int(dur) if isinstance(dur, (int, float)) else None
        else:
            cid = str(entry).strip().lower()
            dur_val = None
        if not cid or cid in seen:
            continue
        seen.add(cid)
        out.append(
            CombatConditionDTO(
                id=cid,
                label_th=CONDITION_LABELS_TH.get(cid, cid.replace("_", " ").title()),
                duration=dur_val,
            )
        )
    return out


def get_combat_action_economy(
    player_c: Dict[str, Any],
    player: Dict[str, Any],
    cs: Dict[str, Any],
) -> ActionEconomyDTO:
    p_conds = combat_manager._get_condition_set(player_c)
    max_actions = 1 + int(cs.get("extra_actions_granted", 0) or 0)
    if "hasted" in p_conds:
        max_actions += 1

    cls_id = str(player.get("class") or player_c.get("class") or "").strip().lower()
    sub_id = str(player.get("subclass") or player_c.get("subclass") or "").strip().lower()
    lvl = int(player.get("level") or player_c.get("level") or 1)
    max_bonus = 2 if (cls_id == "rogue" and sub_id == "thief" and lvl >= 3) else 1

    used_act = int(cs.get("actions_used", 0) or 0)
    used_ba = int(cs.get("bonus_actions_used", 0) or 0)
    base_speed = _resolve_race_speed(player)
    used_move = max(0, int(cs.get("movement_used_ft", 0) or 0))

    return ActionEconomyDTO(
        actions_remaining=max(0, max_actions - used_act),
        actions_max=max_actions,
        bonus_remaining=max(0, max_bonus - used_ba),
        bonus_max=max_bonus,
        reaction_remaining=int(combat_manager.reaction_available(cs, player_c)),
        movement_ft=max(0, base_speed - used_move),
    )


def _entity_initials(name: str, fallback: str = "?") -> str:
    clean = str(name or "").strip()
    if not clean:
        return fallback
    parts = [p for p in clean.replace("(", " ").replace(")", " ").split() if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[1][0]).upper()
    return clean[:2].upper()


def serialize_battlemap(
    cs: Dict[str, Any],
    player: Dict[str, Any],
    world: Dict[str, Any],
    econ: ActionEconomyDTO,
) -> BattlemapDTO:
    bm = cs.get("battlemap")
    if not isinstance(bm, dict) or not bm.get("terrain"):
        bm = combat_manager.init_battlemap(cs, world)
    else:
        combat_manager.sync_battlemap_state(cs)

    terrain = bm.get("terrain") or []
    width = int(bm.get("width", combat_manager.GRID_WIDTH) or combat_manager.GRID_WIDTH)
    height = int(bm.get("height", combat_manager.GRID_HEIGHT) or combat_manager.GRID_HEIGHT)
    positions = bm.get("positions") or {}

    # Non-destructive surface overlay from combat_state["room_surface"]
    surfaces_dto: List[BattlemapSurfaceTileDTO] = []
    surf_obj = cs.get("room_surface") if isinstance(cs.get("room_surface"), dict) else {}
    surf_type = surf_obj.get("type")
    if surf_type and int(surf_obj.get("duration", 0) or 0) > 0:
        for sy in range(2, min(height - 1, 6)):
            for sx in range(3, min(width - 2, 7)):
                if terrain[sy][sx] not in combat_manager.BLOCKING_TERRAIN:
                    surfaces_dto.append(
                        BattlemapSurfaceTileDTO(x=sx, y=sy, surface_type=str(surf_type).lower())
                    )

    props_dto = [
        BattlemapPropDTO(
            id=str(p.get("id") or f"prop_{i}"),
            kind=str(p.get("kind") or "crate"),
            name=str(p.get("name") or ""),
            description=str(p.get("description") or ""),
            x=int(p.get("x", 0)),
            y=int(p.get("y", 0)),
            interactive=bool(p.get("interactive", False)),
            used=bool(p.get("used", False)),
        )
        for i, p in enumerate(bm.get("props") or [])
        if isinstance(p, dict)
    ]

    entities_dto: List[BattlemapEntityDTO] = []
    pc = cs.get("player_combatant") if isinstance(cs.get("player_combatant"), dict) else {}
    p_pos = positions.get("player") or {"x": 1, "y": 3}
    p_name = str(pc.get("name") or player.get("name") or "Player")
    p_hp = pc.get("hp") if isinstance(pc.get("hp"), dict) else {}
    p_hp_cur = max(0, int(p_hp.get("current", 0) or 0))
    entities_dto.append(
        BattlemapEntityDTO(
            id="player",
            name=p_name,
            side="player",
            x=int(p_pos.get("x", 1)),
            y=int(p_pos.get("y", 3)),
            hp_current=p_hp_cur,
            hp_max=max(1, int(p_hp.get("max", 1) or 1)),
            ac=int(pc.get("ac", player.get("ac", 10)) or 10),
            downed=(p_hp_cur <= 0),
            has_high_ground=bool(pc.get("has_high_ground", False)),
            initials=_entity_initials(p_name, "PL"),
        )
    )

    for idx, comp in enumerate(cs.get("companions") or []):
        if not isinstance(comp, dict) or not comp.get("id"):
            continue
        cid = str(comp["id"])
        pos = positions.get(cid) or {"x": 1, "y": 4}
        cname = str(comp.get("name") or cid)
        chp = comp.get("hp") if isinstance(comp.get("hp"), dict) else {}
        chp_cur = max(0, int(chp.get("current", 0) or 0))
        entities_dto.append(
            BattlemapEntityDTO(
                id=cid,
                name=cname,
                side="ally",
                x=int(pos.get("x", 1)),
                y=int(pos.get("y", 4)),
                hp_current=chp_cur,
                hp_max=max(1, int(chp.get("max", 1) or 1)),
                ac=int(comp.get("ac", 10) or 10),
                downed=(chp_cur <= 0),
                has_high_ground=bool(comp.get("has_high_ground", False)),
                initials=_entity_initials(cname, f"A{idx + 1}"),
            )
        )

    for idx, enemy in enumerate(cs.get("enemies") or []):
        if not isinstance(enemy, dict) or not enemy.get("id"):
            continue
        eid = str(enemy["id"])
        pos = positions.get(eid) or {"x": 7, "y": 3}
        ename = str(enemy.get("name") or eid)
        ehp = enemy.get("hp") if isinstance(enemy.get("hp"), dict) else {}
        ehp_cur = max(0, int(ehp.get("current", 0) or 0))
        entities_dto.append(
            BattlemapEntityDTO(
                id=eid,
                name=ename,
                side="enemy",
                x=int(pos.get("x", 7)),
                y=int(pos.get("y", 3)),
                hp_current=ehp_cur,
                hp_max=max(1, int(ehp.get("max", 1) or 1)),
                ac=int(enemy.get("ac", 10) or 10),
                downed=(ehp_cur <= 0),
                has_high_ground=bool(enemy.get("has_high_ground", False)),
                initials=_entity_initials(ename, f"E{idx + 1}"),
            )
        )

    max_speed = _resolve_race_speed(player)
    rem_ft = econ.movement_ft
    p_conds = combat_manager._get_condition_set(pc)
    can_move = (p_hp_cur > 0) and not any(c in p_conds for c in ("stunned", "held", "paralyzed", "sleeping", "restrained", "grappled"))
    reachable_raw = combat_manager.get_reachable_tiles(cs, "player", rem_ft) if can_move else []
    reachable_dto = [
        BattlemapReachableTileDTO(x=int(r["x"]), y=int(r["y"]), cost_ft=int(r["cost_ft"]))
        for r in reachable_raw
    ]

    comp_mv_used = cs.get("companion_movement_used_ft") if isinstance(cs.get("companion_movement_used_ft"), dict) else {}
    comp_reachable: Dict[str, List[BattlemapReachableTileDTO]] = {}
    for comp in cs.get("companions") or []:
        if not isinstance(comp, dict) or not comp.get("id"):
            continue
        cid = str(comp["id"])
        chp_c = int((comp.get("hp") or {}).get("current", 0) or 0)
        c_conds = combat_manager._get_condition_set(comp)
        c_rem = max(0, 30 - int(comp_mv_used.get(cid, 0) or 0))
        c_can_move = (chp_c > 0) and not any(
            c in c_conds for c in ("stunned", "held", "paralyzed", "sleeping", "restrained", "grappled")
        )
        if c_can_move and c_rem >= 5:
            c_raw = combat_manager.get_reachable_tiles(cs, cid, c_rem)
            comp_reachable[cid] = [
                BattlemapReachableTileDTO(x=int(r["x"]), y=int(r["y"]), cost_ft=int(r["cost_ft"]))
                for r in c_raw
            ]
        else:
            comp_reachable[cid] = []

    return BattlemapDTO(
        width=width,
        height=height,
        tile_feet=int(bm.get("tile_feet", combat_manager.TILE_FEET) or combat_manager.TILE_FEET),
        biome=str(bm.get("biome") or "dungeon"),
        biome_label_th=str(bm.get("biome_label_th") or "โถงดันเจี้ยน"),
        terrain=terrain,
        surfaces=surfaces_dto,
        props=props_dto,
        entities=entities_dto,
        reachable_tiles=reachable_dto,
        companion_reachable=comp_reachable,
        player_movement_remaining_ft=rem_ft,
        player_movement_max_ft=max_speed,
    )


def serialize_combat_class_abilities(
    player_c: Dict[str, Any],
    player: Dict[str, Any],
    econ: ActionEconomyDTO,
) -> List[CombatClassAbilityDTO]:
    cls_id = str(player.get("class") or player_c.get("class") or "").strip().lower()
    sub_id = str(player.get("subclass") or player_c.get("subclass") or "").strip().lower()
    lvl = int(player.get("level") or player_c.get("level") or 1)
    resources = player.get("class_resources") if isinstance(player.get("class_resources"), dict) else {}
    p_conds = combat_manager._get_condition_set(player_c)

    abilities: List[CombatClassAbilityDTO] = []

    def _add(
        aid: str,
        name: str,
        desc_th: str,
        cost: str,
        pool: Optional[Dict[str, Any]] = None,
        needs_enemy: bool = False,
        extra_unavailable_reason: Optional[str] = None,
    ) -> None:
        cur = int(pool.get("current", 0) or 0) if isinstance(pool, dict) else None
        mx = int(pool.get("max", 0) or 0) if isinstance(pool, dict) else None
        available = True
        reason: Optional[str] = None
        if extra_unavailable_reason:
            available = False
            reason = extra_unavailable_reason
        elif cur is not None and cur <= 0:
            available = False
            reason = "ใช้หมดแล้ว (รีชาร์จเมื่อพัก)"
        elif cost == "action" and econ.actions_remaining <= 0:
            available = False
            reason = "Action ใช้ไปแล้ว"
        elif cost == "bonus_action" and econ.bonus_remaining <= 0:
            available = False
            reason = "Bonus Action ใช้ไปแล้ว"
        abilities.append(
            CombatClassAbilityDTO(
                id=aid,
                name=name,
                description_th=desc_th,
                action_cost=cost,
                charges_current=cur,
                charges_max=mx,
                needs_enemy_target=needs_enemy,
                available=available,
                disabled_reason=reason,
            )
        )

    if cls_id == "fighter":
        if "second_wind" in resources:
            _add(
                "second_wind",
                "Second Wind",
                f"ฟื้นฟู 1d10+{lvl} HP ทันที",
                "bonus_action",
                resources["second_wind"],
            )
        if lvl >= 2 and "action_surge" in resources:
            _add(
                "action_surge",
                "Action Surge",
                "ได้รับ +1 Action พิเศษในเทิร์นนี้",
                "free",
                resources["action_surge"],
            )
    elif cls_id == "rogue":
        _add(
            "cunning_action_hide",
            "Cunning Action: Hide",
            "ซ่อนตัวในเงามืด (ได้เปรียบการโจมตีครั้งถัดไป)",
            "bonus_action",
            None,
        )
    elif cls_id == "wizard":
        if "arcane_recovery" in resources:
            _add(
                "arcane_recovery",
                "Arcane Recovery",
                "ฟื้นฟูสล็อตเวท Lv.1 หรือ Lv.2 จำนวน 1 ช่อง",
                "bonus_action",
                resources["arcane_recovery"],
            )
    elif cls_id == "cleric":
        if "channel_divinity" in resources:
            if sub_id == "light_domain":
                _add(
                    "channel_divinity_radiance",
                    "Radiance of the Dawn",
                    f"สร้างความเสียหายแสง 2d10+{lvl} ใส่ศัตรูทั้งหมด",
                    "action",
                    resources["channel_divinity"],
                    needs_enemy=True,
                )
            else:
                _add(
                    "channel_divinity_preserve_life",
                    "Preserve Life",
                    f"ฟื้นฟู HP ให้ตัวเองและพันธมิตรคนละ {3 * lvl} หน่วย",
                    "action",
                    resources["channel_divinity"],
                )
    elif cls_id == "bard":
        bi = player.get("bardic_inspiration")
        if isinstance(bi, dict) and int(bi.get("max", 0) or 0) > 0:
            _add(
                "bardic_inspiration",
                "Bardic Inspiration",
                f"มอบโบนัส +{bardic_die(player)} สำหรับการทอยโจมตีครั้งถัดไป",
                "bonus_action",
                bi,
            )
    elif cls_id == "paladin":
        if "lay_on_hands" in resources:
            loh = resources["lay_on_hands"]
            loh_cur = int(loh.get("current", 0) or 0)
            _add(
                "lay_on_hands",
                "Lay on Hands",
                f"รักษา HP จากพลังสะสม ({loh_cur} HP)",
                "action",
                loh,
            )
        if sub_id == "oath_of_vengeance" and "channel_oath" in resources:
            _add(
                "vow_of_enmity",
                "Vow of Enmity",
                "ได้เปรียบ (Advantage) การโจมตี 3 รอบ",
                "bonus_action",
                resources["channel_oath"],
            )
    elif cls_id == "barbarian":
        if "rage_charges" in resources:
            already_raging = "raging" in p_conds
            _add(
                "rage",
                "Rage",
                "คลั่ง 5 รอบ (+2 ดาเมจประชิด และลดดาเมจกายภาพครึ่งหนึ่ง)",
                "bonus_action",
                resources["rage_charges"],
                extra_unavailable_reason="กำลังคลั่งอยู่แล้ว" if already_raging else None,
            )
        if sub_id == "berserker" and lvl >= 3:
            not_raging = "raging" not in p_conds
            _add(
                "frenzied_strike",
                "Frenzied Strike",
                "โจมตีประชิดเพิ่มเติมด้วย Bonus Action",
                "bonus_action",
                None,
                needs_enemy=True,
                extra_unavailable_reason="ต้องเข้าโหมดคลั่ง (Rage) ก่อน" if not_raging else None,
            )

    return abilities


def serialize_combat_consumables(
    player: Dict[str, Any],
    econ: ActionEconomyDTO,
) -> List[CombatConsumableDTO]:
    item_cat = character_creator._load_catalog("item_catalog.json")
    out: List[CombatConsumableDTO] = []

    for entry in player.get("inventory") or []:
        if not isinstance(entry, dict):
            continue
        iid = str(entry.get("item_id") or "")
        qty = int(entry.get("quantity", 1) or 0)
        if not iid or qty <= 0:
            continue
        info = item_cat.get(iid) or {}
        i_type = str(info.get("type") or "").strip().lower()
        eff = info.get("effect") if isinstance(info.get("effect"), dict) else {}
        is_combat_usable = (
            i_type in ("potion", "consumable", "scroll")
            or iid in ("healing_potion", "greater_healing_potion", "antitoxin", "potion_of_invisibility", "potion_of_speed")
            or bool(eff.get("heal") or eff.get("cure") or eff.get("condition"))
        )
        if not is_combat_usable:
            continue
        if i_type in ("ration", "raw_food", "rotten_food"):
            continue
        available = econ.bonus_remaining > 0
        reason = None if available else "Bonus Action ใช้ไปแล้ว"
        out.append(
            CombatConsumableDTO(
                item_id=iid,
                name=_item_display_name(iid, item_cat),
                quantity=qty,
                description_th=ITEM_DESC_TH.get(iid, str(info.get("description") or "")),
                action_cost="bonus_action",
                available=available,
                disabled_reason=reason,
            )
        )
    return out


def serialize_combat_spells(
    player: Dict[str, Any],
    world: Dict[str, Any],
    econ: ActionEconomyDTO,
) -> List[CombatSpellOptionDTO]:
    if not state_manager.has_spells(player):
        return []

    cs = world.get("combat_state") or {}
    touch_by_side = {}
    slots_raw = player.get("spell_slots") if isinstance(player.get("spell_slots"), dict) else {}
    available_by_lvl: Dict[int, int] = {}
    for k, v in slots_raw.items():
        if str(k).isdigit() and isinstance(v, dict) and int(v.get("current", 0) or 0) > 0:
            available_by_lvl[int(k)] = int(v["current"])

    out: List[CombatSpellOptionDTO] = []
    seen = set()
    for sid in player.get("known_spells") or []:
        if sid in seen:
            continue
        seen.add(sid)
        sp = resolve_spell(sid, world_state=world) or {}
        touch = combat_manager.requires_spell_touch(sp)
        friendly = spell_target_mode(sp) == "self_or_ally"
        if touch and friendly not in touch_by_side and cs.get("battlemap"):
            touch_by_side[friendly] = combat_manager.touch_walk_costs(cs, econ.movement_ft, friendly)
        touch_costs = touch_by_side.get(friendly)
        lvl = int(sp.get("level", 0) or 0)
        cost = spell_action_cost(sp)
        target_mode = spell_target_mode(sp)

        eff = sp.get("effect") if isinstance(sp.get("effect"), dict) else {}
        parts: List[str] = []
        if eff.get("damage"):
            parts.append(f"ดาเมจ {eff['damage']} {eff.get('damage_type', '')}".strip())
        if eff.get("heal"):
            parts.append(f"ฟื้นฟู {eff['heal']}")
        if target_mode == "aoe_enemies":
            parts.append("ศัตรูทุกตัว")
        if int(sp.get("projectiles", 1) or 1) > 1:
            parts.append(f"{sp['projectiles']} นัด")
        if eff.get("auto_hit"):
            parts.append("โดนอัตโนมัติ")
        summary = " · ".join(parts)

        if lvl == 0:
            avail_lvls = [0]
            default_lvl = 0
        else:
            avail_lvls = sorted([l for l in available_by_lvl.keys() if l >= lvl])
            default_lvl = avail_lvls[0] if avail_lvls else lvl

        available = True
        reason: Optional[str] = None
        if lvl > 0 and not avail_lvls:
            available = False
            reason = "สล็อตเวทหมด"
        elif cost == "reaction" and econ.reaction_remaining <= 0:
            available = False
            reason = "Reaction ไม่พร้อม"
        elif cost == "action" and econ.actions_remaining <= 0:
            available = False
            reason = "Action ใช้ไปแล้ว"
        elif cost == "bonus_action" and econ.bonus_remaining <= 0:
            available = False
            reason = "Bonus Action ใช้ไปแล้ว"

        out.append(
            CombatSpellOptionDTO(
                touch_walk_ft=touch_costs if touch else None,
                spell_id=str(sid),
                name=str(sp.get("name") or sid.replace("_", " ").title()),
                level=lvl,
                action_cost=cost,
                target_mode=target_mode,
                summary=summary,
                description_th=SPELL_DESC_TH.get(str(sid), str(sp.get("description") or "")),
                concentration=bool(sp.get("concentration", False)),
                available_slot_levels=avail_lvls,
                default_slot_level=default_lvl,
                available=available,
                disabled_reason=reason,
            )
        )
    return out


def format_combat_event_th(ev: Dict[str, Any]) -> Tuple[str, str]:
    """Convert an engine combat event dict into (short_th, roll_detail_th)."""
    if not isinstance(ev, dict):
        return str(ev), ""
    if ev.get("skipped"):
        actor = str(ev.get("attacker_name") or "ตัวละคร")
        reason = str(ev.get("reason") or "")
        reason_th = "เป้าหมายอยู่นอกระยะ" if reason == "out_of_range" else CONDITION_LABELS_TH.get(reason, reason)
        return f"{actor} ข้ามเทิร์น ({reason_th})", f"{actor} ไม่สามารถลงมือได้เพราะ {reason_th}"

    a_type = str(ev.get("action_type") or "")
    attacker = str(ev.get("attacker_name") or ev.get("caster_name") or "ผู้กระทำ")
    target = str(ev.get("target_name") or "เป้าหมาย")

    if a_type == "tactic":
        return ev["narration"], ev["narration"]
    if a_type == "shove":
        if ev.get("success"):
            goal = "ล้มคว่ำ" if ev.get("shove_type") == "prone" else "ถอยหลัง 5 ฟุต"
            dmg = int(ev.get("damage", 0) or 0)
            extra = f" และรับความเสียหาย {dmg}" if dmg > 0 else ""
            short = f"{attacker} ผลัก {target} {goal}สำเร็จ{extra}"
        else:
            short = f"{attacker} ผลัก {target} แต่ไม่สำเร็จ"
        if ev.get("rope"):
            short = ev["narration"]
        elif ev.get("hazard_triggered") == "near_chasm":
            outcome = "เกาะขอบไว้ได้" if ev.get("hazard_saved") else ("ตกเหว" if ev.get("target_downed") else "บาดเจ็บจากการตก")
            short = f"{attacker} ผลัก {target} ไปที่ขอบเหว · {outcome}"
        detail = (
            f"Athletics {ev.get('attacker_roll', '?')}+{ev.get('attacker_mod', 0)}={ev.get('attacker_total', '?')} "
            f"vs {ev.get('target_skill', 'Athletics')} {ev.get('target_roll', '?')}+{ev.get('target_mod', 0)}={ev.get('target_total', '?')}"
        )
        return short, detail

    if a_type == "item":
        healed = int(ev.get("healed", 0) or 0)
        item_name = str(ev.get("item_name") or "ไอเทม")
        if healed > 0:
            short = f"{attacker} ใช้ {item_name} ฟื้นฟู {healed} HP"
        else:
            short = str(ev.get("narration") or f"{attacker} ใช้ {item_name}")
        return short, short

    if a_type == "class_action":
        narr = str(ev.get("narration") or "")
        healed = int(ev.get("healed", 0) or 0)
        dmg = int(ev.get("damage", 0) or 0)
        ca_id = str(ev.get("class_action_id") or "")
        if ca_id == "second_wind":
            short = f"{attacker} ใช้ Second Wind ฟื้นฟู {healed} HP"
        elif ca_id == "action_surge":
            short = f"{attacker} ใช้ Action Surge ได้รับ +1 Action"
        elif ca_id == "cunning_action_hide":
            short = f"{attacker} ซ่อนตัวในเงามืด (ได้เปรียบครั้งถัดไป)"
        elif ca_id == "rage":
            short = f"{attacker} เข้าสู่โหมดคลั่ง (Rage)"
        elif ca_id == "arcane_recovery":
            short = f"{attacker} ฟื้นฟูสล็อตเวท Lv.{ev.get('restored_slot_level', 1)}"
        elif ca_id == "bardic_inspiration":
            short = f"{attacker} มอบ Bardic Inspiration ให้ {target}"
        elif ca_id == "lay_on_hands":
            short = f"{attacker} ใช้ Lay on Hands รักษา {healed} HP"
        elif ca_id == "channel_divinity_preserve_life":
            short = f"{attacker} ใช้ Preserve Life ฟื้นฟูทีม {healed} HP"
        elif ca_id == "channel_divinity_radiance":
            short = f"{attacker} ปลดปล่อยแสงศักดิ์สิทธิ์ รวมดาเมจ {dmg}"
        elif ca_id == "vow_of_enmity":
            short = f"{attacker} สาบาน Vow of Enmity (ได้เปรียบ 3 รอบ)"
        elif ca_id == "frenzied_strike":
            short = (
                f"{attacker} ใช้ Frenzied Strike โดน {target} ({dmg} ดาเมจ)"
                if ev.get("hit")
                else f"{attacker} ใช้ Frenzied Strike แต่พลาด"
            )
        else:
            short = narr or f"{attacker} ใช้ความสามารถคลาส"
        return short, narr or short

    if ev.get("spell_name"):
        sp_name = str(ev.get("spell_name"))
        healed = int(ev.get("healed", 0) or 0)
        dmg = int(ev.get("damage", 0) or 0)
        if "healed" in ev:
            short = f"{attacker} ร่าย {sp_name} ฟื้นฟู {healed} HP ให้ {target}"
            return short, short
        if dmg > 0 or ev.get("aoe_results"):
            down_tag = " (ล้มลง!)" if ev.get("target_downed") else ""
            short = f"{attacker} ร่าย {sp_name} ใส่ {target} ดาเมจ {dmg}{down_tag}"
            detail = f"เวท {sp_name} · ดาเมจ {dmg} {ev.get('damage_type', '')}".strip()
            if ev.get("dc"):
                detail += f" · Save DC {ev['dc']} (ทอย {ev.get('total', '?')})"
            return short, detail
        cond = ev.get("condition_applied")
        if cond:
            c_th = CONDITION_LABELS_TH.get(str(cond), str(cond))
            short = f"{attacker} ร่าย {sp_name} — {target} ติดสถานะ {c_th}"
        else:
            short = f"{attacker} ร่าย {sp_name}"
        return short, short

    weapon = str(ev.get("weapon_action_name") or ev.get("attack_name") or "โจมตี")
    hit = bool(ev.get("hit", False))
    crit = bool(ev.get("crit", False))
    fumble = bool(ev.get("fumble", False))
    dmg = int(ev.get("damage", 0) or 0)
    downed = bool(ev.get("target_downed", False))

    if fumble:
        short = f"{attacker} พลาดอย่างหนักด้วย {weapon} (Natural 1)"
    elif not hit:
        short = f"{attacker} โจมตี {target} ด้วย {weapon} — พลาด"
    else:
        crit_tag = " (คริติคอล!)" if crit else ""
        down_tag = " · ล้มลง!" if downed else ""
        short = f"{attacker} โจมตี {target} ด้วย {weapon}{crit_tag} — ดาเมจ {dmg}{down_tag}"
        if ev.get("cleave_target_name"):
            short += f" และฟันเฉือน {ev['cleave_target_name']} อีก {ev.get('cleave_damage', 0)}"

    detail = (
        f"{attacker} → {target} ({weapon}): d20({ev.get('raw_roll', '?')}) รวม {ev.get('total_to_hit', '?')} "
        f"vs AC {ev.get('target_ac', '?')}"
    )
    if hit:
        detail += f" · ดาเมจ {dmg} {ev.get('damage_type', '')}".rstrip()
    if ev.get("condition_applied"):
        c_lbl = CONDITION_LABELS_TH.get(str(ev["condition_applied"]), str(ev["condition_applied"]))
        detail += f" · สถานะ: {c_lbl}"
    return short, detail


def serialize_round_summary(res_round: Dict[str, Any]) -> CombatRoundSummaryDTO:
    round_num = int(res_round.get("round_num", 1) or 1)
    all_events = list(res_round.get("significant") or []) + list(res_round.get("routine") or [])
    short_parts: List[str] = []
    details: List[CombatRollDetailDTO] = []

    for ev in all_events:
        if not isinstance(ev, dict):
            continue
        short_th, detail_th = format_combat_event_th(ev)
        if short_th:
            short_parts.append(short_th)
        if detail_th:
            cat = "crit" if ev.get("crit") else ("miss" if ev.get("hit") is False and not ev.get("healed") else "hit")
            details.append(CombatRollDetailDTO(text=detail_th, category=cat))

    paragraph = " · ".join(short_parts) if short_parts else "รอบนี้ไม่มีเหตุการณ์สำคัญ"
    return CombatRoundSummaryDTO(round_num=round_num, paragraph=paragraph, details=details)


def serialize_death_save_roll(ds_res: Dict[str, Any]) -> DeathSaveRollDTO:
    roll = int(ds_res.get("roll", 1) or 1)
    crit = bool(ds_res.get("critical", False))
    fumble = bool(ds_res.get("fumble", False))
    stab = bool(ds_res.get("stabilized", False))
    exh = bool(ds_res.get("exhausted", False))
    succ = bool(ds_res.get("success", False))

    if crit:
        msg = "Natural 20! ฟื้นคืนสติกลับมาที่ 1 HP"
    elif exh:
        msg = f"ทอยได้ {roll} — พลาดครบ 3 ครั้ง หมดสติและพ่ายแพ้การต่อสู้"
    elif stab:
        msg = f"ทอยได้ {roll} — สำเร็จครบ 3 ครั้ง อาการเสถียรแล้ว"
    elif fumble:
        msg = "Natural 1! พลาด 2 จุด"
    elif succ:
        msg = f"ทอยได้ {roll} · ผ่าน DC 10"
    else:
        msg = f"ทอยได้ {roll} · พลาด DC 10"

    return DeathSaveRollDTO(
        roll=roll,
        dc=int(ds_res.get("dc", 10) or 10),
        success=succ,
        critical=crit,
        fumble=fumble,
        stabilized=stab,
        exhausted=exh,
        message_th=msg,
    )


def serialize_victory_outcome(
    cs: Dict[str, Any],
    player: Dict[str, Any],
) -> CombatVictoryDTO:
    item_cat = character_creator._load_catalog("item_catalog.json")
    xp_gained = int(cs.get("xp_gained", 0) or 0)
    gold_looted = int(cs.get("gold_looted", 0) or 0)
    raw_items = list(cs.get("items_looted") or [])
    items_looted = [_item_display_name(str(iid), item_cat) for iid in raw_items if iid]
    leveled_up = bool(cs.get("leveled_up", False))
    new_level = int(player.get("level", 1) or 1)
    pacifist = bool(cs.get("pacifist_victory", False))

    parts = [f"ได้รับ {xp_gained} XP"]
    if gold_looted > 0:
        parts.append(f"ทอง {format_gsc(gold_looted)}")
    if items_looted:
        parts.append(f"ไอเทม: {', '.join(items_looted)}")
    if leveled_up:
        parts.append(f"เลเวลอัปเป็น Lv.{new_level}")
    summary = "เอาชนะศัตรูทั้งหมดได้สำเร็จ · " + " · ".join(parts)

    return CombatVictoryDTO(
        xp_gained=xp_gained,
        gold_looted=gold_looted,
        items_looted=items_looted,
        leveled_up=leveled_up,
        new_level=new_level,
        pacifist_victory=pacifist,
        summary_th=summary,
    )


def serialize_defeat_outcome(
    downed_res: Dict[str, Any],
    player: Dict[str, Any],
    world: Dict[str, Any],
) -> CombatDefeatDTO:
    """D1: All 3 non-permanent defeat outcomes matching resolve_downed_outcome()."""
    item_cat = character_creator._load_catalog("item_catalog.json")
    outcome = str(downed_res.get("outcome") or "robbed_and_left")
    penalty = downed_res.get("penalty") if isinstance(downed_res.get("penalty"), dict) else {}
    hp_dict = player.get("hp") if isinstance(player.get("hp"), dict) else {}
    hp_max = max(1, int(hp_dict.get("max", 10) or 10))
    hp_cur = max(0, int(hp_dict.get("current", 1) or 0))

    if outcome == "robbed_and_left":
        gold_lost = int(penalty.get("gold_lost", 0) or 0)
        raw_lost = list(penalty.get("items_lost") or [])
        items_lost = [_item_display_name(str(iid), item_cat) for iid in raw_lost if iid]
        rel_id = str(penalty.get("relocated_to") or world.get("current_location") or "")
        rel_room = dungeon_manager._get_room(rel_id, world) if rel_id else None
        rel_name = str(rel_room.get("name")) if isinstance(rel_room, dict) and rel_room.get("name") else rel_id.replace("_", " ").title()
        return CombatDefeatDTO(
            outcome="robbed_and_left",
            title_th="ถูกปล้นแล้วฟื้น",
            summary_th=f"เจ้าหมดสติและถูกปล้นกลางทาง ก่อนจะฟื้นขึ้นมาอย่างปลอดภัยที่ {rel_name} ด้วยพลังชีวิต 1 HP",
            gold_lost=gold_lost,
            items_lost=items_lost,
            hp_after=1,
            hp_max=hp_max,
            relocated_to_id=rel_id or None,
            relocated_to_name=rel_name or None,
            status="normal",
        )

    if outcome == "captured":
        hp_after = int(penalty.get("hp_set_to") or hp_cur or 1)
        return CombatDefeatDTO(
            outcome="captured",
            title_th="ถูกจับเป็นเชลย",
            summary_th="ศัตรูไม่ปลิดชีวิตเจ้า แต่จับตัวเจ้าเอาไว้เป็นเชลย เตรียมหาทางเอาตัวรอดต่อไป",
            hp_after=hp_after,
            hp_max=hp_max,
            status="captive",
        )

    # rescued_by_npc
    hp_restored = int(penalty.get("hp_restored") or penalty.get("hp_now") or max(1, hp_max // 2))
    return CombatDefeatDTO(
        outcome="rescued_by_npc",
        title_th="มีผู้ช่วยเหลือไว้",
        summary_th=f"นักเดินทางผู้ผ่านทางเข้ามาช่วยชีวิตเจ้าไว้ได้ทัน ฟื้นคืนสติด้วย {hp_restored}/{hp_max} HP",
        hp_after=hp_restored,
        hp_max=hp_max,
        status="normal",
    )


def serialize_combat_state(
    character_name: str,
    player: Dict[str, Any],
    world: Dict[str, Any],
) -> CombatStateDTO:
    session_dto = serialize_game_session(character_name, player, world)
    cs = world.get("combat_state")
    if not isinstance(cs, dict) or cs.get("status") != "active":
        return CombatStateDTO(active=False, session=session_dto)

    player_c = cs.get("player_combatant") if isinstance(cs.get("player_combatant"), dict) else {}
    enemies_raw = list(cs.get("enemies") or [])
    allies_raw = list(cs.get("companions") or [])
    by_id: Dict[str, Tuple[str, Dict[str, Any]]] = {"player": ("player", player_c)}
    for e in enemies_raw:
        if isinstance(e, dict) and e.get("id"):
            by_id[str(e["id"])] = ("enemy", e)
    for a in allies_raw:
        if isinstance(a, dict) and a.get("id"):
            by_id[str(a["id"])] = ("ally", a)

    turn_order_ids = list(cs.get("turn_order") or [])
    turn_idx = int(cs.get("turn_index", 0) or 0)
    turn_chips: List[TurnOrderChipDTO] = []
    for idx, cid in enumerate(turn_order_ids):
        side, obj = by_id.get(str(cid), ("enemy", {}))
        if not obj:
            continue
        hp_cur = int((obj.get("hp") or {}).get("current", 0) or 0)
        turn_chips.append(
            TurnOrderChipDTO(
                id=str(cid),
                name=str(obj.get("name") or cid),
                side=side,
                is_current=(cid == "player") or (idx == turn_idx and "player" not in turn_order_ids),
                is_downed=(hp_cur <= 0),
                initiative=int(obj.get("initiative", 0) or 0),
            )
        )

    boss_keys = tuple(getattr(combat_manager, "BOSS_PHASE_CONFIGS", {}).keys())
    enemies_dto: List[CombatEnemyDTO] = []
    for i, e in enumerate(enemies_raw):
        if not isinstance(e, dict):
            continue
        e_id = str(e.get("id") or f"enemy_{i}")
        e_mid = str(e.get("monster_id") or "").lower()
        e_id_low = e_id.lower()
        e_is_boss = bool(e.get("is_boss")) or any(
            bk == e_mid or e_id_low.startswith(bk) for bk in boss_keys
        )
        raw_cr = e.get("challenge_rating")
        try:
            e_cr = float(raw_cr) if raw_cr is not None and not isinstance(raw_cr, bool) else None
        except (TypeError, ValueError):
            e_cr = None
        e_hp = e.get("hp") or {}
        e_temp_hp = max(0, int(e_hp.get("temp", e.get("temp_hp", 0)) or 0))
        enemies_dto.append(
            CombatEnemyDTO(
                id=e_id,
                name=str(e.get("name") or e.get("id") or "Enemy"),
                hp_current=max(0, int(e_hp.get("current", 0) or 0)),
                hp_max=max(1, int(e_hp.get("max", 1) or 1)),
                ac=int(e.get("ac", 10) or 10),
                downed=int(e_hp.get("current", 0) or 0) <= 0,
                has_high_ground=bool(e.get("has_high_ground", False)),
                conditions=_serialize_conditions(e),
                challenge_rating=e_cr,
                is_boss=e_is_boss,
                phase2_active=bool(e.get("_phase2_triggered", False)),
                temp_hp=e_temp_hp,
            )
        )

    comp_actions_used = cs.get("companion_actions_used") if isinstance(cs.get("companion_actions_used"), dict) else {}
    comp_mv_used = cs.get("companion_movement_used_ft") if isinstance(cs.get("companion_movement_used_ft"), dict) else {}
    comp_heals_used = cs.get("companion_heals_used") if isinstance(cs.get("companion_heals_used"), dict) else {}
    comp_skills_used = cs.get("companion_skills_used") if isinstance(cs.get("companion_skills_used"), dict) else {}
    _healer_classes = {"cleric", "bard", "paladin", "druid", "ranger"}

    allies_dto: List[CombatAllyDTO] = []
    for i, a in enumerate(allies_raw):
        if not isinstance(a, dict):
            continue
        aid = str(a.get("id") or f"ally_{i}")
        a_cls = state_manager.companion_class_key(a)
        a_lvl = max(1, int(a.get("level", 1) or 1))
        a_used = int(comp_actions_used.get(aid, 0) or 0)
        a_mv_rem = max(0, 30 - int(comp_mv_used.get(aid, 0) or 0))
        a_can_heal = a_cls in _healer_classes
        a_heal_max = (1 + a_lvl // 3) if a_can_heal else 0
        a_heal_rem = max(0, a_heal_max - int(comp_heals_used.get(aid, 0) or 0))
        skill_info = state_manager.get_companion_class_skill(a_cls)
        sk_max = int(skill_info.get("max_uses", 1) or 1)
        sk_rem = max(0, sk_max - int(comp_skills_used.get(aid, 0) or 0))
        a_atks = a.get("attacks") if isinstance(a.get("attacks"), list) else []
        atk_label = ""
        if a_atks and isinstance(a_atks[0], dict):
            atk_label = f"{a_atks[0].get('name', 'Attack')} (+{int(a_atks[0].get('attack_bonus', 0) or 0)} · {a_atks[0].get('damage', '1d6')})"
        allies_dto.append(
            CombatAllyDTO(
                id=aid,
                name=str(a.get("name") or "Ally"),
                class_name=a_cls.title(),
                level=a_lvl,
                hp_current=max(0, int((a.get("hp") or {}).get("current", 0) or 0)),
                hp_max=max(1, int((a.get("hp") or {}).get("max", 1) or 1)),
                ac=int(a.get("ac", 10) or 10),
                downed=int((a.get("hp") or {}).get("current", 0) or 0) <= 0,
                has_high_ground=bool(a.get("has_high_ground", False)),
                actions_remaining=0 if combat_manager._get_condition_set(a) & {
                    "stunned", "held", "paralyzed", "sleeping"
                } else max(0, 1 - a_used),
                movement_ft=a_mv_rem,
                can_heal=a_can_heal,
                heals_remaining=a_heal_rem,
                primary_attack_label=atk_label,
                class_skill_name=str(skill_info.get("name") or ""),
                class_skill_desc_th=str(skill_info.get("desc_th") or ""),
                class_skill_remaining=sk_rem,
                class_skill_max=sk_max,
                class_skill_needs_enemy=bool(skill_info.get("needs_enemy", True)),
                conditions=_serialize_conditions(a),
            )
        )

    raw_attacks = list(player_c.get("attacks") or [])
    if not raw_attacks:
        raw_attacks = [
            {
                "name": "Unarmed Strike",
                "attack_bonus": 2,
                "damage": "1+0",
                "damage_type": "bludgeoning",
                "ranged": False,
            }
        ]
    weapons_dto: List[CombatWeaponOptionDTO] = []
    for idx, atk in enumerate(raw_attacks):
        winfo = combat_manager.get_weapon_action_info(atk)
        wname = str(winfo.get("name") or "")
        weapons_dto.append(
            CombatWeaponOptionDTO(
                index=idx,
                name=str(atk.get("name") or "Attack"),
                attack_bonus=int(atk.get("attack_bonus", 0) or 0),
                damage=str(atk.get("damage") or "1d4"),
                damage_type=str(atk.get("damage_type") or ""),
                ranged=bool(atk.get("ranged", False)),
                weapon_action_name=wname,
                weapon_action_desc=WEAPON_ACTION_DESC_TH.get(wname, str(winfo.get("description") or "")),
            )
        )

    cls_id = str(player.get("class") or player_c.get("class") or "").strip().lower()
    sub_id = str(player.get("subclass") or player_c.get("subclass") or "").strip().lower()
    lvl = int(player.get("level") or player_c.get("level") or 1)
    slots = player.get("spell_slots") if isinstance(player.get("spell_slots"), dict) else {}
    has_smite_slot = any(
        isinstance(slots.get(k), dict) and int(slots[k].get("current", 0) or 0) > 0
        for k in ("1", "2", "3", "4", "5", "6")
    )
    sup_pool = (player.get("class_resources") or {}).get("superiority_dice") or {}
    sup_cur = int(sup_pool.get("current", 0) or 0) if isinstance(sup_pool, dict) else 0
    sup_max = int(sup_pool.get("max", 0) or 0) if isinstance(sup_pool, dict) else 0
    bi_pool = player.get("bardic_inspiration") or {}
    bi_cur = int(bi_pool.get("current", 0) or 0) if isinstance(bi_pool, dict) else 0
    maneuvers_list = (
        [{"id": mid, "name": lbl, "desc": dsc} for mid, (lbl, dsc) in MANEUVER_OPTIONS_TH.items()]
        if (cls_id == "fighter" and sub_id == "battle_master" and lvl >= 3 and sup_cur > 0)
        else []
    )

    attack_mods = CombatAttackModifiersDTO(
        can_divine_smite=(cls_id == "paladin" and has_smite_slot),
        can_reckless_attack=(cls_id == "barbarian" and lvl >= 2),
        has_extra_attack=(
            (lvl >= 5 and (
                cls_id in ("fighter", "paladin", "barbarian", "ranger", "monk")
                or (cls_id == "bard" and sub_id == "college_of_swords")
                or (cls_id == "warlock" and sub_id == "the_hexblade")
            ))
            or (lvl >= 6 and cls_id == "bard" and sub_id == "college_of_valour")
        ),
        superiority_dice_current=sup_cur,
        superiority_dice_max=sup_max,
        maneuvers=maneuvers_list,
        can_defensive_flourish=(cls_id == "bard" and sub_id == "college_of_swords" and lvl >= 3 and bi_cur > 0),
        bardic_inspiration_current=bi_cur,
        bardic_die=bardic_die(player),
    )

    econ = get_combat_action_economy(player_c, player, cs)
    w_avail = bool(
        player.get("weapon_actions_available", True)
        and player_c.get("weapon_actions_available", True)
    )
    has_sp = state_manager.has_spells(player)

    surf_obj = cs.get("room_surface") if isinstance(cs.get("room_surface"), dict) else {}
    surf_raw = surf_obj.get("type")
    surf_label = SURFACE_LABELS_TH.get(str(surf_raw), str(surf_raw)) if surf_raw else None
    hazards_labels = [HAZARD_LABELS_TH.get(str(h), str(h).replace("_", " ")) for h in (cs.get("room_hazards") or [])]

    pending_summary = [format_combat_event_th(ev)[0] for ev in (cs.get("pending_player_actions") or []) if isinstance(ev, dict)]
    last_rs = cs.get("last_round_summary")
    round_summary_dto = CombatRoundSummaryDTO(**last_rs) if isinstance(last_rs, dict) and "round_num" in last_rs else None

    p_hp = player_c.get("hp") if isinstance(player_c.get("hp"), dict) else (player.get("hp") or {})
    p_hp_cur = max(0, int(p_hp.get("current", 0) or 0))
    p_hp_max = max(1, int(p_hp.get("max", 10) or 10))
    p_hp_temp = max(0, int(p_hp.get("temp", 0) or 0))

    ds_raw = player_c.get("death_saves") if isinstance(player_c.get("death_saves"), dict) else {}
    last_ds_raw = cs.get("last_death_save")
    last_ds_dto = DeathSaveRollDTO(**last_ds_raw) if isinstance(last_ds_raw, dict) and "roll" in last_ds_raw else None
    ds_dto = DeathSaveStateDTO(
        active=(p_hp_cur <= 0),
        success_count=min(3, max(0, int(ds_raw.get("success", 0) or 0))),
        fail_count=min(3, max(0, int(ds_raw.get("fail", 0) or 0))),
        stabilized=bool(cs.get("player_stabilized", False)),
        last_roll=last_ds_dto,
    )

    conc_id = player.get("concentration")
    conc_name = None
    if conc_id:
        sp_cat = state_manager.get_spell_catalog(world)
        conc_name = str((sp_cat.get(conc_id) or {}).get("name") or str(conc_id).replace("_", " ").title())

    battlemap = serialize_battlemap(cs, player, world, econ)
    return CombatStateDTO(
        guide=combat_manager.battle_guide(cs, world, econ.movement_ft),
        active=True,
        round=int(cs.get("round", 1) or 1),
        turn_order=turn_chips,
        player_name=str(player_c.get("name") or player.get("name") or character_name),
        player_hp_current=p_hp_cur,
        player_hp_max=p_hp_max,
        player_hp_temp=p_hp_temp,
        player_ac=int(player_c.get("ac") or player.get("ac") or 10),
        player_conditions=_serialize_conditions(player_c),
        player_concentration=conc_name,
        action_economy=econ,
        enemies=enemies_dto,
        allies=allies_dto,
        weapons=weapons_dto,
        weapon_actions_available=w_avail,
        attack_modifiers=attack_mods,
        class_abilities=serialize_combat_class_abilities(player_c, player, econ),
        consumables=serialize_combat_consumables(player, econ),
        spells=serialize_combat_spells(player, world, econ),
        has_spells=has_sp,
        room_surface=surf_label,
        room_surface_duration=int(surf_obj.get("duration", 0) or 0),
        smoke_active=bool(cs.get("smoke_active", False)),
        room_hazards=hazards_labels,
        pending_actions_summary=pending_summary,
        round_summary=round_summary_dto,
        death_save=ds_dto,
        battlemap=battlemap,
        session=session_dto,
    )


# ── Phase 5: NPC / Pickpocket / Town / Travel / Rest Serializers ───────────

NPC_SECRET_THRESHOLD = 15
COMPANION_SECRET_THRESHOLD = 65
SHORT_REST_AMBUSH_PCT = 15
LONG_REST_AMBUSH_PCT = 25

DIRECTION_LABELS_TH: Dict[str, str] = {
    "north": "เหนือ",
    "east": "ตะวันออก",
    "south": "ใต้",
    "west": "ตะวันตก",
}

PERIOD_LABELS_TH_MAP: Dict[str, str] = {
    "morning": "เช้า",
    "afternoon": "บ่าย",
    "evening": "เย็น",
    "night": "กลางคืน",
}

BOARD_TYPE_LABELS_TH: Dict[str, str] = {
    "bounty": "ล่า",
    "delivery": "ส่งของ",
    "rumor": "ข่าวลือ",
    "mediation": "ไกล่เกลี่ย",
    "event_quest": "ภารกิจพิเศษ",
}

BOARD_STATUS_LABELS_TH: Dict[str, str] = {
    "expired": "หมดเวลา",
    "available": "รับได้",
    "accepted": "กำลังทำ",
    "completed": "สำเร็จแล้ว",
}


def _copper_to_gsc_dto(total_cp: int) -> CurrencyDTO:
    cp_rem = max(0, int(total_cp))
    gp = cp_rem // 100
    cp_rem %= 100
    sp = cp_rem // 10
    cp = cp_rem % 10
    return CurrencyDTO(gp=gp, sp=sp, cp=cp, text=format_gsc(gp, sp, cp))


def _resolve_npc_dict(npc_id: str, world: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    gen_npcs = world.get("generated_npcs") if isinstance(world.get("generated_npcs"), dict) else {}
    if npc_id in gen_npcs and isinstance(gen_npcs[npc_id], dict):
        return gen_npcs[npc_id]
    party = world.get("party") if isinstance(world.get("party"), dict) else {}
    for list_key in ("companions", "former_companions"):
        for comp in party.get(list_key) or []:
            if isinstance(comp, dict) and str(comp.get("id") or "") == npc_id:
                return comp
    npc_cat = _load_npc_catalog()
    if npc_id in npc_cat and isinstance(npc_cat[npc_id], dict):
        return npc_cat[npc_id]
    for list_key in ("companions", "former_companions"):
        for comp in party.get(list_key) or []:
            if isinstance(comp, dict) and str(comp.get("name") or "") == npc_id:
                return comp
    resolved = state_manager.resolve_npc(npc_id, world)
    return resolved if isinstance(resolved, dict) else None


def _compute_sleight_of_hand_mod(player: Dict[str, Any]) -> int:
    stats = player.get("stats") or {}
    dex_mod = int(state_manager.get_modifier(stats.get("DEX", 10)))
    is_prof = bool(state_manager.is_proficient("Sleight of Hand", player))
    prof = int(player.get("proficiency_bonus", 2) or 2) if is_prof else 0
    active_eff = state_manager.get_active_effects(player) if hasattr(state_manager, "get_active_effects") else {}
    sk_bonus = int((active_eff.get("skill_bonus") or {}).get("Sleight of Hand", 0) or 0)
    return dex_mod + prof + sk_bonus


def serialize_npc_detail(
    npc_id: str,
    player: Dict[str, Any],
    world: Dict[str, Any],
) -> Optional[NpcDetailDTO]:
    npc_data = _resolve_npc_dict(npc_id, world)
    if not isinstance(npc_data, dict):
        return None

    name = str(npc_data.get("name") or npc_id.replace("_", " ").title())
    role = str(npc_data.get("role") or "")
    rels = world.get("npc_relationships") if isinstance(world.get("npc_relationships"), dict) else {}
    attitude = int(rels.get(npc_id, 0) or 0)
    attitude_text = f"ความสัมพันธ์ {attitude:+d}"

    # D2: Keep companion approval (0..100) strictly separate from NPC attitude (-100..+100)
    companions = (world.get("party") or {}).get("companions") or []
    is_comp = any(isinstance(c, dict) and str(c.get("id") or "") == npc_id for c in companions)
    comp_approval: Optional[int] = None
    if is_comp:
        ca_map = world.get("companions_approval") or {}
        if isinstance(ca_map.get(npc_id), dict):
            comp_approval = int(ca_map[npc_id].get("approval", 50) or 50)
        else:
            comp_approval = 50

    raw_secret = str(npc_data.get("secret") or "").strip()
    has_secret = bool(raw_secret)
    secret_progress = min(max(attitude, 0), NPC_SECRET_THRESHOLD)
    secret_unlocked = has_secret and (
        attitude >= NPC_SECRET_THRESHOLD
        or (comp_approval is not None and comp_approval >= COMPANION_SECRET_THRESHOLD)
    )

    dc = int(npc_data.get("passive_perception", npc_data.get("dc", 13)) or 13)
    soh_mod = _compute_sleight_of_hand_mod(player)
    chance_pct = int(state_manager.calculate_check_success_chance(soh_mod, dc, has_advantage=False))

    item_cat = character_creator._load_catalog("item_catalog.json")
    targets: List[PickpocketTargetItemDTO] = []
    gold_amt = int(npc_data.get("gold", 0) or 0)
    if gold_amt > 0:
        targets.append(
            PickpocketTargetItemDTO(
                item_id="gold",
                name=f"ถุงทอง ({gold_amt} G)",
                quantity=1,
                value_gold=gold_amt,
                dc=dc,
                chance_pct=chance_pct,
                risk_bounty_gp=max(20, gold_amt * 2),
            )
        )
    for it in npc_data.get("inventory") or []:
        if not isinstance(it, dict):
            continue
        iid = str(it.get("item_id") or "")
        qty = int(it.get("quantity", 1) or 0)
        if not iid or qty <= 0:
            continue
        i_info = item_cat.get(iid) or (world.get("generated_items") or {}).get(iid) or {}
        val = int(i_info.get("value_gold", 10) or 10)
        targets.append(
            PickpocketTargetItemDTO(
                item_id=iid,
                name=_item_display_name(iid, item_cat),
                quantity=qty,
                value_gold=val,
                dc=dc,
                chance_pct=chance_pct,
                risk_bounty_gp=max(20, val * 2),
            )
        )

    combat_active = isinstance(world.get("combat_state"), dict) and world["combat_state"].get("status") == "active"
    can_pp = (not combat_active) and len(targets) > 0
    pp_reason = (
        COMBAT_LOCK_REASON_TH
        if combat_active
        else (f"{name} ไม่มีของให้ขโมย" if not targets else None)
    )

    party_full = len(companions) >= state_manager.MAX_PARTY_COMPANIONS
    if is_comp:
        can_recruit = False
        recruit_reason: Optional[str] = "อยู่ในปาร์ตี้แล้ว"
        can_dismiss = not combat_active
        dismiss_reason: Optional[str] = COMBAT_LOCK_REASON_TH if combat_active else None
    elif combat_active:
        can_recruit = False
        recruit_reason = COMBAT_LOCK_REASON_TH
        can_dismiss = False
        dismiss_reason = None
    elif party_full:
        can_recruit = False
        recruit_reason = f"ปาร์ตี้เต็มแล้ว ({len(companions)}/{state_manager.MAX_PARTY_COMPANIONS})"
        can_dismiss = False
        dismiss_reason = None
    elif attitude < -20:
        can_recruit = False
        recruit_reason = "ความสัมพันธ์ต่ำเกินไป (ต้อง ≥ -20)"
        can_dismiss = False
        dismiss_reason = None
    else:
        can_recruit = True
        recruit_reason = None
        can_dismiss = False
        dismiss_reason = None

    return NpcDetailDTO(
        memories=memories(world, npc_id),
        id=str(npc_id),
        name=name,
        role=role,
        attitude=attitude,
        attitude_text=attitude_text,
        has_secret=has_secret,
        secret_threshold=NPC_SECRET_THRESHOLD,
        secret_progress=secret_progress,
        secret_unlocked=secret_unlocked,
        secret_text=raw_secret if secret_unlocked else None,
        is_companion=is_comp,
        companion_approval=comp_approval,
        can_recruit=can_recruit,
        recruit_disabled_reason=recruit_reason,
        can_dismiss=can_dismiss,
        dismiss_disabled_reason=dismiss_reason,
        passive_perception=dc,
        pickpocket_targets=targets,
        can_pickpocket=can_pp,
        pickpocket_disabled_reason=pp_reason,
    )


def serialize_npc_page_state(
    npc_id: str,
    character_name: str,
    player: Dict[str, Any],
    world: Dict[str, Any],
) -> Optional[NpcPageStateDTO]:
    npc_dto = serialize_npc_detail(npc_id, player, world)
    if npc_dto is None:
        return None
    scene_dto = serialize_scene_state(character_name, player, world)
    return NpcPageStateDTO(
        npc=npc_dto,
        npcs_in_room=scene_dto.npcs_in_room,
        other_npcs_in_area=scene_dto.other_npcs_in_area,
        location_name=scene_dto.session.location_name,
        dialogue_log=scene_dto.narrative_log,
        choices=scene_dto.choices,
        suggestions_status=scene_dto.suggestions_status,
        suggestions_notice=scene_dto.suggestions_notice,
        session=scene_dto.session,
    )


def serialize_town_state(
    character_name: str,
    player: Dict[str, Any],
    world: Dict[str, Any],
) -> TownStateDTO:
    session_dto = serialize_game_session(character_name, player, world)
    room = dungeon_manager.get_current_room(world) or {}
    svc = compute_room_service_flags(room)
    lock_reason = activity_lock(player, world)
    currency = serialize_currency(player)

    if lock_reason:
        return TownStateDTO(
            accessible=False,
            unavailable_reason=lock_reason,
            location_name=session_dto.location_name,
            period_th=session_dto.period_th,
            currency=currency,
            session=session_dto,
        )

    if not svc["can_access_town_services"]:
        return TownStateDTO(
            accessible=False,
            unavailable_reason="พื้นที่นี้ไม่มีร้านค้าหรือกระดานภารกิจ (เข้าได้เฉพาะในเมืองหรือโรงเตี๊ยม)",
            location_name=session_dto.location_name,
            period_th=session_dto.period_th,
            currency=currency,
            session=session_dto,
        )

    shop_cat = state_manager._get_shop_catalog()
    item_cat = character_creator._load_catalog("item_catalog.json")
    cur_period = str((world.get("game_time") or {}).get("period") or "morning")
    cur_day = int((world.get("game_time") or {}).get("day", 1) or 1)
    player_total_cp = int(state_manager.get_total_copper(player))

    shops_dto: List[ShopDTO] = []
    for sid in room.get("shops") or []:
        s_data = shop_cat.get(sid)
        if not isinstance(s_data, dict):
            continue
        open_periods = list(s_data.get("open_periods") or [])
        open_periods_th = [PERIOD_LABELS_TH_MAP.get(p, p) for p in open_periods]
        is_open = (not open_periods) or (cur_period in open_periods)
        closed_reason = (
            f"ปิดให้บริการในช่วง{session_dto.period_th} (เปิดช่วง {', '.join(open_periods_th)})"
            if not is_open
            else None
        )

        from state.economy import market_terms, stock
        haggle_info, eff_sell_mult, market_note = market_terms(world, sid, s_data)
        haggled_today = haggle_info.get("haggled_day") == cur_day
        guild_discount = dungeon_manager.get_faction_reputation(world).get("merchants_guild", 0) >= 20
        sell_ids = list(s_data.get("sell_items") or [])
        if haggle_info.get("secret_unlocked") and haggle_info.get("secret_item_id"):
            if haggle_info["secret_item_id"] not in sell_ids:
                sell_ids.append(haggle_info["secret_item_id"])

        items_for_sale: List[ShopItemDTO] = []
        for iid in sell_ids:
            i_info = item_cat.get(iid) or (world.get("generated_items") or {}).get(iid) or {}
            if not i_info and iid == haggle_info.get("secret_item_id"):
                i_info = haggle_info.get("secret_item") or {}
            cost = state_manager.get_item_price_breakdown(i_info, eff_sell_mult)
            c_gp = int(cost.get("gp", 0) or 0)
            c_sp = int(cost.get("sp", 0) or 0)
            c_cp = int(cost.get("cp", 0) or 0)
            price_total_cp = c_gp * 100 + c_sp * 10 + c_cp
            affordable = bool(state_manager.can_afford(player, gp=c_gp, sp=c_sp, cp=c_cp))
            shortage_text = None
            if not affordable:
                diff_dto = _copper_to_gsc_dto(price_total_cp - player_total_cp)
                shortage_text = f"เงินไม่พอ (ขาดอีก {diff_dto.text})"
            items_for_sale.append(
                ShopItemDTO(
                    type=str(i_info.get("type") or "other"),
                    comparison=comparison(player, iid, i_info, item_cat),
                    item_id=str(iid),
                    name=_item_display_name(str(iid), item_cat),
                    description_th=ITEM_DESC_TH.get(str(iid), str(i_info.get("description") or "")),
                    price=CurrencyDTO(gp=c_gp, sp=c_sp, cp=c_cp, text=format_gsc(c_gp, c_sp, c_cp)),
                    stock=stock(world, sid, iid, i_info),
                    can_afford=affordable,
                    shortage_text=shortage_text,
                    is_secret=(iid == haggle_info.get("secret_item_id")),
                )
            )

        buy_mult = float(s_data.get("buy_multiplier", 0.5))
        sellable_items: Dict[str, SellableItemDTO] = {}
        for inv_it in player.get("inventory") or []:
            if not isinstance(inv_it, dict) or inv_it.get("equipped"):
                continue
            iid = str(inv_it.get("item_id") or "")
            qty = int(inv_it.get("quantity", 1) or 0)
            if not iid or qty <= 0:
                continue
            i_info = state_manager._inventory_item_info(inv_it, item_cat)
            if bool(i_info.get("cursed")) or bool(i_info.get("cannot_unequip")):
                continue
            # Trade requests select by id, including food stacks of different ages.
            if iid in sellable_items:
                sellable_items[iid].quantity += qty
                continue
            gain = state_manager.get_item_sell_breakdown(i_info, buy_mult)
            g_gp = int(gain.get("gp", 0) or 0)
            g_sp = int(gain.get("sp", 0) or 0)
            g_cp = int(gain.get("cp", 0) or 0)
            if not (g_gp or g_sp or g_cp):
                continue
            sellable_items[iid] = SellableItemDTO(
                item_id=iid,
                name=_item_display_name(iid, item_cat),
                quantity=qty,
                sell_price=CurrencyDTO(gp=g_gp, sp=g_sp, cp=g_cp, text=format_gsc(g_gp, g_sp, g_cp)),
            )

        shops_dto.append(
            ShopDTO(
                id=str(sid),
                name=str(s_data.get("name") or sid.replace("_", " ").title()),
                description=str(s_data.get("description") or ""),
                is_open=is_open,
                open_periods_th=open_periods_th,
                closed_reason=closed_reason,
                market_note=market_note,
                items_for_sale=items_for_sale,
                sellable_items=list(sellable_items.values()),
                can_haggle_today=(not haggled_today),
                haggle_discount_pct=int(haggle_info.get("discount_percent", 0) or 0) if haggled_today else 0,
                secret_unlocked=bool(haggle_info.get("secret_unlocked", False)),
                guild_discount_active=guild_discount,
            )
        )

    board_dto: List[NoticeBoardCardDTO] = []
    has_active_med = False
    if svc["has_notice_board"]:
        raw_entries = dungeon_manager.get_notice_board(world)
        inv_ids = {
            str(it.get("item_id"))
            for it in (player.get("inventory") or [])
            if isinstance(it, dict) and not it.get("equipped") and int(it.get("quantity", 1) or 0) > 0
        }
        cleared = set(world.get("cleared_rooms") or [])
        gen_npcs = world.get("generated_npcs") or {}
        for entry in raw_entries:
            if not isinstance(entry, dict):
                continue
            e_type = str(entry.get("type") or "side")
            e_status = str(entry.get("status") or "available")
            if e_type == "mediation" and e_status != "completed":
                has_active_med = True

            # D13: Rumor cards strictly omit ALL reward fields!
            if e_type == "rumor":
                r_gold = None
                r_xp = None
                r_text = None
                pac_text = None
            else:
                g_val = int(entry.get("reward_gold", 0) or 0)
                xp_val = int(entry.get("reward_xp", 0) or 0)
                r_gold = g_val if g_val > 0 else None
                r_xp = xp_val if xp_val > 0 else None
                r_parts = []
                if r_gold:
                    r_parts.append(format_gsc(r_gold))
                if r_xp:
                    r_parts.append(f"{r_xp} XP")
                r_text = " · ".join(r_parts) if r_parts else None
                pac_text = "โบนัสเจรจาสันติ +25 G" if e_type == "bounty" else None

            can_complete = False
            complete_lbl = None
            if e_status == "accepted":
                if e_type == "delivery":
                    tgt_item = str(entry.get("target_item") or "")
                    if tgt_item and tgt_item in inv_ids:
                        can_complete = True
                        complete_lbl = "ส่งมอบสินค้า"
                elif e_type == "bounty":
                    tgt_rm = str(entry.get("target_room_id") or "")
                    tgt_mon = str(entry.get("target_monster") or "")
                    if (tgt_rm in cleared) or bool(entry.get("pacified_completed")) or (f"pacified_{tgt_mon}" in gen_npcs):
                        can_complete = True
                        complete_lbl = "ส่งมอบภารกิจล่า"

            loc_name = str(entry.get("target_room_name") or "").strip() or None
            board_dto.append(
                NoticeBoardCardDTO(
                    advice=relief_advice(world) if can_complete and r_gold else [],
                    outcome=str(entry.get("outcome") or ""),
                    deadline=calendar.deadline_label(entry, world),
                    id=str(entry.get("id") or ""),
                    type=e_type,
                    type_label_th=BOARD_TYPE_LABELS_TH.get(e_type, e_type),
                    title=str(entry.get("title") or "ประกาศ"),
                    description=str(entry.get("description") or ""),
                    status=e_status,
                    status_label_th=BOARD_STATUS_LABELS_TH.get(e_status, e_status),
                    reward_gold=r_gold,
                    reward_xp=r_xp,
                    reward_text=r_text,
                    pacifist_bonus_text=pac_text,
                    location_name=loc_name,
                    can_accept=(e_status == "available"),
                    can_complete=can_complete,
                    complete_label_th=complete_lbl,
                )
            )

    note, allowed = calendar.patrol_state(world)
    return TownStateDTO(
        patrol_note=note,
        can_patrol=allowed,
        accessible=True,
        location_name=session_dto.location_name,
        period_th=session_dto.period_th,
        currency=currency,
        shops=shops_dto,
        has_notice_board=svc["has_notice_board"],
        notice_board=board_dto,
        has_active_mediation=has_active_med,
        session=session_dto,
    )


def serialize_travel_state(
    character_name: str,
    player: Dict[str, Any],
    world: Dict[str, Any],
) -> TravelStateDTO:
    session_dto = serialize_game_session(character_name, player, world)
    lock_reason = activity_lock(player, world)
    cur_room_id = str(world.get("current_location") or "")
    cur_room = dungeon_manager.get_current_room(world) or {}
    cur_type = str(cur_room.get("type") or "town")
    visited_ids = list(world.get("visited_rooms") or [])
    visited_set = set(visited_ids)
    cleared_set = set(world.get("cleared_rooms") or [])

    exits_raw = dungeon_manager.get_available_exits(world) or {}
    from state.camp import camp_plan, meal_note
    after = state_manager.preview_rest_time(world)["short_rest_after"]
    outdoor_note = ""
    if after["period_changed"]:
        outdoor_note = f"เข้าสู่ช่วง{after['period_th']} · " + meal_note(camp_plan(player, world, False))
    exits_dto: List[TravelExitDTO] = []
    for direction in ("north", "east", "south", "west"):
        dest_id = exits_raw.get(direction)
        if not dest_id:
            continue
        dest = dungeon_manager._get_room(str(dest_id), world)
        if not isinstance(dest, dict):
            continue
        d_type = str(dest.get("type") or "wilderness")
        d_safe = bool(dest.get("is_safe", d_type == "town"))
        d_cleared = str(dest_id) in cleared_set
        food = outdoor_note if d_type != "town" else ""
        event = encounter(world, dest)
        exits_dto.append(
            TravelExitDTO(
                direction=direction,
                direction_th=DIRECTION_LABELS_TH.get(direction, direction),
                room_id=str(dest_id),
                room_name=str(dest.get("name") or str(dest_id).replace("_", " ").title()),
                room_type=d_type,
                room_type_th=LOCATION_TYPE_LABELS_TH.get(d_type, d_type),
                is_safe=d_safe,
                is_cleared=d_cleared,
                is_visited=(str(dest_id) in visited_set),
                meal_note=food,
                encounter=event,
                requires_confirm=bool(food or event) or (not d_safe and not d_cleared),
            )
        )

    visited_dto: List[VisitedAreaDTO] = []
    for rid in visited_ids:
        r_obj = dungeon_manager._get_room(str(rid), world)
        r_type = str(r_obj.get("type") or "wilderness") if isinstance(r_obj, dict) else "wilderness"
        r_name = str(r_obj.get("name")) if isinstance(r_obj, dict) and r_obj.get("name") else str(rid).replace("_", " ").title()
        r_safe = bool(r_obj.get("is_safe", r_type == "town")) if isinstance(r_obj, dict) else False
        visited_dto.append(
            VisitedAreaDTO(
                room_id=str(rid),
                room_name=r_name,
                room_type_th=LOCATION_TYPE_LABELS_TH.get(r_type, r_type),
                is_current=(str(rid) == cur_room_id),
                is_safe=r_safe,
                is_cleared=(str(rid) in cleared_set),
            )
        )

    can_travel = not lock_reason
    return TravelStateDTO(
        arrival_th=f"วันที่ {after['day']} · {after['period_th']}",
        can_travel=can_travel,
        locked_reason=lock_reason,
        current_room_id=cur_room_id,
        current_room_name=session_dto.location_name,
        current_room_type_th=LOCATION_TYPE_LABELS_TH.get(cur_type, cur_type),
        day=session_dto.day,
        period_th=session_dto.period_th,
        exits=exits_dto,
        visited_areas=visited_dto,
        world_map=WorldMapDTO(**dungeon_manager.build_world_map_graph(world)),
        session=session_dto,
    )


def serialize_rest_preview(
    character_name: str,
    player: Dict[str, Any],
    world: Dict[str, Any],
) -> RestPreviewDTO:
    """D3: Deterministic rest preview strictly derived from preview_rest_time() & player state."""
    session_dto = serialize_game_session(character_name, player, world)
    lock_reason = activity_lock(player, world)
    room = dungeon_manager.get_current_room(world) or {}
    is_town = room.get("type") == "town"
    protected = bool(calendar.active_patrol(world) and calendar.active_patrol(world) == world.get("current_location"))
    is_safe = is_town or protected or bool(room.get("is_safe"))
    is_cleared = str(world.get("current_location") or "") in set(world.get("cleared_rooms") or [])
    has_sp = bool(state_manager.has_spells(player))

    prev = state_manager.preview_rest_time(world)
    cur = prev["current"]
    short_after = prev["short_rest_after"]
    long_after = prev["long_rest_after"]

    hp = player.get("hp") or {}
    hp_cur = max(0, int(hp.get("current", 0) or 0))
    hp_max = max(1, int(hp.get("max", 10) or 10))
    short_heal = max(1, hp_max // 2)

    short_effects: List[str] = [f"ฟื้นฟู HP +{short_heal} (ไม่เกิน {hp_max})", "สหายที่ยังมีสติฟื้นครึ่งหนึ่งของ HP สูงสุด", "รีชาร์จท่าไม้ตายอาวุธ"]
    cls_id = str(player.get("class") or "").strip().lower()
    resources = player.get("class_resources") or {}
    short_res_names = {
        "second_wind": "Second Wind",
        "action_surge": "Action Surge",
        "superiority_dice": "Superiority Dice",
        "channel_divinity": "Channel Divinity",
        "channel_oath": "Channel Oath",
    }
    for k, label in short_res_names.items():
        if k in resources:
            short_effects.append(f"รีชาร์จ {label}")
    if has_sp and (cls_id == "warlock" or resources.get("pact_magic")):
        short_effects.append("รีชาร์จสล็อตเวทมนตร์ Pact Magic")

    from state.camp import camp_plan, meal_note
    camp = camp_plan(player, world, is_town)
    long_effects = [f"ฟื้นฟู HP เต็ม ({hp_max}/{hp_max})", "รีชาร์จท่าไม้ตายอาวุธ"]
    if not is_town:
        meal = meal_note(camp)
        long_effects.append(meal)
        if short_after["period_changed"]:
            short_effects.append(meal)
    if is_town or camp["stews"] or camp["rations"] >= camp["needed"]:
        long_effects.append("ล้างสถานะอ่อนล้า")
    if has_sp:
        long_effects.append("ฟื้นฟูสล็อตเวทมนตร์ทั้งหมด")
    if resources:
        long_effects.append("รีชาร์จความสามารถประจำคลาสทั้งหมด")

    short_ambush_pct = SHORT_REST_AMBUSH_PCT if ((not is_safe) and (not is_town) and (not is_cleared)) else 0
    long_ambush_pct = LONG_REST_AMBUSH_PCT if ((not is_safe) and (not is_cleared)) else 0

    any_expended_slot = has_sp and any(
        isinstance(v, dict) and int(v.get("current", 0) or 0) < int(v.get("max", 0) or 0)
        for v in (player.get("spell_slots") or {}).values()
    )
    any_expended_res = any(
        isinstance(v, dict) and int(v.get("current", 0) or 0) < int(v.get("max", 0) or 0)
        for v in resources.values()
    )
    conds = {
        (c.get("condition") or c.get("name")) if isinstance(c, dict) else str(c)
        for c in (player.get("active_conditions") or [])
    }
    needs_long_rest = (
        (hp_cur < hp_max)
        or any_expended_slot
        or any_expended_res
        or ("exhausted" in conds)
        or (not bool(player.get("weapon_actions_available", True)))
    )

    short_dto = RestOptionDTO(
        kind="short",
        title_th="พักสั้น",
        rule_duration_th="1 ชั่วโมง",
        time_summary_th=short_after["summary_th"],
        effects_th=short_effects,
        ambush_risk_pct=short_ambush_pct,
        ambush_warning_th=f"เสี่ยงถูกซุ่มโจมตี {short_ambush_pct}%" if short_ambush_pct > 0 else None,
        recommended=False,
        available=not lock_reason,
        disabled_reason=lock_reason,
    )
    long_dto = RestOptionDTO(
        kind="long",
        title_th="พักยาว",
        rule_duration_th="8 ชั่วโมง",
        time_summary_th=long_after["summary_th"],
        effects_th=long_effects,
        ambush_risk_pct=long_ambush_pct,
        ambush_warning_th=f"เสี่ยงถูกซุ่มโจมตี {long_ambush_pct}%" if long_ambush_pct > 0 else None,
        recommended=needs_long_rest,
        available=not lock_reason,
        disabled_reason=lock_reason,
    )

    loc_badge = (
        "โรงเตี๊ยม · พักได้ปลอดภัย"
        if is_town
        else ("ตั้งแคมป์ · พื้นที่ปลอดภัย" if (is_safe or is_cleared) else "ตั้งแคมป์ · พื้นที่อันตราย")
    )

    camp_dtos: List[RestCampCompanionDTO] = []
    side_quests = (world.get("quest_log") or {}).get("side") if isinstance(world.get("quest_log"), dict) else []
    active_camp_map = world.get("active_camp_dialogue") if isinstance(world.get("active_camp_dialogue"), dict) else {}
    for comp in (world.get("party") or {}).get("companions") or []:
        if not isinstance(comp, dict) or not comp.get("id"):
            continue
        cid = str(comp["id"])
        app_info = state_manager.get_companion_approval(world, cid)
        app_val = max(0, min(100, int(app_info.get("approval", comp.get("approval", 50)) or 50)))
        pq = next(
            (q for q in (side_quests or []) if isinstance(q, dict) and q.get("id") == f"personal_{cid}"),
            None,
        )
        raw_dlg = active_camp_map.get(cid)
        active_dlg = (
            CampDialogueDTO(
                companion_id=cid,
                companion_name=str(raw_dlg.get("companion_name") or comp.get("name") or cid),
                topic=str(raw_dlg.get("topic") or "คุยรอบกองไฟ"),
                statement=str(raw_dlg.get("statement") or ""),
                options={str(k): str(v) for k, v in (raw_dlg.get("options") or {}).items()},
            )
            if isinstance(raw_dlg, dict) and raw_dlg.get("statement")
            else None
        )
        from state.journeys import story_view
        camp_dtos.append(
            RestCampCompanionDTO(
                invitation=story_view(world, comp)["invitation"],
                id=cid,
                name=str(comp.get("name") or cid),
                role=str(comp.get("role") or ""),
                approval=app_val,
                approval_label_th=_approval_tier_label_th(app_val),
                talked_today=app_info.get("last_camp_day") == (world.get("game_time") or {}).get("day", 1),
                camp_dialogue_pending=bool(app_info.get("camp_dialogue_pending", False)),
                secret_unlocked=bool(app_info.get("secret_unlocked", False) or app_val >= 65),
                personal_quest_title=(str(pq.get("title")) if isinstance(pq, dict) and pq.get("title") else None),
                active_dialogue=active_dlg,
            )
        )

    return RestPreviewDTO(
        camp=camp,
        due_today=calendar.urgent(world),
        patrol_note=calendar.patrol_state(world)[0] if protected else "",
        can_rest=not lock_reason,
        locked_reason=lock_reason,
        location_name=session_dto.location_name,
        location_badge_th=loc_badge,
        is_town=is_town,
        is_safe=(is_safe or is_cleared),
        day=int(cur["day"]),
        period=str(cur["period"]),
        period_th=str(cur["period_th"]),
        step_index=int(cur["step"]),
        steps_per_period=int(cur["steps_per_period"]),
        short_rest_after_period=str(short_after["period"]),
        short_rest_after_step=int(short_after["step"]),
        has_spells=has_sp,
        hp_current=hp_cur,
        hp_max=hp_max,
        short_rest=short_dto,
        long_rest=long_dto,
        camp_companions=camp_dtos,
        session=session_dto,
    )


# ── Phase 6: Prison / Captivity (D9) & Level Up (D4) Serializers ────────────

STAT_LABELS_TH_MAP: Dict[str, str] = {
    "STR": "พละกำลัง (Strength)",
    "DEX": "ความคล่องแคล่ว (Dexterity)",
    "CON": "ความทรหด (Constitution)",
    "INT": "สติปัญญา (Intelligence)",
    "WIS": "ปัญญาญาณ (Wisdom)",
    "CHA": "เสน่ห์ (Charisma)",
}


def _calc_d20_chance(total_mod: int, dc: int) -> int:
    """Exact D&D 5e d20 success chance (Nat 20 always passes, Nat 1 always fails)."""
    wins = 0
    for die in range(1, 21):
        if die == 20:
            wins += 1
        elif die == 1:
            continue
        elif (die + total_mod) >= dc:
            wins += 1
    return int(round((wins / 20.0) * 100))


def serialize_prison_state(
    char_name: str,
    player: Dict[str, Any],
    world: Dict[str, Any],
) -> PrisonStateDTO:
    session_dto = serialize_game_session(char_name, player, world)
    flags = session_dto.context_flags

    if flags.is_captive and flags.captive_reason == "crime":
        mode = "crime_cell"
    elif flags.is_captive:
        mode = "combat_captive"
    elif flags.is_wanted:
        mode = "wanted_guards"
    else:
        mode = "none"

    bounty = max(0, int(player.get("bounty", 0) or 0))
    prison_days_left = max(0, int(player.get("prison_days_left", 0) or 0))
    cur_dto = serialize_currency(player)
    total_cp = cur_dto.gp * 100 + cur_dto.sp * 10 + cur_dto.cp
    can_afford_bounty = (bounty > 0) and (total_cp >= bounty * 100)

    # D9: strictly forbid paying bounty while inside the jail cell
    can_pay_bounty = (mode == "wanted_guards") and (bounty > 0)

    item_cat = character_creator._load_catalog("item_catalog.json")
    stolen_ids = {str(x) for x in (player.get("stolen_items") or [])}
    conf_items: List[PrisonConfiscatedItemDTO] = []
    for raw_item in (player.get("confiscated_items") or []):
        if isinstance(raw_item, dict):
            iid = str(raw_item.get("item_id") or raw_item.get("id") or "")
            cat_entry = item_cat.get(iid, {}) if isinstance(item_cat, dict) else {}
            display_name = str(
                raw_item.get("name")
                or cat_entry.get("name")
                or iid.replace("_", " ").title()
                or "สิ่งของ"
            )
            qty = int(raw_item.get("quantity", 1) or 1)
            if qty > 1:
                display_name = f"{display_name} ×{qty}"
            is_stolen = bool(raw_item.get("stolen")) or (iid in stolen_ids)
        else:
            iid = str(raw_item)
            cat_entry = item_cat.get(iid, {}) if isinstance(item_cat, dict) else {}
            display_name = str(cat_entry.get("name") or iid.replace("_", " ").title() or "สิ่งของ")
            is_stolen = iid in stolen_ids
        conf_items.append(PrisonConfiscatedItemDTO(id=iid, name=display_name, stolen=is_stolen))

    stats = player.get("stats") if isinstance(player.get("stats"), dict) else {}
    dex_mod = state_manager.get_modifier(int(stats.get("DEX", 10) or 10))
    cha_mod = state_manager.get_modifier(int(stats.get("CHA", 10) or 10))
    prof = int(player.get("proficiency_bonus", 2) or 2)
    eff = state_manager.get_active_effects(player)
    skill_bonuses = eff.get("skill_bonus", {}) if isinstance(eff, dict) else {}

    soh_mod = dex_mod + (prof if state_manager.is_proficient("Sleight of Hand", player) else 0)
    stealth_mod = dex_mod + (prof if state_manager.is_proficient("Stealth", player) else 0)
    persuade_mod = (
        cha_mod
        + (prof if state_manager.is_proficient("Persuasion", player) else 0)
        + int(skill_bonuses.get("Persuasion", 0) or 0)
    )

    insp_cur = int(state_manager.get_inspiration(player) or 0)
    pending_raw = world.get("pending_escape_reroll")
    pending_dto: Optional[PrisonPendingRerollDTO] = None
    if mode == "combat_captive" and isinstance(pending_raw, dict) and insp_cur > 0:
        pending_dto = PrisonPendingRerollDTO(
            stat=str(pending_raw.get("stat") or "DEX"),
            dc=int(pending_raw.get("dc", 15) or 15),
            modifier=int(pending_raw.get("modifier", dex_mod) or 0),
            original_roll=int(pending_raw.get("original_roll", 1) or 1),
            original_total=int(pending_raw.get("original_total", 1) or 1),
            inspiration_available=insp_cur,
        )

    return PrisonStateDTO(
        mode=mode,
        location_name=session_dto.location_name,
        prison_days_left=prison_days_left,
        bounty=bounty,
        bounty_text=format_gsc(bounty, 0, 0),
        can_afford_bounty=can_afford_bounty,
        player_currency=cur_dto,
        confiscated_items=conf_items,
        has_stolen_items=any(it.stolen for it in conf_items),
        can_pay_bounty=can_pay_bounty,
        lockpick_soh_chance=_calc_d20_chance(soh_mod, 14),
        lockpick_stealth_chance=_calc_d20_chance(stealth_mod, 13),
        escape_dex_chance=_calc_d20_chance(dex_mod, 15),
        persuade_cha_chance=_calc_d20_chance(persuade_mod, 15),
        inspiration_current=insp_cur,
        pending_escape_reroll=pending_dto,
        session=session_dto,
    )


def serialize_levelup_status(
    char_name: str,
    player: Dict[str, Any],
    world: Dict[str, Any],
) -> LevelUpStatusDTO:
    session_dto = serialize_game_session(char_name, player, world)
    stats_dict = player.get("stats") if isinstance(player.get("stats"), dict) else {}
    owned_feats = [str(f) for f in (player.get("feats") or [])]

    stat_options: List[LevelUpStatOptionDTO] = []
    for key in ("STR", "DEX", "CON", "INT", "WIS", "CHA"):
        cur = int(stats_dict.get(key, 10) or 10)
        stat_options.append(
            LevelUpStatOptionDTO(
                stat=key,
                label_th=STAT_LABELS_TH_MAP.get(key, key),
                current=cur,
                modifier=state_manager.get_modifier(cur),
                can_add_1=(cur < 20),
                can_add_2=(cur <= 18),
            )
        )

    feat_options: List[FeatOptionDTO] = []
    for fid, info in state_manager.BG3_FEATS.items():
        feat_options.append(
            FeatOptionDTO(
                id=fid,
                name=str(info.get("name") or fid),
                description_th=str(info.get("description") or ""),
                already_owned=(fid in owned_feats),
            )
        )

    hp_dict = player.get("hp") if isinstance(player.get("hp"), dict) else {}
    spell_cat = character_creator._load_catalog("spell_catalog.json")
    known_spells: List[str] = []
    swappable_known: List[LevelUpSpellOptionDTO] = []
    for sp_id in (player.get("known_spells") or []):
        sid = str(sp_id)
        entry = spell_cat.get(sid, {}) if isinstance(spell_cat, dict) else {}
        sp_name = str(entry.get("name") or sid.replace("_", " ").title())
        known_spells.append(sp_name)
        sp_lvl = int(entry.get("level", 0) or 0)
        if sp_lvl >= 1:
            swappable_known.append(
                LevelUpSpellOptionDTO(
                    id=sid,
                    name=sp_name,
                    level=sp_lvl,
                    spell_type=str(entry.get("type") or ""),
                    action_cost=str(entry.get("action_cost") or "action"),
                    description=str(entry.get("description") or ""),
                )
            )
    swappable_known.sort(key=lambda x: (x.level, x.name))

    eligible = state_manager.get_eligible_levelup_spells(player, spell_catalog=spell_cat)
    avail_cantrips = [LevelUpSpellOptionDTO(**c) for c in eligible["cantrips"]]
    avail_spells = [LevelUpSpellOptionDTO(**s) for s in eligible["spells"]]

    return LevelUpStatusDTO(
        level=int(player.get("level", 1) or 1),
        hp_current=int(hp_dict.get("current", 10) or 0),
        hp_max=int(hp_dict.get("max", 10) or 10),
        proficiency_bonus=int(player.get("proficiency_bonus", 2) or 2),
        subclass_name=str(player.get("subclass_name") or ""),
        class_features=[str(f) for f in (player.get("class_features") or [])],
        known_spells=known_spells,
        pending_choices=max(0, int(player.get("pending_level_up_choices", 0) or 0)),
        pending_spell_picks=max(0, int(player.get("pending_spell_picks", 0) or 0)),
        pending_cantrip_picks=max(0, int(player.get("pending_cantrip_picks", 0) or 0)),
        pending_spell_swaps=max(0, int(player.get("pending_spell_swaps", 0) or 0)),
        max_spell_level=state_manager.get_max_unlocked_spell_level(player),
        available_cantrips=avail_cantrips,
        available_spells=avail_spells,
        swappable_known_spells=swappable_known,
        stats=stat_options,
        feats=feat_options,
        owned_feats=owned_feats,
        session=session_dto,
    )
