"""
api/serializers.py — Clean display serializers converting engine dicts into UI-ready DTOs.

Rules enforced:
- Unified G / S / C currency formatting everywhere (never 'GP').
- Never leak raw catalog IDs ('town_riverside', 'innkeeper_mira') to UI labels.
- Never render 'None' for missing background.
"""

import datetime
from typing import Any, Dict, Optional

import character_creator
import dungeon_manager
import state_manager
from api.schemas import (
    CurrencyDTO,
    GameSessionDTO,
    SaveSummaryDTO,
    ShellContextFlagsDTO,
    ShellPlayerDTO,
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
