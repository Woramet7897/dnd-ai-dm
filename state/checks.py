"""
state/checks.py — Inspiration points, ability checks, death saves, concentration checks, and state/quest update application.
"""

import copy
import logging
import re as _re
from typing import Any, Dict, Optional, Tuple

from rules import (
    CONCENTRATION_DC_FLOOR,
    inspired_die,
    DIFFICULTY_TO_DC,
    _get_item_catalog,
    get_modifier,
    is_proficient,
)
from state.currency import _ensure_currency, add_currency, subtract_currency

logger = logging.getLogger("state_manager")

MAX_INSPIRATION = 4


def award_inspiration(player_state: Dict[str, Any], reason: str = "") -> bool:
    """
    Award 1 Inspiration Point to the player (Module B §1 / Phase 12.1).
    Capped at MAX_INSPIRATION (4). Returns True if awarded, False if already at cap.
    """
    if "inspiration" not in player_state:
        player_state["inspiration"] = 0

    if isinstance(player_state["inspiration"], dict):
        cur = player_state["inspiration"].get("current", 0)
        max_cap = player_state["inspiration"].get("max", MAX_INSPIRATION)
        if cur >= max_cap:
            logger.debug(f"award_inspiration: at cap ({cur}/{max_cap}) — no-op.")
            return False
        player_state["inspiration"]["current"] = cur + 1
        logger.info(f"award_inspiration: +1 ({cur+1}/{max_cap}). Reason: {reason}")
        return True
    else:
        cur = int(player_state["inspiration"])
        max_cap = player_state.get("max_inspiration", MAX_INSPIRATION)
        if cur >= max_cap:
            logger.debug(f"award_inspiration: at cap ({cur}/{max_cap}) — no-op.")
            return False
        player_state["inspiration"] = cur + 1
        logger.info(f"award_inspiration: +1 ({cur+1}/{max_cap}). Reason: {reason}")
        return True


def spend_inspiration(player_state: Dict[str, Any]) -> bool:
    """
    Spend 1 Inspiration Point from player_state (Module B §1 / Phase 12.1).
    Returns True if successfully consumed, False if 0 points available.
    """
    if "inspiration" not in player_state:
        player_state["inspiration"] = 0

    if isinstance(player_state["inspiration"], dict):
        cur = player_state["inspiration"].get("current", 0)
        if cur <= 0:
            return False
        player_state["inspiration"]["current"] = cur - 1
        logger.info(f"spend_inspiration: consumed 1 point ({cur-1} remaining).")
        return True
    else:
        cur = int(player_state["inspiration"])
        if cur <= 0:
            return False
        player_state["inspiration"] = cur - 1
        logger.info(f"spend_inspiration: consumed 1 point ({cur-1} remaining).")
        return True


def get_inspiration(player_state: Dict[str, Any]) -> int:
    """Return the current number of inspiration points."""
    val = player_state.get("inspiration", 0)
    if isinstance(val, dict):
        return int(val.get("current", 0))
    return int(val)


def check_inspiration_trigger(
    character_state: Dict[str, Any],
    trigger_type: str,
    details: Optional[Dict[str, Any]] = None,
) -> bool:
    """Check if a game event satisfies the character's background inspiration trigger."""
    if details is None:
        details = {}

    bg = str(character_state.get("background", "")).strip().lower().replace(" ", "_").replace("-", "_")

    if bg == "criminal":
        if trigger_type in ("theft", "lockpick", "sleight_of_hand", "stealth") and details.get("success", True):
            return award_inspiration(character_state, "Criminal: successful theft or lockpicking")
    elif bg == "soldier":
        if trigger_type == "combat_victory_no_casualties":
            return award_inspiration(character_state, "Soldier: won battle without losing a teammate")
        elif trigger_type == "shove_assist" and details.get("success", True):
            return award_inspiration(character_state, "Soldier: tactical shove assist")
    elif bg == "sage":
        if trigger_type == "arcana" and details.get("success", True):
            return award_inspiration(character_state, "Sage: solved an Arcana check")
    elif bg == "acolyte":
        if trigger_type in ("religion", "insight") and details.get("success", True):
            return award_inspiration(character_state, "Acolyte: upheld religious rites")
    elif bg == "folk_hero":
        if trigger_type in ("survival", "animal_handling") and details.get("success", True):
            return award_inspiration(character_state, "Folk Hero: heroic feat of survival")
    elif bg == "noble":
        if trigger_type in ("persuasion", "history") and details.get("success", True):
            return award_inspiration(character_state, "Noble: diplomatic leadership")
    elif bg == "entertainer":
        if trigger_type in ("performance", "acrobatics") and details.get("success", True):
            return award_inspiration(character_state, "Entertainer: crowd-pleasing performance")

    return False


def _consume_bardic_inspiration(player_state: Dict[str, Any]) -> bool:
    """Decrement Bardic Inspiration current charge in both top-level and class_resources dicts."""
    bi = player_state.get("bardic_inspiration")
    cr_bi = (player_state.get("class_resources") or {}).get("bardic_inspiration")
    cur = 0
    if isinstance(bi, dict):
        cur = int(bi.get("current", 0) or 0)
    elif isinstance(cr_bi, dict):
        cur = int(cr_bi.get("current", 0) or 0)
    if cur <= 0:
        return False
    next_cur = cur - 1
    if isinstance(bi, dict):
        bi["current"] = next_cur
    if isinstance(cr_bi, dict):
        cr_bi["current"] = next_cur
    return True


def resolve_check(
    stat: str,
    difficulty: str,
    state: Dict[str, Any],
    advantage: bool = False,
    disadvantage: bool = False,
    proficient: bool = False,
    bonus_dice: Optional[str] = None,
    skill: Optional[str] = None,
    use_inspiration: bool = False,
    use_bardic_inspiration: bool = False,
    use_guidance: bool = False,
    dc_adjustment: int = 0,
    dc_adjustment_reason: Optional[str] = None,
    buffer_state: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """
    Resolve a D&D 5e ability check using the difficulty enum.
    Uses state_manager._roll_d20() and state_manager._roll_dice() so test patches apply cleanly.
    """
    import state_manager
    if difficulty not in DIFFICULTY_TO_DC:
        raise ValueError(
            f"Unknown difficulty '{difficulty}'. Must be one of: {list(DIFFICULTY_TO_DC.keys())}"
        )
    dc = max(5, DIFFICULTY_TO_DC[difficulty] + int(dc_adjustment or 0))

    stats = state.get("stats", {})
    stat_value = stats.get(stat, 10)
    modifier = get_modifier(stat_value)

    if skill and not proficient:
        if is_proficient(skill, state):
            proficient = True

    prof_bonus = state.get("proficiency_bonus", 2)
    prof_contribution = prof_bonus if proficient else 0

    cond_set = {
        (c.get("condition") or c.get("name")) if isinstance(c, dict) else str(c)
        for c in state.get("active_conditions", [])
    }
    skill_low = str(skill or "").strip().lower()
    is_social_check = (stat == "CHA") or (skill_low in ("persuasion", "deception", "intimidation", "performance", "insight", "animal_handling", "animal handling"))

    if is_social_check and any(sc in cond_set for sc in ("friends_advantage", "thaumaturgy", "detect_thoughts", "disguised")):
        advantage = True

    bond_info = state.get("party_bond_bonuses", {}) if isinstance(state.get("party_bond_bonuses"), dict) else {}

    bardic_bonus = 0
    guidance_bonus = 0
    other_dice_bonus = 0

    if use_bardic_inspiration or use_guidance:
        buf = buffer_state if isinstance(buffer_state, dict) else state
        buf_conds = {
            (c.get("condition") or c.get("name")) if isinstance(c, dict) else str(c)
            for c in buf.get("active_conditions", [])
        }
        if use_bardic_inspiration:
            if "bardic_inspired" in buf_conds or _consume_bardic_inspiration(buf):
                bardic_bonus = state_manager._roll_dice(inspired_die(buf))
        if use_guidance:
            guidance_bonus = state_manager._roll_dice("1d4")
        elif bond_info.get("auto_guidance"):
            guidance_bonus = state_manager._roll_dice("1d4")
    else:
        if bonus_dice:
            dval = state_manager._roll_dice(bonus_dice)
            if bonus_dice == "1d6":
                bardic_bonus = dval
            elif bonus_dice == "1d4":
                guidance_bonus = dval
            else:
                other_dice_bonus = dval
        elif "bardic_inspired" in cond_set:
            bardic_bonus = state_manager._roll_dice(inspired_die(state))
        elif "guidance" in cond_set or bond_info.get("auto_guidance"):
            guidance_bonus = state_manager._roll_dice("1d4")

    if bardic_bonus:
        source = buffer_state if isinstance(buffer_state, dict) else state
        source["active_conditions"] = [
            c for c in source.get("active_conditions", [])
            if (c.get("condition") or c.get("name") if isinstance(c, dict) else c) != "bardic_inspired"
        ]

    skill_key = skill_low.replace(" ", "_")
    bond_bonus = int(bond_info.get("skill_bonuses", {}).get(skill_key, 0)) if skill_key else 0
    peacemaker_bonus = 2 if (skill_key == "persuasion" and (state.get("peacemaker_active") or int(state.get("pacified_count", 0)) >= 2)) else 0

    inspiration_used = False
    if use_inspiration and spend_inspiration(state):
        inspiration_used = True

    if advantage and not disadvantage:
        roll1, roll2 = state_manager._roll_d20(), state_manager._roll_d20()
        roll = max(roll1, roll2)
    elif disadvantage and not advantage:
        roll1, roll2 = state_manager._roll_d20(), state_manager._roll_d20()
        roll = min(roll1, roll2)
    else:
        roll = state_manager._roll_d20()

    # Halfling Lucky (D&D 5e / BG3 Racial Trait): automatically reroll a natural 1
    halfling_lucky_reroll = False
    if roll == 1 and str(state.get("race", "")).strip().lower() == "halfling":
        roll = state_manager._roll_d20()
        halfling_lucky_reroll = True

    if inspiration_used:
        reroll = state_manager._roll_d20()
        roll = max(roll, reroll)

    critical = (roll == 20)
    fumble = (roll == 1)

    other_bonus = other_dice_bonus + bond_bonus + peacemaker_bonus
    bonus = bardic_bonus + guidance_bonus + other_bonus

    total = roll + modifier + prof_contribution + bonus

    if critical:
        success = True
    elif fumble:
        success = False
    else:
        success = total >= dc

    if success and skill:
        trigger = str(skill).strip().lower().replace(" ", "_")
        check_inspiration_trigger(state, trigger, {"success": True})

    return {
        "roll":              roll,
        "modifier":          modifier,
        "proficiency":       prof_contribution,
        "bonus":             bonus,
        "bardic_bonus":      bardic_bonus,
        "guidance_bonus":    guidance_bonus,
        "other_bonus":       other_bonus,
        "bond_bonus":        bond_bonus,
        "peacemaker_bonus":  peacemaker_bonus,
        "dc_adjustment":     int(dc_adjustment or 0),
        "dc_adjustment_reason": dc_adjustment_reason,
        "total":             total,
        "dc":                dc,
        "difficulty":        difficulty,
        "stat":              stat,
        "skill":             skill,
        "success":           success,
        "critical":          critical,
        "fumble":            fumble,
        "inspiration_spent": inspiration_used,
        "halfling_lucky_reroll": halfling_lucky_reroll,
    }


def reroll_check(
    previous_result: Dict[str, Any],
    state: Dict[str, Any],
) -> Dict[str, Any]:
    """Spend 1 inspiration point to reroll an ability check."""
    import state_manager
    if not spend_inspiration(state):
        res = dict(previous_result)
        res["rerolled"] = False
        res["reason"] = "No inspiration points available."
        return res

    new_roll = state_manager._roll_d20()
    effective_roll = max(previous_result.get("roll", 1), new_roll)
    total = effective_roll + previous_result.get("modifier", 0) + previous_result.get("proficiency", 0) + previous_result.get("bonus", 0)

    critical = (effective_roll == 20)
    fumble = (effective_roll == 1)
    if critical:
        success = True
    elif fumble:
        success = False
    else:
        success = total >= previous_result.get("dc", 10)

    res = dict(previous_result)
    res.update({
        "roll":              effective_roll,
        "raw_reroll":        new_roll,
        "total":             total,
        "success":           success,
        "critical":          critical,
        "fumble":            fumble,
        "rerolled":          True,
        "inspiration_spent": True,
    })
    if success and res.get("skill"):
        trigger = str(res["skill"]).strip().lower().replace(" ", "_")
        check_inspiration_trigger(state, trigger, {"success": True})
    return res


def resolve_death_save(state: Dict[str, Any]) -> Dict[str, Any]:
    """Roll a death saving throw for a downed character."""
    import state_manager
    roll = state_manager._roll_d20()
    death_saves = state.setdefault("death_saves", {"success": 0, "fail": 0})

    stabilized = False
    exhausted = False

    if roll == 20:
        stabilized = True
        death_saves["success"] = 0
        death_saves["fail"] = 0
        state["hp"]["current"] = 1
        state["status"] = "normal"
        success = True
    elif roll == 1:
        death_saves["fail"] = min(3, death_saves["fail"] + 2)
        success = False
    elif roll >= 10:
        death_saves["success"] = min(3, death_saves["success"] + 1)
        success = True
    else:
        death_saves["fail"] = min(3, death_saves["fail"] + 1)
        success = False

    if death_saves["success"] >= 3 and not stabilized:
        stabilized = True
        death_saves["success"] = 0
        death_saves["fail"] = 0
        state["status"] = "normal"

    if death_saves["fail"] >= 3:
        exhausted = True

    return {
        "roll":        roll,
        "dc":          10,
        "success":     success,
        "critical":    roll == 20,
        "fumble":      roll == 1,
        "stabilized":  stabilized,
        "exhausted":   exhausted,
        "death_saves": dict(death_saves),
    }


def resolve_concentration_check(damage_taken: int, state: Dict[str, Any]) -> Dict[str, Any]:
    """Auto-triggered inside apply_state_updates() whenever hp_change < 0 and concentration is active."""
    import state_manager
    dc_value = max(CONCENTRATION_DC_FLOOR, damage_taken // 2)

    stats = state.get("stats", {})
    con_value = stats.get("CON", 10)
    modifier = get_modifier(con_value)
    proficient_saves = state.get("saving_throw_proficiencies") or state.get("proficient_saves", [])
    proficient = "CON" in proficient_saves
    prof_bonus = state.get("proficiency_bonus", 2)
    prof_contribution = prof_bonus if proficient else 0

    is_bladesinger = (
        str(state.get("class", "")).strip().lower() == "wizard"
        and str(state.get("subclass", "")).strip().lower() == "bladesinging"
    )
    if "war_caster" in state.get("feats", []) or is_bladesinger:
        roll = max(state_manager._roll_d20(), state_manager._roll_d20())
    else:
        roll = state_manager._roll_d20()
    if roll == 1 and str(state.get("race", "")).strip().lower() == "halfling":
        roll = state_manager._roll_d20()
    critical = (roll == 20)
    fumble = (roll == 1)
    total = roll + modifier + prof_contribution

    if critical:
        success = True
    elif fumble:
        success = False
    else:
        success = total >= dc_value

    if not success:
        logger.debug(
            f"Concentration check failed (roll={roll}, total={total}, dc={dc_value}). "
            f"Clearing concentration spell: {state.get('concentration')}"
        )
        state["concentration"] = None

    return {
        "roll":        roll,
        "modifier":    modifier,
        "proficiency": prof_contribution,
        "bonus":       0,
        "total":       total,
        "dc":          dc_value,
        "stat":        "CON",
        "success":     success,
        "critical":    critical,
        "fumble":      fumble,
        "concentration_broken": not success,
    }


def log_roll(entry: Dict[str, Any], state: Dict[str, Any]):
    """Append a roll result to state['roll_log'] (keeps last 50 entries)."""
    roll_log = state.setdefault("roll_log", [])
    roll_log.append(entry)
    if len(roll_log) > 50:
        state["roll_log"] = roll_log[-50:]


def apply_state_updates(
    updates: Dict[str, Any],
    state: Dict[str, Any],
    world_state: Optional[Dict[str, Any]] = None,
) -> Tuple[Dict[str, Any], Optional[Dict[str, Any]]]:
    """Apply validated extraction-call updates to the character state (and optionally world state)."""
    import state_manager
    concentration_result = None

    if "hp_change" in updates:
        delta = updates["hp_change"]
        hp = state.setdefault("hp", {"current": 10, "max": 10})
        old_hp = hp["current"]
        hp["current"] = max(0, min(hp["max"], old_hp + delta))

        if delta < 0 and state.get("concentration") is not None:
            damage_taken = abs(delta)
            concentration_result = state_manager.resolve_concentration_check(damage_taken, state)
            log_roll({"type": "concentration_check", **concentration_result}, state)

        if hp["current"] == 0 and state.get("status") == "normal":
            state["status"] = "downed"
            logger.debug("Character downed at 0 HP.")

    if "gold_change" in updates:
        _ensure_currency(state)
        change = updates["gold_change"]
        if change >= 0:
            add_currency(state, gp=change)
        else:
            if not subtract_currency(state, gp=abs(change)):
                state["currency"] = {"gp": 0, "sp": 0, "cp": 0}
                state["gold"] = 0

    if "add_item_id" in updates:
        item_id = updates["add_item_id"]
        inventory = state.setdefault("inventory", [])
        existing = next((i for i in inventory if i.get("item_id") == item_id), None)
        if existing and existing.get("quantity") is not None:
            existing["quantity"] = existing.get("quantity", 1) + 1
            if "definition" not in existing and world_state and "generated_items" in world_state:
                gen_def = world_state["generated_items"].get(item_id)
                if gen_def:
                    existing["definition"] = copy.deepcopy(gen_def)
        elif not existing:
            item_entry: Dict[str, Any] = {"item_id": item_id, "equipped": False, "quantity": 1}
            cat = _get_item_catalog()
            if item_id not in cat and world_state and "generated_items" in world_state:
                gen_def = world_state["generated_items"].get(item_id)
                if gen_def:
                    item_entry["definition"] = copy.deepcopy(gen_def)
            inventory.append(item_entry)

    if "remove_item_id" in updates:
        item_id = updates["remove_item_id"]
        inventory = state.get("inventory", [])
        for i, item in enumerate(inventory):
            if item.get("item_id") == item_id:
                qty = item.get("quantity", 1)
                if qty > 1:
                    item["quantity"] = qty - 1
                else:
                    inventory.pop(i)
                break

    if world_state is not None and "move_to_location_id" in updates:
        dest_id = updates["move_to_location_id"]
        captive = (world_state.get("is_imprisoned") or state.get("status") == "captive"
                   or (state.get("crime_state") or {}).get("imprisoned"))
        if not captive and dest_id != world_state.get("current_location"):
            import dungeon_manager
            destination = dungeon_manager._get_room(dest_id, world_state)
            if destination is not None:
                dungeon_manager.enter_room(world_state, dest_id, destination, state)

    if world_state is not None and "recruit_companion_id" in updates:
        cid = updates["recruit_companion_id"]
        gen_npcs = world_state.get("generated_npcs", {})
        npc_data = gen_npcs.get(cid)
        if not npc_data:
            former = world_state.get("party", {}).get("former_companions", [])
            npc_data = next((c for c in former if c.get("id") == cid), None)
        if not npc_data:
            from rules import _get_npc_catalog
            npc_data = _get_npc_catalog().get(cid)
        from dungeon.calendar_events import present
        if npc_data and present(world_state, cid):
            from state.companions import prepare_recruit
            state_manager.recruit_companion(prepare_recruit(cid, npc_data), world_state, player_level=int(state.get("level") or 1))
            state_manager.sync_companions_level(world_state, int(state.get("level") or 1))

    if "learn_spell_id" in updates or "add_spell_id" in updates:
        sid = updates.get("learn_spell_id") or updates.get("add_spell_id")
        if sid:
            state_manager.learn_spell(sid, state, world_state=world_state)

    return state, concentration_result


def apply_npc_relationship_change(
    nrc: Dict[str, Any],
    world_state: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    """
    Apply an npc_relationship_change dict ({'npc_id': str, 'delta': int}) to world_state.
    Updates both world_state['npc_relationships'][npc_id] and, if npc_id is a party companion,
    updates world_state['companions_approval'][npc_id]['approval'] as well!
    """
    if not isinstance(nrc, dict) or not isinstance(world_state, dict):
        return None
    npc_id = nrc.get("npc_id")
    delta = nrc.get("delta")
    if not isinstance(npc_id, str) or not isinstance(delta, (int, float)):
        return None

    delta_int = int(delta)
    rels = world_state.setdefault("npc_relationships", {})
    old_rel = rels.get(npc_id, 0)
    rels[npc_id] = max(-100, min(100, old_rel + delta_int))

    # Also check if npc_id matches a companion in party
    companions = world_state.get("party", {}).get("companions", [])
    comp_match = next(
        (c for c in companions if isinstance(c, dict) and (c.get("id") == npc_id or c.get("name") == npc_id)),
        None,
    )
    comp_name = npc_id
    if comp_match:
        import state_manager
        cid = comp_match.get("id") or comp_match.get("name")
        comp_name = comp_match.get("name", cid)
        app_info = state_manager.get_companion_approval(world_state, cid)
        app_info["approval"] = max(0, min(100, app_info.get("approval", 50) + delta_int))
        comp_match["approval"] = app_info["approval"]
        if app_info["approval"] >= 65:
            app_info["secret_unlocked"] = True
        state_manager.evaluate_companion_approval_consequences(cid, world_state)
        state_manager.get_party_bond_bonuses(world_state)
    else:
        gen_npc = world_state.get("generated_npcs", {}).get(npc_id)
        if isinstance(gen_npc, dict):
            comp_name = gen_npc.get("name", npc_id)

    return {
        "npc_id": npc_id,
        "npc_name": comp_name,
        "delta": delta_int,
        "new_attitude": rels[npc_id],
    }


def apply_quest_updates(
    quest_updates: Dict[str, Any],
    world_state: Dict[str, Any],
    player_state: Optional[Dict[str, Any]] = None,
) -> None:
    """Apply a validated quest_updates dict to world_state."""
    quest_log = world_state.setdefault("quest_log", {"main": [], "side": []})

    if "new_quest" in quest_updates:
        nq = quest_updates["new_quest"]
        quest_type = nq.get("quest_type", "side")
        base_slug = "q_" + _re.sub(r"[^a-z0-9]+", "_", nq["title"].lower()).strip("_")
        existing_ids = {
            q.get("id")
            for cat in ("main", "side")
            for q in quest_log.get(cat, [])
            if q.get("id")
        }
        quest_id = base_slug
        suffix = 2
        while quest_id in existing_ids:
            quest_id = f"{base_slug}_{suffix}"
            suffix += 1
        raw_objs = nq.get("objectives") or []
        norm_objs = []
        for obj in raw_objs:
            if isinstance(obj, str) and obj.strip():
                norm_objs.append({"description": obj.strip(), "done": False})
            elif isinstance(obj, dict) and str(obj.get("description") or "").strip():
                norm_objs.append({"description": str(obj["description"]).strip(), "done": bool(obj.get("done", False))})
        new_entry = {
            "id":          quest_id,
            "title":       nq["title"],
            "status":      "active",
            "description": nq.get("description", ""),
            "reward_gold": int(nq.get("reward_gold", 0) or 0),
            "objectives":  norm_objs,
        }
        quest_log.setdefault(quest_type, []).append(new_entry)
        logger.debug(f"apply_quest_updates: added '{nq['title']}' (id='{quest_id}') to {quest_type} log.")

    if "objective_update" in quest_updates:
        ou = quest_updates["objective_update"]
        qid = ou["quest_id"]
        obj_idx = ou["objective_index"]
        done = ou["done"]
        found = False
        for category in ("main", "side"):
            for quest in quest_log.get(category, []):
                if quest.get("title") == qid or quest.get("id") == qid:
                    if quest.get("board_contract") or quest.get("field_partner") or quest.get("journey_partner"):
                        break
                    objectives = quest.setdefault("objectives", [])
                    while len(objectives) <= obj_idx:
                        objectives.append({"description": "", "done": False})
                    objectives[obj_idx]["done"] = done
                    found = True
                    logger.debug(
                        f"apply_quest_updates: objective[{obj_idx}] of '{qid}' set done={done}."
                    )
                    break
            if found:
                break
        if not found:
            logger.debug(f"apply_quest_updates: quest_id '{qid}' not found in quest_log — no-op.")

    if "complete_quest" in quest_updates:
        cq = quest_updates["complete_quest"]
        qid = str(cq.get("quest_id") or "").strip() if isinstance(cq, dict) else str(cq or "").strip()
        target_status = str(cq.get("status") or "completed").strip().lower() if isinstance(cq, dict) else "completed"
        if target_status not in ("completed", "failed", "abandoned", "active"):
            target_status = "completed"
        matched_q = None
        for category in ("main", "side"):
            for quest in quest_log.get(category, []):
                if quest.get("id") == qid or quest.get("title") == qid or str(quest.get("title") or "").strip().lower() == qid.lower():
                    matched_q = quest
                    break
            if matched_q is not None:
                break
        if matched_q is not None:
            if matched_q.get("board_contract") or matched_q.get("journey_partner"):
                return
            if matched_q.get("field_partner") and not matched_q.get("field_verified"):
                return
            was_completed = matched_q.get("status") == "completed"
            if any(entry.get("id") == matched_q.get("id") and entry.get("type") in ("delivery", "bounty", "mediation") for entry in
                   (world_state.get("notice_board") or {}).get("entries", []) if isinstance(entry, dict)):
                return  # Board rewards require the board's objective checks.
            if was_completed or matched_q.get("reward_claimed"):
                return
            matched_q["status"] = target_status
            if target_status == "completed":
                for obj in matched_q.setdefault("objectives", []):
                    if isinstance(obj, dict):
                        obj["done"] = True
                if not was_completed and isinstance(player_state, dict):
                    matched_q["reward_claimed"] = True
                    gp = int((cq.get("reward_gold") if isinstance(cq, dict) else 0) or matched_q.get("reward_gold") or 0)
                    xp = int((cq.get("reward_xp") if isinstance(cq, dict) else 0) or matched_q.get("reward_xp") or 0)
                    if gp > 0:
                        _ensure_currency(player_state)
                        add_currency(player_state, gp=gp)
                    if xp > 0:
                        import state_manager
                        state_manager.award_xp(xp, player_state)
                        while state_manager.check_level_up(player_state):
                            state_manager.apply_level_up(player_state)
                        state_manager.sync_companions_level(world_state, int(player_state.get("level") or 1))
            logger.debug(f"apply_quest_updates: quest '{qid}' set status='{target_status}'.")
        else:
            logger.debug(f"apply_quest_updates: complete_quest '{qid}' not found in quest_log — no-op.")


def calculate_check_success_chance(
    total_modifier: int,
    dc: int,
    has_advantage: bool = False,
) -> int:
    """
    Calculate D&D 5e / BG3 percentage chance (5% to 99%) of passing a d20 check
    given total_modifier and dc (accounting for Nat 20 auto-success and Nat 1 auto-fail).
    """
    success_faces = 0
    for die in range(1, 21):
        if die == 20:
            success_faces += 1
        elif die == 1:
            continue
        elif (die + total_modifier) >= dc:
            success_faces += 1
    p = success_faces / 20.0
    if has_advantage:
        p = 1.0 - ((1.0 - p) ** 2)
    return int(round(p * 100))


def companion_check_actor(result: Dict[str, Any]) -> str:
    if not isinstance(result, dict) or result.get("roller_id") == "player":
        return ""
    name = result.get("roller_name")
    if not isinstance(name, str):
        return ""
    return " ".join(name.replace("[", "").replace("]", "").split())[:100]


def format_roll_result_tag(check_res: Dict[str, Any]) -> str:
    """Format a check result dictionary into the deterministic system tag passed to the DM LLM."""
    label = check_res.get("skill") or check_res.get("stat", "Ability")
    actor = companion_check_actor(check_res)
    if actor:
        label = (f"{actor} เป็นสหายในปาร์ตี้และเป็นผู้ลงมือเอง "
                 "เล่าผลสำเร็จหรือความล้มเหลวของสหายคนนี้โดยระบุชื่อ "
                 "อย่าให้ผู้เล่นเป็นคนทำแทน แม้คำขอเดิมใช้สรรพนามบุรุษที่หนึ่ง — "
                 f"{label}")
    outcome = "CRITICAL SUCCESS" if check_res.get("critical") else (
        "CRITICAL FAILURE" if check_res.get("fumble") else (
            "SUCCESS" if check_res.get("success") else "FAILURE"
        )
    )
    return (
        f"[System: {label} Check ({check_res.get('stat')}) — "
        f"Rolled {check_res.get('roll')} (total {check_res.get('total')}) vs DC {check_res.get('dc')} -> {outcome}]"
    )


def begin_pending_check(
    player_state: Dict[str, Any],
    world_state: Dict[str, Any],
    action_text: str,
    stat: str,
    difficulty: str,
    advantage: bool = False,
    disadvantage: bool = False,
    proficient: bool = False,
    bonus_dice: Optional[str] = None,
    skill: Optional[str] = None,
    use_bardic_inspiration: bool = False,
    use_guidance: bool = False,
    dc_adjustment: int = 0,
    dc_adjustment_reason: Optional[str] = None,
    roller_state: Optional[Dict[str, Any]] = None,
    roller_id: Optional[str] = None,
    roller_name: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Step 1 of Turn Check Flow (Rule #2):
    Roll d20 -> show result -> open Heroic Inspiration reroll window BEFORE committing pending_narration.
    When roller_state is given, a party companion rolls instead of the player.
    Ally buffs (Guidance / Bardic Inspiration) come from player_state (buffer_state),
    while self-only advantage stays restricted to the player.
    """
    res = resolve_check(
        stat=stat,
        difficulty=difficulty,
        state=roller_state if isinstance(roller_state, dict) else player_state,
        advantage=False if roller_state else advantage,
        disadvantage=disadvantage,
        proficient=proficient,
        bonus_dice=bonus_dice,
        skill=skill,
        use_inspiration=False,
        use_bardic_inspiration=use_bardic_inspiration,
        use_guidance=use_guidance,
        dc_adjustment=dc_adjustment,
        dc_adjustment_reason=dc_adjustment_reason,
        buffer_state=player_state if roller_state else None,
    )
    if roller_state:
        res["roller_id"] = roller_id
        res["roller_name"] = roller_name
    can_reroll = (get_inspiration(player_state) > 0) and (not res.get("success", False))
    pending_obj = {
        "action": action_text,
        "result": copy.deepcopy(res),
        "rerolled": False,
    }
    world_state["pending_check"] = pending_obj
    return {
        "action": action_text,
        "result": res,
        "can_reroll": can_reroll,
        "rerolled": False,
    }


def reroll_pending_check(
    player_state: Dict[str, Any],
    world_state: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Step 2 of Turn Check Flow (Rule #2):
    Spend 1 Heroic Inspiration to reroll ONLY while pending_check is open (before confirm_pending_action).
    """
    pending = world_state.get("pending_check")
    if not isinstance(pending, dict) or not isinstance(pending.get("result"), dict):
        return {"rerolled": False, "can_reroll": False, "reason": "ไม่มีการทอยเต๋าที่รอยืนยันอยู่ในขณะนี้"}
    if pending.get("rerolled"):
        return {
            "rerolled": False,
            "can_reroll": False,
            "result": pending["result"],
            "reason": "ใช้สิทธิ์ทอยซ้ำสำหรับการทอยนี้ไปแล้ว",
        }

    new_res = reroll_check(pending["result"], player_state)
    if not new_res.get("rerolled"):
        return {
            "rerolled": False,
            "can_reroll": False,
            "result": pending["result"],
            "reason": new_res.get("reason", "ไม่มีแต้ม Inspiration เพียงพอ"),
        }

    pending["result"] = copy.deepcopy(new_res)
    pending["rerolled"] = True
    return {
        "action": pending.get("action", ""),
        "result": new_res,
        "rerolled": True,
        "can_reroll": False,
    }


def confirm_pending_action(
    character_name: str,
    player_state: Dict[str, Any],
    world_state: Dict[str, Any],
    action_text: Optional[str] = None,
    roll_result_str: Optional[str] = None,
    round_result_str: Optional[str] = None,
    save: bool = True,
) -> Dict[str, Any]:
    """
    Step 3 of Turn Check Flow (Rule #2):
    Close the reroll window permanently, commit pending_narration into world_state,
    and atomically save character + world BEFORE calling the LLM narrator.
    """
    import state_manager

    pending_chk = world_state.pop("pending_check", None)
    check_data = None
    if isinstance(pending_chk, dict):
        if not action_text:
            action_text = pending_chk.get("action", "")
        check_data = pending_chk.get("result")
        if isinstance(check_data, dict) and not roll_result_str:
            roll_result_str = format_roll_result_tag(check_data)

    pending_narration = {
        "user_input": action_text or "",
        "roll_result": roll_result_str,
        "round_result": round_result_str,
        "check_data": check_data,
    }
    world_state["pending_narration"] = pending_narration

    if save and character_name:
        state_manager.save_game_pair(character_name, player_state, world_state)

    return {"confirmed": True, "pending_narration": pending_narration}


def clear_pending_narration(
    character_name: str,
    player_state: Dict[str, Any],
    world_state: Dict[str, Any],
    save: bool = True,
) -> None:
    """Clear pending_narration once LLM narration completes and optionally persist state."""
    import state_manager

    world_state.pop("pending_narration", None)
    if save and character_name:
        state_manager.save_game_pair(character_name, player_state, world_state)
