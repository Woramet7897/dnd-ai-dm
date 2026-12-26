"""
state/companions.py — Party companion recruitment, dismissal, approval, and camp dialogue responses.
"""

import logging
from typing import Any, Dict, Optional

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
    return {
        "name": comp.get("name"),
        "stats": {k: int(v) for k, v in stats.items() if isinstance(v, (int, float))},
        "proficiency_bonus": 2 + (lvl - 1) // 4,
        "proficient_skills": list(CLASS_SKILL_PROFICIENCIES[companion_class_key(comp)]),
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

    companions.pop(target_idx)
    target_comp["last_location"] = world_state.get("current_location", "town_riverside")
    former.append(target_comp)

    logger.info(f"dismiss_companion: '{npc_id}' moved to former_companions at {target_comp['last_location']}.")
    return {"npc_id": npc_id, "dismissed_at": target_comp["last_location"]}


def recruit_companion(companion_data: Dict[str, Any], world_state: Dict[str, Any]) -> Dict[str, Any]:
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

    comp_entry = dict(companion_data)
    comp_entry.setdefault("side", "player")
    comp_entry.setdefault("active_conditions", [])
    comp_entry.setdefault("death_saves", {"success": 0, "fail": 0})
    companions.append(comp_entry)

    if cid:
        app_info = get_companion_approval(world_state, cid)
        if "approval" in companion_data:
            app_info["approval"] = companion_data["approval"]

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
    if new_approval >= 75:
        comp_state["secret_unlocked"] = True

    topic = None
    if dialogue_data and isinstance(dialogue_data, dict):
        topic = dialogue_data.get("topic") or dialogue_data.get("statement")
    if topic:
        comp_state["last_discussion_topic"] = topic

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
        "secret_unlocked": new_approval >= 75,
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
