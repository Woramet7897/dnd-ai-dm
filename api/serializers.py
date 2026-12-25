"""
api/serializers.py — Clean display serializers converting engine dicts into UI-ready DTOs.

Rules enforced:
- Unified G / S / C currency formatting everywhere (never 'GP').
- Never leak raw catalog IDs ('town_riverside', 'innkeeper_mira') to UI labels.
- Never render 'None' for missing background.
"""

import datetime
from typing import Any, Dict, List, Optional

import character_creator
import dungeon_manager
import state_manager
from api.schemas import (
    BackgroundOptionDTO,
    CampaignToneOptionDTO,
    CharacterPreviewRequest,
    CharacterPreviewResponse,
    ClassOptionDTO,
    CreationCatalogResponse,
    CurrencyDTO,
    FightingStyleOptionDTO,
    GameSessionDTO,
    PointBuyMetaDTO,
    RaceOptionDTO,
    SaveSummaryDTO,
    ShellContextFlagsDTO,
    ShellPlayerDTO,
    SkillChoiceOptionDTO,
    SkillSelectionMetaDTO,
    SpellCreationMetaDTO,
    SpellOptionDTO,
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
