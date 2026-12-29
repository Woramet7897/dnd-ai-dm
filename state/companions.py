"""
state/companions.py — Party companion recruitment, dismissal, approval, and camp dialogue responses.
"""

import copy
import logging
import re
from rules import CLASS_PRIORITY, get_modifier
from typing import Any, Dict, List, Optional, Tuple

logger = logging.getLogger("state_manager")

MAX_PARTY_COMPANIONS = 3

# D&D 5e (SRD) class skill proficiency lists, used so party members can roll skill checks.
CLASS_SKILL_PROFICIENCIES: Dict[str, tuple] = {
    "fighter": ("acrobatics", "animal_handling", "athletics", "history", "insight", "intimidation", "perception", "survival"),
    "barbarian": ("animal_handling", "athletics", "intimidation", "nature", "perception", "survival"),
    "paladin": ("athletics", "insight", "intimidation", "medicine", "persuasion", "religion"),
    "ranger": ("animal_handling", "athletics", "insight", "investigation", "nature", "perception", "stealth", "survival"),
    "rogue": ("acrobatics", "athletics", "deception", "insight", "intimidation", "investigation", "perception", "performance", "persuasion", "sleight_of_hand", "stealth"),
    "bard": ("acrobatics", "animal_handling", "arcana", "athletics", "deception", "history", "insight", "intimidation", "investigation", "medicine", "nature", "perception", "performance", "persuasion", "religion", "sleight_of_hand", "stealth", "survival"),
    "cleric": ("history", "insight", "medicine", "persuasion", "religion"),
    "druid": ("arcana", "animal_handling", "insight", "medicine", "nature", "perception", "religion", "survival"),
    "monk": ("acrobatics", "athletics", "history", "insight", "religion", "stealth"),
    "sorcerer": ("arcana", "deception", "insight", "intimidation", "persuasion", "religion"),
    "warlock": ("arcana", "deception", "history", "intimidation", "investigation", "nature", "religion"),
    "wizard": ("arcana", "history", "insight", "investigation", "medicine", "religion"),
}


# Use a fixed selection from each class pool for NPCs without authored choices.
# Counts follow proficient_skills_choose in classes_catalog.json.
_DEFAULT_COMPANION_SKILLS = {
    "fighter": ("athletics", "survival"),
    "barbarian": ("athletics", "intimidation"),
    "paladin": ("persuasion", "religion"),
    "ranger": ("perception", "stealth", "survival"),
    "rogue": ("sleight_of_hand", "stealth", "acrobatics", "investigation"),
    "bard": ("performance", "persuasion", "deception"),
    "cleric": ("medicine", "insight"),
    "druid": ("nature", "animal_handling"),
    "monk": ("acrobatics", "insight"),
    "sorcerer": ("arcana", "persuasion"),
    "warlock": ("arcana", "deception"),
    "wizard": ("arcana", "history"),
}


def get_companion_record(world_state: Dict[str, Any], companion_id: str) -> Optional[Dict[str, Any]]:
    """Return a merged view of an ACTIVE party companion (party entry over generated_npcs record)."""
    for comp in (world_state.get("party") or {}).get("companions") or []:
        if isinstance(comp, dict) and str(comp.get("id") or "") == str(companion_id):
            gen = (world_state.get("generated_npcs") or {}).get(companion_id)
            merged = dict(gen) if isinstance(gen, dict) else {}
            merged.update(comp)
            return merged
    return None


def companion_class_key(comp: Dict[str, Any]) -> str:
    raw = str(comp.get("class_name") or comp.get("class") or "").strip().lower()
    if raw not in CLASS_SKILL_PROFICIENCIES:
        from validators.entities import infer_npc_class
        raw = infer_npc_class(comp.get("role"), comp.get("name")).lower()
    return raw if raw in CLASS_SKILL_PROFICIENCIES else "fighter"


def build_companion_check_state(comp: Dict[str, Any], default_level: int = 1) -> Dict[str, Any]:
    """Pseudo character-state so state.checks.resolve_check can roll for a companion."""
    try:
        lvl = max(1, int(comp.get("level") or default_level))
    except (TypeError, ValueError):
        lvl = 1
    stats = comp.get("stats") if isinstance(comp.get("stats"), dict) else {}
    chosen = comp.get("proficient_skills")
    if not isinstance(chosen, list):
        chosen = _DEFAULT_COMPANION_SKILLS[companion_class_key(comp)]
    return {
        "name": comp.get("name"),
        "stats": {k: int(v) for k, v in stats.items() if isinstance(v, (int, float))},
        "proficiency_bonus": 2 + (lvl - 1) // 4,
        "proficient_skills": ["_".join(str(skill).lower().split()) for skill in chosen],
        "active_conditions": [],
        "race": "",
    }


def companion_check_modifiers(comp: Dict[str, Any], skill_id: str, stat: str, default_level: int = 1) -> Dict[str, int]:
    """Return {'modifier','proficiency','total_modifier'} for a companion rolling skill_id/stat."""
    from rules import get_modifier
    st = build_companion_check_state(comp, default_level)
    mod = get_modifier(int(st["stats"].get(stat, 10)))
    key = str(skill_id or "").strip().lower().replace(" ", "_")
    prof = st["proficiency_bonus"] if key in st["proficient_skills"] else 0
    return {"modifier": mod, "proficiency": prof, "total_modifier": mod + prof}


_COMPANION_HIT_DIE_AVG: Dict[str, int] = {
    "barbarian": 7,
    "fighter": 6,
    "paladin": 6,
    "ranger": 6,
    "wizard": 4,
    "sorcerer": 4,
}

_CLASS_PRIMARY_STAT: Dict[str, str] = {
    "fighter": "STR",
    "barbarian": "STR",
    "paladin": "STR",
    "rogue": "DEX",
    "ranger": "DEX",
    "monk": "DEX",
    "wizard": "INT",
    "cleric": "WIS",
    "druid": "WIS",
    "bard": "CHA",
    "sorcerer": "CHA",
    "warlock": "CHA",
}

_MARTIAL_EXTRA_ATTACK_CLASSES = {"fighter", "barbarian", "paladin", "ranger", "monk"}

COMPANION_EQUIP_SLOTS: Tuple[str, ...] = ("main_hand", "off_hand", "chest", "cloak", "ring")

COMPANION_SLOT_LABELS_TH: Dict[str, str] = {
    "main_hand": "อาวุธหลัก",
    "off_hand": "มือรอง/โล่",
    "chest": "เกราะ",
    "cloak": "ผ้าคลุม",
    "ring": "แหวน",
}

COMPANION_CLASS_SKILLS: Dict[str, Dict[str, Any]] = {
    "fighter": {
        "id": "second_wind",
        "name": "Second Wind (ฟื้นพลัง)",
        "desc_th": "ฟื้นฟู HP ตัวเอง 1d10 + เลเวล",
        "max_uses": 1,
        "needs_enemy": False,
        "effect_kind": "self_heal",
    },
    "barbarian": {
        "id": "reckless_strike",
        "name": "Reckless Strike (ฟาดสุดแรง)",
        "desc_th": "โจมตีได้เปรียบ (Advantage) + ดาเมจเสริม +2",
        "max_uses": 2,
        "needs_enemy": True,
        "effect_kind": "power_attack",
        "bonus_damage": "1d4+2",
        "advantage": True,
    },
    "rogue": {
        "id": "sneak_strike",
        "name": "Sneak Strike (ลอบแทงจุดตาย)",
        "desc_th": "โจมตีแม่นยำพร้อมดาเมจเสริม +1d6",
        "max_uses": 2,
        "needs_enemy": True,
        "effect_kind": "power_attack",
        "bonus_damage": "1d6",
    },
    "ranger": {
        "id": "hunters_shot",
        "name": "Hunter's Shot (ยิงจุดอ่อน)",
        "desc_th": "โจมตีแม่นขึ้น +2 พร้อมดาเมจเสริม +1d6",
        "max_uses": 2,
        "needs_enemy": True,
        "effect_kind": "power_attack",
        "bonus_damage": "1d6",
        "attack_bonus_extra": 2,
    },
    "paladin": {
        "id": "sacred_smite",
        "name": "Sacred Smite (ดาบศักดิ์สิทธิ์)",
        "desc_th": "โจมตีเสริมพลังแสง +2d8 Radiant",
        "max_uses": 1,
        "needs_enemy": True,
        "effect_kind": "power_attack",
        "bonus_damage": "2d8",
        "bonus_damage_type": "radiant",
    },
    "monk": {
        "id": "flurry_of_blows",
        "name": "Flurry of Blows (หมัดรัว)",
        "desc_th": "ออกหมัดโจมตีต่อเนื่อง 2 ครั้ง",
        "max_uses": 2,
        "needs_enemy": True,
        "effect_kind": "flurry",
    },
    "wizard": {
        "id": "arcane_bolt",
        "name": "Arcane Bolt (ศรเวทมนตร์)",
        "desc_th": "ยิงพลังเวทระยะไกล 2d6 + INT (Force)",
        "max_uses": 2,
        "needs_enemy": True,
        "effect_kind": "spell_bolt",
        "damage": "2d6",
        "damage_type": "force",
        "cast_stat": "INT",
    },
    "sorcerer": {
        "id": "chaos_bolt",
        "name": "Chaos Bolt (สายฟ้าโกลาหล)",
        "desc_th": "ยิงพลังเวทระยะไกล 2d6 + CHA (Lightning)",
        "max_uses": 2,
        "needs_enemy": True,
        "effect_kind": "spell_bolt",
        "damage": "2d6",
        "damage_type": "lightning",
        "cast_stat": "CHA",
    },
    "warlock": {
        "id": "eldritch_blast",
        "name": "Eldritch Blast (ลำแสงต้องสาป)",
        "desc_th": "ยิงลำแสงระยะไกล 1d10 + CHA (Force)",
        "max_uses": 3,
        "needs_enemy": True,
        "effect_kind": "spell_bolt",
        "damage": "1d10",
        "damage_type": "force",
        "cast_stat": "CHA",
    },
    "cleric": {
        "id": "guiding_bolt",
        "name": "Guiding Bolt (ศรแสงศักดิ์สิทธิ์)",
        "desc_th": "ยิงแสงระยะไกล 2d6 + WIS (Radiant)",
        "max_uses": 2,
        "needs_enemy": True,
        "effect_kind": "spell_bolt",
        "damage": "2d6",
        "damage_type": "radiant",
        "cast_stat": "WIS",
    },
    "bard": {
        "id": "vicious_mockery",
        "name": "Vicious Mockery (วาจาเสียดแทง)",
        "desc_th": "โจมตีจิตใจ 1d6 + CHA (Psychic) และทำให้ศัตรูสับสน",
        "max_uses": 2,
        "needs_enemy": True,
        "effect_kind": "spell_bolt",
        "damage": "1d6",
        "damage_type": "psychic",
        "cast_stat": "CHA",
        "applies_condition": "dazed",
    },
    "druid": {
        "id": "entangling_thorns",
        "name": "Entangling Thorns (หนามพันธนาการ)",
        "desc_th": "โจมตี 1d8 + WIS (Piercing) และตรึงศัตรู (Restrained)",
        "max_uses": 2,
        "needs_enemy": True,
        "effect_kind": "spell_bolt",
        "damage": "1d8",
        "damage_type": "piercing",
        "cast_stat": "WIS",
        "applies_condition": "restrained",
    },
}


def get_companion_class_skill(class_key: str) -> Dict[str, Any]:
    """Return a copy of the class combat skill definition for a party companion."""
    key = str(class_key or "").strip().lower()
    skill = COMPANION_CLASS_SKILLS.get(key) or COMPANION_CLASS_SKILLS["fighter"]
    return dict(skill)


def _mirror_companion_to_generated(world_state: Optional[Dict[str, Any]], comp: Dict[str, Any]) -> None:
    """Keep generated_npcs[cid] aligned with party companion progression/gear."""
    if not isinstance(world_state, dict) or not isinstance(comp, dict):
        return
    cid = str(comp.get("id") or "")
    if not cid:
        return
    gen_npcs = world_state.get("generated_npcs")
    if isinstance(gen_npcs, dict) and isinstance(gen_npcs.get(cid), dict):
        target = gen_npcs[cid]
        for key in (
            "level", "proficiency_bonus", "extra_attacks", "hp", "ac",
            "stats", "attacks", "equipment", "base_ac", "base_attacks",
            "base_proficiency_bonus", "class_name", "auto_build", "combat_style", "gear_initialized", "weapon_initialized",
        ):
            if key in comp:
                target[key] = copy.deepcopy(comp[key])


def _normalize_attack_bonus_in_formula(dmg: str, bonus: int) -> str:
    base = re.sub(r"[+-]\d+$", "", str(dmg or "1d6").strip())
    if bonus > 0:
        return f"{base}+{bonus}"
    if bonus < 0:
        return f"{base}{bonus}"
    return base


# Basic magical attacks use the same companion damage budget, not spell slots.
_STORY_MAGIC = {
    "cleric": ("Divine Spark", "radiant"), "druid": ("Thorn Bolt", "piercing"),
    "bard": ("Echoing Note", "thunder"), "wizard": ("Frost Spark", "cold"),
    "sorcerer": ("Ember Bolt", "fire"), "warlock": ("Pact Bolt", "force"),
}


def _starter_weapon(comp):
    cls = companion_class_key(comp)
    eq = comp.setdefault("equipment", {})
    if not comp.get("weapon_initialized") and not eq.get("main_hand") and cls not in _STORY_MAGIC:
        eq["main_hand"] = ("shortbow" if comp["combat_style"] == "archer" else
                           "shortsword" if CLASS_PRIORITY[cls][0] == "DEX" else
                           "greataxe" if cls == "barbarian" else "longsword")
    comp["weapon_initialized"] = True


def provision_story_party(world):
    """Issue armor on joining a game and migrate pre-equipment saves exactly once."""
    for comp in (world.get("party") or {}).get("companions") or []:
        if not comp.get("auto_build") or comp.get("gear_initialized"):
            continue
        _starter_weapon(comp)
        cls = companion_class_key(comp)
        eq = comp["equipment"]
        if not eq.get("chest") and cls not in ("wizard", "sorcerer", "monk", "barbarian"):
            heavy = cls in ("fighter", "paladin") and comp["combat_style"] != "archer"
            eq["chest"] = "chain_mail" if heavy else "leather_armor"
        comp["gear_initialized"] = True
        recompute_companion_equipment_stats(comp, world)
        _mirror_companion_to_generated(world, comp)


def _refresh_natural_gear(comp):
    """Update only the fallback attack and unarmored AC. Equipped items take precedence."""
    cls = companion_class_key(comp)
    stats = comp["stats"]
    dex = get_modifier(stats["DEX"])
    ac = 10 + dex
    if cls in ("monk", "barbarian"):
        ac += get_modifier(stats["WIS" if cls == "monk" else "CON"])
    comp["base_ac"] = ac
    primary = CLASS_PRIORITY[cls][0]
    prof = comp["proficiency_bonus"]
    if cls in _STORY_MAGIC:
        name, damage = _STORY_MAGIC[cls]
        bonus, dice, ranged = get_modifier(stats[primary]), "1d6", True
    else:
        name, damage, ranged = "Unarmed Strike", "bludgeoning", False
        bonus, dice = (dex, "1d4") if cls == "monk" else (get_modifier(stats["STR"]), "1")
    comp["base_proficiency_bonus"] = prof
    comp["base_attacks"] = [dict(name=name, attack_bonus=prof + bonus, ranged=ranged,
                                 damage=_normalize_attack_bonus_in_formula(dice, bonus), damage_type=damage)]


def initialize_story_companion(comp, world):
    """Apply the shared character-creation array once, retaining injuries and story data."""
    if comp.get("auto_build"):
        return
    cls = companion_class_key(comp)
    style = comp.get("combat_style")
    if cls in ("fighter", "ranger") and style not in ("archer", "melee"):
        role = str(comp.get("role") or "").lower()
        style = "archer" if cls == "ranger" or any(word in role for word in ("archer", "นักธนู")) else "melee"
    if cls not in ("fighter", "ranger"):
        style = "class"
    priority = list(CLASS_PRIORITY[cls])
    if style == "archer" and cls == "fighter":
        priority[0], priority[2] = priority[2], priority[0]
    stats = dict(zip(priority, (15, 14, 13, 12, 10, 8)))
    level = max(1, min(12, int(comp.get("level") or 1)))
    stats[priority[0]] = min(20, stats[priority[0]] + 2 * (level // 4))
    avg = _COMPANION_HIT_DIE_AVG.get(cls, 5)
    maximum = 2 * (avg - 1) + (level - 1) * avg + level * get_modifier(stats["CON"])
    hp = comp.setdefault("hp", {})
    old_max = int(hp.get("max") or maximum)
    current = int(hp.get("current", old_max))
    hp.update(max=maximum, current=0 if current <= 0 else max(1, maximum - max(0, old_max - current)))
    attacks = 2 if cls in _MARTIAL_EXTRA_ATTACK_CLASSES and level >= 5 else 1
    comp.update(auto_build=True, combat_style=style, stats=stats, level=level,
                proficiency_bonus=2 + (level - 1) // 4,
                extra_attacks=3 if cls == "fighter" and level >= 11 else attacks)
    _starter_weapon(comp)
    recompute_companion_equipment_stats(comp, world)
    _mirror_companion_to_generated(world, comp)


def recompute_companion_equipment_stats(
    comp: Dict[str, Any],
    world_state: Optional[Dict[str, Any]] = None,
) -> None:
    """Recompute companion AC and attacks from base stats + level proficiency + equipped items."""
    from rules import get_modifier, resolve_item

    if comp.get("auto_build"):
        _refresh_natural_gear(comp)
    if "base_ac" not in comp:
        comp["base_ac"] = int(comp.get("ac", 12) or 12)
    if "base_attacks" not in comp:
        comp["base_attacks"] = copy.deepcopy(comp.get("attacks") or [])
    if "base_proficiency_bonus" not in comp:
        comp["base_proficiency_bonus"] = int(comp.get("proficiency_bonus", 2) or 2)

    stats = comp.get("stats") if isinstance(comp.get("stats"), dict) else {}
    dex_mod = get_modifier(int(stats.get("DEX", 10) or 10))
    str_mod = get_modifier(int(stats.get("STR", 10) or 10))
    lvl = max(1, min(12, int(comp.get("level", 1) or 1)))
    cur_prof = int(comp.get("proficiency_bonus") or (4 if lvl >= 9 else (3 if lvl >= 5 else 2)))
    base_prof = int(comp.get("base_proficiency_bonus", 2) or 2)
    prof_delta = cur_prof - base_prof

    eq = comp.get("equipment") if isinstance(comp.get("equipment"), dict) else {}

    # AC calculation
    chest_id = eq.get("chest")
    chest_data = resolve_item(chest_id, world_state) if chest_id else None
    if isinstance(chest_data, dict):
        eff = chest_data.get("effects") or {}
        armor_base = int(eff.get("ac_base", eff.get("base_ac", chest_data.get("ac_bonus", 12))) or 12)
        max_dex = eff.get("max_dex_bonus")
        # Catalog armor uses stat_mod; older generated armor only has a DEX cap.
        dex_add = dex_mod if eff.get("stat_mod", "DEX") == "DEX" else 0
        if max_dex is not None:
            dex_add = min(dex_add, int(max_dex)) if int(max_dex) else 0
        ac = armor_base + dex_add
    else:
        ac = int(comp.get("base_ac", 12) or 12)

    off_id = eq.get("off_hand")
    off_data = resolve_item(off_id, world_state) if off_id else None
    if isinstance(off_data, dict):
        o_eff = off_data.get("effects") or {}
        ac += int(o_eff.get("ac_bonus", 2 if off_data.get("type") == "wearable" and off_data.get("slot") == "off_hand" else 0) or 0)

    for extra_slot in ("cloak", "ring"):
        eid = eq.get(extra_slot)
        edata = resolve_item(eid, world_state) if eid else None
        if isinstance(edata, dict):
            ac += int((edata.get("effects") or {}).get("ac_bonus", 0) or 0)

    comp["ac"] = max(8, ac)

    # Attack calculation
    main_id = eq.get("main_hand")
    main_data = resolve_item(main_id, world_state) if main_id else None
    base_atks = copy.deepcopy(comp.get("base_attacks") or [])
    scaled_base: List[Dict[str, Any]] = []
    for atk in base_atks:
        if not isinstance(atk, dict):
            continue
        atk_c = dict(atk)
        atk_c["attack_bonus"] = int(atk_c.get("attack_bonus", 2) or 2) + prof_delta
        scaled_base.append(atk_c)

    if isinstance(main_data, dict):
        w_eff = main_data.get("effects") or {}
        is_ranged = bool(w_eff.get("ranged", False) or main_data.get("ranged", False))
        props = [str(p).lower() for p in (w_eff.get("properties") or main_data.get("properties") or [])]
        is_finesse = bool(main_data.get("finesse") or w_eff.get("finesse") or "finesse" in props)
        use_mod = dex_mod if is_ranged else (max(str_mod, dex_mod) if is_finesse else str_mod)
        item_atk_bonus = int(w_eff.get("attack_bonus", 0) or 0)
        item_dmg_bonus = int(w_eff.get("damage_bonus", 0) or 0)
        dmg_dice = str(w_eff.get("damage") or w_eff.get("damage_dice") or main_data.get("damage") or "1d6")
        dmg_str = _normalize_attack_bonus_in_formula(dmg_dice, use_mod + item_dmg_bonus)
        primary_atk = {
            "name": str(main_data.get("name") or main_id),
            "attack_bonus": use_mod + cur_prof + item_atk_bonus,
            "damage": dmg_str,
            "damage_type": str(w_eff.get("damage_type") or main_data.get("damage_type") or "slashing"),
            "ranged": is_ranged,
            "finesse": is_finesse,
        }
        comp["attacks"] = [primary_atk] + scaled_base[1:]
    else:
        comp["attacks"] = scaled_base


def sync_companions_level(world_state: Dict[str, Any], target_level: int) -> List[Dict[str, Any]]:
    """Sync all active party companions up to target_level (HP, proficiency, ASI at 4/8/12, Extra Attack at 5)."""
    from rules import get_modifier

    if not isinstance(world_state, dict):
        return []
    tgt = max(1, min(12, int(target_level or 1)))
    companions = (world_state.get("party") or {}).get("companions") or []
    leveled: List[Dict[str, Any]] = []

    for comp in companions:
        if not isinstance(comp, dict):
            continue
        cur_lvl = max(1, int(comp.get("level", 1) or 1))
        if cur_lvl >= tgt:
            continue

        cls_key = companion_class_key(comp)
        stats = comp.setdefault("stats", {"STR": 10, "DEX": 10, "CON": 10, "INT": 10, "WIS": 10, "CHA": 10})
        con_mod = get_modifier(int(stats.get("CON", 10) or 10))
        hd_avg = _COMPANION_HIT_DIE_AVG.get(cls_key, 5)
        hp_gain = max(1, hd_avg + con_mod) * (tgt - cur_lvl)

        hp_obj = comp.setdefault("hp", {"current": 10, "max": 10})
        if isinstance(hp_obj, dict):
            old_max = int(hp_obj.get("max", 10) or 10)
            old_cur = int(hp_obj.get("current", old_max) or 0)
            hp_obj["max"] = old_max + hp_gain
            hp_obj["current"] = min(hp_obj["max"], max(0, old_cur + hp_gain))

        asi_gained = 0
        primary_stat = "DEX" if comp.get("combat_style") == "archer" else _CLASS_PRIMARY_STAT.get(cls_key, "STR")
        for crossed in range(cur_lvl + 1, tgt + 1):
            if crossed in (4, 8, 12):
                old_stat = int(stats.get(primary_stat, 10) or 10)
                if old_stat < 20:
                    stats[primary_stat] = min(20, old_stat + 2)
                    asi_gained += stats[primary_stat] - old_stat

        comp.setdefault("base_ac", int(comp.get("ac", 12) or 12))
        comp.setdefault("base_attacks", copy.deepcopy(comp.get("attacks") or []))
        comp.setdefault("base_proficiency_bonus", int(comp.get("proficiency_bonus", 2) or 2))

        comp["level"] = tgt
        comp["proficiency_bonus"] = 4 if tgt >= 9 else (3 if tgt >= 5 else 2)
        comp["extra_attacks"] = 2 if (cls_key in _MARTIAL_EXTRA_ATTACK_CLASSES and tgt >= 5) else 1
        if cls_key == "fighter" and tgt >= 11:
            comp["extra_attacks"] = 3
        recompute_companion_equipment_stats(comp, world_state)
        _mirror_companion_to_generated(world_state, comp)

        leveled.append({
            "id": str(comp.get("id") or ""),
            "name": str(comp.get("name") or ""),
            "old_level": cur_lvl,
            "new_level": tgt,
            "hp_gain": hp_gain,
            "primary_stat_boost": f"{primary_stat} +{asi_gained}" if asi_gained else None,
        })

    return leveled


def equip_item_on_companion(
    companion_id: str,
    item_id: str,
    player_state: Dict[str, Any],
    world_state: Dict[str, Any],
) -> Tuple[bool, str]:
    """Transfer an unequipped weapon/wearable from player's inventory onto a party companion."""
    from rules import resolve_item

    if isinstance(world_state.get("combat_state"), dict) and world_state["combat_state"].get("status") == "active":
        return False, "ไม่สามารถเปลี่ยนอุปกรณ์ให้สหายระหว่างการต่อสู้ได้"

    companions = (world_state.get("party") or {}).get("companions") or []
    comp = next((c for c in companions if isinstance(c, dict) and str(c.get("id") or "") == str(companion_id)), None)
    if comp is None:
        return False, "ไม่พบสหายคนนี้ในปาร์ตี้"

    inv = player_state.setdefault("inventory", [])
    inv_entry = next(
        (
            e for e in inv
            if isinstance(e, dict) and str(e.get("item_id") or "") == str(item_id) and not e.get("equipped")
        ),
        None,
    )
    if inv_entry is None:
        return False, "ไม่พบไอเทมนี้ในสัมภาระ (หรือคุณกำลังสวมใส่อยู่)"
    if inv_entry.get("cursed"):
        return False, "ไม่สามารถมอบไอเทมต้องสาปให้สหายได้"

    item_data = resolve_item(item_id, world_state)
    if not isinstance(item_data, dict):
        return False, "ไม่พบข้อมูลไอเทมในแคตตาล็อก"
    itype = str(item_data.get("type") or "").lower()
    if itype not in ("weapon", "wearable"):
        return False, "มอบให้สหายสวมใส่ได้เฉพาะอาวุธและเครื่องสวมใส่เท่านั้น"

    slot = str(item_data.get("slot") or ("main_hand" if itype == "weapon" else "chest")).lower()
    if slot not in COMPANION_EQUIP_SLOTS:
        slot = "main_hand" if itype == "weapon" else "chest"

    eq = comp.setdefault("equipment", {})
    prev_item_id = eq.get(slot)
    if prev_item_id:
        existing_prev = next(
            (e for e in inv if isinstance(e, dict) and e.get("item_id") == prev_item_id and not e.get("equipped")),
            None,
        )
        if existing_prev:
            existing_prev["quantity"] = int(existing_prev.get("quantity", 1) or 1) + 1
        else:
            inv.append({"item_id": prev_item_id, "quantity": 1, "equipped": False, "identified": True})

    qty = int(inv_entry.get("quantity", 1) or 1)
    if qty <= 1:
        inv.remove(inv_entry)
    else:
        inv_entry["quantity"] = qty - 1

    eq[slot] = item_id
    recompute_companion_equipment_stats(comp, world_state)
    _mirror_companion_to_generated(world_state, comp)
    item_name = str(item_data.get("name") or item_id)
    comp_name = str(comp.get("name") or companion_id)
    return True, f"ให้ {comp_name} สวมใส่ {item_name} แล้ว (AC {comp['ac']})"


def unequip_item_from_companion(
    companion_id: str,
    slot: str,
    player_state: Dict[str, Any],
    world_state: Dict[str, Any],
) -> Tuple[bool, str]:
    """Remove equipped gear from a companion slot and return it to player's inventory."""
    from rules import resolve_item

    if isinstance(world_state.get("combat_state"), dict) and world_state["combat_state"].get("status") == "active":
        return False, "ไม่สามารถถอดอุปกรณ์สหายระหว่างการต่อสู้ได้"

    companions = (world_state.get("party") or {}).get("companions") or []
    comp = next((c for c in companions if isinstance(c, dict) and str(c.get("id") or "") == str(companion_id)), None)
    if comp is None:
        return False, "ไม่พบสหายคนนี้ในปาร์ตี้"

    eq = comp.setdefault("equipment", {})
    item_id = eq.pop(slot, None)
    if not item_id:
        return False, "ไม่มีอุปกรณ์สวมใส่อยู่ในช่องนี้"

    inv = player_state.setdefault("inventory", [])
    existing = next(
        (e for e in inv if isinstance(e, dict) and e.get("item_id") == item_id and not e.get("equipped")),
        None,
    )
    if existing:
        existing["quantity"] = int(existing.get("quantity", 1) or 1) + 1
    else:
        inv.append({"item_id": item_id, "quantity": 1, "equipped": False, "identified": True})

    recompute_companion_equipment_stats(comp, world_state)
    _mirror_companion_to_generated(world_state, comp)
    item_data = resolve_item(item_id, world_state) or {}
    item_name = str(item_data.get("name") or item_id)
    return True, f"ถอด {item_name} คืนเข้าสัมภาระแล้ว"


def get_companion_approval(world_state: Dict[str, Any], companion_id: str) -> Dict[str, Any]:
    """
    Spec Module D §2 / Phase 14.2:
    Get or initialize approval state for companion_id in world_state['companions_approval'].
    Baseline approval is 50 (range 0 to 100).
    """
    comp_approval_map = world_state.setdefault("companions_approval", {})
    if companion_id not in comp_approval_map:
        comp_approval_map[companion_id] = {
            "approval": 50,
            "camp_dialogue_pending": True,
            "last_discussion_topic": None,
        }
    return comp_approval_map[companion_id]


def dismiss_companion(npc_id: str, world_state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Spec Section 21 / PART 9:
    Move companion from party.companions to party.former_companions, recording last_location.
    Disallowed during active combat.
    """
    if world_state.get("combat_state") is not None:
        raise ValueError("Cannot dismiss companions during active combat.")

    party = world_state.setdefault("party", {"companions": [], "former_companions": []})
    companions = party.setdefault("companions", [])
    former = party.setdefault("former_companions", [])

    target_idx = None
    target_comp = None
    for idx, comp in enumerate(companions):
        if comp.get("id") == npc_id or comp.get("name") == npc_id:
            target_idx = idx
            target_comp = comp
            break

    if target_comp is None:
        raise ValueError(f"Companion '{npc_id}' is not in active party.")

    if target_comp.get("auto_build") and target_comp["hp"]["current"] <= 0:
        from state.party_story import remember
        remember(target_comp, "ข้ายังจำได้ว่าเจ้าปล่อยข้าไว้ตอนบาดเจ็บสาหัส")
    companions.pop(target_idx)
    target_comp["last_location"] = world_state.get("current_location", "town_riverside")
    clock = world_state.get("game_time") or {}
    target_comp["dismissed_at_period"] = [clock.get("day", 1), clock.get("period", "morning")]
    former.append(target_comp)

    logger.info(f"dismiss_companion: '{npc_id}' moved to former_companions at {target_comp['last_location']}.")
    return {"npc_id": npc_id, "dismissed_at": target_comp["last_location"]}


def prepare_recruit(npc_id: str, npc_source: Dict[str, Any]) -> Dict[str, Any]:
    comp_data = copy.deepcopy(npc_source)
    comp_data["id"] = npc_id
    comp_data.setdefault("name", npc_id.replace("_", " ").title())
    comp_data.setdefault("role", "")
    hp_raw = comp_data.get("hp")
    if isinstance(hp_raw, dict):
        hp_max = max(1, int(hp_raw.get("max", hp_raw.get("current", 14)) or 14))
        hp_cur = max(1, min(hp_max, int(hp_raw.get("current", hp_max) or 0)))
        comp_data["hp"] = {"current": hp_cur, "max": hp_max}
    elif isinstance(hp_raw, (int, float)):
        hp_v = max(1, int(hp_raw))
        comp_data["hp"] = {"current": hp_v, "max": hp_v}
    else:
        comp_data["hp"] = {"current": 14, "max": 14}
    comp_data.setdefault("ac", 13)
    comp_data.setdefault(
        "stats",
        {"STR": 12, "DEX": 12, "CON": 12, "INT": 10, "WIS": 10, "CHA": 10},
    )
    if not comp_data.get("attacks"):
        comp_data["attacks"] = [
            {
                "name": "Weapon Strike",
                "attack_bonus": 3,
                "damage": "1d6+1",
                "damage_type": "slashing",
                "ranged": False,
            }
        ]

    return comp_data


def recruit_companion(companion_data: Dict[str, Any], world_state: Dict[str, Any], *, player_level=None) -> Dict[str, Any]:
    """
    Recruit an NPC/companion into world_state['party']['companions'].
    Enforces MAX_PARTY_COMPANIONS cap (default 3 active companions).
    Initializes approval state in world_state['companions_approval'].
    """
    party = world_state.setdefault("party", {"companions": [], "former_companions": []})
    companions = party.setdefault("companions", [])
    cid = companion_data.get("id")

    for c in companions:
        if c.get("id") == cid or (cid and c.get("name") == companion_data.get("name")):
            return {"status": "already_in_party", "companion": c}

    if len(companions) >= MAX_PARTY_COMPANIONS:
        logger.warning(
            f"recruit_companion: party already full ({len(companions)}/{MAX_PARTY_COMPANIONS}). "
            f"Cannot recruit '{cid}'."
        )
        return {"status": "party_full", "companion": companion_data}

    former = party.setdefault("former_companions", [])
    party["former_companions"] = [c for c in former if c.get("id") != cid]

    previous = next((c for c in former if c.get("id") == cid), None)
    comp_entry = copy.deepcopy(previous or companion_data)
    stats = comp_entry.get("stats") or {}
    generated = cid in (world_state.get("generated_npcs") or {}) or str(cid).startswith("gen_npc_")
    if generated and previous is None and player_level and int(comp_entry.get("level") or 1) > player_level:
        comp_entry.update(level=player_level, auto_build=False, combat_style=comp_entry.get("combat_style") or "class", base_attacks=[])
    if generated and not comp_entry.get("base_attacks") and (
        comp_entry.get("combat_style") or all(stats.get(k, 10) == 10 for k in CLASS_PRIORITY["fighter"])
    ):
        initialize_story_companion(comp_entry, world_state)
    comp_entry.setdefault("side", "player")
    comp_entry.setdefault("active_conditions", [])
    comp_entry.setdefault("death_saves", {"success": 0, "fail": 0})
    companions.append(comp_entry)

    if cid:
        app_info = get_companion_approval(world_state, cid)
        if previous is None and "approval" in companion_data:
            app_info["approval"] = companion_data["approval"]

        comp_entry["approval"] = app_info["approval"]
    if player_level:
        provision_story_party(world_state)
    _mirror_companion_to_generated(world_state, comp_entry)
    logger.info(f"recruit_companion: '{companion_data.get('name')}' ({cid}) recruited into active party.")
    return {"status": "recruited", "companion": comp_entry}


def respond_to_camp_dialogue(
    companion_id: str,
    response_type: str,
    world_state: Dict[str, Any],
    dialogue_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Spec Module D §2 / Phase 14.2:
    Process player response (agree, disagree, neutral) to camp companion dialogue.
    """
    comp_state = get_companion_approval(world_state, companion_id)
    old_approval = comp_state.get("approval", 50)

    resp_lower = (response_type or "").strip().lower()
    if resp_lower == "agree":
        delta = 5
    elif resp_lower in ("persuade", "insight", "comfort", "deep_talk"):
        delta = 10
    elif resp_lower == "disagree":
        delta = -5
    elif resp_lower == "neutral":
        delta = 0
    else:
        logger.warning(f"Unknown camp response_type '{response_type}', defaulting to 0 delta.")
        delta = 0

    new_approval = max(0, min(100, old_approval + delta))
    comp_state["approval"] = new_approval
    comp_state["camp_dialogue_pending"] = False
    if new_approval >= 65:
        comp_state["secret_unlocked"] = True

    topic = None
    if dialogue_data and isinstance(dialogue_data, dict):
        topic = dialogue_data.get("topic") or dialogue_data.get("statement")
    if topic:
        comp_state["last_discussion_topic"] = topic

    for member in (world_state.get("party") or {}).get("companions") or []:
        if member.get("id") == companion_id and member.get("auto_build"):
            from state.party_story import remember
            member["approval"] = new_approval
            opinion = ("ข้าดีใจที่เจ้ารับฟัง" if delta > 0 else
                       "ข้ายังไม่เห็นด้วยกับเจ้า" if delta < 0 else "ข้ายังรอฟังคำตอบ")
            remember(member, opinion + (" เรื่อง " + str(topic)[:70] if topic else " ที่ค่าย"))
    bond_summary = get_party_bond_bonuses(world_state)
    consequence = evaluate_companion_approval_consequences(companion_id, world_state)

    logger.info(
        f"respond_to_camp_dialogue: companion '{companion_id}' {resp_lower} -> "
        f"approval {old_approval} -> {new_approval} (delta={delta:+d})."
    )
    return {
        "companion_id": companion_id,
        "response_type": resp_lower,
        "approval_change": delta,
        "old_approval": old_approval,
        "new_approval": new_approval,
        "camp_dialogue_pending": False,
        "last_discussion_topic": comp_state.get("last_discussion_topic"),
        "secret_unlocked": new_approval >= 65,
        "bond_summary": bond_summary,
        "consequence": consequence,
    }


def evaluate_companion_approval_consequences(
    companion_id: str,
    world_state: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Evaluate real gameplay consequences for companion approval thresholds:
      - approval >= 75: unlocks one-time personal side quest in quest_log["side"]
      - 11 <= approval <= 20: flags departure warning
      - approval <= 10: companion leaves party (if not currently in combat)
    """
    comp_state = get_companion_approval(world_state, companion_id)
    app_val = int(comp_state.get("approval", 50))
    companions = world_state.get("party", {}).get("companions", [])
    comp = next((c for c in companions if isinstance(c, dict) and (c.get("id") == companion_id or c.get("name") == companion_id)), None)
    comp_name = str(comp.get("name") if isinstance(comp, dict) else companion_id)

    result: Dict[str, Any] = {
        "companion_id": companion_id,
        "approval": app_val,
        "personal_quest_unlocked": False,
        "personal_quest_id": None,
        "departure_warning": False,
        "departed": False,
        "message_th": None,
    }

    if app_val >= 75 and not comp_state.get("personal_quest_unlocked"):
        q_id = f"personal_{companion_id}"
        side_list = world_state.setdefault("quest_log", {}).setdefault("side", [])
        if isinstance(side_list, list):
            if not any(isinstance(q, dict) and q.get("id") == q_id for q in side_list):
                side_list.append({
                    "id": q_id,
                    "title": f"เรื่องส่วนตัวของ {comp_name}",
                    "status": "active",
                    "giver": comp_name,
                    "objectives": [{"text": f"พูดคุยและช่วยเหลือ {comp_name} สะสางอดีตที่ค้างคา", "done": False}],
                    "reward_gold": 35,
                })
                if comp and comp.get("auto_build"):
                    from state.party_story import personal_goal
                    goal = personal_goal(comp)
                    side_list[-1].update(field_partner=companion_id, title=f"คำสัญญาของ {comp_name}",
                                         objectives=[dict(text=goal, description=goal, done=False)])
        comp_state["personal_quest_unlocked"] = True
        result["personal_quest_unlocked"] = True
        result["personal_quest_id"] = q_id
        result["message_th"] = f"{comp_name} ไว้วางใจคุณมากจนปลดล็อกเควสส่วนตัว: เรื่องส่วนตัวของ {comp_name}"
    elif app_val <= 10 and comp is not None and world_state.get("combat_state") is None:
        dismiss_companion(companion_id, world_state)
        result["departed"] = True
        result["message_th"] = f"{comp_name} หมดความอดทนและออกจากปาร์ตี้ไปแล้ว!"
    elif 11 <= app_val <= 20:
        comp_state["departure_warning"] = True
        result["departure_warning"] = True
        result["message_th"] = f"คำเตือน: {comp_name} ไม่พอใจอย่างมากและอาจออกจากปาร์ตี้!"

    return result


def get_companion_bond_perk(companion: Dict[str, Any], approval: int) -> Optional[Dict[str, Any]]:
    """
    BG3 Companion Bond Perk system:
    When a companion's approval reaches 75+ (Trusted) or 90+ (Sworn Bond),
    returns their active passive bond perk that assists the player in dialogue and skill checks.
    """
    if approval < 75 or not isinstance(companion, dict):
        return None

    tier = "👑 คู่หูร่วมสาบาน (Sworn Soulmate 90+)" if approval >= 90 else "💚 สหายรู้ใจ (Trusted Bond 75+)"
    bonus_val = 3 if approval >= 90 else 2
    comp_str = " ".join([
        str(companion.get("id", "")),
        str(companion.get("name", "")),
        str(companion.get("class", "")),
        str(companion.get("role", "")),
    ]).lower()

    if any(k in comp_str for k in ("cleric", "druid", "priest", "healer", "acolyte", "elira", "shadowheart", "mira")):
        return {
            "id": "bond_divine_guidance",
            "tier": tier,
            "name": "🙏 พรนำทางแห่งสหาย (Companion's Guidance)",
            "auto_guidance": True,
            "skill_bonus": bonus_val,
            "skills": ["insight", "persuasion", "religion", "medicine"],
            "description": f"สหายช่วยร่าย Guidance (+1d4) นำทางให้อัตโนมัติทุกครั้งที่ทอยเช็ค และบวก +{bonus_val} ให้ Insight/Persuasion",
        }
    if any(k in comp_str for k in ("rogue", "bard", "ranger", "scout", "thief", "smuggler", "astarion")):
        return {
            "id": "bond_silver_whisper",
            "tier": tier,
            "name": "🃏 เสียงกระซิบสายลับ (Silver Whisper)",
            "auto_guidance": False,
            "skill_bonus": bonus_val,
            "skills": ["persuasion", "deception", "sleight_of_hand", "stealth", "insight"],
            "description": f"สหายคอยส่งซิกและช่วยรับลูกในการเจรจา มอบโบนัส +{bonus_val} ให้ Persuasion, Deception, Insight และ Sleight of Hand",
        }
    if any(k in comp_str for k in ("wizard", "mage", "warlock", "sorcerer", "sage", "scholar", "cultist", "malakor", "gale")):
        return {
            "id": "bond_arcane_insight",
            "tier": tier,
            "name": "🔮 เนตรหยั่งรู้เวทมนตร์ (Arcane Insight)",
            "auto_guidance": False,
            "skill_bonus": bonus_val,
            "skills": ["arcana", "investigation", "history", "insight", "persuasion"],
            "description": f"สหายช่วยวิเคราะห์จุดอ่อนคู่สนทนา มอบโบนัส +{bonus_val} ให้ Arcana, Investigation, Insight และ Persuasion",
        }
    return {
        "id": "bond_stalwart_presence",
        "tier": tier,
        "name": "🛡️ บารมีสหายร่วมสาบาน (Stalwart Presence)",
        "auto_guidance": False,
        "skill_bonus": bonus_val,
        "skills": ["intimidation", "persuasion", "athletics", "survival"],
        "description": f"สหายยืนเคียงข้างเสริมบารมี มอบโบนัส +{bonus_val} ให้ Intimidation, Persuasion และ Survival",
    }


def get_party_bond_bonuses(world_state: Dict[str, Any], player_state: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Aggregate all active Companion Bond Perks across the current party and store in world_state['party_bond_bonuses']
    (and player_state['party_bond_bonuses'] if provided).
    """
    companions = world_state.get("party", {}).get("companions", [])
    active_perks = []
    auto_guidance = False
    skill_bonuses: Dict[str, int] = {}

    for comp in companions:
        if not isinstance(comp, dict):
            continue
        cid = comp.get("id") or comp.get("name", "")
        c_app = get_companion_approval(world_state, cid)
        app_val = int(c_app.get("approval", comp.get("approval", 50)))
        perk = get_companion_bond_perk(comp, app_val)
        if perk:
            c_app["secret_unlocked"] = True
            perk_copy = dict(perk)
            perk_copy["companion_id"] = cid
            perk_copy["companion_name"] = comp.get("name", cid)
            active_perks.append(perk_copy)
            if perk.get("auto_guidance"):
                auto_guidance = True
            s_bon = int(perk.get("skill_bonus", 0))
            for sk in perk.get("skills", []):
                sk_low = sk.strip().lower().replace(" ", "_")
                skill_bonuses[sk_low] = max(skill_bonuses.get(sk_low, 0), s_bon)

    summary = {
        "active_perks": active_perks,
        "auto_guidance": auto_guidance,
        "skill_bonuses": skill_bonuses,
    }
    world_state["party_bond_bonuses"] = summary
    if isinstance(player_state, dict):
        player_state["party_bond_bonuses"] = summary
    return summary
