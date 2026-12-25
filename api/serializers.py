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

import character_creator
import check_manager
import dungeon_manager
import paths
import state_manager
from api.schemas import (
    BackgroundOptionDTO,
    CampaignToneOptionDTO,
    CharacterPreviewRequest,
    CharacterPreviewResponse,
    CheckBonusOptionDTO,
    ChoiceCheckPreviewDTO,
    ClassOptionDTO,
    CreationCatalogResponse,
    CurrencyDTO,
    DrawerAbilityDTO,
    DrawerCharacterDTO,
    DrawerInventoryDTO,
    DrawerItemDTO,
    DrawerQuestDTO,
    DrawerQuestsDTO,
    DrawerSpellDTO,
    DrawerSpellsDTO,
    FightingStyleOptionDTO,
    GameSessionDTO,
    NarrativeEntryDTO,
    PendingCheckResultDTO,
    PendingNarrationDTO,
    PendingStateExtractionDTO,
    PointBuyMetaDTO,
    QuestObjectiveDTO,
    RaceOptionDTO,
    SaveSummaryDTO,
    SceneChoiceDTO,
    SceneNpcSummaryDTO,
    SceneStateDTO,
    ShellContextFlagsDTO,
    ShellPlayerDTO,
    SkillChoiceOptionDTO,
    SkillSelectionMetaDTO,
    SpellCreationMetaDTO,
    SpellOptionDTO,
    SpellSlotLevelDTO,
    StatBreakdownDTO,
    SubclassOptionDTO,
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
    if isinstance(player.get("currency"), dict):
        c = player["currency"]
        gp = int(c.get("gp", 0) or 0)
        sp = int(c.get("sp", 0) or 0)
        cp = int(c.get("cp", 0) or 0)
    else:
        gp = int(player.get("gold", 0) or 0)
        sp = 0
        cp = 0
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
        has_spells=spells_flag,
        can_access_town_services=svc["can_access_town_services"],
        has_shops=svc["has_shops"],
        has_notice_board=svc["has_notice_board"],
        is_combat_active=combat_active,
        combat_lock_reason=COMBAT_LOCK_REASON_TH if combat_active else None,
        has_pending_narration=has_pending,
        pending_narration_status=state_manager.PENDING_NARRATION_STATUS_TEXT if has_pending else None,
    )

    return GameSessionDTO(
        active=True,
        character_name=character_name,
        player=player_dto,
        location_name=loc_name,
        room_description=room_desc,
        day=day,
        period_th=period_th,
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

CLASS_PRIORITY: Dict[str, List[str]] = {
    "fighter": ["STR", "CON", "DEX", "WIS", "INT", "CHA"],
    "wizard": ["INT", "DEX", "CON", "WIS", "CHA", "STR"],
    "rogue": ["DEX", "CON", "INT", "CHA", "WIS", "STR"],
    "cleric": ["WIS", "CON", "STR", "DEX", "CHA", "INT"],
    "bard": ["CHA", "DEX", "CON", "WIS", "INT", "STR"],
    "paladin": ["STR", "CHA", "CON", "WIS", "DEX", "INT"],
    "barbarian": ["STR", "CON", "DEX", "WIS", "CHA", "INT"],
    "warlock": ["CHA", "CON", "DEX", "WIS", "INT", "STR"],
    "druid": ["WIS", "CON", "DEX", "INT", "CHA", "STR"],
    "sorcerer": ["CHA", "CON", "DEX", "WIS", "INT", "STR"],
    "ranger": ["DEX", "WIS", "CON", "STR", "INT", "CHA"],
    "monk": ["DEX", "WIS", "CON", "STR", "INT", "CHA"],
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
    "shield_spell": "[Bonus Action / Reaction] สร้างเกราะเวทล่องหน เพิ่ม +5 AC นาน 2 รอบ",
    "shield": "[Bonus Action / Reaction] สร้างเกราะเวทล่องหน เพิ่ม +5 AC นาน 2 รอบ",
    "detect_magic": "รับรู้การมีอยู่ของพลังเวทมนตร์รอบตัวในรัศมี 30 ฟุต",
    "bless": "[สมาธิ] อวยพรทั้งปาร์ตี้ เพิ่ม +1d4 ให้ทุกการทอยโจมตีและทอยป้องกันนาน 5 รอบ",
    "divine_favor": "[Bonus Action, สมาธิ] เคลือบอาวุธด้วยแสงศักดิ์สิทธิ์ สร้างความเสียหายแสงเพิ่ม +1d4",
    "thunderous_smite": "[Bonus Action] ฟาดอาวุธพร้อมเสียงฟ้าร้อง สร้าง 2d6 Thunder และทอย STR ไม่ผ่านจะล้ม (Prone)",
    "hex": "[Bonus Action, สมาธิ] สาปศัตรู สร้าง 1d6 Necrotic และโจมตีเป้าหมายนั้นได้ดาเมจเพิ่ม +1d6 Necrotic",
    "hellish_rebuke": "[Bonus Action / Reaction] โต้กลับด้วยเปลวเพลิงนรก 2d10 ความเสียหายไฟ (ทอย DEX ลดครึ่งหนึ่ง)",
    "armor_of_agathys": "คลุมกายด้วยเกราะน้ำแข็ง รับ +5 HP ชั่วคราว (+5 ต่อระดับอัปคาสต์), +1 AC และสะท้อนความเย็น 5",
    "arms_of_hadar": "[หมู่] หนวดเงามืดพุ่งโจมตีศัตรูรอบตัว 2d6 Necrotic และทำให้มึนงง (Dazed)",
    "burning_hands": "[หมู่] พ่นเปลวไฟแผดเผาศัตรูทั้งหมดด้านหน้า 3d6 ความเสียหายไฟ (ทอย DEX ลดครึ่งหนึ่ง)",
    "inflict_wounds": "สัมผัสโจมตีระยะประชิด สร้างความเสียหายมืด (Necrotic) รุนแรงถึง 3d10",
    "sleep": "ทำให้เป้าหมายหลับใหล 2 รอบ ข้ามเทิร์นและถูกโจมตีระยะประชิดติด Critical Hit อัตโนมัติ",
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
    "hold_person": "[สมาธิ] ทำให้ศัตรูเป็นอัมพาต (Held) ข้ามเทิร์นและโจมตีใส่ติด Critical Hit อัตโนมัติ",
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
    "counterspell": "[Reaction / Bonus Action] ขัดขวางเวทศัตรูและสร้างเกราะป้องกัน +4 AC นาน 2 รอบ",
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
    "trail_rations": "เนื้อตากแห้ง ขนมปังกรอบ และถุงน้ำ เพียงพอสำหรับเดินทาง 1 วัน",
    "rations": "เสบียงอาหารแห้งสำหรับพกพาเดินทางไกล",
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
    "hearty_stew": "สตูว์ร้อนๆ ชามโต เพิ่ม +5 HP ชั่วคราว และลดความเหนื่อยล้า 1 ระดับ",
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
    """D5: Read movement speed strictly from races_catalog.json (Dwarf/Halfling = 25)."""
    races_cat = character_creator._load_catalog("races_catalog.json")
    race_key = _norm_key(player.get("race"))
    r_data = races_cat.get(race_key)
    if isinstance(r_data, dict):
        return int(r_data.get("speed", 30) or 30)
    return 30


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
                label="Guidance (+1d4)",
                description="บวกเต๋า 1d4 จากคาถา Guidance",
                kind="bonus_dice",
                value="1d4",
            )
        )

    bi = player.get("bardic_inspiration") or (player.get("class_resources") or {}).get("bardic_inspiration")
    bi_cur = int(bi.get("current", 0) or 0) if isinstance(bi, dict) else 0
    if bi_cur > 0 or "bardic_inspired" in conds:
        options.append(
            CheckBonusOptionDTO(
                id="bardic_inspiration",
                label="Bardic Inspiration (+1d6)",
                description="บวกเต๋า 1d6 จากแรงบันดาลใจกวี",
                kind="bonus_dice",
                value="1d6",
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
        skill=res.get("skill"),
        stat=str(res.get("stat") or "STR"),
        dc=int(res.get("dc", 10) or 10),
        roll=int(res.get("roll", 1) or 1),
        previous_roll=pending.get("previous_roll"),
        modifier=int(res.get("modifier", 0) or 0),
        proficiency=int(res.get("proficiency", 0) or 0),
        bonus=int(res.get("bonus", 0) or 0),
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


def serialize_drawer_character(player: Dict[str, Any]) -> DrawerCharacterDTO:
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

        # Sell price preview (half base value, minimum 1 SP / 1 C or G/S/C)
        val_gp = int(cat_info.get("value_gold") or 0)
        sell_price_text = None
        if val_gp > 0:
            sell_price_text = format_gsc(max(1, val_gp // 2))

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
                can_sell=can_sell_here and (not cannot_unequip),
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

    for cat in ("main", "side"):
        for q in q_log.get(cat) or []:
            if not isinstance(q, dict):
                continue
            objs = [
                QuestObjectiveDTO(
                    description=str(o.get("description") or ""),
                    done=bool(o.get("done", False)),
                )
                for o in (q.get("objectives") or [])
                if isinstance(o, dict)
            ]
            reward_text = None
            r_gold = q.get("reward_gold")
            if isinstance(r_gold, (int, float)) and r_gold > 0:
                reward_text = format_gsc(int(r_gold))
            loc_id = q.get("location_id")
            loc_name = None
            if loc_id:
                loc_name = str(loc_id).replace("_", " ").title()
                target_room = dungeon_manager._get_room(str(loc_id), world)
                if isinstance(target_room, dict) and target_room.get("name"):
                    loc_name = str(target_room["name"])

            quests.append(
                DrawerQuestDTO(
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


def _serialize_room_npcs(room: Dict[str, Any], world: Dict[str, Any]) -> List[SceneNpcSummaryDTO]:
    npc_cat = _load_npc_catalog()
    gen_npcs = world.get("generated_npcs") if isinstance(world.get("generated_npcs"), dict) else {}
    rels = world.get("npc_relationships") if isinstance(world.get("npc_relationships"), dict) else {}
    room_npc_ids = list(room.get("npcs") or [])
    out: List[SceneNpcSummaryDTO] = []
    seen = set()
    for nid in room_npc_ids:
        if nid in seen:
            continue
        seen.add(nid)
        n_data = npc_cat.get(nid) or gen_npcs.get(nid)
        if not isinstance(n_data, dict):
            continue
        out.append(
            SceneNpcSummaryDTO(
                id=str(nid),
                name=str(n_data.get("name") or str(nid).replace("_", " ").title()),
                role=str(n_data.get("role") or ""),
                attitude=int(rels.get(nid, 0) or 0),
                has_secret=bool(n_data.get("secret")),
            )
        )
    return out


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
    sugg_notice = SUGGESTIONS_EMPTY_NOTICE_TH if sugg_status != "ok" else None

    pn_raw = world.get("pending_narration")
    pending_narration = (
        PendingNarrationDTO(
            user_input=str(pn_raw.get("user_input") or ""),
            roll_result=pn_raw.get("roll_result"),
            round_result=pn_raw.get("round_result"),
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

    return SceneStateDTO(
        session=session_dto,
        is_safe_location=is_safe,
        location_type_th=loc_type_th,
        room_description=room_desc,
        recap_text=recap_text,
        narrative_log=narrative_log,
        choices=choices,
        suggestions_status=sugg_status,
        suggestions_notice=sugg_notice,
        npcs_in_room=_serialize_room_npcs(room, world),
        pending_narration=pending_narration,
        pending_state_extraction=pending_state_ext,
        pending_check=serialize_pending_check(world.get("pending_check"), player),
        drawer_character=serialize_drawer_character(player),
        drawer_inventory=serialize_drawer_inventory(player, world, room, combat_active),
        drawer_quests=serialize_drawer_quests(world, room, combat_active),
        drawer_spells=serialize_drawer_spells(player, world),
    )
