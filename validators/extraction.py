"""
validators/extraction.py — Field-level whitelist validation for LLM extraction output.
"""

import copy
import logging
import re
import uuid
from typing import Any, Dict, List, Optional, Tuple

from validators.entities import (
    validate_generated_event,
    validate_generated_item,
    validate_generated_monster,
    validate_generated_npc,
    validate_generated_spell,
)

logger = logging.getLogger("validation")

ACTION_TAGS: List[str] = [
    "honesty", "kindness", "curiosity", "humor",
    "cruelty", "greed", "cowardice", "bravery", "flirtation",
]

NUMERIC_BOUNDS: Dict[str, tuple] = {
    "hp_change": (-200, 200),
    "npc_relationship_change_delta": (-50, 50),
}

VALID_QUEST_STATUSES: set = {"active", "completed", "failed", "abandoned"}

STATIC_NPC_ALIASES: Dict[str, List[str]] = {
    "captain_valdis": ["valdis", "วาลดิส", "กัปตันวาลดิส"],
    "old_herbalist": ["herbalist", "หมอสมุนไพรชรา", "ผู้เฒ่าสมุนไพร"],
    "travelling_merchant": ["พ่อค้าพเนจร", "พ่อค้าเร่"],
    "jailer_karr": ["karr", "คาร์", "ผู้คุมคาร์"],
    "innkeeper_mira": ["mira", "มิรา", "มิร่า", "เถ้าแก่เนี้ยมิรา"],
    "bard_lorien": ["lorien", "ลอเรียน", "ลอริเอน"],
    "hooded_stranger": ["คนแปลกหน้าสวมฮู้ด", "ชายสวมฮู้ด"],
    "druid_elowen": ["elowen", "เอโลเวน", "เอโลเว็น"],
    "captured_merchant": ["พ่อค้าที่ถูกจับ"],
    "forgemaster_thrain": ["thrain", "เทรน", "ธเรน"],
    "scholar_vael": ["vael", "เวล", "วาเอล"],
    "high_cultist_malakor": ["malakor", "มาลาคอร์"],
}

_GENERIC_NPC_STOPWORDS: set = {
    "innkeeper", "captain", "sister", "brother", "lord", "lady", "sir",
    "merchant", "guard", "old", "the", "high", "cultist", "druid", "bard",
    "scholar", "jailer", "forgemaster", "travelling", "captured", "hooded",
    "stranger", "npc", "gen", "companion",
    "แม่ชี", "กัปตัน", "ลอร์ด", "พ่อค้า", "ทหาร", "คน", "ชาย", "หญิง",
    "นาย", "นาง", "หลวงพ่อ", "บาทหลวง", "หมอ", "หัวหน้า", "ท่านหญิง",
    "อัศวิน", "นักบวช", "ผู้เฒ่า", "คุณยาย", "คุณตา", "ลุง", "ป้า",
    "ช่างตีเหล็ก", "แม่ค้า", "เจ้าของร้าน", "นายพราน", "จอมเวท", "หมอสมุนไพร",
}

_INVALID_SCENE_NPC_PLACEHOLDERS: set = {
    "none", "null", "nil", "n/a", "na", "empty", "nobody", "no one",
    "player", "party", "self", "unknown", "adventurer",
    "ไม่มี", "ผู้เล่น", "เจ้า",
}

_THAI_GENERIC_NAME_TAILS: set = {
    "อาวุธ", "สมุนไพร", "ยา", "ผ้า", "ปลา", "เนื้อ", "ขนม", "ของ",
    "ทั่วไป", "เร่ร่อน", "หนุ่ม", "สาว", "ชรา", "แก่", "คนนั้น", "คนนี้",
    "คนหนึ่ง", "แปลกหน้า", "ข้างทาง", "ในเมือง", "ในหมู่บ้าน", "รับจ้าง",
    "ประจำ", "หน้าตา", "ตัวสูง", "ลึกลับ",
}

_THAI_TITLES_PATTERN = (
    r"(แม่ชี|หลวงพ่อ|บาทหลวง|พ่อค้า|ช่างตีเหล็ก|หมอสมุนไพร|หมอ|หัวหน้า|"
    r"กัปตัน|ลอร์ด|ท่านหญิง|อัศวิน|นักบวช|ผู้เฒ่า|คุณยาย|คุณตา|ลุง|ป้า|"
    r"นายพราน|จอมเวท|แม่ค้า)"
)
_THAI_ACTION_VERBS_PATTERN = (
    r"(?:พูด|เอ่ย|ถาม|ตอบ|พึมพำ|กระซิบ|ยิ้ม|พยักหน้า|ส่ายหน้า|หันมา|ขยับ|"
    r"หยิบ|ยื่น|เปิดประตู|ก้าวออกมา|จ้องมอง|ถอนหายใจ|วาง|ชี้|เดินเข้ามา|"
    r"ยืนอยู่|รินชา|หัวเราะ|ส่งเสียง|ก้มหน้า)"
)
_THAI_TITLED_NPC_RE = re.compile(
    rf"{_THAI_TITLES_PATTERN}([ก-๙]{{2,18}}?)(?=(?:ที่เริ่ม|ยังคง|กำลัง|ซึ่ง|ที่|เอง|ก็|ค่อยๆ|ค่อย|รีบ|หันมา|\s){{0,2}}(?:{_THAI_ACTION_VERBS_PATTERN}))"
)
_THAI_NAME_TAIL_SPLIT_RE = re.compile(r"(?:ยังคง|กำลัง|ซึ่ง|ที่|เอง|ก็|เริ่ม|ค่อย|รีบ|และ|กับ|หรือ|แต่|จึง|แล้ว).*$")
_THAI_TITLED_NPC_LOOSE_RE = re.compile(
    rf"{_THAI_TITLES_PATTERN}([ก-๙]{{2,18}}?)(?=[\s\"“”'’,.!?]|(?:{_THAI_ACTION_VERBS_PATTERN}))"
)

_QUOTED_SPEECH_RE = re.compile(r'"[^"\n]{1,400}"|“[^”\n]{1,400}”|‘[^’\n]{1,400}’')


def _strip_quoted_speech(text: str) -> str:
    """Remove paired quoted dialogue so narration-level NPC matching ignores mere mentions in speech."""
    if not text:
        return ""
    return _QUOTED_SPEECH_RE.sub(" ", text)


def _attach_npc_to_current_room(world_state: Optional[Dict[str, Any]], npc_id: str) -> None:
    """Attach an NPC ID to the current room's dynamic npcs list so UI/pickpocket sees it."""
    if not isinstance(world_state, dict) or not npc_id:
        return
    try:
        import validation
        dm = validation._get_dungeon_manager()
        cur_room = dm.get_current_room(world_state)
        if isinstance(cur_room, dict):
            cur_loc_id = world_state.get("current_location")
            dyn_rooms = world_state.setdefault("dynamic_rooms", {})
            if cur_loc_id and cur_loc_id not in dyn_rooms:
                cur_room = copy.deepcopy(cur_room)
                dyn_rooms[cur_loc_id] = cur_room
            r_npcs = cur_room.setdefault("npcs", [])
            if npc_id not in r_npcs:
                r_npcs.append(npc_id)
    except Exception:
        pass


def _npc_match_tokens(npc_id: str, npc_dict: Optional[Dict[str, Any]]) -> List[str]:
    """Collect lowercase name/alias tokens used to match an NPC in Thai or English narration."""
    tokens: List[str] = []
    seen: set = set()

    def _add(raw_tok: str) -> None:
        t = str(raw_tok or "").strip().lower()
        if len(t) < 2 or t in seen or t in _GENERIC_NPC_STOPWORDS:
            return
        seen.add(t)
        tokens.append(t)

    nid = str(npc_id or "").strip().lower()
    for alias in STATIC_NPC_ALIASES.get(nid, []):
        _add(alias)

    if nid and not re.match(r"^gen_npc_[0-9a-f]{6,12}$", nid):
        _add(nid)
        for part in re.split(r"[_\-\s]+", nid):
            if len(part) >= 3:
                _add(part)

    if isinstance(npc_dict, dict):
        name = str(npc_dict.get("name") or "").strip()
        if name:
            _add(name)
            # Parenthesized English part, e.g. "เคียร์ (Kier)" -> "kier"
            for paren in re.findall(r"\(([^)]+)\)", name):
                _add(paren)
                for w in re.split(r"[\s·\-_/]+", paren):
                    if len(w) >= 3:
                        _add(w)
            # Non-parenthesized part, e.g. "แม่ชีเอเลนอร์ (Sister Eleanor)" -> "แม่ชีเอเลนอร์"
            base = re.sub(r"\([^)]*\)", "", name).strip()
            _add(base)
            # Also strip leading Thai honorific/title for bare-name matching (e.g. "เอเลนอร์")
            bare_thai = re.sub(rf"^{_THAI_TITLES_PATTERN}", "", base).strip()
            if bare_thai and bare_thai != base and len(bare_thai) >= 3 and bare_thai not in _THAI_GENERIC_NAME_TAILS:
                _add(bare_thai)
            for w in re.split(r"[\s·\-_/]+", base):
                if len(w) >= 3:
                    _add(w)

    return tokens


def _get_npc_record(
    npc_id: str,
    world_state: Optional[Dict[str, Any]],
    static_npcs: Dict[str, Any],
) -> Optional[Dict[str, Any]]:
    if isinstance(world_state, dict):
        gen_npcs = world_state.get("generated_npcs")
        if isinstance(gen_npcs, dict) and isinstance(gen_npcs.get(npc_id), dict):
            return gen_npcs[npc_id]
        for comp in (world_state.get("party") or {}).get("companions") or []:
            if isinstance(comp, dict) and str(comp.get("id") or "") == npc_id:
                return comp
    if isinstance(static_npcs.get(npc_id), dict):
        return static_npcs[npc_id]
    return None


def _find_existing_npc_id(
    candidate: str,
    world_state: Optional[Dict[str, Any]],
    static_npcs: Dict[str, Any],
) -> Optional[str]:
    """Match an ID, full name, or unique Thai/English alias token to an existing NPC ID."""
    cand = str(candidate or "").strip()
    if not cand:
        return None
    cand_low = cand.lower()

    entries: List[Tuple[str, Dict[str, Any]]] = []
    seen_ids: set = set()
    if isinstance(world_state, dict):
        gen_npcs = world_state.get("generated_npcs")
        if isinstance(gen_npcs, dict):
            for gid, gval in gen_npcs.items():
                if isinstance(gval, dict) and gid not in seen_ids:
                    seen_ids.add(str(gid))
                    entries.append((str(gid), gval))
        for cval in (world_state.get("party") or {}).get("companions") or []:
            if isinstance(cval, dict) and cval.get("id"):
                cid = str(cval["id"])
                if cid not in seen_ids:
                    seen_ids.add(cid)
                    entries.append((cid, cval))
    for sid, sval in (static_npcs or {}).items():
        if isinstance(sval, dict) and str(sid) not in seen_ids:
            seen_ids.add(str(sid))
            entries.append((str(sid), sval))

    # Pass 1: exact ID or exact lowercase name
    for nid, ndict in entries:
        if nid.lower() == cand_low:
            return nid
        n_name = str(ndict.get("name") or "").strip().lower()
        if n_name and n_name == cand_low:
            return nid

    # Pass 2: exact token match (unique preferred; if multiple, require longer/first match)
    tok_matches: List[str] = []
    for nid, ndict in entries:
        toks = _npc_match_tokens(nid, ndict)
        if cand_low in toks:
            tok_matches.append(nid)
    if len(tok_matches) == 1:
        return tok_matches[0]

    # Pass 3: cand_low without Thai title matches a token (e.g. "แม่ชีเอเลนอร์" -> "เอเลนอร์")
    cand_bare = re.sub(rf"^{_THAI_TITLES_PATTERN}", "", cand_low).strip()
    if cand_bare and cand_bare != cand_low and len(cand_bare) >= 3:
        bare_matches = [nid for nid, ndict in entries if cand_bare in _npc_match_tokens(nid, ndict)]
        if len(bare_matches) == 1:
            return bare_matches[0]

    return None


def _format_npc_stub_name(raw_candidate: str) -> str:
    """Format an ASCII snake_case slug like 'sister_eleanor' into 'Sister Eleanor'; keep Thai names as-is."""
    cand = str(raw_candidate or "").strip()
    if re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_\-]*", cand):
        return cand.replace("_", " ").replace("-", " ").title()
    return cand


def _is_valid_auto_stub_name(
    raw_candidate: str,
    player_state: Optional[Dict[str, Any]] = None,
) -> bool:
    cand = str(raw_candidate or "").strip()
    if len(cand) < 2:
        return False
    low = cand.lower()
    if low in _INVALID_SCENE_NPC_PLACEHOLDERS or low in _GENERIC_NPC_STOPWORDS:
        return False
    if player_state and isinstance(player_state, dict):
        p_name = str(player_state.get("name") or "").strip().lower()
        if p_name and low == p_name:
            return False
    if re.fullmatch(r"gen_npc_[0-9a-f]{6,12}", low):
        return False
    if re.fullmatch(r"\d+", low):
        return False
    return True


def validate_spell_id(spell_id: Any, world_state: Optional[Dict] = None) -> bool:
    """Return True if spell_id exists in spell_catalog.json OR generated_spells in world_state."""
    if not isinstance(spell_id, str):
        logger.debug(f"spell_id is not a string (got {type(spell_id).__name__}: {spell_id!r}) — invalid.")
        return False

    import validation
    catalog = validation._get_spell_catalog()
    if spell_id in catalog:
        return True

    if world_state and isinstance(world_state, dict):
        gen_spells = world_state.get("generated_spells", {})
        if spell_id in gen_spells:
            return True

    logger.debug(f"Unknown spell_id '{spell_id}' — not in spell_catalog.json or generated_spells, dropped.")
    return False


def validate_action_tags(tags: Any) -> List[str]:
    """Drop any tag not in the fixed ACTION_TAGS vocabulary."""
    if not isinstance(tags, list):
        logger.debug(f"action_tags is not a list (got {type(tags).__name__}) — dropping entire field.")
        return []

    valid = []
    for tag in tags:
        if not isinstance(tag, str):
            logger.debug(f"action_tag entry is not a string: {tag!r} — dropped.")
            continue
        if tag in ACTION_TAGS:
            valid.append(tag)
        else:
            logger.debug(f"Unknown action_tag '{tag}' — not in fixed vocabulary, dropped.")
    return valid


def validate_quest_updates(quest_updates: Any) -> Optional[Dict]:
    """Validate and whitelist the quest_updates block from LLM extraction output."""
    if not isinstance(quest_updates, dict):
        logger.debug(f"quest_updates is not a dict ({type(quest_updates).__name__}) — dropped.")
        return None

    cleaned: Dict = {}

    if "new_quest" in quest_updates:
        nq = quest_updates["new_quest"]
        if isinstance(nq, dict):
            nq_clean: Dict = {}
            title = nq.get("title")
            if isinstance(title, str) and title.strip():
                nq_clean["title"] = title.strip()
            else:
                logger.debug("quest_updates.new_quest.title missing or not a string — dropped.")
            quest_type = nq.get("quest_type", "side")
            if quest_type not in ("main", "side"):
                logger.debug(f"quest_updates.new_quest.quest_type '{quest_type}' invalid — defaulting to 'side'.")
                quest_type = "side"
            nq_clean["quest_type"] = quest_type
            desc = nq.get("description")
            if isinstance(desc, str):
                nq_clean["description"] = desc
            if "reward_gold" in nq:
                rg = validate_numeric_range("quest_updates.new_quest.reward_gold", nq["reward_gold"], 0, 500)
                if rg is not None:
                    nq_clean["reward_gold"] = rg
            if isinstance(nq.get("objectives"), list):
                norm_objs = []
                for obj in nq["objectives"][:6]:
                    if isinstance(obj, str) and obj.strip():
                        norm_objs.append({"description": obj.strip(), "done": False})
                    elif isinstance(obj, dict) and isinstance(obj.get("description"), str) and obj["description"].strip():
                        norm_objs.append({"description": obj["description"].strip(), "done": bool(obj.get("done", False))})
                if norm_objs:
                    nq_clean["objectives"] = norm_objs
            if "title" in nq_clean:
                cleaned["new_quest"] = nq_clean
            else:
                logger.debug("quest_updates.new_quest had no valid title — dropped.")
        else:
            logger.debug(f"quest_updates.new_quest not a dict ({type(nq).__name__}) — dropped.")

    if "complete_quest" in quest_updates:
        cq = quest_updates["complete_quest"]
        cq_clean: Dict = {}
        if isinstance(cq, str) and cq.strip():
            cq_clean = {"quest_id": cq.strip(), "status": "completed", "reward_gold": 0, "reward_xp": 0}
        elif isinstance(cq, dict):
            qid = cq.get("quest_id") or cq.get("id") or cq.get("title")
            if isinstance(qid, str) and qid.strip():
                st = str(cq.get("status") or "completed").strip().lower()
                if st not in VALID_QUEST_STATUSES:
                    st = "completed"
                rg = validate_numeric_range("quest_updates.complete_quest.reward_gold", cq.get("reward_gold", 0), 0, 500) if cq.get("reward_gold") is not None else 0
                rx = validate_numeric_range("quest_updates.complete_quest.reward_xp", cq.get("reward_xp", 0), 0, 500) if cq.get("reward_xp") is not None else 0
                cq_clean = {
                    "quest_id": qid.strip(),
                    "status": st,
                    "reward_gold": rg if rg is not None else 0,
                    "reward_xp": rx if rx is not None else 0,
                }
        if cq_clean:
            cleaned["complete_quest"] = cq_clean

    if "objective_update" in quest_updates:
        ou = quest_updates["objective_update"]
        if isinstance(ou, dict):
            ou_clean: Dict = {}
            qid = ou.get("quest_id")
            if isinstance(qid, str) and qid.strip():
                ou_clean["quest_id"] = qid.strip()
            else:
                logger.debug("quest_updates.objective_update.quest_id missing or not a string — dropped.")
            obj_idx = ou.get("objective_index")
            if isinstance(obj_idx, int) and obj_idx >= 0:
                ou_clean["objective_index"] = obj_idx
            else:
                logger.debug(f"quest_updates.objective_update.objective_index invalid ({obj_idx!r}) — dropped.")
            done = ou.get("done")
            if isinstance(done, bool):
                ou_clean["done"] = done
            else:
                logger.debug(f"quest_updates.objective_update.done not a bool ({done!r}) — dropped.")
            if "quest_id" in ou_clean and "objective_index" in ou_clean and "done" in ou_clean:
                cleaned["objective_update"] = ou_clean
            else:
                logger.debug("quest_updates.objective_update missing required fields — dropped.")
        else:
            logger.debug(f"quest_updates.objective_update not a dict ({type(ou).__name__}) — dropped.")

    if not cleaned:
        logger.debug("quest_updates had no valid fields after filtering — dropped.")
        return None

    return cleaned


def validate_item_id(item_id: Any, world_state: Optional[Dict] = None) -> bool:
    """Return True if item_id exists in item_catalog.json OR generated_items in world_state."""
    if not isinstance(item_id, str):
        logger.debug(f"item_id is not a string (got {type(item_id).__name__}: {item_id!r}) — invalid.")
        return False

    import validation
    catalog = validation._get_item_catalog()
    if item_id in catalog:
        return True

    if world_state and isinstance(world_state, dict):
        gen_items = world_state.get("generated_items", {})
        if item_id in gen_items:
            return True

    logger.debug(f"Unknown item_id '{item_id}' — not in item_catalog.json or generated_items, dropped.")
    return False


def validate_monster_ids(enemy_ids: Any, world_state: Optional[Dict] = None) -> List[str]:
    """Validate a list of monster IDs against monster_catalog.json and world_state["generated_monsters"]."""
    if not isinstance(enemy_ids, list):
        logger.debug(f"enemy_ids is not a list (got {type(enemy_ids).__name__}) — returning empty.")
        return []

    import validation
    catalog = validation._get_monster_catalog()
    gen_monsters = world_state.get("generated_monsters", {}) if isinstance(world_state, dict) else {}
    valid = []
    for mid in enemy_ids:
        if not isinstance(mid, str):
            logger.debug(f"monster_id entry is not a string: {mid!r} — dropped.")
            continue
        if mid in catalog:
            valid.append(mid)
        elif mid in gen_monsters:
            valid.append(mid)
        else:
            logger.debug(f"Unknown monster_id '{mid}' — not in monster_catalog.json or generated_monsters, dropped.")
    return valid


def validate_npc_id(npc_id: Any, world_state: Dict) -> bool:
    """Return True if npc_id exists in npc_catalog.json, room npcs, npc_relationships, party.companions, or generated_npcs."""
    if not isinstance(npc_id, str):
        logger.debug(f"npc_id is not a string (got {type(npc_id).__name__}: {npc_id!r}) — invalid.")
        return False

    import validation
    npc_cat = validation._get_npc_catalog()
    if npc_id in npc_cat:
        return True

    npc_rels = world_state.get("npc_relationships", {}) if isinstance(world_state, dict) else {}
    if npc_id in npc_rels:
        return True

    party = world_state.get("party", {}) if isinstance(world_state, dict) else {}
    companions = party.get("companions", [])
    companion_ids = {c.get("id") for c in companions if isinstance(c, dict)}
    if npc_id in companion_ids:
        return True

    gen_npcs = world_state.get("generated_npcs", {}) if isinstance(world_state, dict) else {}
    if npc_id in gen_npcs:
        return True

    logger.debug(f"Unknown npc_id '{npc_id}' — not in npc_catalog.json, npc_relationships, party.companions, or generated_npcs, dropped.")
    return False


def validate_numeric_range(field_name: str, value: Any, min_val: int, max_val: int) -> Optional[int]:
    """Check value is an int/float within [min_val, max_val]. Out-of-range values are DROPPED."""
    if not isinstance(value, (int, float)):
        logger.debug(f"Field '{field_name}' is not numeric (got {type(value).__name__}: {value!r}) — dropped.")
        return None

    int_value = int(value)
    if int_value < min_val or int_value > max_val:
        logger.debug(
            f"Field '{field_name}' value {int_value} is outside allowed range "
            f"[{min_val}, {max_val}] — dropped (not clamped)."
        )
        return None

    return int_value


def validate_extraction_output(
    raw: Any,
    world_state: Optional[Dict] = None,
    player_state: Optional[Dict] = None,
    *, strict: bool = False,
) -> Dict:
    """Top-level entry point. Runs every sub-validator field by field on the raw extraction output."""
    try:
        import validation
        return validation._validate_extraction_output_inner(raw, world_state=world_state, player_state=player_state)
    except Exception as ex:
        if strict:
            raise
        logger.error(f"validate_extraction_output failed: {ex}")
        return {}


def _validate_extraction_output_inner(
    raw: Any,
    world_state: Optional[Dict] = None,
    player_state: Optional[Dict] = None,
) -> Dict:
    import validation
    if world_state is None:
        world_state = {}

    if not isinstance(raw, dict):
        logger.debug(f"Extraction output is not a dict (got {type(raw).__name__}) — returning empty.")
        return {}

    cleaned: Dict = {}

    # ── generated_monsters ────────────────────────────────────────────────────
    alias_to_real_mon_id: Dict[str, str] = {}
    if "generated_monsters" in raw and isinstance(raw["generated_monsters"], dict):
        catalog = validation._get_monster_catalog()
        p_lvl = 1
        if player_state and isinstance(player_state, dict):
            p_lvl = player_state.get("level", 1)

        for alias, m_data in raw["generated_monsters"].items():
            if not isinstance(alias, str) or not alias.strip():
                continue
            alias_clean = alias.strip().lower()

            if alias_clean in catalog:
                logger.warning(
                    f"generated_monsters rejected override of static catalog monster '{alias_clean}'."
                )
                continue

            valid_m = validate_generated_monster(m_data, player_level=p_lvl)
            if valid_m is None:
                logger.debug(f"generated_monster '{alias}' failed validation — dropped.")
                continue

            real_id = f"gen_mon_{uuid.uuid4().hex[:8]}"
            valid_m["id"] = real_id

            if world_state is not None and isinstance(world_state, dict):
                gen_monsters = world_state.setdefault("generated_monsters", {})
                gen_monsters[real_id] = valid_m
                logger.info(f"Registered dynamic monster '{valid_m['name']}' as '{real_id}' in world_state.")

            alias_to_real_mon_id[alias] = real_id
            alias_to_real_mon_id[alias_clean] = real_id

    # ── generated_items ───────────────────────────────────────────────────────
    alias_to_real_item_id: Dict[str, str] = {}
    if "generated_items" in raw and isinstance(raw["generated_items"], dict):
        item_catalog = validation._get_item_catalog()
        for alias, i_data in raw["generated_items"].items():
            if not isinstance(alias, str) or not alias.strip():
                continue
            alias_clean = alias.strip().lower()

            if alias_clean in item_catalog:
                logger.warning(
                    f"generated_items rejected override of static catalog item '{alias_clean}'."
                )
                continue

            valid_item = validate_generated_item(i_data)
            if valid_item is None:
                logger.debug(f"generated_item '{alias}' failed validation — dropped.")
                continue

            real_id = f"gen_item_{uuid.uuid4().hex[:8]}"
            valid_item["item_id"] = real_id

            if world_state is not None and isinstance(world_state, dict):
                gen_items = world_state.setdefault("generated_items", {})
                gen_items[real_id] = valid_item
                logger.info(f"Registered dynamic item '{valid_item['name']}' as '{real_id}' in world_state.")

            alias_to_real_item_id[alias] = real_id
            alias_to_real_item_id[alias_clean] = real_id

    # ── Pre-validate world_updates.new_location so move_to_location_id & generated_events can reference it! ──
    validated_new_location: Optional[Dict[str, Any]] = None
    if "world_updates" in raw and isinstance(raw["world_updates"], dict):
        wu = raw["world_updates"]
        if "new_location" in wu and isinstance(wu["new_location"], dict):
            dm = validation._get_dungeon_manager()
            nl_candidate = dm.normalize_new_location(wu["new_location"], world_state) if hasattr(dm, "normalize_new_location") else wu["new_location"]
            # Remap dynamic loot item aliases and dynamic encounter monster aliases inside new_location!
            if isinstance(nl_candidate.get("loot"), list):
                remapped_loot = []
                for lit in nl_candidate["loot"]:
                    if isinstance(lit, dict) and isinstance(lit.get("item_id"), str):
                        raw_lid = lit["item_id"]
                        real_lid = alias_to_real_item_id.get(raw_lid, alias_to_real_item_id.get(raw_lid.lower(), raw_lid))
                        lit_copy = dict(lit)
                        lit_copy["item_id"] = real_lid
                        remapped_loot.append(lit_copy)
                    elif isinstance(lit, str):
                        real_lid = alias_to_real_item_id.get(lit, alias_to_real_item_id.get(lit.lower(), lit))
                        remapped_loot.append({"item_id": real_lid, "quantity": 1})
                nl_candidate["loot"] = remapped_loot
            if isinstance(nl_candidate.get("encounter_table"), list):
                remapped_enc = []
                for em in nl_candidate["encounter_table"]:
                    if isinstance(em, str):
                        remapped_enc.append(alias_to_real_mon_id.get(em, alias_to_real_mon_id.get(em.lower(), em)))
                if remapped_enc:
                    nl_candidate["encounter_table"] = remapped_enc
            ok, _ = dm.validate_new_location(nl_candidate, world_state)
            if ok:
                validated_new_location = nl_candidate

    # ── generated_npcs ────────────────────────────────────────────────────────
    import validation
    static_npcs = validation._get_npc_catalog() or {}
    alias_to_real_npc_id: Dict[str, str] = {}
    newly_registered_npc_ids: List[str] = []
    if "generated_npcs" in raw and isinstance(raw["generated_npcs"], dict):
        p_lvl = 1
        if player_state and isinstance(player_state, dict):
            p_lvl = player_state.get("level", 1)

        party_comp_ids = set()
        if world_state and isinstance(world_state, dict):
            party_comp_ids = {
                c.get("id") for c in world_state.get("party", {}).get("companions", [])
                if isinstance(c, dict) and c.get("id")
            }

        for alias, n_data in raw["generated_npcs"].items():
            if not isinstance(alias, str) or not alias.strip():
                continue
            alias_clean = alias.strip().lower()

            if alias_clean in party_comp_ids:
                logger.warning(
                    f"generated_npcs rejected override of existing companion '{alias_clean}'."
                )
                continue

            valid_npc = validate_generated_npc(n_data, player_level=p_lvl)
            if valid_npc is None:
                logger.debug(f"generated_npc '{alias}' failed validation — dropped.")
                continue

            # Deduplicate against already-registered dynamic NPCs or static catalog NPCs
            existing_id = (
                _find_existing_npc_id(alias_clean, world_state, static_npcs)
                or _find_existing_npc_id(valid_npc["name"], world_state, static_npcs)
            )
            if existing_id:
                if existing_id in party_comp_ids:
                    alias_to_real_npc_id[alias] = existing_id
                    alias_to_real_npc_id[alias_clean] = existing_id
                    continue
                if existing_id in static_npcs:
                    real_id = existing_id
                elif world_state is not None and isinstance(world_state, dict):
                    gen_npcs = world_state.setdefault("generated_npcs", {})
                    if existing_id in gen_npcs and isinstance(gen_npcs[existing_id], dict):
                        cur_entry = gen_npcs[existing_id]
                        if not cur_entry.get("auto_build") and cur_entry.get("combat_style") in (None, "class"):
                            if valid_npc.get("combat_style") in ("archer", "melee"):
                                cur_entry["combat_style"] = valid_npc["combat_style"]
                            if (n_data.get("class") or n_data.get("class_name")) and not cur_entry.get("base_attacks"):
                                cur_entry["class_name"] = valid_npc["class_name"]
                        if valid_npc.get("secret") and not cur_entry.get("secret"):
                            cur_entry["secret"] = valid_npc["secret"]
                        cur_seed = str(cur_entry.get("persona_seed") or "")
                        if valid_npc.get("persona_seed") and (
                            not cur_seed
                            or cur_seed.startswith("A companion named ")
                            or cur_seed.startswith("ตัวละครที่พบในฉาก:")
                        ):
                            cur_entry["persona_seed"] = valid_npc["persona_seed"]
                        if valid_npc.get("role") and cur_entry.get("role") in ("", "Companion", "ตัวละครในฉาก"):
                            cur_entry["role"] = valid_npc["role"]
                    real_id = existing_id
                    _attach_npc_to_current_room(world_state, real_id)
                else:
                    real_id = existing_id
                alias_to_real_npc_id[alias] = real_id
                alias_to_real_npc_id[alias_clean] = real_id
                if real_id not in newly_registered_npc_ids:
                    newly_registered_npc_ids.append(real_id)
                continue

            real_id = f"gen_npc_{uuid.uuid4().hex[:8]}"
            valid_npc["id"] = real_id

            if world_state is not None and isinstance(world_state, dict):
                gen_npcs = world_state.setdefault("generated_npcs", {})
                gen_npcs[real_id] = valid_npc
                _attach_npc_to_current_room(world_state, real_id)
                logger.info(f"Registered dynamic NPC '{valid_npc['name']}' as '{real_id}' in world_state.")

            alias_to_real_npc_id[alias] = real_id
            alias_to_real_npc_id[alias_clean] = real_id
            if real_id not in newly_registered_npc_ids:
                newly_registered_npc_ids.append(real_id)

    # ── generated_events ──────────────────────────────────────────────────────
    alias_to_real_event_id: Dict[str, str] = {}
    if "generated_events" in raw and isinstance(raw["generated_events"], dict):
        dm = validation._get_dungeon_manager()
        for alias, e_data in raw["generated_events"].items():
            if not isinstance(alias, str) or not alias.strip():
                continue
            alias_clean = alias.strip().lower()

            valid_event = validate_generated_event(e_data, world_state=world_state)
            if valid_event is None:
                logger.debug(f"generated_event '{alias}' failed validation — dropped.")
                continue

            real_id = dm.register_dynamic_event(valid_event, world_state if world_state else {})
            alias_to_real_event_id[alias] = real_id
            alias_to_real_event_id[alias_clean] = real_id

    # ── generated_spells ──────────────────────────────────────────────────────
    alias_to_real_spell_id: Dict[str, str] = {}
    if "generated_spells" in raw and isinstance(raw["generated_spells"], dict):
        spell_cat = validation._get_spell_catalog()
        p_lvl = 1
        if player_state and isinstance(player_state, dict):
            p_lvl = player_state.get("level", 1)

        for alias, s_data in raw["generated_spells"].items():
            if not isinstance(alias, str) or not alias.strip():
                continue
            alias_clean = alias.strip().lower()

            if alias_clean in spell_cat:
                logger.warning(
                    f"generated_spells rejected override of static catalog spell '{alias_clean}'."
                )
                continue

            valid_spell = validate_generated_spell(s_data, player_level=p_lvl)
            if valid_spell is None:
                logger.debug(f"generated_spell '{alias}' failed validation — dropped.")
                continue

            real_id = f"gen_spell_{uuid.uuid4().hex[:8]}"
            valid_spell["spell_id"] = real_id

            if world_state is not None and isinstance(world_state, dict):
                gen_spells = world_state.setdefault("generated_spells", {})
                gen_spells[real_id] = valid_spell
                logger.info(f"Registered dynamic spell '{valid_spell['name']}' as '{real_id}' in world_state.")

            alias_to_real_spell_id[alias] = real_id
            alias_to_real_spell_id[alias_clean] = real_id

    # ── state_updates ──────────────────────────────────────────────────────────
    if "state_updates" in raw:
        su_raw = raw["state_updates"]
        if isinstance(su_raw, dict):
            su_clean: Dict = {}

            if "hp_change" in su_raw:
                hp_min, hp_max = NUMERIC_BOUNDS["hp_change"]
                result = validate_numeric_range("hp_change", su_raw["hp_change"], hp_min, hp_max)
                if result is not None:
                    su_clean["hp_change"] = result
                else:
                    logger.debug("hp_change dropped from state_updates.")

            if "add_item_id" in su_raw:
                raw_iid = su_raw["add_item_id"]
                target_iid = alias_to_real_item_id.get(
                    raw_iid, alias_to_real_item_id.get(raw_iid.lower(), raw_iid)
                ) if isinstance(raw_iid, str) else raw_iid
                if validate_item_id(target_iid, world_state):
                    su_clean["add_item_id"] = target_iid

            if "remove_item_id" in su_raw:
                raw_iid = su_raw["remove_item_id"]
                target_iid = alias_to_real_item_id.get(
                    raw_iid, alias_to_real_item_id.get(raw_iid.lower(), raw_iid)
                ) if isinstance(raw_iid, str) else raw_iid
                if validate_item_id(target_iid, world_state):
                    su_clean["remove_item_id"] = target_iid

            if "gold_change" in su_raw:
                result = validate_numeric_range("gold_change", su_raw["gold_change"], -10000, 10000)
                if result is not None:
                    su_clean["gold_change"] = result

            if "recruit_companion_id" in su_raw or "add_companion_id" in su_raw:
                raw_cid = su_raw.get("recruit_companion_id") or su_raw.get("add_companion_id")
                target_cid = alias_to_real_npc_id.get(
                    raw_cid, alias_to_real_npc_id.get(str(raw_cid).lower(), raw_cid)
                ) if isinstance(raw_cid, str) else raw_cid
                if validate_npc_id(target_cid, world_state):
                    su_clean["recruit_companion_id"] = target_cid

            if "learn_spell_id" in su_raw or "add_spell_id" in su_raw:
                raw_sid = su_raw.get("learn_spell_id") or su_raw.get("add_spell_id")
                target_sid = alias_to_real_spell_id.get(
                    raw_sid, alias_to_real_spell_id.get(str(raw_sid).lower(), raw_sid)
                ) if isinstance(raw_sid, str) else raw_sid
                if validate_spell_id(target_sid, world_state):
                    su_clean["learn_spell_id"] = target_sid

            if "move_to_location_id" in su_raw:
                dest_id = su_raw["move_to_location_id"]
                if isinstance(dest_id, str) and dest_id.strip():
                    dm = validation._get_dungeon_manager()
                    known = set(dm._all_known_room_ids(world_state if world_state else {}))
                    if validated_new_location and isinstance(validated_new_location.get("id"), str):
                        known.add(validated_new_location["id"])
                    if dest_id in known:
                        su_clean["move_to_location_id"] = dest_id
                    else:
                        logger.debug(
                            f"state_updates.move_to_location_id '{dest_id}' not in known rooms — dropped."
                        )
                else:
                    logger.debug("state_updates.move_to_location_id not a non-empty string — dropped.")

            if su_clean:
                cleaned["state_updates"] = su_clean
        else:
            logger.debug(f"state_updates is not a dict (got {type(su_raw).__name__}) — dropped.")

    # ── requires_roll ─────────────────────────────────────────────────────────
    if "requires_roll" in raw:
        rr = raw["requires_roll"]
        VALID_D = {"easy", "medium", "hard", "very_hard"}
        VALID_S = {"STR", "DEX", "CON", "INT", "WIS", "CHA"}
        if isinstance(rr, dict):
            d, s = rr.get("difficulty"), rr.get("stat")
            if d not in VALID_D:
                logger.debug(f"requires_roll.difficulty '{d}' invalid — dropped.")
            elif s not in VALID_S:
                logger.debug(f"requires_roll.stat '{s}' invalid — dropped.")
            else:
                cleaned["requires_roll"] = {"difficulty": d, "stat": s}
        else:
            logger.debug("requires_roll not a dict — dropped.")

    # ── combat_start ──────────────────────────────────────────────────────────
    if "combat_start" in raw:
        cs = raw["combat_start"]
        if isinstance(cs, dict) and "enemies" in cs:
            raw_enemies = cs.get("enemies", [])
            remapped_enemies = []
            if isinstance(raw_enemies, list):
                for e in raw_enemies:
                    if isinstance(e, str):
                        remapped_enemies.append(alias_to_real_mon_id.get(e, alias_to_real_mon_id.get(e.lower(), e)))
                    else:
                        remapped_enemies.append(e)
            else:
                remapped_enemies = raw_enemies

            valid_enemies = validate_monster_ids(remapped_enemies, world_state=world_state)
            if valid_enemies:
                cleaned["combat_start"] = {"enemies": valid_enemies}
            else:
                logger.debug("combat_start.enemies had no valid monster IDs — combat_start dropped.")
        else:
            logger.debug("combat_start malformed (no 'enemies' key or not a dict) — dropped.")

    # ── world_updates ─────────────────────────────────────────────────────────
    if "world_updates" in raw:
        wu = raw["world_updates"]
        if isinstance(wu, dict):
            wu_clean = dict(wu)
            if "new_location" in wu_clean:
                if validated_new_location is not None:
                    wu_clean["new_location"] = validated_new_location
                else:
                    nl = wu_clean["new_location"]
                    dm = validation._get_dungeon_manager()
                    ok, reason = dm.validate_new_location(nl, world_state)
                    if not ok:
                        logger.debug(
                            f"world_updates.new_location failed validation — stripped from world_updates. "
                            f"Reason: {reason}"
                        )
                        del wu_clean["new_location"]
            if wu_clean:
                cleaned["world_updates"] = wu_clean
        else:
            logger.debug("world_updates is not a dict — dropped.")

    # ── quest_updates ─────────────────────────────────────────────────────────
    if "quest_updates" in raw:
        qu_clean = validate_quest_updates(raw["quest_updates"])
        if qu_clean is not None:
            cleaned["quest_updates"] = qu_clean

    # ── action_tags ───────────────────────────────────────────────────────────
    if "action_tags" in raw:
        valid_tags = validate_action_tags(raw["action_tags"])
        if valid_tags:
            cleaned["action_tags"] = valid_tags

    # ── scene_npcs ───────────────────────────────────────────────────────────
    if "scene_npcs" in raw and isinstance(raw["scene_npcs"], list):
        p_lvl = 1
        if player_state and isinstance(player_state, dict):
            p_lvl = player_state.get("level", 1)

        valid_scene_npcs: List[str] = []
        seen_scene: set = set()
        for raw_nid in raw["scene_npcs"]:
            if not isinstance(raw_nid, str) or not raw_nid.strip():
                continue
            cand = raw_nid.strip()
            mapped = alias_to_real_npc_id.get(cand, alias_to_real_npc_id.get(cand.lower(), cand))
            if not validate_npc_id(mapped, world_state):
                existing = _find_existing_npc_id(cand, world_state, static_npcs)
                if existing:
                    mapped = existing
                elif world_state is not None and isinstance(world_state, dict) and _is_valid_auto_stub_name(cand, player_state):
                    display_name = _format_npc_stub_name(cand)
                    stub_npc = validate_generated_npc(
                        {
                            "name": display_name,
                            "role": "ตัวละครในฉาก",
                            "persona_seed": f"ตัวละครที่พบในฉาก: {display_name}",
                            "hp": 12,
                            "ac": 11,
                        },
                        player_level=p_lvl,
                    )
                    if stub_npc is not None:
                        real_id = f"gen_npc_{uuid.uuid4().hex[:8]}"
                        stub_npc["id"] = real_id
                        world_state.setdefault("generated_npcs", {})[real_id] = stub_npc
                        _attach_npc_to_current_room(world_state, real_id)
                        alias_to_real_npc_id[cand] = real_id
                        alias_to_real_npc_id[cand.lower()] = real_id
                        mapped = real_id
                        logger.info(f"Auto-registered scene NPC '{display_name}' as '{real_id}' in world_state.")
                    else:
                        continue
                else:
                    continue
            if mapped not in seen_scene:
                seen_scene.add(mapped)
                valid_scene_npcs.append(mapped)

        for nid in newly_registered_npc_ids:
            if nid not in seen_scene:
                seen_scene.add(nid)
                valid_scene_npcs.append(nid)
        cleaned["scene_npcs"] = valid_scene_npcs
    elif newly_registered_npc_ids:
        merged: List[str] = (
            list(world_state["scene_npcs"])
            if isinstance(world_state, dict) and isinstance(world_state.get("scene_npcs"), list)
            else []
        )
        for nid in newly_registered_npc_ids:
            if nid not in merged:
                merged.append(nid)
        cleaned["scene_npcs"] = merged

    memory = raw.get("npc_memory")
    if isinstance(memory, dict):
        from state.social import witnesses
        who = memory.get("npc_id")
        kind = memory.get("kind")
        if (isinstance(who, str) and kind in ("help", "lie", "promise", "kept", "broken")
                and who in witnesses(world_state)):
            cleaned["npc_memory"] = {"npc_id": who, "kind": kind}
    moment = raw.get("party_moment")
    if moment in ("mercy", "threat", "deceive", "protect"):
        cleaned["party_moment"] = moment
    clues = raw.get("observations")
    if isinstance(clues, list):
        cleaned["observations"] = list(dict.fromkeys(
            " ".join(s.split())[:90] for s in clues[:6] if isinstance(s, str) and s.strip()
        ))[:3]
    facts = raw.get("npc_facts")
    if isinstance(facts, list):
        for entry in facts[:3]:
            if not isinstance(entry, dict):
                continue
            key, fact = entry.get("id"), entry.get("fact")
            if not isinstance(key, str) or not isinstance(fact, str) or not fact.strip():
                continue
            cid = alias_to_real_npc_id.get(key, alias_to_real_npc_id.get(key.lower(), key))
            if validate_npc_id(cid, world_state):
                cleaned.setdefault("npc_facts", []).append(dict(id=cid, fact=" ".join(fact.split())[:110]))

    # ── npc_relationship_change ───────────────────────────────────────────────
    if "npc_relationship_change" in raw:
        nrc = raw["npc_relationship_change"]
        if isinstance(nrc, dict):
            raw_nid = nrc.get("npc_id")
            target_nid = alias_to_real_npc_id.get(
                raw_nid, alias_to_real_npc_id.get(str(raw_nid).lower(), raw_nid)
            ) if isinstance(raw_nid, str) else raw_nid
            delta = nrc.get("delta")

            npc_ok = validate_npc_id(target_nid, world_state)
            d_min, d_max = NUMERIC_BOUNDS["npc_relationship_change_delta"]
            delta_ok = validate_numeric_range("npc_relationship_change.delta", delta, d_min, d_max)

            if npc_ok and delta_ok is not None:
                cleaned["npc_relationship_change"] = {"npc_id": target_nid, "delta": delta_ok}
            else:
                logger.debug("npc_relationship_change dropped (bad npc_id or delta out of range).")
        else:
            logger.debug("npc_relationship_change is not a dict — dropped.")

    return cleaned


def reconcile_scene_npcs_with_narrative(
    world_state: Dict[str, Any],
    narrative_text: str,
    user_input: str = "",
    extracted_scene_npcs: Optional[List[str]] = None,
    newly_generated_ids: Optional[List[str]] = None,
    prev_scene_npcs: Optional[List[str]] = None,
    player_state: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """
    Deterministically reconcile world_state['scene_npcs'] against the turn's narrative
    (zero extra LLM calls):
    - Auto-registers named Thai-titled NPCs actively speaking/acting outside quoted speech
      when the LLM forgot to put them in generated_npcs/scene_npcs.
    - Strips absent area NPCs echoed by the LLM into scene_npcs if they are NOT companions,
      NOT newly generated this turn, and NOT mentioned in user_input or narration outside quotes.
    """
    if not isinstance(world_state, dict) or not (narrative_text or "").strip():
        return list(world_state.get("scene_npcs") or []) if isinstance(world_state, dict) else []

    import validation

    static_npcs = validation._get_npc_catalog() or {}
    gen_npcs = world_state.setdefault("generated_npcs", {})
    if not isinstance(gen_npcs, dict):
        gen_npcs = {}
        world_state["generated_npcs"] = gen_npcs

    companions = (world_state.get("party") or {}).get("companions") or []
    comp_ids = {str(c.get("id") or "") for c in companions if isinstance(c, dict) and c.get("id")}

    room_npcs: List[str] = []
    try:
        dm = validation._get_dungeon_manager()
        cur_room = dm.get_current_room(world_state)
        if isinstance(cur_room, dict):
            room_npcs = [str(n) for n in (cur_room.get("npcs") or []) if n]
    except Exception:
        pass

    p_lvl = 1
    if isinstance(player_state, dict):
        p_lvl = int(player_state.get("level", 1) or 1)

    narration_outside_quotes = _strip_quoted_speech(narrative_text)
    narration_lower = narration_outside_quotes.lower()
    combined_lower = ((user_input or "") + "\n" + narration_outside_quotes).lower()

    def _is_mentioned(nid: str, text_lower: str) -> bool:
        n_dict = _get_npc_record(nid, world_state, static_npcs)
        if not n_dict:
            return False
        for tok in _npc_match_tokens(nid, n_dict):
            if tok and tok in text_lower:
                return True
        return False

    # Step A: Detect unregistered Thai titled NPC actively acting/speaking outside quotes
    detected_acting_ids: List[str] = []
    seen_detected: set = set()
    for match in _THAI_TITLED_NPC_RE.finditer(narration_outside_quotes):
        title = match.group(1).strip()
        bare_name = _THAI_NAME_TAIL_SPLIT_RE.sub("", match.group(2).strip()).strip()
        if len(bare_name) < 2 or bare_name in _THAI_GENERIC_NAME_TAILS:
            continue
        # Reject captures that start with common Thai grammatical connectors
        if bare_name.startswith(("ที่", "ซึ่ง", "และ", "กับ", "ของ", "ใน", "จาก", "คน", "ตัว", "หนึ่ง")):
            continue
        full_name = f"{title}{bare_name}"
        if not _is_valid_auto_stub_name(full_name, player_state):
            continue

        existing_id = (
            _find_existing_npc_id(full_name, world_state, static_npcs)
            or _find_existing_npc_id(bare_name, world_state, static_npcs)
        )
        if existing_id:
            if existing_id not in seen_detected and existing_id not in comp_ids:
                seen_detected.add(existing_id)
                detected_acting_ids.append(existing_id)
            continue

        stub_npc = validate_generated_npc(
            {
                "name": full_name,
                "role": title,
                "persona_seed": f"ตัวละครที่พบในฉาก: {full_name}",
                "hp": 12,
                "ac": 11,
            },
            player_level=p_lvl,
        )
        if stub_npc is not None:
            real_id = f"gen_npc_{uuid.uuid4().hex[:8]}"
            stub_npc["id"] = real_id
            gen_npcs[real_id] = stub_npc
            _attach_npc_to_current_room(world_state, real_id)
            logger.info(f"Auto-detected active scene NPC '{full_name}' as '{real_id}' from narration.")
            if real_id not in seen_detected:
                seen_detected.add(real_id)
                detected_acting_ids.append(real_id)

    # Step B: Find known non-companion room/dynamic NPCs actively acting outside quotes
    acting_known_ids: List[str] = []
    cand_pool: List[str] = []
    cand_seen: set = set()
    for nid in room_npcs + list(gen_npcs.keys()):
        sid = str(nid)
        if sid in comp_ids or sid in cand_seen:
            continue
        cand_seen.add(sid)
        cand_pool.append(sid)

    for nid in cand_pool:
        if _is_mentioned(nid, narration_lower):
            acting_known_ids.append(nid)

    # Step C: Reconcile world_state['scene_npcs']
    protected_ids: List[str] = []
    protected_set: set = set()
    for nid in list(newly_generated_ids or []) + detected_acting_ids:
        sid = str(nid)
        if sid not in protected_set:
            protected_set.add(sid)
            protected_ids.append(sid)

    reconciled: List[str] = []
    rec_seen: set = set()

    def _push(nid: str) -> None:
        sid = str(nid)
        if sid and sid not in rec_seen and validate_npc_id(sid, world_state):
            rec_seen.add(sid)
            reconciled.append(sid)

    if isinstance(extracted_scene_npcs, list):
        for nid in extracted_scene_npcs:
            sid = str(nid)
            if sid in comp_ids or sid in protected_set or _is_mentioned(sid, combined_lower):
                _push(sid)
        for nid in protected_ids:
            _push(nid)
        for nid in acting_known_ids:
            _push(nid)
        world_state["scene_npcs"] = reconciled
    else:
        base = list(prev_scene_npcs) if isinstance(prev_scene_npcs, list) else []
        new_actors = [n for n in protected_ids + acting_known_ids if n not in base and n not in comp_ids]
        for nid in base:
            sid = str(nid)
            if sid in comp_ids or sid in protected_set or _is_mentioned(sid, combined_lower) or not new_actors:
                _push(sid)
        for nid in protected_ids:
            _push(nid)
        for nid in acting_known_ids:
            _push(nid)
        if reconciled or isinstance(prev_scene_npcs, list):
            world_state["scene_npcs"] = reconciled

    return list(world_state.get("scene_npcs") or [])
