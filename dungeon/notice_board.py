"""
dungeon/notice_board.py — Tavern Notice Board Quest Generator & Completion (Phase 13.5 / Module C §2).
"""

import copy
import logging
import random
from typing import Any, Dict, List, Optional

from dungeon.navigation import _all_known_room_ids, _get_room

logger = logging.getLogger("dungeon_manager")

_MONSTER_NAMES_TH: Dict[str, str] = {
    "goblin_scout": "ก็อบลินสอดแนม",
    "goblin_warrior": "นักรบก็อบลิน",
    "goblin_boss": "หัวหน้าก็อบลิน",
    "skeleton": "โครงกระดูกต้องคำสาป",
    "bandit": "โจรป่า",
    "bandit_captain": "หัวหน้าโจรป่า",
    "giant_spider": "แมงมุมยักษ์",
    "wolf": "หมาป่าดุร้าย",
    "orc": "ออร์คจอมคลั่ง",
    "zombie": "ซอมบี้",
    "cultist": "สาวกลัทธิมืด",
    "town_guard": "ทหารยามนอกรีต",
    "ogre": "ยักษ์โอเกอร์",
    "ghoul": "กูลกระหายเลือด",
}

_ITEM_NAMES_TH: Dict[str, str] = {
    "herbs": "สมุนไพรรักษาแผล",
    "rations": "เสบียงเดินทาง",
}


def _pick_varied(candidates: List[Any], avoid: set, fallback: Any) -> Any:
    if not candidates:
        return fallback
    fresh = [c for c in candidates if c not in avoid]
    return random.choice(fresh if fresh else candidates)


def _sync_board_to_town_rooms(world_state: Dict[str, Any], entries: List[Dict[str, Any]]) -> None:
    import dungeon_manager
    all_rooms = _all_known_room_ids(world_state)
    tavern_id = _find_tavern_room_id(world_state)
    for tid in {tavern_id, "town_riverside"}:
        if tid in all_rooms:
            if tid not in world_state.setdefault("dynamic_rooms", {}):
                t_copy = dungeon_manager._load_static_catalog().get(tid)
                if t_copy:
                    world_state["dynamic_rooms"][tid] = copy.deepcopy(t_copy)
                else:
                    world_state["dynamic_rooms"][tid] = {"id": tid}
            world_state["dynamic_rooms"][tid]["notice_board"] = entries


def _find_tavern_room_id(world_state: Dict[str, Any]) -> str:
    """Find the tavern or central town room in world_state."""
    all_rooms = _all_known_room_ids(world_state)
    if "tavern" in all_rooms:
        return "tavern"
    for r_id in all_rooms:
        r_obj = _get_room(r_id, world_state) or {}
        if "tavern" in r_id.lower() or "tavern" in r_obj.get("name", "").lower():
            return r_id
    if "town_riverside" in all_rooms:
        return "town_riverside"
    return next(iter(all_rooms)) if all_rooms else "town_riverside"


def refresh_notice_board(
    world_state: Dict[str, Any],
    force: bool = False,
) -> List[Dict[str, Any]]:
    """
    Every in-game 3 days, generates quests in the tavern room (Module C §2):
    1. Bounty (kill a monster in an uncleared room).
    2. Item Delivery (deliver herbs/rations to an NPC, 1.5x payout).
    3. Rumor (reveals a `hidden_cache: true` flag on a target room).
    """
    gt = world_state.setdefault("game_time", {"day": 1, "period": "morning", "steps_since_period_start": 0})
    current_day = gt.get("day", 1)

    nb = world_state.setdefault("notice_board", {})
    last_day = nb.get("last_refreshed_day", 0)

    if not force and last_day > 0 and (current_day - last_day) < 3 and "entries" in nb:
        return nb.get("entries", [])

    import dungeon_manager
    all_rooms = _all_known_room_ids(world_state)
    prev_entries = nb.get("entries") if isinstance(nb.get("entries"), list) else []
    prev_bounty_rooms = {e.get("target_room_id") for e in prev_entries if isinstance(e, dict) and e.get("type") == "bounty"}
    prev_delivery_npcs = {e.get("target_npc") for e in prev_entries if isinstance(e, dict) and e.get("type") == "delivery"}
    prev_rumor_rooms = {e.get("target_room_id") for e in prev_entries if isinstance(e, dict) and e.get("type") == "rumor"}
    refresh_count = nb.get("refresh_count", 0) + 1

    entries = []

    # ── 1. Bounty Quest: Kill monster in uncleared room ────────────────────────
    cleared = set(world_state.get("cleared_rooms", []))
    bounty_candidates = [
        r_id for r_id in sorted(all_rooms)
        if r_id not in cleared and (_get_room(r_id, world_state) or {}).get("type") in ("wilderness", "dungeon")
    ]
    if not bounty_candidates:
        bounty_candidates = [r_id for r_id in sorted(all_rooms) if (_get_room(r_id, world_state) or {}).get("type") != "town"] or sorted(all_rooms)

    bounty_room_id = _pick_varied(bounty_candidates, prev_bounty_rooms, bounty_candidates[0])
    b_room_obj = _get_room(bounty_room_id, world_state) or {}
    b_room_name = b_room_obj.get("name", bounty_room_id.replace("_", " ").title())
    enc_table = list(b_room_obj.get("encounter_table", ["goblin_scout"]) or ["goblin_scout"])
    target_monster = random.choice(enc_table)
    mon_th = _MONSTER_NAMES_TH.get(target_monster, target_monster.replace("_", " ").title())
    bounty_templates = [
        (
            f"ประกาศล่าค่าหัว: {mon_th}",
            f"มีรายงานพบ {mon_th} ออกอาละวาดแถว {b_room_name} ชาวบ้านลงขันตั้งรางวัลนำจับสำหรับผู้ที่กำจัดได้ (หรือเจรจาให้ยอมถอย)",
        ),
        (
            f"กำจัดภัยคุกคาม: {mon_th}",
            f"กองยามต้องการนักผจญภัยเข้าตรวจสอบและจัดการ {mon_th} ที่ซุ่มซ่อนอยู่ใน {b_room_name} เพื่อความปลอดภัยของเส้นทางค้าขาย",
        ),
        (
            f"สัญญาจ้างล่า: {mon_th} แห่ง {b_room_name}",
            f"คาราวานสินค้าถูกข่มขู่จาก {mon_th} บริเวณ {b_room_name} ผู้ที่เคลียร์พื้นที่ได้จะได้รับค่าตอบแทนจากสมาคม",
        ),
    ]
    b_title, b_desc = random.choice(bounty_templates)
    bounty_reward = random.choice([45, 50, 60, 65])

    bounty_entry = {
        "id": f"bounty_{bounty_room_id}_{target_monster}_{refresh_count}",
        "type": "bounty",
        "title": b_title,
        "description": b_desc,
        "target_room_id": bounty_room_id,
        "target_room_name": b_room_name,
        "target_monster": target_monster,
        "reward_gold": bounty_reward,
        "status": "available",
    }
    entries.append(bounty_entry)

    # ── 2. Item Delivery Quest: Deliver herbs/rations to an NPC, 1.5x payout ───
    npc_targets = []
    for r_id in sorted(all_rooms):
        r_obj = _get_room(r_id, world_state) or {}
        for npc in r_obj.get("npcs", []):
            npc_targets.append((r_id, npc, r_obj.get("name", r_id.replace("_", " ").title())))

    if not npc_targets:
        npc_targets = [("town_riverside", "captain_valdis", "Riverside Village")]

    fresh_npcs = [t for t in npc_targets if t[1] not in prev_delivery_npcs]
    del_room_id, target_npc, del_room_name = random.choice(fresh_npcs if fresh_npcs else npc_targets)
    delivery_item = random.choice(["herbs", "rations"])
    item_th = _ITEM_NAMES_TH.get(delivery_item, delivery_item)
    npc_disp = target_npc.replace("_", " ").title()
    gen_npcs = world_state.get("generated_npcs") if isinstance(world_state.get("generated_npcs"), dict) else {}
    if isinstance(gen_npcs.get(target_npc), dict) and gen_npcs[target_npc].get("name"):
        npc_disp = str(gen_npcs[target_npc]["name"])
    base_val = 10 if delivery_item == "herbs" else 4
    reward_gold = int(base_val * 1.5)
    payout = max(15, reward_gold * 3 if reward_gold < 15 else reward_gold)

    del_templates = [
        (
            f"ส่งเสบียงด่วนให้ {npc_disp}",
            f"ช่วยนำ {item_th} ไปส่งให้ {npc_disp} ที่ {del_room_name} โดยเร็ว รับค่าตอบแทนสูงกว่าราคาตลาด 1.5 เท่า",
        ),
        (
            f"จ้างส่งของ: {item_th} ถึง {npc_disp}",
            f"มีพัสดุสำคัญ ({item_th}) ต้องส่งให้ถึงมือ {npc_disp} ณ {del_room_name} จ่ายสดเมื่อส่งมอบสำเร็จ",
        ),
    ]
    d_title, d_desc = random.choice(del_templates)

    delivery_entry = {
        "id": f"delivery_{target_npc}_{delivery_item}_{refresh_count}",
        "type": "delivery",
        "title": d_title,
        "description": d_desc,
        "target_npc": target_npc,
        "target_item": delivery_item,
        "target_room_id": del_room_id,
        "target_room_name": del_room_name,
        "base_value": base_val,
        "reward_gold": payout,
        "status": "available",
    }
    entries.append(delivery_entry)

    # ── 3. Rumor: Reveals a `hidden_cache: true` flag on a target room ─────────
    rumor_candidates = [
        r_id for r_id in sorted(all_rooms)
        if (_get_room(r_id, world_state) or {}).get("type") in ("wilderness", "dungeon")
    ]
    if not rumor_candidates:
        rumor_candidates = sorted(all_rooms)

    rumor_room_id = _pick_varied(rumor_candidates, prev_rumor_rooms, rumor_candidates[0])
    r_room_obj = _get_room(rumor_room_id, world_state) or {}
    r_room_name = r_room_obj.get("name", rumor_room_id.replace("_", " ").title())

    if rumor_room_id not in world_state.setdefault("dynamic_rooms", {}):
        static_copy = dungeon_manager._load_static_catalog().get(rumor_room_id)
        if static_copy:
            world_state["dynamic_rooms"][rumor_room_id] = copy.deepcopy(static_copy)
        else:
            world_state["dynamic_rooms"][rumor_room_id] = {"id": rumor_room_id, "name": r_room_name}
    world_state["dynamic_rooms"][rumor_room_id]["hidden_cache"] = True

    rumor_templates = [
        (
            f"ข่าวลือ: สมบัติซ่อนอยู่ใน {r_room_name}",
            f"แขกในโรงเตี๊ยมกระซิบกันว่ามีหีบเสบียงและของมีค่าถูกซ่อนไว้ในมุมลับของ {r_room_name} ลองไปสำรวจดูสิ",
        ),
        (
            f"เบาะแสลับ: ช่องซ่อนของที่ {r_room_name}",
            f"พ่อค้าเร่เล่าว่าเคยเห็นคนเร้นกายแอบฝังของบางอย่างไว้บริเวณ {r_room_name} ก่อนหายตัวไปในเงามืด",
        ),
    ]
    r_title, r_desc = random.choice(rumor_templates)

    rumor_entry = {
        "id": f"rumor_cache_{rumor_room_id}_{refresh_count}",
        "type": "rumor",
        "title": r_title,
        "description": r_desc,
        "target_room_id": rumor_room_id,
        "target_room_name": r_room_name,
        "revealed": True,
        "status": "available",
    }
    entries.append(rumor_entry)

    nb["last_refreshed_day"] = current_day
    nb["refresh_count"] = refresh_count
    entries = [e for e in prev_entries if isinstance(e, dict) and e.get("status") == "accepted"] + entries
    nb["entries"] = entries

    _sync_board_to_town_rooms(world_state, entries)

    logger.info(f"refresh_notice_board: refreshed notice board for Day {current_day} ({len(entries)} quests posted).")
    return entries


def apply_ai_notice_board_entries(
    world_state: Dict[str, Any],
    ai_entries: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    """
    Validate and merge up to 3 AI-generated notice board quests (bounty, delivery, rumor)
    while preserving any already accepted quests and enforcing D13 (no reward on rumor).
    """
    import dungeon_manager
    gt = world_state.setdefault("game_time", {"day": 1, "period": "morning", "steps_since_period_start": 0})
    current_day = gt.get("day", 1)
    nb = world_state.setdefault("notice_board", {})
    prev_entries = nb.get("entries") if isinstance(nb.get("entries"), list) else []
    preserved = [e for e in prev_entries if isinstance(e, dict) and e.get("status") == "accepted"]
    refresh_count = int(nb.get("refresh_count", 0)) + 1

    all_rooms = sorted(_all_known_room_ids(world_state))
    field_rooms = [
        r for r in all_rooms if (_get_room(r, world_state) or {}).get("type") in ("wilderness", "dungeon")
    ] or all_rooms

    def _safe_room(rid: Any, fallback_pool: List[str]) -> str:
        s = str(rid or "").strip()
        return s if s in all_rooms else random.choice(fallback_pool)

    new_entries: List[Dict[str, Any]] = []
    for idx, raw in enumerate(ai_entries[:3]):
        if not isinstance(raw, dict):
            continue
        qtype = str(raw.get("type") or ("bounty" if idx == 0 else ("delivery" if idx == 1 else "rumor"))).strip().lower()
        if qtype not in ("bounty", "delivery", "rumor"):
            qtype = "rumor"
        title = str(raw.get("title") or "").strip()[:100]
        desc = str(raw.get("description") or "").strip()[:320]
        if not title:
            continue

        if qtype == "rumor":
            r_id = _safe_room(raw.get("target_room_id"), field_rooms)
            r_obj = _get_room(r_id, world_state) or {}
            r_name = r_obj.get("name", r_id.replace("_", " ").title())
            if r_id not in world_state.setdefault("dynamic_rooms", {}):
                static_copy = dungeon_manager._load_static_catalog().get(r_id)
                world_state["dynamic_rooms"][r_id] = copy.deepcopy(static_copy) if static_copy else {"id": r_id, "name": r_name}
            world_state["dynamic_rooms"][r_id]["hidden_cache"] = True
            new_entries.append({
                "id": f"ai_rumor_{r_id}_{refresh_count}_{idx}",
                "type": "rumor",
                "title": title,
                "description": desc,
                "target_room_id": r_id,
                "target_room_name": r_name,
                "revealed": True,
                "status": "available",
                "is_ai_generated": True,
            })
        elif qtype == "bounty":
            r_id = _safe_room(raw.get("target_room_id"), field_rooms)
            r_obj = _get_room(r_id, world_state) or {}
            r_name = r_obj.get("name", r_id.replace("_", " ").title())
            enc = list(r_obj.get("encounter_table") or ["goblin_scout"])
            t_mon = str(raw.get("target_monster") or "").strip()
            if not t_mon or (t_mon not in _MONSTER_NAMES_TH and t_mon not in enc):
                t_mon = random.choice(enc)
            reward = max(25, min(120, int(raw.get("reward_gold") or 50)))
            new_entries.append({
                "id": f"ai_bounty_{r_id}_{t_mon}_{refresh_count}_{idx}",
                "type": "bounty",
                "title": title,
                "description": desc,
                "target_room_id": r_id,
                "target_room_name": r_name,
                "target_monster": t_mon,
                "reward_gold": reward,
                "status": "available",
                "is_ai_generated": True,
            })
        else:
            r_id = _safe_room(raw.get("target_room_id"), all_rooms)
            r_obj = _get_room(r_id, world_state) or {}
            r_name = r_obj.get("name", r_id.replace("_", " ").title())
            t_item = str(raw.get("target_item") or "herbs").strip().lower()
            if t_item not in ("herbs", "rations"):
                t_item = "herbs"
            t_npc = str(raw.get("target_npc") or (r_obj.get("npcs") or ["captain_valdis"])[0])
            reward = max(15, min(80, int(raw.get("reward_gold") or 20)))
            new_entries.append({
                "id": f"ai_delivery_{t_npc}_{t_item}_{refresh_count}_{idx}",
                "type": "delivery",
                "title": title,
                "description": desc,
                "target_npc": t_npc,
                "target_item": t_item,
                "target_room_id": r_id,
                "target_room_name": r_name,
                "base_value": 10 if t_item == "herbs" else 4,
                "reward_gold": reward,
                "status": "available",
                "is_ai_generated": True,
            })

    combined = preserved + new_entries
    nb["last_refreshed_day"] = current_day
    nb["refresh_count"] = refresh_count
    nb["entries"] = combined
    _sync_board_to_town_rooms(world_state, combined)
    return combined


def get_notice_board(world_state: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Return active notice board entries, generating them if not yet initialized."""
    nb = world_state.get("notice_board", {})
    if not nb or "entries" not in nb:
        return refresh_notice_board(world_state)
    return nb.get("entries", [])


def accept_notice_board_quest(
    world_state: Dict[str, Any],
    quest_id: str,
) -> Dict[str, Any]:
    """Accept an available notice board quest and register it into world_state['quest_log']['side']."""
    nb = world_state.get("notice_board", {})
    entries = nb.get("entries", [])
    target = next((q for q in entries if q.get("id") == quest_id), None)
    if not target:
        return {"success": False, "message": f"Quest '{quest_id}' not found on notice board."}

    if target.get("status") != "available":
        return {"success": False, "message": "ภารกิจนี้ถูกรับหรือจบแล้ว"}
    from dungeon.calendar_events import day, DURATIONS
    duration = DURATIONS.get(target.get("type"))
    if duration:
        target["due_day"] = day(world_state) + duration - 1
    target["status"] = "accepted"

    ql = world_state.setdefault("quest_log", {"main": [], "side": []})
    existing = next((q for q in ql.get("side", []) if q.get("id") == quest_id), None)
    if not existing:
        ql.setdefault("side", []).append({
            "id": target["id"],
            "title": target["title"],
            "status": "active",
            "description": target["description"],
            "board_contract": True,
            "due_day": target.get("due_day"),
            "type": target.get("type", "side"),
            "target_room_id": target.get("target_room_id"),
            "target_monster": target.get("target_monster"),
            "target_npc": target.get("target_npc"),
            "target_item": target.get("target_item"),
            "reward_gold": target.get("reward_gold", 0),
            "objectives": [{"description": target["title"], "done": False}],
        })

    logger.info(f"accept_notice_board_quest: accepted quest '{quest_id}'.")
    return {"success": True, "quest": target, "message": f"Accepted quest: {target['title']}"}


def complete_notice_board_quest(
    world_state: Dict[str, Any],
    quest_id: str,
    character_state: Optional[Dict[str, Any]] = None,
    ending: str = "claim",
) -> Dict[str, Any]:
    """Complete an accepted notice board quest, granting reward and updating quest log."""
    from dungeon.calendar_events import update_calendar
    update_calendar(world_state)
    nb = world_state.get("notice_board", {})
    entries = nb.get("entries", [])
    target = next((q for q in entries if q.get("id") == quest_id), None)
    if not target:
        return {"success": False, "message": f"Quest '{quest_id}' not found."}

    if ending not in ("claim", "donate") or (ending == "donate" and not target.get("reward_gold")):
        return {"success": False, "message": "เลือกผลลัพธ์นี้ไม่ได้"}
    if target.get("status") != "accepted" or target.get("type") not in ("bounty", "delivery"):
        return {"success": False, "message": "ยังส่งภารกิจนี้ไม่ได้"}
    if target.get("type") == "bounty":
        monster = target.get("target_monster")
        pacified = target.get("pacified_completed") or f"pacified_{monster}" in world_state.get("generated_npcs", {})
        if not pacified and target.get("target_room_id") not in (world_state.get("cleared_rooms") or []):
            return {"success": False, "message": "ยังไม่ได้จัดการเป้าหมาย"}
    if target.get("type") == "delivery":
        item_id = target.get("target_item")
        if character_state is not None and item_id:
            inv = character_state.get("inventory", [])
            has_item = False
            for it in inv:
                if (isinstance(it, dict) and it.get("item_id") == item_id
                        and not it.get("equipped") and it.get("quantity", 1) > 0):
                    if it.get("quantity", 1) > 1:
                        it["quantity"] -= 1
                    else:
                        inv.remove(it)
                    has_item = True
                    break
            if not has_item:
                return {
                    "success": False,
                    "message": f"Cannot complete delivery: you do not have '{item_id}' in inventory.",
                }

    target["status"] = "completed"
    reward = target.get("reward_gold", 0)
    pacifist_bonus = 0
    xp_bonus = 0

    if target.get("type") == "bounty":
        tgt_mon = str(target.get("target_monster", ""))
        pac_id = f"pacified_{tgt_mon}"
        is_pacified = bool(
            target.get("pacified_completed")
            or (pac_id in world_state.get("generated_npcs", {}))
        )
        if is_pacified:
            pacifist_bonus = int(target.get("pacifist_bonus_gold", 25))
            reward += pacifist_bonus
            xp_bonus = 50

    from dungeon.calendar_events import day, _record
    from state.social import remember
    target["ending"] = ending
    if ending == "donate":
        world_state["relief_until"] = max(day(world_state), world_state.get("relief_until", 0)) + 2
        outcome = f"บริจาค {reward} G เข้ากองทุนชุมชน · ร้านค้าลด 10% ถึงเช้าวันที่ {world_state['relief_until']}"
        reward = 0
    else:
        outcome = f"รับค่าจ้าง {reward} G"
    target["outcome"] = outcome
    _record(world_state, f"{target['title']} · {outcome}")
    recipient = target.get("target_npc") if target["type"] == "delivery" else "captain_valdis"
    if recipient:
        remember(world_state, recipient, "help", str(target["title"])[:60])
    if character_state is not None:
        import state_manager
        if reward > 0:
            state_manager.add_currency(character_state, gp=reward)
        if xp_bonus > 0:
            state_manager.award_xp(xp_bonus, character_state)
            while state_manager.check_level_up(character_state):
                state_manager.apply_level_up(character_state)
            state_manager.sync_companions_level(world_state, int(character_state.get("level") or 1))

    ql = world_state.get("quest_log", {})
    for q in ql.get("side", []):
        if q.get("id") == quest_id:
            q["status"] = "completed"
            q.update(ending=ending, outcome=outcome)
            for obj in q.get("objectives", []):
                obj["done"] = True

    import dungeon_manager
    dungeon_manager.adjust_faction_reputation(world_state, "riverside_guard", 10, f"Completed {target.get('title', quest_id)}")
    if target.get("type") == "delivery":
        dungeon_manager.adjust_faction_reputation(world_state, "merchants_guild", 10, f"Completed delivery {target.get('title', quest_id)}")

    pac_note = f" (รวมโบนัสเจรจาสันติ +{pacifist_bonus} GP & +{xp_bonus} XP!)" if pacifist_bonus > 0 else ""
    logger.info(f"complete_notice_board_quest: completed '{quest_id}', rewarded {reward} GP{pac_note}.")
    return {
        "success": True,
        "reward_gold": reward,
        "outcome": outcome,
        "pacifist_bonus": pacifist_bonus,
        "xp_bonus": xp_bonus,
        "message": f"{target['title']} · {outcome}" + (f" · +{xp_bonus} XP" if xp_bonus else ""),
    }


def post_mediation_quest(world_state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Generate or retrieve an active Diplomatic Mediation & Investigation Quest on the Tavern Notice Board
    for conversational roleplay players.
    """
    nb = world_state.setdefault("notice_board", {})
    entries = nb.setdefault("entries", [])
    existing = next((e for e in entries if e.get("type") == "mediation" and e.get("status") != "completed"), None)
    if existing:
        return existing

    all_rooms = sorted(_all_known_room_ids(world_state))
    npc_targets = []
    for r_id in all_rooms:
        r_obj = _get_room(r_id, world_state) or {}
        for npc in r_obj.get("npcs", []):
            npc_targets.append((r_id, npc, r_obj.get("name", r_id.replace("_", " ").title())))
    if not npc_targets:
        npc_targets = [("town_riverside", "captain_valdis", "Riverside Village")]

    refresh_count = int(nb.get("refresh_count", 1))
    med_room_id, target_npc, med_room_name = npc_targets[refresh_count % len(npc_targets)]
    npc_title = target_npc.replace("_", " ").title()

    med_entry = {
        "id": f"mediation_{target_npc}_{refresh_count}_{len(entries) + 1}",
        "type": "mediation",
        "title": f"Mediation: ไกล่เกลี่ยข้อพิพาทของ {npc_title}",
        "description": (
            f"เกิดความขัดแย้งและข่าวลือเรื่องการทุจริตใน {med_room_name} ที่เกี่ยวข้องกับ {npc_title} "
            f"ผู้ว่าจ้างต้องการนักเจรจาฝีปากเอกไปช่วยสืบสวนหรือไกล่เกลี่ยด้วย Persuasion, Insight หรือ Investigation โดยไม่ใช้กำลัง"
        ),
        "target_npc": target_npc,
        "target_room_id": med_room_id,
        "target_room_name": med_room_name,
        "reward_gold": 45,
        "reward_xp": 75,
        "status": "available",
    }
    entries.append(med_entry)
    return med_entry


def resolve_mediation_quest(
    world_state: Dict[str, Any],
    quest_id: str,
    character_state: Dict[str, Any],
    skill: str = "Persuasion",
    roll_override: Optional[int] = None,
) -> Dict[str, Any]:
    """
    Resolve an accepted Diplomatic Mediation / Investigation quest using Persuasion, Insight, or Investigation.
    On success: completes the quest, awards 45 GP + 75 XP, increases town reputation & NPC relationship,
    and increments pacified_count toward the Peacemaker title!
    """
    import state_manager
    nb = world_state.get("notice_board", {})
    entries = nb.get("entries", [])
    target = next((q for q in entries if q.get("id") == quest_id), None)
    if not target:
        return {"success": False, "message": f"Mediation quest '{quest_id}' not found."}

    if target.get("type") != "mediation" or target.get("status") != "accepted":
        return {"success": False, "message": "ภารกิจไกล่เกลี่ยนี้ยังไม่ได้รับหรือจบแล้ว"}
    skill_norm = (skill or "Persuasion").strip()
    stat = "WIS" if skill_norm.lower() == "insight" else ("INT" if skill_norm.lower() == "investigation" else "CHA")
    is_prof = state_manager.is_proficient(skill_norm, character_state)

    if roll_override is not None:
        dc = 13
        mod = state_manager.get_modifier(character_state.get("stats", {}).get(stat, 10))
        pb = character_state.get("proficiency_bonus", 2) if is_prof else 0
        tot = int(roll_override) + mod + pb
        succ = True if int(roll_override) == 20 else (False if int(roll_override) == 1 else (tot >= dc))
        chk_res = {"roll": int(roll_override), "total": tot, "dc": dc, "success": succ, "skill": skill_norm, "stat": stat}
    else:
        chk_res = state_manager.resolve_check(
            stat=stat,
            difficulty="medium",
            state=character_state,
            proficient=is_prof,
            skill=skill_norm,
        )

    if not chk_res["success"]:
        return {
            "success": False,
            "check_result": chk_res,
            "message": (
                f"❌ การไกล่เกลี่ยยังไม่สำเร็จ (ทอย {stat} [{skill_norm}] ได้ **{chk_res['total']}** vs **DC {chk_res['dc']}**) "
                f"— คุณสามารถเตรียมบัฟ Guidance / Friends หรือใช้ Inspiration แล้วลองเจรจาใหม่ได้!"
            ),
        }

    reward_gp = int(target.get("reward_gold", 45))
    reward_xp = int(target.get("reward_xp", 75))
    target["status"] = "completed"

    state_manager.add_currency(character_state, gp=reward_gp)
    state_manager.award_xp(reward_xp, character_state)
    while state_manager.check_level_up(character_state):
        state_manager.apply_level_up(character_state)
    state_manager.sync_companions_level(world_state, int(character_state.get("level") or 1))

    ql = world_state.get("quest_log", {})
    for q in ql.get("side", []):
        if q.get("id") == quest_id:
            q["status"] = "completed"
            for obj in q.get("objectives", []):
                obj["done"] = True

    import dungeon_manager
    dungeon_manager.adjust_faction_reputation(world_state, "riverside_guard", 10, f"Completed {target.get('title', quest_id)}")
    if target.get("type") == "delivery":
        dungeon_manager.adjust_faction_reputation(world_state, "merchants_guild", 10, f"Completed delivery {target.get('title', quest_id)}")

    tgt_npc = target.get("target_npc")
    if tgt_npc:
        rels = world_state.setdefault("npc_relationships", {})
        rels[tgt_npc] = int(rels.get(tgt_npc, 0)) + 15

    world_state["pacified_count"] = int(world_state.get("pacified_count", 0)) + 1
    character_state["pacified_count"] = world_state["pacified_count"]
    if world_state["pacified_count"] >= 2:
        character_state["peacemaker_active"] = True
        world_state["peacemaker_title"] = "🕊️ ผู้สร้างสันติลิ้นทองคำ (Silver-Tongued Peacemaker)"

    return {
        "success": True,
        "check_result": chk_res,
        "reward_gold": reward_gp,
        "reward_xp": reward_xp,
        "peacemaker_active": bool(character_state.get("peacemaker_active")),
        "message": (
            f"🕊️ **ไกล่เกลี่ยสำเร็จ!** คุณใช้ **{skill_norm}** (ทอยได้ **{chk_res['total']}** vs **DC {chk_res['dc']}**) "
            f"คลี่คลายความขัดแย้งอย่างสันติ! ได้รับ **+{reward_gp} GP**, **+{reward_xp} XP** และความสัมพันธ์กับ NPC **+15**!"
        ),
    }
