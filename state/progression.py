"""
state/progression.py — Experience points, leveling up, BG3 class progression, Feats/ASI,
time period changes, short/long rests, and downed outcomes.
"""

import json
import logging
import math
import os
import random
from typing import Any, Dict, List, Optional, Tuple

import paths
from rules import _get_item_catalog, get_modifier
from state.currency import SP_PER_GP, _ensure_currency, subtract_currency

logger = logging.getLogger("state_manager")

LEVEL_THRESHOLDS: Dict[int, int] = {
    1: 0,
    2: 300,
    3: 900,
    4: 2700,
    5: 6500,
    6: 14000,
    7: 23000,
    8: 34000,
    9: 48000,
    10: 64000,
    11: 85000,
    12: 100000,
}

BG3_FEATS: Dict[str, Dict[str, str]] = {
    "alert": {
        "name": "Alert (ระวังภัยสูงสุด)",
        "description": "+5 Initiative — ได้เริ่มเทิร์นก่อนศัตรูเกือบทุกครั้ง และไม่ถูก Surprise",
    },
    "tough": {
        "name": "Tough (อึดถึกทน)",
        "description": "+2 Max HP ต่อเลเวลของตัวละคร (เพิ่มเลือดสูงสุดทันทีและทุกเลเวลถัดไป)",
    },
    "great_weapon_master": {
        "name": "Great Weapon Master (จ้าวศัสตราหนัก)",
        "description": "+5 ความเสียหายเมื่อโจมตีระยะประชิด (Melee Damage Bonus)",
    },
    "sharpshooter": {
        "name": "Sharpshooter (จอมแม่นปืน/ธนู)",
        "description": "+5 ความเสียหายเมื่อโจมตีระยะไกล (Ranged Damage Bonus)",
    },
    "war_caster": {
        "name": "War Caster (จอมเวทสมรภูมิ)",
        "description": "ได้เปรียบ (Advantage) เมื่อทอยรักษาสมาธิเวท (Concentration Save)",
    },
    "lucky": {
        "name": "Lucky (ดวงมหาโชค)",
        "description": "เพิ่มแต้ม Inspiration สูงสุด +1 และรับ 1 Inspiration ทันที",
    },
    "tavern_brawler": {
        "name": "Tavern Brawler (นักสู้ข้างถนน)",
        "description": "+1 STR (เพดาน 20) และบวก STR mod ซ้ำเข้าดาเมจโจมตีระยะประชิดด้วยมือเปล่า/อาวุธเบาหรือพื้นฐาน",
    },
    "sentinel": {
        "name": "Sentinel (ผู้พิทักษ์ป้อม)",
        "description": "+2 โบนัสความแม่นยำเมื่อโจมตีระยะประชิด และตรึงศัตรูไม่ให้หนีพ้นง่ายๆ",
    },
    "mobile": {
        "name": "Mobile (คล่องแคล่วว่องไว)",
        "description": "+10 ft ความเร็วเคลื่อนที่บนแผนที่สนามรบทุกเทิร์น (30 → 40 ft)",
    },
    "spell_sniper": {
        "name": "Spell Sniper (จอมซุ่มยิงเวท)",
        "description": "+1 โบนัสโจมตีเวท (Spell Attack Roll) และเวทโจมตีติด Critical Hit ที่ 19–20",
    },
    "elemental_adept": {
        "name": "Elemental Adept (จ้าวธาตุ)",
        "description": "+3 ดาเมจเสริมเมื่อร่ายเวทธาตุไฟ น้ำแข็ง สายฟ้า เสียง หรือกรด (Fire/Cold/Lightning/Thunder/Acid)",
    },
    "heavy_armor_master": {
        "name": "Heavy Armor Master (ปรมาจารย์เกราะหนัก)",
        "description": "+1 STR (เพดาน 20) และลดความเสียหายกายภาพประชิดที่ได้รับลง 3 แต้ม (ขั้นต่ำ 1)",
    },
}

_SUBCLASS_BONUS_SPELLS: Dict[str, List[str]] = {
    "the_hexblade": ["shield_spell"],
    "the_archfey": ["charm_person"],
    "oathbreaker": ["hellish_rebuke", "inflict_wounds", "blight"],
    "oath_of_the_crown": ["command", "spirit_guardians"],
    "college_of_glamour": ["command"],
    "light_domain": ["burning_hands", "fireball", "wall_of_fire"],
    "death_domain": ["inflict_wounds", "blight"],
    "tempest_domain": ["thunderwave", "shatter", "ice_storm", "destructive_wave"],
}

_FULL_CASTER_SLOTS: Dict[int, Dict[str, int]] = {
    1: {"1": 2},
    2: {"1": 3},
    3: {"1": 4, "2": 2},
    4: {"1": 4, "2": 3},
    5: {"1": 4, "2": 3, "3": 2},
    6: {"1": 4, "2": 3, "3": 3},
    7: {"1": 4, "2": 3, "3": 3, "4": 1},
    8: {"1": 4, "2": 3, "3": 3, "4": 2},
    9: {"1": 4, "2": 3, "3": 3, "4": 3, "5": 1},
    10: {"1": 4, "2": 3, "3": 3, "4": 3, "5": 2},
    11: {"1": 4, "2": 3, "3": 3, "4": 3, "5": 2, "6": 1},
    12: {"1": 4, "2": 3, "3": 3, "4": 3, "5": 2, "6": 1},
}

_HALF_CASTER_SLOTS: Dict[int, Dict[str, int]] = {
    2: {"1": 2},
    3: {"1": 3},
    4: {"1": 3},
    5: {"1": 4, "2": 2},
    6: {"1": 4, "2": 2},
    7: {"1": 4, "2": 3},
    8: {"1": 4, "2": 3},
    9: {"1": 4, "2": 3, "3": 2},
    10: {"1": 4, "2": 3, "3": 2},
    11: {"1": 4, "2": 3, "3": 3},
    12: {"1": 4, "2": 3, "3": 3},
}

_WARLOCK_SLOTS: Dict[int, Dict[str, int]] = {
    level: {str(min(5, (level + 1) // 2)): 1 if level == 1 else 3 if level >= 11 else 2}
    for level in range(1, 13)
}

_THIRD_CASTER_SLOTS: Dict[int, Dict[str, int]] = {
    3: {"1": 2},
    4: {"1": 3},
    5: {"1": 3},
    6: {"1": 3},
    7: {"1": 4, "2": 2},
    8: {"1": 4, "2": 2},
    9: {"1": 4, "2": 2},
    10: {"1": 4, "2": 3},
    11: {"1": 4, "2": 3},
    12: {"1": 4, "2": 3},
}

SIGNATURE_LEVEL_UP_SPELLS: Dict[str, Dict[int, List[str]]] = {
    "wizard": {
        2: ["scorching_ray", "misty_step"],
        3: ["hold_person", "shatter"],
        4: ["mirror_image"],
        5: ["fireball", "haste", "counterspell"],
    },
    "cleric": {
        2: ["lesser_restoration", "spiritual_weapon"],
        3: ["hold_person", "silence"],
        4: ["remove_curse"],
        5: ["spirit_guardians", "mass_healing_word", "revivify"],
    },
    "bard": {
        2: ["shatter", "invisibility"],
        3: ["hold_person", "lesser_restoration"],
        4: ["silence"],
        5: ["hypnotic_pattern", "mass_healing_word"],
    },
    "paladin": {
        2: ["cure_wounds", "divine_favor", "bless", "command"],
        3: ["shield_of_faith", "thunderous_smite"],
        5: ["lesser_restoration", "magic_weapon"],
    },
    "warlock": {
        2: ["hellish_rebuke"],
        3: ["misty_step", "scorching_ray", "hold_person"],
        5: ["fireball", "hunger_of_hadar", "counterspell"],
    },
    "fighter": {
        3: ["shield", "magic_missile", "fire_bolt"],  # Eldritch Knight
    },
    "rogue": {
        3: ["sleep", "invisibility", "minor_illusion"],  # Arcane Trickster
    },
    "druid": {
        2: ["lesser_restoration", "speak_with_animals"],
        3: ["hold_person", "misty_step"],
        5: ["mass_healing_word", "revivify"],
    },
    "sorcerer": {
        2: ["detect_thoughts", "scorching_ray", "misty_step"],
        3: ["hold_person", "invisibility"],
        5: ["fireball", "haste", "counterspell"],
    },
    "ranger": {
        2: ["cure_wounds", "speak_with_animals", "entangle"],
        3: ["lesser_restoration", "misty_step"],
        5: ["silence"],
    },
}


def award_xp(amount: int, state: Dict[str, Any]) -> int:
    """Add XP to state["xp_current"]. Negative or zero amounts are clean no-ops."""
    if amount <= 0:
        return state.get("xp_current", 0)
    current_xp = state.get("xp_current", 0)
    new_xp = current_xp + amount
    state["xp_current"] = new_xp
    logger.debug(f"award_xp: awarded {amount} XP. Total now: {new_xp}")
    return new_xp


def check_level_up(state: Dict[str, Any]) -> bool:
    """Check if state["xp_current"] crosses threshold for level + 1 (capped at level 12)."""
    lvl = state.get("level", 1)
    if lvl >= 12:
        return False
    threshold = LEVEL_THRESHOLDS.get(lvl + 1, 999999)
    return state.get("xp_current", 0) >= threshold


def _sync_class_resources_on_level_up(state: Dict[str, Any], new_lvl: int) -> None:
    """Update class resources and unlocked features when leveling up (Lv. 1-12)."""
    cls_id = str(state.get("class", state.get("class_name", "Fighter"))).strip().lower()
    resources = state.setdefault("class_resources", {})

    if cls_id == "fighter":
        resources.setdefault("second_wind", {"current": 1, "max": 1})
        if new_lvl >= 2:
            resources["action_surge"] = {"current": 1, "max": 1}
        if new_lvl >= 3:
            sup_max = 5 if new_lvl >= 7 else 4
            resources["superiority_dice"] = {"current": sup_max, "max": sup_max}
    elif cls_id == "rogue":
        resources["sneak_attack_dice"] = (new_lvl + 1) // 2
        resources["cunning_action"] = True
    elif cls_id == "wizard":
        resources.setdefault("arcane_recovery", {"current": 1, "max": 1})
    elif cls_id == "cleric":
        cd_max = 2 if new_lvl >= 6 else 1
        resources["channel_divinity"] = {"current": cd_max, "max": cd_max}
    elif cls_id == "bard":
        cha_mod = max(1, get_modifier(state.get("stats", {}).get("CHA", 10)))
        bi = state.setdefault("bardic_inspiration", {"current": cha_mod, "max": cha_mod})
        bi["max"] = cha_mod
        bi["current"] = cha_mod
        resources["bardic_inspiration"] = bi
    elif cls_id == "paladin":
        resources["lay_on_hands"] = {"current": new_lvl * 5, "max": new_lvl * 5}
        resources.setdefault("channel_oath", {"current": 1, "max": 1})
    elif cls_id == "barbarian":
        rage_max = 5 if new_lvl >= 12 else (4 if new_lvl >= 6 else (3 if new_lvl >= 3 else 2))
        resources["rage_charges"] = {"current": rage_max, "max": rage_max}
    elif cls_id == "warlock":
        resources["pact_magic"] = True
    elif cls_id == "druid":
        resources.setdefault("wild_shape", {"current": 2, "max": 2})
    elif cls_id == "sorcerer":
        resources["sorcery_points"] = {"current": new_lvl, "max": new_lvl}
    elif cls_id == "monk":
        resources["ki_points"] = {"current": new_lvl, "max": new_lvl}
    elif cls_id == "ranger":
        resources["favored_enemy"] = True

    # Load features_by_level from classes_catalog.json
    try:
        cat_path = os.path.join(paths.CATALOG_DIR, "classes_catalog.json")
        with open(cat_path, "r", encoding="utf-8") as f:
            classes_cat = json.load(f)
        cls_data = classes_cat.get(cls_id, {})
        lvl_feats = cls_data.get("features_by_level", {}).get(str(new_lvl), [])
        c_feats = state.setdefault("class_features", [])
        for feat_name in lvl_feats:
            if feat_name not in c_feats:
                c_feats.append(feat_name)
    except Exception:
        pass


def get_max_unlocked_spell_level(player_state: Dict[str, Any]) -> int:
    """Return highest spell tier (0-6) the character's class/level can learn."""
    cls_id = str(player_state.get("class", player_state.get("class_name", ""))).strip().lower()
    sub_id = str(player_state.get("subclass", "")).strip().lower()
    lvl = max(1, min(12, int(player_state.get("level", 1) or 1)))
    if cls_id in ("wizard", "cleric", "bard", "druid", "sorcerer"):
        cfg = _FULL_CASTER_SLOTS.get(lvl, {})
        return max((int(k) for k in cfg.keys()), default=1)
    if cls_id == "warlock":
        cfg = _WARLOCK_SLOTS.get(lvl, {})
        return max((int(k) for k in cfg.keys()), default=1)
    if cls_id in ("paladin", "ranger"):
        cfg = _HALF_CASTER_SLOTS.get(lvl, {})
        return max((int(k) for k in cfg.keys()), default=0)
    if (cls_id == "fighter" and sub_id == "eldritch_knight") or (cls_id == "rogue" and sub_id == "arcane_trickster"):
        cfg = _THIRD_CASTER_SLOTS.get(lvl, {})
        return max((int(k) for k in cfg.keys()), default=0)
    return 0


def _load_spell_catalog_safe() -> Dict[str, Any]:
    try:
        cat_path = os.path.join(paths.CATALOG_DIR, "spell_catalog.json")
        with open(cat_path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def get_eligible_levelup_spells(
    player_state: Dict[str, Any],
    spell_catalog: Optional[Dict[str, Any]] = None,
) -> Dict[str, List[Dict[str, Any]]]:
    """Return eligible unknown cantrips and leveled spells for manual picking/swapping."""
    cat = spell_catalog if isinstance(spell_catalog, dict) else _load_spell_catalog_safe()
    cls_id = str(player_state.get("class", player_state.get("class_name", ""))).strip().lower()
    sub_id = str(player_state.get("subclass", "")).strip().lower()
    known = {str(s) for s in (player_state.get("known_spells") or [])}
    max_lvl = get_max_unlocked_spell_level(player_state)

    # Third-casters learn from the Wizard list
    match_class = "wizard" if (
        (cls_id == "fighter" and sub_id == "eldritch_knight")
        or (cls_id == "rogue" and sub_id == "arcane_trickster")
    ) else cls_id
    sub_bonus = set(_SUBCLASS_BONUS_SPELLS.get(sub_id, []))

    cantrips: List[Dict[str, Any]] = []
    spells: List[Dict[str, Any]] = []

    for sid, entry in cat.items():
        if not isinstance(entry, dict) or sid in known:
            continue
        sp_lvl = int(entry.get("level", 0) or 0)
        sp_classes = [str(c).strip().lower() for c in (entry.get("class") or [])]
        is_allowed = (match_class in sp_classes) or (sid in sub_bonus)
        if not is_allowed:
            continue
        item = {
            "id": sid,
            "name": str(entry.get("name") or sid.replace("_", " ").title()),
            "level": sp_lvl,
            "spell_type": str(entry.get("type") or ""),
            "action_cost": str(entry.get("action_cost") or "action"),
            "description": str(entry.get("description") or ""),
        }
        if sp_lvl == 0:
            cantrips.append(item)
        elif 1 <= sp_lvl <= max_lvl:
            spells.append(item)

    cantrips.sort(key=lambda x: x["name"])
    spells.sort(key=lambda x: (x["level"], x["name"]))
    return {"cantrips": cantrips, "spells": spells}


def normalize_pact_slots(state: Dict[str, Any]) -> None:
    """Retire obsolete lower tiers in older pact-magic saves without refilling slots."""
    if str(state.get("class") or state.get("class_name") or "").lower() != "warlock":
        return
    level = min(12, max(1, int(state.get("level") or 1)))
    for tier, slot in (state.get("spell_slots") or {}).items():
        if isinstance(slot, dict) and tier not in _WARLOCK_SLOTS[level]:
            slot.update(current=0, max=0)


def clamp_spell_picks(state: Dict[str, Any]) -> None:
    """Existing saves may have more pending picks than the remaining catalog."""
    if not (state.get("pending_spell_picks") or state.get("pending_cantrip_picks")):
        return
    eligible = get_eligible_levelup_spells(state)
    for key, pool in (("pending_spell_picks", "spells"), ("pending_cantrip_picks", "cantrips")):
        if key in state:
            state[key] = min(int(state[key] or 0), len(eligible[pool]))


def pick_levelup_spell(
    player_state: Dict[str, Any],
    spell_id: str,
    is_cantrip: bool = False,
) -> Tuple[bool, str]:
    """Manually learn one eligible cantrip or leveled spell during level-up."""
    sid = str(spell_id or "").strip()
    if not sid:
        return False, "กรุณาเลือกเวทมนตร์ที่ต้องการเรียนรู้"
    known = player_state.setdefault("known_spells", [])
    if sid in known:
        return False, "ตัวละครเรียนรู้เวทนี้แล้ว"

    eligible = get_eligible_levelup_spells(player_state)
    pool_key = "cantrips" if is_cantrip else "spells"
    counter_key = "pending_cantrip_picks" if is_cantrip else "pending_spell_picks"
    if int(player_state.get(counter_key, 0) or 0) <= 0:
        label = "Cantrip" if is_cantrip else "เวทมนตร์"
        return False, f"ไม่มีโควตาเลือก{label}ที่เหลือในขณะนี้"

    match = next((s for s in eligible[pool_key] if s["id"] == sid), None)
    if not match:
        return False, "เวทมนตร์นี้ยังไม่พร้อมให้คลาสหรือเลเวลปัจจุบันเรียนรู้"

    known.append(sid)
    player_state[counter_key] = max(0, int(player_state.get(counter_key, 0) or 0) - 1)
    return True, f"เรียนรู้เวท {match['name']} เรียบร้อยแล้ว!"


def swap_levelup_spell(
    player_state: Dict[str, Any],
    forget_spell_id: str,
    learn_spell_id: str,
) -> Tuple[bool, str]:
    """Swap one known leveled spell for another eligible leveled spell (1 swap per level-up)."""
    if int(player_state.get("pending_spell_swaps", 0) or 0) <= 0:
        return False, "ไม่มีสิทธิ์เปลี่ยนเวทที่เหลือในเลเวลนี้"
    old_id = str(forget_spell_id or "").strip()
    new_id = str(learn_spell_id or "").strip()
    known = player_state.setdefault("known_spells", [])
    if not old_id or old_id not in known:
        return False, "ไม่พบเวทเดิมที่ต้องการเปลี่ยน"
    if not new_id or new_id in known:
        return False, "ไม่สามารถเปลี่ยนเป็นเวทที่มีอยู่แล้วได้"

    cat = _load_spell_catalog_safe()
    old_entry = cat.get(old_id, {})
    if int(old_entry.get("level", 0) or 0) <= 0:
        return False, "ไม่สามารถสลับ Cantrip ได้ (เลือกได้เฉพาะเวทระดับ 1 ขึ้นไป)"

    eligible = get_eligible_levelup_spells(player_state, spell_catalog=cat)
    new_match = next((s for s in eligible["spells"] if s["id"] == new_id), None)
    if not new_match:
        return False, "เวทใหม่ไม่อยู่ในรายการที่คลาสหรือเลเวลนี้ใช้ได้"

    idx = known.index(old_id)
    known[idx] = new_id
    player_state["pending_spell_swaps"] = max(0, int(player_state.get("pending_spell_swaps", 0) or 0) - 1)
    old_name = str(old_entry.get("name") or old_id)
    return True, f"เปลี่ยนเวทจาก {old_name} เป็น {new_match['name']} เรียบร้อยแล้ว!"


def apply_level_up(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Increments level (up to Lv.12), updates proficiency_bonus, hit points (max and current),
    class features/resources, spell slots, and grants manual spell-pick / swap / Feat-ASI quotas.
    """
    if not check_level_up(state):
        return {"leveled_up": False, "level": state.get("level", 1)}

    old_lvl = state.get("level", 1)
    new_lvl = min(12, old_lvl + 1)
    state["level"] = new_lvl

    state["proficiency_bonus"] = 4 if new_lvl >= 9 else (3 if new_lvl >= 5 else 2)

    cls_name = state.get("class", state.get("class_name", "Fighter"))
    cls_id = str(cls_name).strip().lower()
    sub_id = str(state.get("subclass", "")).strip().lower()
    if cls_name in ("Fighter", "Paladin", "Ranger") or cls_id in ("fighter", "paladin", "ranger"):
        hit_die_avg = 6
    elif cls_name == "Barbarian" or cls_id == "barbarian":
        hit_die_avg = 7
    elif cls_name in ("Wizard", "Sorcerer") or cls_id in ("wizard", "sorcerer"):
        hit_die_avg = 4
    else:
        hit_die_avg = 5

    con_mod = get_modifier(state.get("stats", {}).get("CON", 10))
    tough_bonus = 2 if "tough" in state.get("feats", []) else 0
    draconic_bonus = 1 if (cls_id == "sorcerer" and sub_id == "draconic_bloodline") else 0
    hp_gain = max(1, hit_die_avg + con_mod + tough_bonus + draconic_bonus)

    hp = state.setdefault("hp", {"current": 10, "max": 10})
    hp["max"] = hp.get("max", 10) + hp_gain
    hp["current"] = hp.get("current", 10) + hp_gain

    # Spell slot tables Lv.1-12
    target_cfg: Dict[str, int] = {}
    if cls_id in ("bard", "cleric", "wizard", "druid", "sorcerer"):
        target_cfg = _FULL_CASTER_SLOTS.get(new_lvl, {"1": 2})
    elif cls_id in ("paladin", "ranger"):
        target_cfg = _HALF_CASTER_SLOTS.get(new_lvl, {})
    elif cls_id == "warlock":
        target_cfg = _WARLOCK_SLOTS.get(new_lvl, {"1": 2})
    elif (cls_id == "fighter" and sub_id == "eldritch_knight") or (cls_id == "rogue" and sub_id == "arcane_trickster"):
        target_cfg = _THIRD_CASTER_SLOTS.get(new_lvl, {})

    if target_cfg:
        slots = state.setdefault("spell_slots", {})
        normalize_pact_slots(state)
        for tier_str, target_max in target_cfg.items():
            curr_info = slots.setdefault(tier_str, {"max": 0, "current": 0})
            old_max = curr_info.get("max", 0)
            delta = max(0, target_max - old_max)
            curr_info["max"] = target_max
            curr_info["current"] = curr_info.get("current", 0) + delta

    # Manual BG3-style spell picking & swapping (no longer auto-appends signature spells)
    state.setdefault("known_spells", [])
    spells_granted = 0
    cantrips_granted = 0
    is_third = (cls_id == "fighter" and sub_id == "eldritch_knight") or (cls_id == "rogue" and sub_id == "arcane_trickster")
    if cls_id in ("wizard", "cleric", "bard", "druid", "sorcerer"):
        spells_granted = 2
    elif cls_id == "warlock":
        spells_granted = 1
    elif cls_id in ("paladin", "ranger") and new_lvl >= 2:
        spells_granted = 1
    elif is_third and new_lvl >= 3:
        spells_granted = 1

    if new_lvl in (4, 10) and (cls_id in ("wizard", "cleric", "bard", "druid", "sorcerer", "warlock") or is_third):
        cantrips_granted = 1

    if spells_granted > 0:
        state["pending_spell_picks"] = int(state.get("pending_spell_picks", 0) or 0) + spells_granted
    if cantrips_granted > 0:
        state["pending_cantrip_picks"] = int(state.get("pending_cantrip_picks", 0) or 0) + cantrips_granted
    if get_max_unlocked_spell_level(state) >= 1:
        state["pending_spell_swaps"] = max(int(state.get("pending_spell_swaps", 0) or 0), 1)

    clamp_spell_picks(state)
    _sync_class_resources_on_level_up(state, new_lvl)

    # Grant Feat / Ability Score Improvement at Lv.4, Lv.8, Lv.12 (+ Lv.6 for Fighter!)
    if new_lvl in (4, 8, 12) or (cls_id == "fighter" and new_lvl == 6):
        state["pending_level_up_choices"] = state.get("pending_level_up_choices", 0) + 1

    logger.info(f"apply_level_up: {state.get('name')} reached Level {new_lvl}! HP +{hp_gain} (max={hp['max']}).")
    return {
        "leveled_up":        True,
        "old_level":         old_lvl,
        "new_level":         new_lvl,
        "hp_gain":           hp_gain,
        "hp_max":            hp["max"],
        "proficiency_bonus": state["proficiency_bonus"],
        "spells_learned":    [],
        "pending_spell_picks": int(state.get("pending_spell_picks", 0) or 0),
        "pending_cantrip_picks": int(state.get("pending_cantrip_picks", 0) or 0),
    }


def apply_feat_or_asi(
    player_state: Dict[str, Any],
    choice_type: str,
    feat_id: Optional[str] = None,
    stat_1: Optional[str] = None,
    stat_2: Optional[str] = None,
) -> Tuple[bool, str]:
    """
    Apply a Level 4 BG3 Feat or Ability Score Improvement (+2 to one stat, or +1 to two stats).
    """
    if choice_type == "asi":
        stats = player_state.setdefault("stats", {})
        if not stat_1 or stat_1 not in stats:
            return False, "กรุณาเลือกค่าสถานะที่ต้องการเพิ่ม"
        old_con_mod = get_modifier(stats.get("CON", 10))
        if not stat_2 or stat_2 == stat_1:
            stats[stat_1] = min(20, stats.get(stat_1, 10) + 2)
            msg = f"เพิ่มค่าสถานะ {stat_1} +2 (เป็น {stats[stat_1]}) เรียบร้อย!"
        else:
            stats[stat_1] = min(20, stats.get(stat_1, 10) + 1)
            stats[stat_2] = min(20, stats.get(stat_2, 10) + 1)
            msg = f"เพิ่มค่าสถานะ {stat_1} +1 และ {stat_2} +1 เรียบร้อย!"

        new_con_mod = get_modifier(stats.get("CON", 10))
        if new_con_mod > old_con_mod:
            hp_diff = (new_con_mod - old_con_mod) * player_state.get("level", 1)
            hp = player_state.setdefault("hp", {"current": 10, "max": 10})
            hp["max"] += hp_diff
            hp["current"] += hp_diff
        import state_manager
        player_state["ac"] = state_manager._compute_ac(player_state)
        if player_state.get("pending_level_up_choices", 0) > 0:
            player_state["pending_level_up_choices"] -= 1
        return True, msg

    elif choice_type == "feat":
        if not feat_id or feat_id not in BG3_FEATS:
            return False, f"ไม่พบ Feat '{feat_id}'"
        feats = player_state.setdefault("feats", [])
        if feat_id in feats:
            return False, f"คุณมี Feat '{BG3_FEATS[feat_id]['name']}' อยู่แล้ว"
        feats.append(feat_id)

        if feat_id == "tough":
            lvl = player_state.get("level", 1)
            hp_bonus = 2 * lvl
            hp = player_state.setdefault("hp", {"current": 10, "max": 10})
            hp["max"] += hp_bonus
            hp["current"] += hp_bonus
        elif feat_id == "lucky":
            player_state["max_inspiration"] = player_state.get("max_inspiration", 4) + 1
            player_state["inspiration"] = min(player_state["max_inspiration"], player_state.get("inspiration", 0) + 1)
        elif feat_id in ("tavern_brawler", "heavy_armor_master"):
            stats = player_state.setdefault("stats", {})
            stats["STR"] = min(20, int(stats.get("STR", 10) or 10) + 1)
            import state_manager
            player_state["ac"] = state_manager._compute_ac(player_state)

        if player_state.get("pending_level_up_choices", 0) > 0:
            player_state["pending_level_up_choices"] -= 1
        return True, f"ปลดล็อก Feat: {BG3_FEATS[feat_id]['name']} เรียบร้อย!"

    return False, "ตัวเลือกไม่ถูกต้อง"


def handle_period_change(
    world_state: Dict[str, Any],
    character_state: Dict[str, Any],
) -> Tuple[bool, str]:
    """
    Spec Section 22d:
    Called when advance_time() triggers period_changed == True.
    If player is outside town, consumes 1 ration item. If none available, applies 'exhausted'.
    """
    import dungeon_manager
    current_room = dungeon_manager.get_current_room(world_state)
    if current_room and current_room.get("type") == "town":
        return True, "In town — no rations consumed."

    catalog = _get_item_catalog()
    inventory = character_state.get("inventory", [])
    ration_item = None
    for item in inventory:
        if isinstance(item, dict):
            item_id = item.get("item_id")
            info = catalog.get(item_id, {})
            if info.get("type") == "ration" and item.get("quantity", 0) > 0:
                ration_item = item
                break

    active_conditions = character_state.setdefault("active_conditions", [])

    if ration_item:
        qty = ration_item.get("quantity", 1)
        if qty > 1:
            ration_item["quantity"] = qty - 1
        else:
            inventory.remove(ration_item)
        if "exhausted" in active_conditions:
            active_conditions.remove("exhausted")
            logger.debug("Consumed ration — removed exhausted condition.")
        return True, "Consumed a ration."
    else:
        if "exhausted" not in active_conditions:
            active_conditions.append("exhausted")
            logger.debug("No rations — applied exhausted condition.")
        return False, "Out of rations! You are now exhausted."


def long_rest(
    world_state: Dict[str, Any],
    character_state: Dict[str, Any],
) -> None:
    """
    Spec Section 22c & BG3 Overhaul:
    Hard overwrite game_time to morning of next day, restore HP to max, clear exhausted,
    restore ALL spell slots and ALL class resources (Rage, Lay on Hands, Arcane Recovery, Bardic Inspiration, etc.).
    """
    gt = world_state.setdefault("game_time", {"day": 1, "period": "morning", "steps_since_period_start": 0})
    gt["period"] = "morning"
    gt["day"] = gt.get("day", 1) + 1
    gt["steps_since_period_start"] = 0

    hp = character_state.setdefault("hp", {"current": 10, "max": 10})
    hp["current"] = hp.get("max", 10)

    active_conditions = character_state.setdefault("active_conditions", [])
    if "exhausted" in active_conditions:
        active_conditions.remove("exhausted")

    import state_manager
    state_manager.tick_food_spoilage(character_state, days=1)

    character_state["weapon_actions_available"] = True
    character_state["concentration"] = None

    # Restore all Spell Slots to max
    for tier_info in character_state.get("spell_slots", {}).values():
        if isinstance(tier_info, dict) and "max" in tier_info:
            tier_info["current"] = tier_info["max"]

    # Restore Bardic Inspiration
    bi = character_state.get("bardic_inspiration")
    if isinstance(bi, dict) and "max" in bi:
        bi["current"] = bi["max"]

    # Restore all Class Resources
    for res_val in character_state.get("class_resources", {}).values():
        if isinstance(res_val, dict) and "max" in res_val:
            res_val["current"] = res_val["max"]

    character_state["death_saves"] = {"success": 0, "fail": 0}
    for comp in world_state.get("party", {}).get("companions", []):
        if not isinstance(comp, dict):
            continue
        comp_hp = comp.get("hp")
        if isinstance(comp_hp, dict) and comp_hp.get("max"):
            comp_hp["current"] = comp_hp["max"]
        comp["death_saves"] = {"success": 0, "fail": 0}
        for slot in (comp.get("spell_slots") or {}).values():
            if isinstance(slot, dict) and "max" in slot:
                slot["current"] = slot["max"]
        for flag in ("_emergency_heal_used", "_bond_advantage_used", "_out_of_fight"):
            comp.pop(flag, None)
        cid = comp.get("id") or comp.get("name")
        if cid:
            c_app = state_manager.get_companion_approval(world_state, cid)
            c_app["camp_dialogue_pending"] = True

    logger.debug("Long rest completed. HP, spell slots, and class resources restored.")


def perform_short_rest(
    character_state: Dict[str, Any],
    world_state: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Perform a short rest:
    - Recharges weapon actions
    - Restores up to 50% Max HP (BG3 Short Rest healing)
    - Recharges Short Rest class resources (Fighter Second Wind/Action Surge/Superiority Dice, Cleric Channel Divinity,
      Paladin Channel Oath, Bard Font of Inspiration at Lv5+, and Warlock Pact Magic spell slots!)
    - Advances time by 1 step
    """
    character_state["weapon_actions_available"] = True

    # BG3 Short Rest: heal 50% of Max HP if injured (safe: never reduces HP, and if full HP does nothing)
    hp = character_state.get("hp")
    if isinstance(hp, dict) and "current" in hp and "max" in hp:
        heal_amt = max(1, hp["max"] // 2)
        hp["current"] = min(hp["max"], hp["current"] + heal_amt)

    cls_id = str(character_state.get("class", character_state.get("class_name", ""))).strip().lower()
    resources = character_state.get("class_resources", {})
    for r_key in ("second_wind", "action_surge", "superiority_dice", "channel_divinity", "channel_oath"):
        if r_key in resources and isinstance(resources[r_key], dict):
            resources[r_key]["current"] = resources[r_key].get("max", 1)

    # Warlock Pact Magic: recharge all spell slots on Short Rest!
    if cls_id == "warlock" or resources.get("pact_magic"):
        for tier_info in character_state.get("spell_slots", {}).values():
            if isinstance(tier_info, dict) and "max" in tier_info:
                tier_info["current"] = tier_info["max"]

    # Bard Lv5 Font of Inspiration: recharge Bardic Inspiration on Short Rest
    if cls_id == "bard" and character_state.get("level", 1) >= 5:
        bi = character_state.get("bardic_inspiration")
        if isinstance(bi, dict) and "max" in bi:
            bi["current"] = bi["max"]

    if world_state:
        import dungeon_manager
        import state_manager
        dungeon_manager.advance_time(world_state, steps=1, character_state=character_state)
        for comp in world_state.get("party", {}).get("companions", []):
            cid = comp.get("id") or comp.get("name")
            if cid:
                c_app = state_manager.get_companion_approval(world_state, cid)
                c_app["camp_dialogue_pending"] = True
    logger.debug("perform_short_rest: weapon_actions_available and short-rest class resources recharged.")
    return {
        "success": True,
        "weapon_actions_available": True,
        "message": "You take a short rest. Your weapon actions and short-rest class abilities are recharged!",
    }


PERIOD_LABELS_TH = {
    "morning": "เช้า",
    "afternoon": "บ่าย",
    "evening": "เย็น",
    "night": "กลางคืน",
}


def preview_rest_time(world_state: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Compute deterministic post-rest game_time previews for Short Rest (+1 step) and Long Rest (next morning)
    using dungeon.navigation constants so UI never hardcodes placeholder text.
    """
    import dungeon_manager

    gt = (world_state or {}).get("game_time") or {}
    cur_day = int(gt.get("day", 1) or 1)
    cur_period = str(gt.get("period", "morning") or "morning")
    cur_step = int(gt.get("steps_since_period_start", 0) or 0)

    periods = list(getattr(dungeon_manager, "DAY_PERIODS", ["morning", "afternoon", "evening", "night"]))
    steps_per = int(getattr(dungeon_manager, "STEPS_PER_PERIOD", 4))
    p_idx = periods.index(cur_period) if cur_period in periods else 0

    short_step = cur_step + 1
    short_day = cur_day
    short_p_idx = p_idx
    if short_step >= steps_per:
        short_step = 0
        short_p_idx = (p_idx + 1) % len(periods)
        if short_p_idx == 0:
            short_day += 1
    short_period = periods[short_p_idx]

    long_day = cur_day + 1
    long_period = "morning"

    cur_th = PERIOD_LABELS_TH.get(cur_period, cur_period)
    short_th = PERIOD_LABELS_TH.get(short_period, short_period)
    long_th = PERIOD_LABELS_TH.get(long_period, long_period)

    return {
        "current": {"day": cur_day, "period": cur_period, "period_th": cur_th, "step": cur_step, "steps_per_period": steps_per},
        "short_rest_after": {
            "day": short_day,
            "period": short_period,
            "period_th": short_th,
            "step": short_step,
            "period_changed": (short_period != cur_period) or (short_day != cur_day),
            "summary_th": (
                f"วันที่ {cur_day} · {cur_th} → วันที่ {short_day} · {short_th}"
                if short_day != cur_day
                else (
                    f"{cur_th} → {short_th}"
                    if short_period != cur_period
                    else f"วันที่ {cur_day} · {cur_th} (ขั้น {cur_step + 1}/{steps_per} → {short_step + 1}/{steps_per})"
                )
            ),
        },
        "long_rest_after": {
            "day": long_day,
            "period": long_period,
            "period_th": long_th,
            "step": 0,
            "summary_th": f"ไปถึงวันที่ {long_day} · {long_th}",
        },
    }


def resolve_downed_outcome(
    combatant: Dict[str, Any],
    combat_state: Optional[Dict[str, Any]] = None,
    world_state: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Spec Section 17a (Kenshi-lite downed outcome system).
    Selects one of ['robbed_and_left', 'captured', 'rescued_by_npc'] using context-weighted choice.
    """
    import dungeon_manager

    outcomes = ["robbed_and_left", "captured", "rescued_by_npc"]

    room = dungeon_manager.get_current_room(world_state) if world_state else None
    room_type = room.get("type", "wilderness") if room else "wilderness"
    is_safe = room.get("is_safe", False) if room else False

    if is_safe or room_type == "town":
        weights = [0.20, 0.10, 0.70]
    elif room_type == "dungeon":
        weights = [0.50, 0.35, 0.15]
    else:
        weights = [0.45, 0.25, 0.30]

    outcome = random.choices(outcomes, weights=weights, k=1)[0]
    penalty: Dict[str, Any] = {
        "gold_lost": 0,
        "items_lost": [],
        "hp_set_to": None,
        "hp_restored": None,
        "status": "normal",
        "relocated_to": None,
    }

    combatant["death_saves"] = {"success": 0, "fail": 0}

    hp_dict = combatant.setdefault("hp", {"current": 0, "max": 10})
    max_hp = hp_dict.get("max", 10)

    if outcome == "robbed_and_left":
        _ensure_currency(combatant)
        cur_total_gp = combatant["currency"]["gp"] + combatant["currency"]["sp"] // SP_PER_GP
        gold_lost = random.randint(math.ceil(cur_total_gp * 0.5), max(1, cur_total_gp)) if cur_total_gp > 0 else 0
        subtract_currency(combatant, gp=gold_lost)

        inventory = combatant.get("inventory", [])
        items_lost = []
        kept_inventory = []
        for item in inventory:
            if isinstance(item, dict) and item.get("equipped") is True:
                kept_inventory.append(item)
            else:
                item_id = item.get("item_id") if isinstance(item, dict) else item
                items_lost.append(item_id)
        combatant["inventory"] = kept_inventory

        hp_dict["current"] = 1
        combatant["status"] = "normal"

        relocated_to = dungeon_manager.find_nearest_visited_safe_room(world_state) if world_state else "town_riverside"
        if world_state:
            world_state["current_location"] = relocated_to

        penalty["gold_lost"] = gold_lost
        penalty["items_lost"] = items_lost
        penalty["hp_set_to"] = 1
        penalty["status"] = "normal"
        penalty["relocated_to"] = relocated_to

    elif outcome == "captured":
        combatant["status"] = "captive"
        if hp_dict.get("current", 0) <= 0:
            hp_dict["current"] = 1
        penalty["status"] = "captive"
        penalty["hp_set_to"] = hp_dict["current"]

    elif outcome == "rescued_by_npc":
        hp_restored = max(1, max_hp // 2)
        hp_dict["current"] = hp_restored
        combatant["status"] = "normal"

        penalty["hp_restored"] = hp_restored
        penalty["hp_now"] = hp_restored
        penalty["status"] = "normal"

    if combat_state:
        combat_state["status"] = "ended"
        combat_state["outcome"] = "player_defeat"

    logger.info(f"resolve_downed_outcome: outcome='{outcome}', penalty={penalty}")
    return {"outcome": outcome, "penalty": penalty}
