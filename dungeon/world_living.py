"""
dungeon/world_living.py — Living World systems:
  - Dynamic Weather tied to advance_time() (rain extinguishes outdoor fire surfaces)
  - Persistent Room Surfaces (carry into combat)
  - Room Traps (Passive Perception spot + DEX save + existing conditions)
  - Per-Faction Reputation (4 core factions, -100..+100)
  - NPC Daily Schedules (active_periods)

Architecture rule: NEVER import dungeon_manager, state_manager, or combat_manager at module top level.
Import inside functions to avoid circular imports.
"""

import random
from typing import Any, Dict, List, Optional, Tuple

WEATHER_TYPES: Tuple[str, ...] = ("clear", "cloudy", "rain", "storm", "fog")

WEATHER_WEIGHTS: List[Tuple[str, int]] = [
    ("clear", 40),
    ("cloudy", 25),
    ("rain", 18),
    ("fog", 10),
    ("storm", 7),
]

WEATHER_LABELS_TH: Dict[str, str] = {
    "clear": "แจ่มใส",
    "cloudy": "มีเมฆมาก",
    "rain": "ฝนตก",
    "storm": "พายุฝนฟ้าคะนอง",
    "fog": "หมอกลง",
}

FACTIONS_META_TH: Dict[str, str] = {
    "riverside_guard": "กองกำลังยามริเวอร์ไซด์",
    "merchants_guild": "สมาคมพ่อค้า",
    "redcloak_bandits": "กลุ่มโจรเสื้อคลุมแดง",
    "cult_of_the_abyss": "ลัทธิห้วงเหว",
}


def get_current_weather(world_state: Optional[Dict[str, Any]]) -> Dict[str, str]:
    wid = str((world_state or {}).get("weather") or "clear").strip().lower()
    if wid not in WEATHER_LABELS_TH:
        wid = "clear"
    return {"id": wid, "label_th": WEATHER_LABELS_TH[wid]}


def roll_weather_transition(world_state: Dict[str, Any]) -> Dict[str, Any]:
    """Roll a weighted weather state on period change; rain/storm extinguishes outdoor fire."""
    ids = [w for w, _ in WEATHER_WEIGHTS]
    weights = [wt for _, wt in WEATHER_WEIGHTS]
    new_weather = random.choices(ids, weights=weights, k=1)[0]
    old_weather = str(world_state.get("weather") or "clear")
    world_state["weather"] = new_weather

    extinguished_rooms: List[str] = []
    if new_weather in ("rain", "storm"):
        import dungeon_manager
        pers_surfs = world_state.get("persistent_surfaces")
        if isinstance(pers_surfs, dict):
            for rid, surf in list(pers_surfs.items()):
                if surf == "fire":
                    room = dungeon_manager._get_room(str(rid), world_state) or {}
                    if room.get("type") in ("town", "wilderness"):
                        pers_surfs.pop(rid, None)
                        extinguished_rooms.append(str(rid))
        cs = world_state.get("combat_state")
        if isinstance(cs, dict):
            cur_room = dungeon_manager.get_current_room(world_state) or {}
            rs = cs.get("room_surface")
            if cur_room.get("type") in ("town", "wilderness") and isinstance(rs, dict) and rs.get("type") == "fire":
                cs["room_surface"] = {"type": None, "duration": 0}
                extinguished_rooms.append(str(cur_room.get("id") or "combat"))

    return {
        "old_weather": old_weather,
        "weather": new_weather,
        "label_th": WEATHER_LABELS_TH.get(new_weather, new_weather),
        "extinguished_fire_rooms": extinguished_rooms,
    }


def get_room_surface(
    world_state: Optional[Dict[str, Any]],
    room_id: Optional[str],
    room: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    if isinstance(world_state, dict) and room_id:
        pers = world_state.get("persistent_surfaces")
        if isinstance(pers, dict) and room_id in pers:
            val = pers.get(room_id)
            return str(val).lower() if val else None
    if isinstance(room, dict) and room.get("default_surface"):
        return str(room["default_surface"]).lower()
    return None


def set_room_surface(
    world_state: Dict[str, Any],
    room_id: str,
    surface_type: Optional[str],
) -> None:
    if not isinstance(world_state, dict) or not room_id:
        return
    pers = world_state.setdefault("persistent_surfaces", {})
    if surface_type:
        pers[room_id] = str(surface_type).strip().lower()
    else:
        pers.pop(room_id, None)


def check_room_trap(
    room: Optional[Dict[str, Any]],
    world_state: Dict[str, Any],
    character_state: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """
    Evaluate an optional static room trap upon entering the room.
    - Skips if already triggered or room is cleared.
    - Passive Perception vs spot_dc can spot the trap safely.
    - Otherwise rolls a DEX save vs save_dc; on fail deals trap damage (leaves >= 1 HP)
      and applies the trap's existing condition.
    """
    if not isinstance(room, dict) or character_state is None:
        return None
    trap = room.get("trap")
    if not isinstance(trap, dict):
        return None
    room_id = str(room.get("id") or "")
    if not room_id:
        return None

    triggered_list = world_state.setdefault("triggered_traps", [])
    cleared_list = world_state.get("cleared_rooms") or []
    if room_id in triggered_list or room_id in cleared_list:
        return None

    import combat_manager
    import state_manager

    triggered_list.append(room_id)
    trap_name = str(trap.get("name") or "กับดัก")
    spot_dc = int(trap.get("spot_dc", 13) or 13)
    save_dc = int(trap.get("save_dc", 12) or 12)

    stats = character_state.get("stats") or {}
    wis_mod = state_manager.get_modifier(stats.get("WIS", 10))
    prof = int(character_state.get("proficiency_bonus", 2) or 2)
    is_perc_prof = state_manager.is_proficient("Perception", character_state)
    passive_perc = 10 + wis_mod + (prof if is_perc_prof else 0)

    if passive_perc >= spot_dc:
        event = {
            "room_id": room_id,
            "trap_name": trap_name,
            "spotted": True,
            "saved": True,
            "triggered": False,
            "damage": 0,
            "condition": None,
            "message_th": f"สังเกตเห็น {trap_name} ล่วงหน้า (Passive Perception {passive_perc} ≥ DC {spot_dc}) และหลบหลีกได้อย่างปลอดภัย!",
        }
        world_state["last_trap_event"] = event
        return event

    dex_mod = state_manager.get_modifier(stats.get("DEX", 10))
    prof_saves = character_state.get("proficient_saves") or []
    save_bonus = dex_mod + (prof if "DEX" in prof_saves else 0)
    raw_roll = state_manager._roll_d20()
    total = raw_roll + save_bonus
    saved = (raw_roll == 20) or (raw_roll != 1 and total >= save_dc)

    if saved:
        event = {
            "room_id": room_id,
            "trap_name": trap_name,
            "spotted": False,
            "saved": True,
            "triggered": True,
            "damage": 0,
            "condition": None,
            "message_th": f"กับดักทำงาน! {trap_name} — แต่คุณหลบได้ทัน (DEX Save {total} vs DC {save_dc})",
        }
        world_state["last_trap_event"] = event
        return event

    dmg_expr = str(trap.get("damage") or "1d6")
    try:
        dmg = combat_manager.roll_dice(dmg_expr)
    except Exception:
        dmg = 3
    hp = character_state.setdefault("hp", {"current": 10, "max": 10})
    cur_hp = int(hp.get("current", 10) or 10)
    actual_dmg = max(0, min(dmg, max(0, cur_hp - 1)))
    hp["current"] = max(1, cur_hp - actual_dmg)

    cond = trap.get("condition")
    if cond:
        state_manager.apply_condition_to_state(character_state, str(cond), duration_rounds=2)

    cond_txt = f" และติดสถานะ {cond}" if cond else ""
    event = {
        "room_id": room_id,
        "trap_name": trap_name,
        "spotted": False,
        "saved": False,
        "triggered": True,
        "damage": actual_dmg,
        "condition": cond,
        "message_th": f"เหยียบกับดัก {trap_name}! (DEX Save {total} vs DC {save_dc}) เสียหาย {actual_dmg} HP{cond_txt}",
    }
    world_state["last_trap_event"] = event
    return event


def get_faction_reputation(world_state: Optional[Dict[str, Any]]) -> Dict[str, int]:
    raw = (world_state or {}).get("faction_reputation") if isinstance(world_state, dict) else {}
    raw = raw if isinstance(raw, dict) else {}
    return {fid: max(-100, min(100, int(raw.get(fid, 0) or 0))) for fid in FACTIONS_META_TH}


def get_faction_standing_th(score: int) -> str:
    val = int(score)
    if val >= 50:
        return "พันธมิตรใกล้ชิด"
    if val >= 20:
        return "เป็นมิตร"
    if val <= -50:
        return "ศัตรู"
    if val <= -20:
        return "ไม่ไว้วางใจ"
    return "เป็นกลาง"


def adjust_faction_reputation(
    world_state: Dict[str, Any],
    faction_id: str,
    delta: int,
    reason: str = "",
) -> Dict[str, Any]:
    fid = str(faction_id or "").strip().lower()
    rep = world_state.setdefault("faction_reputation", {})
    old_val = int(rep.get(fid, 0) or 0)
    new_val = max(-100, min(100, old_val + int(delta)))
    rep[fid] = new_val
    return {
        "faction_id": fid,
        "name_th": FACTIONS_META_TH.get(fid, fid),
        "old_score": old_val,
        "new_score": new_val,
        "delta": int(delta),
        "standing_th": get_faction_standing_th(new_val),
        "reason": reason,
    }


def is_npc_active_at_period(npc_dict: Optional[Dict[str, Any]], period: str) -> bool:
    if not isinstance(npc_dict, dict):
        return False
    active_periods = npc_dict.get("active_periods")
    if not active_periods or not isinstance(active_periods, list):
        return True
    return str(period or "morning").strip().lower() in {str(p).strip().lower() for p in active_periods}
