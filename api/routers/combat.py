"""
api/routers/combat.py — Phase 4 Combat API (/combat).

Enforces:
- D1: Non-permanent defeat via resolve_downed_outcome() (robbed_and_left / captured / rescued_by_npc).
- D7: No /api/combat/flee endpoint until flee rules are added to combat/.
- D10: Death Save rolls directly via state_manager.resolve_death_save() (no RollModal reroll).
- D18: Spell upcasting via upcast_level.
- §9.3 & §9.6: Immediately call combat_manager.end_combat(world) on any outcome so SideRail unlocks.
"""

import copy
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException
from rules import resolve_spell, spell_action_cost, spell_target_mode

import character_creator
import combat_manager
import state_manager
from api import llm_service
from api.schemas import (
    BattleDMRequest, BattleDMResponse,
    CombatActionRequest,
    CombatActionResponse,
    CombatLastRollDTO,
    CombatMoveRequest,
    CombatStateDTO,
    CompanionCombatActionRequest,
)
from api.serializers import (
    _item_display_name,
    format_combat_event_th,
    get_combat_action_economy,
    serialize_combat_state,
    serialize_death_save_roll,
    serialize_defeat_outcome,
    serialize_round_summary,
    serialize_scene_state,
    serialize_victory_outcome,
)
from api.session_store import session_store

router = APIRouter(prefix="/api/combat", tags=["combat"])


def _require_session():
    char_name, player, world = session_store.get_session()
    if not char_name or not isinstance(player, dict) or not isinstance(world, dict):
        raise HTTPException(status_code=400, detail="ยังไม่มีเซสชันตัวละครที่เปิดอยู่")
    return char_name, player, world


def _require_active_combat(world: Dict[str, Any]) -> Dict[str, Any]:
    cs = world.get("combat_state")
    if not isinstance(cs, dict) or cs.get("status") != "active":
        raise HTTPException(status_code=400, detail="ขณะนี้ไม่ได้อยู่ในการต่อสู้")
    return cs


def _rebind_player_combatant(player: Dict[str, Any], cs: Dict[str, Any]) -> Dict[str, Any]:
    """Re-attach _player_state and share mutable sub-dicts between player and player_combatant."""
    player_c = cs.setdefault("player_combatant", {})
    player_c["_player_state"] = player

    # Keep HP dict shared so combat damage & StatusBar stay perfectly in sync
    if isinstance(player_c.get("hp"), dict) and "current" in player_c["hp"]:
        player["hp"] = player_c["hp"]
    elif isinstance(player.get("hp"), dict):
        player_c["hp"] = player["hp"]
    else:
        hp = {"current": 10, "max": 10}
        player["hp"] = hp
        player_c["hp"] = hp

    # Keep death_saves shared
    if isinstance(player_c.get("death_saves"), dict):
        player["death_saves"] = player_c["death_saves"]
    else:
        ds = {"success": 0, "fail": 0}
        player["death_saves"] = ds
        player_c["death_saves"] = ds

    # Share inventory, currency, spell_slots from authoritative player dict
    for key in ("currency", "inventory", "spell_slots", "class_resources", "bardic_inspiration"):
        if key in player:
            player_c[key] = player[key]

    # Ensure combatant metadata fields exist for engine calculations
    for key in ("name", "class", "subclass", "fighting_style", "level", "proficiency_bonus", "feats", "race"):
        if key in player and key not in player_c:
            player_c[key] = player[key]

    if "weapon_actions_available" in player_c and "weapon_actions_available" in player:
        shared_w = bool(player_c["weapon_actions_available"] and player["weapon_actions_available"])
        player_c["weapon_actions_available"] = shared_w
        player["weapon_actions_available"] = shared_w

    return player_c


def _sync_combat_to_player(player: Dict[str, Any], cs: Optional[Dict[str, Any]]) -> None:
    if not isinstance(cs, dict):
        return
    player_c = cs.get("player_combatant")
    if not isinstance(player_c, dict):
        return
    combat_manager.sync_player_state(player_c)
    for key in ("hp", "death_saves", "status", "xp_current", "level", "proficiency_bonus", "ac", "weapon_actions_available"):
        if key in player_c:
            player[key] = player_c[key]
    for key in ("currency", "inventory", "spell_slots", "class_resources", "bardic_inspiration"):
        if key in player:
            player_c[key] = player[key]


def _persist_combat_session(char_name: str, player: Dict[str, Any], world: Dict[str, Any]) -> None:
    """Persist character & world cleanly without ever writing _player_state into world JSON."""
    cs = world.get("combat_state")
    player_c = cs.get("player_combatant") if isinstance(cs, dict) else None
    saved_ref = None
    if isinstance(player_c, dict):
        _sync_combat_to_player(player, cs)
        saved_ref = player_c.pop("_player_state", None)
    try:
        state_manager.save_game_pair(char_name, player, world)
    finally:
        if isinstance(player_c, dict) and saved_ref is not None:
            player_c["_player_state"] = saved_ref


def _find_enemy(cs: Dict[str, Any], target_id: Optional[str], require_alive: bool = True) -> Optional[Dict[str, Any]]:
    enemies = [e for e in (cs.get("enemies") or []) if isinstance(e, dict)]
    if target_id:
        match = next((e for e in enemies if str(e.get("id")) == str(target_id)), None)
        if match and (not require_alive or int((match.get("hp") or {}).get("current", 0) or 0) > 0):
            return match
        return None
    if require_alive:
        return next((e for e in enemies if int((e.get("hp") or {}).get("current", 0) or 0) > 0), None)
    return enemies[0] if enemies else None


def _require_ally(cs, target_id):
    allies = [cs["player_combatant"], *(cs.get("companions") or [])]
    for ally in allies:
        if isinstance(ally, dict) and target_id and str(ally.get("id") or "") == target_id:
            return ally
    raise HTTPException(status_code=400, detail="ไม่พบผู้รับเวทในกลุ่ม กรุณาเลือกตัวเองหรือสหายใหม่")


def _require_range(cs, actor, target, attack, movement_ft=None):
    if not combat_manager.approach_for_attack(cs, actor, target, attack, movement_ft=movement_ft):
        raise HTTPException(status_code=400, detail="เป้าหมายอยู่นอกระยะและเดินไปไม่ถึง ลองขยับตำแหน่งหรือเปลี่ยนเป้าหมาย")


def _extract_last_roll(results: List[Dict[str, Any]]) -> Optional[CombatLastRollDTO]:
    if not results:
        return None
    r = next((event for event in reversed(results) if isinstance(event, dict)
              and ("raw_roll" in event or "attacker_roll" in event)), None)
    if not isinstance(r, dict) or r.get("auto_hit"):
        return None
    if "raw_roll" in r and "total_to_hit" in r:
        raw = int(r["raw_roll"])
        total = int(r["total_to_hit"])
        return CombatLastRollDTO(
            label=str(r.get("weapon_action_name") or r.get("attack_name") or "Attack"),
            raw_roll=raw,
            modifier=total - raw,
            total=total,
            target_number=int(r.get("target_ac", 10) or 10),
            target_label="AC",
            success=bool(r.get("hit")),
            critical=bool(r.get("crit")),
            fumble=bool(r.get("fumble")),
            damage=int(r.get("damage", 0) or 0),
            damage_type=str(r.get("damage_type") or ""),
        )
    if r.get("action_type") == "shove" and "attacker_roll" in r:
        raw = int(r["attacker_roll"])
        return CombatLastRollDTO(
            label="ใช้เชือกเกี่ยวขา" if r.get("rope") else ("ผลักล้มคว่ำ" if r.get("shove_type") == "prone" else "ผลัก 5 ฟุต"),
            raw_roll=raw,
            modifier=int(r.get("attacker_mod", 0) or 0),
            total=int(r.get("attacker_total", 0) or 0),
            target_number=int(r.get("target_total") or 0),
            target_label=str(r.get("target_skill") or "DC"),
            success=bool(r.get("success")),
            # Opposed checks use the engine's strict total comparison, even on 1 and 20.
            opposed=True,
            damage=int(r.get("damage", 0) or 0),
            damage_type=str(r.get("damage_type") or ""),
        )
    return None


def _build_post_combat_recap(
    cs: Dict[str, Any],
    player: Dict[str, Any],
    world: Dict[str, Any],
    outcome_kind: str,
    summary_th: str,
    last_message_th: str = "",
) -> str:
    """Build a rich factual Thai combat recap for narrative_log and post-combat DM narration."""
    rounds = max(1, int(cs.get("round", 1) or 1))
    enemy_counts: Dict[str, int] = {}
    for e in (cs.get("enemies") or []):
        if isinstance(e, dict):
            ename = str(e.get("name") or e.get("monster_id") or e.get("id") or "ศัตรู").strip()
            enemy_counts[ename] = enemy_counts.get(ename, 0) + 1
    enemy_label = ", ".join(
        f"{n} ×{cnt}" if cnt > 1 else n for n, cnt in enemy_counts.items()
    ) or "ศัตรู"

    comp_names = [
        str(c.get("name") or "").strip()
        for c in (cs.get("companions") or [])
        if isinstance(c, dict) and str(c.get("name") or "").strip()
    ]
    party_label = f"คุณและ {', '.join(comp_names)}" if comp_names else "คุณ"

    p_ds = (cs.get("player_combatant") or {}).get("death_saves") or {}
    was_downed = bool(
        cs.get("_player_was_downed")
        or cs.get("player_stabilized")
        or int(p_ds.get("fail", 0) or 0) > 0
        or int(p_ds.get("success", 0) or 0) > 0
    )

    parts = [
        f"สรุปการต่อสู้ ({rounds} รอบ): {party_label} {'เอาชนะ' if outcome_kind == 'victory' else 'พ่ายแพ้ต่อ'} {enemy_label}"
    ]
    if cs.get("tactical_events"):
        parts.append("เหตุการณ์ในฉาก " + " · ".join(cs["tactical_events"][-5:]))
    clean_last = (last_message_th or "").strip()
    if clean_last and clean_last != (summary_th or "").strip():
        parts.append(f"ปิดฉาก: {clean_last}")
    if outcome_kind == "victory" and was_downed:
        parts.append("ระหว่างสู้คุณเคยล้มลงหมดสติและฟื้นคืนสติกลับมาได้")
    if summary_th:
        parts.append(summary_th.strip())
    return " · ".join(parts)


def _set_post_combat_pending_narration(world: Dict[str, Any], rich_recap: str) -> None:
    """Queue an automatic post-combat DM epilogue narration on /scene."""
    world["action_suggestions"] = []
    world["suggestions_status"] = "missing"
    world["last_combat_summary"] = rich_recap
    world["pending_narration"] = {
        "user_input": "",
        "roll_result": None,
        "round_result": (
            f"[System: Post-Combat Outcome]\n{rich_recap}\n"
            "บรรยายฉากควันหลงหลังจบการต่อสู้ทันทีเป็นภาษาไทย (ปฏิกิริยาของสหายและ NPC ที่อยู่ในฉาก "
            "สภาพของศัตรู/เบาะแสที่หลงเหลือ และสถานการณ์ถัดไป) พร้อมสร้างตัวเลือก 3 ข้อใหม่ให้ตรงกับสถานการณ์หลังสู้ "
            "ห้ามเปิดการต่อสู้ใหม่โดยที่ผู้เล่นยังไม่ได้ยั่วยุ"
        ),
        "auto_narrate": True,
        "label_th": "เล่าฉากหลังจบการต่อสู้",
    }


def _advance_death_save_round(
    cs: Dict[str, Any],
    world: Dict[str, Any],
    player_c: Dict[str, Any],
) -> tuple[List[Dict[str, Any]], Optional[str]]:
    """
    Advance living companions (auto if not manually commanded) and living enemies
    (targeting living companions only so downed players aren't instant-killed) during a Death Save round.
    Returns (round_events, combat_outcome_or_none).
    """
    cur_round = max(1, int(cs.get("round", 1) or 1))
    round_events: List[Dict[str, Any]] = []
    actions_used = cs.get("companion_actions_used") or {}
    enemies = [e for e in (cs.get("enemies") or []) if isinstance(e, dict)]

    # 1) Living companions that were NOT commanded manually this round act automatically
    for comp in (cs.get("companions") or []):
        if not isinstance(comp, dict) or int((comp.get("hp") or {}).get("current", 0) or 0) <= 0:
            continue
        cid = str(comp.get("id") or "")
        if int(actions_used.get(cid, 0) or 0) > 0:
            continue
        res_c = combat_manager.resolve_companion_turn(comp, enemies, combat_state=cs)
        round_events.append(res_c)

    # If a companion auto-heal revived the player, clear downed/stabilized state
    if int((player_c.get("hp") or {}).get("current", 0) or 0) > 0:
        cs["player_stabilized"] = False
        player_c["death_saves"] = {"success": 0, "fail": 0}
        player_c["status"] = "normal"

    # Check if companions already defeated all enemies
    outcome = combat_manager.check_combat_end(cs, world)
    if outcome == "player_victory":
        if round_events:
            rs = serialize_round_summary({"round_num": cur_round, "significant": round_events, "routine": []})
            cs["last_round_summary"] = rs.model_dump()
        return round_events, outcome

    # 2) Living enemies attack living companions (NOT downed player) so they don't stand idle
    living_companions = [
        c for c in (cs.get("companions") or [])
        if isinstance(c, dict) and int((c.get("hp") or {}).get("current", 0) or 0) > 0
    ]
    if living_companions:
        for enemy in enemies:
            if int((enemy.get("hp") or {}).get("current", 0) or 0) <= 0:
                continue
            still_living = [
                c for c in living_companions if int((c.get("hp") or {}).get("current", 0) or 0) > 0
            ]
            if not still_living:
                break
            res_e = combat_manager.resolve_enemy_turn(enemy, still_living, combat_state=cs)
            round_events.append(res_e)

    for enemy in enemies:
        bp_event = combat_manager.check_and_trigger_boss_phase(enemy, cs)
        if bp_event:
            round_events.append(bp_event)

    combat_manager.tick_conditions(cs)
    combat_manager.tick_surface(cs)
    cs["round"] = cur_round + 1
    cs["companion_actions_used"] = {}
    cs["companion_movement_used_ft"] = {}
    combat_manager.sync_battlemap_state(cs)
    if round_events:
        rs = serialize_round_summary({"round_num": cur_round, "significant": round_events, "routine": []})
        cs["last_round_summary"] = rs.model_dump()
    return round_events, combat_manager.check_combat_end(cs, world)


def _finalize_victory(
    char_name: str,
    player: Dict[str, Any],
    world: Dict[str, Any],
    cs: Dict[str, Any],
    last_message_th: str = "",
    last_roll: Optional[CombatLastRollDTO] = None,
) -> CombatActionResponse:
    victory_dto = serialize_victory_outcome(cs, player)
    state_manager.sync_companions_level(world, int(player.get("level", 1) or 1))
    rich_recap = _build_post_combat_recap(
        cs, player, world, "victory", victory_dto.summary_th, last_message_th=last_message_th
    )
    world.setdefault("narrative_log", []).append({
        "role": "assistant",
        "content": rich_recap,
    })
    _set_post_combat_pending_narration(world, rich_recap)
    combat_manager.end_combat(world)
    _persist_combat_session(char_name, player, world)
    return CombatActionResponse(
        ok=True,
        message_th=last_message_th or victory_dto.summary_th,
        combat_ended=True,
        outcome="player_victory",
        combat=None,
        victory=victory_dto,
        last_roll=last_roll,
        state=serialize_scene_state(char_name, player, world),
    )


def _finalize_defeat(
    char_name: str,
    player: Dict[str, Any],
    world: Dict[str, Any],
    cs: Dict[str, Any],
    player_c: Dict[str, Any],
    last_message_th: str = "",
    death_save_roll=None,
) -> CombatActionResponse:
    downed_res = cs.get("downed_outcome")
    if not isinstance(downed_res, dict):
        downed_res = state_manager.resolve_downed_outcome(player_c, cs, world)
        cs["downed_outcome"] = downed_res
    _sync_combat_to_player(player, cs)
    defeat_dto = serialize_defeat_outcome(downed_res, player, world)
    rich_recap = _build_post_combat_recap(
        cs, player, world, "defeat", f"{defeat_dto.title_th} — {defeat_dto.summary_th}", last_message_th=last_message_th
    )
    world.setdefault("narrative_log", []).append({
        "role": "assistant",
        "content": rich_recap,
    })
    if defeat_dto.outcome != "captured":
        _set_post_combat_pending_narration(world, rich_recap)
    else:
        world["action_suggestions"] = []
        world["suggestions_status"] = "missing"
        world["last_combat_summary"] = rich_recap
    combat_manager.end_combat(world)
    _persist_combat_session(char_name, player, world)
    return CombatActionResponse(
        ok=True,
        message_th=last_message_th or defeat_dto.summary_th,
        combat_ended=True,
        outcome="player_defeat",
        combat=None,
        defeat=defeat_dto,
        death_save_roll=death_save_roll,
        state=serialize_scene_state(char_name, player, world),
    )


@router.get("", response_model=CombatStateDTO)
def get_combat_state() -> CombatStateDTO:
    char_name, player, world = _require_session()
    cs = world.get("combat_state")
    if isinstance(cs, dict) and cs.get("status") == "active":
        _rebind_player_combatant(player, cs)
    return serialize_combat_state(char_name, player, world)


@router.post("/guide", response_model=BattleDMResponse)
def battle_dm(req: BattleDMRequest):
    char_name, player, world = _require_session()
    cs = _require_active_combat(world)
    if cs.get("encounter_id", "") != req.encounter_id or cs.get("round", 1) != req.round:
        raise HTTPException(status_code=409, detail="สถานการณ์เปลี่ยนแล้ว กรุณาเลือกใหม่")
    # Work on a private snapshot. A slow DM response must never rewind the campaign.
    p, w = copy.deepcopy((player, world))
    state = serialize_combat_state(char_name, p, w)
    guide = state.guide
    target = next((e for e in state.enemies if e.id == req.target_id and not e.downed), None)
    if not guide or not state.battlemap or (req.target_id and not target):
        raise HTTPException(status_code=409, detail="ไม่พบฉากหรือเป้าหมายแล้ว")
    options = {}
    econ = state.action_economy
    for opt in guide.options:
        if opt.target_id and opt.target_id != req.target_id:
            continue
        if (opt.cost == "action" and not econ.actions_remaining) or (opt.cost == "bonus_action" and not econ.bonus_remaining):
            continue
        options[opt.key] = f"{opt.label} · {opt.hint}"
    for spell in state.spells:
        if not spell.available:
            continue
        description = spell.name + " " + spell.target_mode
        if spell.touch_walk_ft is not None and spell.target_mode == "self_or_ally":
            description += " · สัมผัสได้ " + ", ".join(spell.touch_walk_ft)
        elif spell.touch_walk_ft is not None:
            if not target or target.id not in spell.touch_walk_ft:
                continue
            description += f" · สัมผัส 5 ฟุต เดิน {spell.touch_walk_ft[target.id]} ฟุต"
        options["spell:" + spell.spell_id] = description
    for item in state.consumables:
        if item.available:
            options["item:" + item.item_id] = item.name
    # Give the narrator the last scene and the actual grid, including disconnected hazards.
    last_scene = next((str(e.get("content") or "")[-550:] for e in reversed(w.get("narrative_log") or [])
                       if isinstance(e, dict) and e.get("role") == "assistant"), "")
    terrain = {}
    for y, row in enumerate(state.battlemap.terrain):
        for x, tile in enumerate(row):
            if tile != "floor":
                terrain.setdefault(tile, []).append([x, y])
    if {c.id for c in state.player_conditions} & {"stunned", "held", "paralyzed", "sleeping"}:
        options.clear()
    facts = {
        "scene": last_scene if state.round == 1 else "", "tiles": terrain,
        "location": guide.location, "round": state.round, "situation": guide.summary,
        "terrain": guide.cues, "surface": state.room_surface, "smoke": state.smoke_active,
        "actors": [[c.id, c.name, c.side, c.x, c.y, c.hp_current, c.hp_max] for c in state.battlemap.entities],
        "target": [target.id, target.name] if target else None,
        "objects": [[o.name, o.x, o.y] for o in state.battlemap.props if o.interactive and not o.used],
        "used": [o.name for o in state.battlemap.props if o.used],
        "options": options, "previous": state.round_summary.paragraph[:750] if state.round_summary else "",
        "current": state.pending_actions_summary[-5:],
    }
    try:
        return llm_service.describe_api_battle(facts, req.question.strip())
    except RuntimeError as exc:
        raise HTTPException(status_code=502, detail=str(exc)[:450]) from exc


@router.post("/action", response_model=CombatActionResponse)
def perform_combat_action(req: CombatActionRequest) -> CombatActionResponse:
    char_name, player, world = _require_session()
    cs = _require_active_combat(world)
    player_c = _rebind_player_combatant(player, cs)

    if int((player_c.get("hp") or {}).get("current", 0) or 0) <= 0:
        raise HTTPException(status_code=400, detail="คุณล้มลงแล้ว กรุณาทอย Death Save")

    p_conds = combat_manager._get_condition_set(player_c)
    skip_cond = next((c for c in ("stunned", "held", "paralyzed", "sleeping") if c in p_conds), None)
    if skip_cond:
        raise HTTPException(status_code=400, detail=f"ไม่สามารถลงมือได้ในขณะติดสถานะ {skip_cond}")

    econ = get_combat_action_economy(player_c, player, cs)
    a_type = (req.action_type or "").strip().lower()
    results_to_queue: List[Dict[str, Any]] = []
    if a_type in ("shove", "tactic"):
        if not (cs.get("battlemap") or {}).get("terrain"):
            combat_manager.init_battlemap(cs, world)
        else:
            combat_manager.sync_battlemap_state(cs)

    if a_type == "attack":
        if econ.actions_remaining <= 0:
            raise HTTPException(status_code=400, detail="Action ในเทิร์นนี้ใช้ไปแล้ว")
        target = _find_enemy(cs, req.target_id, require_alive=True)
        if not target:
            raise HTTPException(status_code=400, detail="ไม่พบศัตรูที่ยังมีชีวิตอยู่")
        attacks = list(player_c.get("attacks") or [])
        if not attacks:
            attacks = [{"name": "Unarmed Strike", "attack_bonus": 2, "damage": "1+0", "damage_type": "bludgeoning", "ranged": False}]
        w_idx = max(0, min(req.weapon_index, len(attacks) - 1))
        chosen_atk = attacks[w_idx]

        _require_range(cs, player_c, target, chosen_atk, econ.movement_ft)
        res = combat_manager.resolve_attack(
            player_c,
            target,
            chosen_atk,
            combat_state=cs,
            use_divine_smite=req.use_divine_smite,
            use_reckless_attack=req.use_reckless_attack,
            maneuver=req.maneuver,
            use_flourish=req.use_flourish,
        )
        results_to_queue.append(res)

        # BG3 Extra Attack scaling (Lv.5 Fighter/Paladin/Barbarian/Ranger/Monk/Swords/Hexblade, Lv.6 Valour, Lv.11 Fighter 3rd!)
        p_cls = str(player.get("class") or "").strip().lower()
        p_sub = str(player.get("subclass") or "").strip().lower()
        p_lvl = int(player.get("level", 1) or 1)
        extra_count = 0
        if p_cls == "fighter" and p_lvl >= 11:
            extra_count = 2
        elif (
            (p_lvl >= 5 and (
                p_cls in ("fighter", "paladin", "barbarian", "ranger", "monk")
                or (p_cls == "bard" and p_sub == "college_of_swords")
                or (p_cls == "warlock" and p_sub == "the_hexblade")
            ))
            or (p_lvl >= 6 and p_cls == "bard" and p_sub == "college_of_valour")
        ):
            extra_count = 1
        for _ea in range(extra_count):
            phase = combat_manager.check_and_trigger_boss_phase(target, cs)
            if phase:
                results_to_queue.append(phase)
            second_target = target if int((target.get("hp") or {}).get("current", 0) or 0) > 0 else _find_enemy(cs, None, require_alive=True)
            if not second_target:
                break
            remaining = get_combat_action_economy(player_c, player, cs).movement_ft
            if not combat_manager.approach_for_attack(cs, player_c, second_target, chosen_atk, movement_ft=remaining):
                break
            target = second_target
            extra_res = combat_manager.resolve_attack(
                player_c,
                second_target,
                chosen_atk,
                combat_state=cs,
                use_reckless_attack=req.use_reckless_attack,
            )
            extra_res["attack_name"] = f"{chosen_atk.get('name', 'Attack')} (Extra Attack)"
            results_to_queue.append(extra_res)

        cs["actions_used"] = int(cs.get("actions_used", 0) or 0) + 1

    elif a_type == "weapon_action":
        if econ.actions_remaining <= 0:
            raise HTTPException(status_code=400, detail="Action ในเทิร์นนี้ใช้ไปแล้ว")
        if not (player.get("weapon_actions_available", True) and player_c.get("weapon_actions_available", True)):
            raise HTTPException(status_code=400, detail="ท่าไม้ตายอาวุธติดคูลดาวน์ ต้องพักสั้นเพื่อรีชาร์จ")
        target = _find_enemy(cs, req.target_id, require_alive=True)
        if not target:
            raise HTTPException(status_code=400, detail="ไม่พบศัตรูที่ยังมีชีวิตอยู่")
        attacks = list(player_c.get("attacks") or [])
        if not attacks:
            attacks = [{"name": "Unarmed Strike", "attack_bonus": 2, "damage": "1+0", "damage_type": "bludgeoning", "ranged": False}]
        w_idx = max(0, min(req.weapon_index, len(attacks) - 1))
        chosen_atk = attacks[w_idx]

        adj_target = _find_enemy(cs, req.adjacent_target_id, require_alive=True) if req.adjacent_target_id else None
        if adj_target and str(adj_target.get("id")) == str(target.get("id")):
            adj_target = None

        _require_range(cs, player_c, target, chosen_atk, econ.movement_ft)
        w_res = combat_manager.resolve_weapon_action(
            attacker=player_c,
            target=target,
            attack=chosen_atk,
            combat_state=cs,
            adjacent_target=adj_target,
        )
        if w_res.get("success") is False:
            raise HTTPException(status_code=400, detail=w_res.get("reason") or "ใช้ท่าไม้ตายอาวุธไม่สำเร็จ")
        results_to_queue.append(w_res)
        cs["actions_used"] = int(cs.get("actions_used", 0) or 0) + 1

    elif a_type == "shove":
        if econ.bonus_remaining <= 0:
            raise HTTPException(status_code=400, detail="Bonus Action ในเทิร์นนี้ใช้ไปแล้ว")
        target = _find_enemy(cs, req.target_id, require_alive=True)
        if not target:
            raise HTTPException(status_code=400, detail="ไม่พบศัตรูที่ยังมีชีวิตอยู่")
        goal = "prone" if req.shove_type == "prone" else "push"
        push = combat_manager.preview_push(cs, target, econ.movement_ft) if cs.get("battlemap") else None
        if goal == "push" and push and push["blocked"]:
            raise HTTPException(status_code=400, detail="ด้านหลังศัตรูมีสิ่งกีดขวาง ลองผลักให้ล้มแทน")
        _require_range(cs, player_c, target, {}, econ.movement_ft)
        # A room tag alone is insufficient. Only the actual landing tile can cause a fall.
        hazards = None if not push else (["near_chasm"] if push["pushed_into_chasm"] else [])
        shove_res = combat_manager.resolve_shove(
            attacker=player_c, target=target, combat_state=cs, shove_type=goal, room_hazards=hazards,
        )
        if shove_res.get("success") and goal == "push" and push:
            if not push["pushed_into_chasm"] or shove_res.get("target_downed"):
                combat_manager.push_entity_away(cs, "player", str(target["id"]), tiles=1)
        results_to_queue.append(shove_res)
        cs["bonus_actions_used"] = int(cs.get("bonus_actions_used", 0) or 0) + 1

    elif a_type == "tactic":
        if econ.actions_remaining <= 0:
            raise HTTPException(status_code=400, detail="Action ในเทิร์นนี้ใช้ไปแล้ว")
        target = _find_enemy(cs, req.target_id, require_alive=True) if req.target_id else None
        try:
            event = combat_manager.use_tactic(cs, world, econ.movement_ft, req.tactic_id, target)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        results_to_queue.append(event)
        cs["actions_used"] = int(cs.get("actions_used", 0) or 0) + 1

    elif a_type == "class_ability":
        ca_id = str(req.class_action_id or "").strip()
        if not ca_id:
            raise HTTPException(status_code=400, detail="กรุณาระบุความสามารถคลาส")
        ca_costs = {
            "second_wind": "bonus_action",
            "action_surge": "free",
            "cunning_action_hide": "bonus_action",
            "arcane_recovery": "bonus_action",
            "channel_divinity_preserve_life": "action",
            "channel_divinity_radiance": "action",
            "bardic_inspiration": "bonus_action",
            "lay_on_hands": "action",
            "vow_of_enmity": "bonus_action",
            "rage": "bonus_action",
            "frenzied_strike": "bonus_action",
        }
        cost = ca_costs.get(ca_id, "bonus_action")
        if cost == "action" and econ.actions_remaining <= 0:
            raise HTTPException(status_code=400, detail="Action ในเทิร์นนี้ใช้ไปแล้ว")
        if cost == "bonus_action" and econ.bonus_remaining <= 0:
            raise HTTPException(status_code=400, detail="Bonus Action ในเทิร์นนี้ใช้ไปแล้ว")

        target = _find_enemy(cs, req.target_id, require_alive=True) if ca_id in ("frenzied_strike", "channel_divinity_radiance") else player_c
        if ca_id == "frenzied_strike" and target and "raging" in combat_manager._get_condition_set(player_c):
            _require_range(cs, player_c, target, {}, econ.movement_ft)
        ca_res = combat_manager.resolve_class_action(
            actor=player_c,
            action_id=ca_id,
            target=target,
            combat_state=cs,
        )
        if ca_res.get("success") is False:
            raise HTTPException(status_code=400, detail=ca_res.get("reason") or "ใช้ความสามารถคลาสไม่สำเร็จ")
        results_to_queue.append(ca_res)
        if cost == "action":
            cs["actions_used"] = int(cs.get("actions_used", 0) or 0) + 1
        elif cost == "bonus_action":
            cs["bonus_actions_used"] = int(cs.get("bonus_actions_used", 0) or 0) + 1

    elif a_type == "item":
        if econ.bonus_remaining <= 0:
            raise HTTPException(status_code=400, detail="Bonus Action ในเทิร์นนี้ใช้ไปแล้ว")
        iid = str(req.item_id or "").strip()
        if not iid:
            raise HTTPException(status_code=400, detail="กรุณาระบุไอเทมที่ต้องการใช้")
        ok, msg, info = state_manager.use_consumable(iid, player, world_state=world, from_drawer=False)
        if not ok:
            raise HTTPException(status_code=400, detail=msg or "ไม่สามารถใช้ไอเทมนี้ได้")
        player_c["hp"] = player["hp"]
        item_cat = character_creator._load_catalog("item_catalog.json")
        item_name = _item_display_name(iid, item_cat)
        healed = int(info.get("healed", 0) or 0) if isinstance(info, dict) else 0
        results_to_queue.append({
            "action_type": "item",
            "attacker_id": "player",
            "attacker_name": player_c.get("name", player.get("name", "Player")),
            "item_id": iid,
            "item_name": item_name,
            "healed": healed,
            "narration": msg or f"ใช้ {item_name} สำเร็จ",
        })
        cs["bonus_actions_used"] = int(cs.get("bonus_actions_used", 0) or 0) + 1

    elif a_type == "spell":
        sid = str(req.spell_id or "").strip()
        if not sid or sid not in (player.get("known_spells") or []):
            raise HTTPException(status_code=400, detail="ตัวละครยังไม่รู้จักเวทมนตร์นี้")
        sp = resolve_spell(sid, world_state=world)
        if not isinstance(sp, dict):
            raise HTTPException(status_code=404, detail=f"ไม่พบเวทมนตร์ '{sid}'")

        cost = spell_action_cost(sp)
        if cost == "reaction" and econ.reaction_remaining <= 0:
            raise HTTPException(status_code=400, detail="ไม่สามารถใช้ Reaction ในรอบนี้ได้")
        if cost == "action" and econ.actions_remaining <= 0:
            raise HTTPException(status_code=400, detail="Action ในเทิร์นนี้ใช้ไปแล้ว")
        if cost == "bonus_action" and econ.bonus_remaining <= 0:
            raise HTTPException(status_code=400, detail="Bonus Action ในเทิร์นนี้ใช้ไปแล้ว")

        mode = spell_target_mode(sp)
        if mode == "self_or_ally":
            target = player_c if req.target_id is None else _require_ally(cs, req.target_id)
        elif mode in ("self", "all_allies"):
            target = player_c
        else:
            target = _find_enemy(cs, req.target_id, require_alive=True)
            if target is None:
                raise HTTPException(status_code=400, detail="ไม่พบเป้าหมายที่ยังมีชีวิต")

        if combat_manager.requires_spell_touch(sp) and not (cs.get("battlemap") or {}).get("terrain"):
            combat_manager.init_battlemap(cs, world)
        cast_res = state_manager.cast_spell(
            caster=player_c,
            target=target,
            spell_id=sid,
            character_state=player,
            world_state=world,
            upcast_level=req.upcast_level,
        )
        if cast_res.get("success") is False:
            raise HTTPException(status_code=400, detail=cast_res.get("reason") or "ร่ายเวทไม่สำเร็จ")
        results_to_queue.append(cast_res)
        if cast_res.get("water_shock"):
            results_to_queue.append(cast_res["water_shock"])
        # cast_spell records reactions for all combat clients.
        if cost == "action":
            cs["actions_used"] = int(cs.get("actions_used", 0) or 0) + 1
        elif cost == "bonus_action":
            cs["bonus_actions_used"] = int(cs.get("bonus_actions_used", 0) or 0) + 1

    else:
        raise HTTPException(status_code=400, detail=f"ไม่รู้จักประเภทคำสั่งต่อสู้ '{a_type}'")

    # Check multi-phase boss triggers after player action
    for e in (cs.get("enemies") or []):
        bp = combat_manager.check_and_trigger_boss_phase(e, cs)
        if bp:
            results_to_queue.append(bp)

    cs.setdefault("pending_player_actions", []).extend(results_to_queue)
    msg_th = " · ".join(format_combat_event_th(r)[0] for r in results_to_queue)
    if a_type in ("tactic", "shove") or any(r.get("water_shock") for r in results_to_queue):
        cs.setdefault("tactical_events", []).append(msg_th)
    last_roll_dto = _extract_last_roll(results_to_queue)

    # Check immediate victory (all enemies defeated by this action)
    outcome = combat_manager.check_combat_end(cs, world)
    if outcome == "player_victory":
        return _finalize_victory(char_name, player, world, cs, last_message_th=msg_th, last_roll=last_roll_dto)

    _persist_combat_session(char_name, player, world)
    return CombatActionResponse(
        ok=True,
        message_th=msg_th,
        combat_ended=False,
        outcome=None,
        combat=serialize_combat_state(char_name, player, world),
        last_roll=last_roll_dto,
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/move", response_model=CombatActionResponse)
def move_on_battlemap(req: CombatMoveRequest) -> CombatActionResponse:
    """Move the player or a controlled party companion on the 10x8 procedural battlemap grid."""
    char_name, player, world = _require_session()
    cs = _require_active_combat(world)
    player_c = _rebind_player_combatant(player, cs)

    actor_id = (req.actor_id or "player").strip()
    if actor_id == "player":
        actor_c = player_c
        if int((actor_c.get("hp") or {}).get("current", 0) or 0) <= 0:
            raise HTTPException(status_code=400, detail="คุณล้มลงแล้ว ไม่สามารถเคลื่อนที่ได้")
        econ = get_combat_action_economy(player_c, player, cs)
        avail_ft = econ.movement_ft
        actor_label = "คุณ"
    else:
        actor_c = next(
            (c for c in (cs.get("companions") or []) if isinstance(c, dict) and str(c.get("id") or "") == actor_id),
            None,
        )
        if actor_c is None:
            raise HTTPException(status_code=404, detail="ไม่พบสหายคนนี้ในสนามรบ")
        if int((actor_c.get("hp") or {}).get("current", 0) or 0) <= 0:
            raise HTTPException(status_code=400, detail="สหายคนนี้ล้มลงแล้ว ไม่สามารถเคลื่อนที่ได้")
        used_mv = int((cs.get("companion_movement_used_ft") or {}).get(actor_id, 0) or 0)
        avail_ft = max(0, 30 - used_mv)
        actor_label = str(actor_c.get("name") or actor_id)

    a_conds = combat_manager._get_condition_set(actor_c)
    lock_cond = next((c for c in ("stunned", "held", "paralyzed", "sleeping", "restrained", "grappled") if c in a_conds), None)
    if lock_cond:
        raise HTTPException(status_code=400, detail=f"ไม่สามารถเคลื่อนที่ได้ขณะติดสถานะ {lock_cond}")

    if not isinstance(cs.get("battlemap"), dict):
        combat_manager.init_battlemap(cs, world)

    res = combat_manager.move_combatant(cs, actor_id, int(req.x), int(req.y), avail_ft)
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=str(res.get("reason") or "ไม่สามารถเดินไปช่องนี้ได้"))

    hg_note = " · ได้เปรียบที่สูง (High Ground)!" if res.get("has_high_ground") else ""
    msg_th = f"{actor_label}เคลื่อนที่ไปยังช่อง ({res['x']}, {res['y']}) ใช้ระยะ {res['cost_ft']} ft{hg_note}"
    _persist_combat_session(char_name, player, world)
    return CombatActionResponse(
        ok=True,
        message_th=msg_th,
        combat_ended=False,
        outcome=None,
        combat=serialize_combat_state(char_name, player, world),
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/companion-action", response_model=CombatActionResponse)
def perform_companion_combat_action(req: CompanionCombatActionRequest) -> CombatActionResponse:
    """Manual BG3-style companion control: attack, heal ally, or defend (Dodge)."""
    char_name, player, world = _require_session()
    cs = _require_active_combat(world)
    player_c = _rebind_player_combatant(player, cs)

    cid = (req.companion_id or "").strip()
    comp = next(
        (c for c in (cs.get("companions") or []) if isinstance(c, dict) and str(c.get("id") or "") == cid),
        None,
    )
    if comp is None:
        raise HTTPException(status_code=404, detail="ไม่พบสหายคนนี้ในสนามรบ")
    if int((comp.get("hp") or {}).get("current", 0) or 0) <= 0:
        raise HTTPException(status_code=400, detail="สหายคนนี้ล้มลงแล้ว")

    if combat_manager._get_condition_set(comp) & {"stunned", "held", "paralyzed", "sleeping"}:
        raise HTTPException(status_code=400, detail="สหายติดสถานะที่ทำให้ลงมือไม่ได้")
    actions_used = cs.setdefault("companion_actions_used", {})
    if int(actions_used.get(cid, 0) or 0) >= 1:
        raise HTTPException(status_code=400, detail="สหายคนนี้ใช้ Action ของรอบนี้ไปแล้ว")

    action_type = (req.action_type or "").strip().lower()
    comp_name = str(comp.get("name") or cid)
    last_roll_dto: Optional[CombatLastRollDTO] = None

    if action_type == "attack":
        target = _find_enemy(cs, req.target_id, require_alive=True)
        if not target:
            raise HTTPException(status_code=400, detail="ไม่พบศัตรูที่ยังมีชีวิต")
        comp_attacks = comp.get("attacks") if isinstance(comp.get("attacks"), list) else []
        primary_attack = (
            comp_attacks[0]
            if (comp_attacks and isinstance(comp_attacks[0], dict))
            else {"name": "Strike", "attack_bonus": 3, "damage": "1d6+1", "damage_type": "bludgeoning"}
        )
        num_atks = max(1, int(comp.get("extra_attacks", 1) or 1))
        results: List[Dict[str, Any]] = []
        msgs: List[str] = []
        _require_range(cs, comp, target, primary_attack)
        for _ in range(num_atks):
            if int((target.get("hp") or {}).get("current", 0) or 0) <= 0:
                alt = _find_enemy(cs, None, require_alive=True)
                if not alt:
                    break
                if not combat_manager.approach_for_attack(cs, comp, alt, primary_attack):
                    break
                target = alt
            atk_res = combat_manager.resolve_attack(comp, target, attack=primary_attack, combat_state=cs)
            results.append(atk_res)
            msgs.append(format_combat_event_th(atk_res)[0])
            bp = combat_manager.check_and_trigger_boss_phase(target, cs)
            if bp and (bp.get("narration") or bp.get("message_th")):
                msgs.append(str(bp.get("narration") or bp.get("message_th")))
        actions_used[cid] = 1
        last_roll_dto = _extract_last_roll(results)
        msg_th = " · ".join(m for m in msgs if m) or f"{comp_name} โจมตีแล้ว"
        outcome = combat_manager.check_combat_end(cs, world)
        if outcome == "player_victory":
            return _finalize_victory(char_name, player, world, cs, last_message_th=msg_th, last_roll=last_roll_dto)

    elif action_type == "heal":
        cls_key = state_manager.companion_class_key(comp)
        if cls_key not in ("cleric", "bard", "paladin", "druid", "ranger"):
            raise HTTPException(status_code=400, detail=f"{comp_name} ({cls_key.title()}) ไม่มีสกิลรักษาในสนามรบ")
        lvl = max(1, int(comp.get("level", 1) or 1))
        max_heals = 1 + lvl // 3
        heals_used = cs.setdefault("companion_heals_used", {})
        if int(heals_used.get(cid, 0) or 0) >= max_heals:
            raise HTTPException(status_code=400, detail="โควตารักษาของสหายหมดแล้วในไฟต์นี้")

        candidates = [player_c] + [c for c in (cs.get("companions") or []) if isinstance(c, dict)]
        if req.target_id is not None:
            target_ally = _require_ally(cs, req.target_id)
        else:
            target_ally = min(
                candidates,
                key=lambda c: int((c.get("hp") or {}).get("current", 0) or 0) / max(1, int((c.get("hp") or {}).get("max", 1) or 1)),
            )
        stats = comp.get("stats") if isinstance(comp.get("stats"), dict) else {}
        cast_stat = "CHA" if cls_key in ("bard", "paladin") else "WIS"
        mod = max(0, state_manager.get_modifier(int(stats.get(cast_stat, 10) or 10)))
        healed = max(1, state_manager._roll_dice("1d8") + mod)
        healed = state_manager.restore_combat_hp(target_ally, healed, cs)
        thp = target_ally["hp"]
        heals_used[cid] = int(heals_used.get(cid, 0) or 0) + 1
        actions_used[cid] = 1
        t_name = str(target_ally.get("name") or "พันธมิตร")
        msg_th = f"{comp_name} รักษา {t_name} ฟื้นฟู {healed} HP (เหลือ {thp['current']}/{thp['max']})"

    elif action_type == "defend":
        conds = comp.setdefault("active_conditions", [])
        if not any((c.get("condition") if isinstance(c, dict) else c) == "dodging" for c in conds):
            conds.append({"condition": "dodging", "duration": 1})
        actions_used[cid] = 1
        msg_th = f"{comp_name} ตั้งท่าป้องกัน (Dodge) — ศัตรูโจมตีเสียเปรียบ 1 รอบ"

    elif action_type == "class_skill":
        cls_key = state_manager.companion_class_key(comp)
        skill = state_manager.get_companion_class_skill(cls_key)
        skills_used = cs.setdefault("companion_skills_used", {})
        max_uses = int(skill.get("max_uses", 1) or 1)
        if int(skills_used.get(cid, 0) or 0) >= max_uses:
            raise HTTPException(status_code=400, detail=f"ใช้ {skill['name']} ครบโควตาในไฟต์นี้แล้ว")

        effect_kind = str(skill.get("effect_kind") or "self_heal")
        sk_name = str(skill.get("name") or "Class Skill")
        lvl = max(1, int(comp.get("level", 1) or 1))
        stats = comp.get("stats") if isinstance(comp.get("stats"), dict) else {}
        prof = int(comp.get("proficiency_bonus") or (4 if lvl >= 9 else (3 if lvl >= 5 else 2)))

        if effect_kind == "self_heal":
            healed = max(1, state_manager._roll_dice("1d10") + lvl)
            healed = state_manager.restore_combat_hp(comp, healed, cs)
            chp = comp["hp"]
            max_hp = chp["max"]
            skills_used[cid] = int(skills_used.get(cid, 0) or 0) + 1
            actions_used[cid] = 1
            msg_th = f"{comp_name} ใช้ {sk_name} ฟื้นฟู {healed} HP (เหลือ {chp['current']}/{max_hp})"

        elif effect_kind == "power_attack":
            target = _find_enemy(cs, req.target_id, require_alive=True)
            if not target:
                raise HTTPException(status_code=400, detail="ไม่พบศัตรูที่ยังมีชีวิต")
            base_atks = comp.get("attacks") if isinstance(comp.get("attacks"), list) else []
            atk = copy.deepcopy(base_atks[0]) if (base_atks and isinstance(base_atks[0], dict)) else {
                "name": sk_name,
                "attack_bonus": prof + max(0, state_manager.get_modifier(int(stats.get("STR", 10) or 10))),
                "damage": "1d6+2",
                "damage_type": "slashing",
            }
            atk["name"] = sk_name
            if skill.get("attack_bonus_extra"):
                atk["attack_bonus"] = int(atk.get("attack_bonus", 0) or 0) + int(skill["attack_bonus_extra"])
            _require_range(cs, comp, target, atk)
            added_vow = False
            comp_conds = comp.setdefault("active_conditions", [])
            if skill.get("advantage") and not any(
                (c.get("condition") if isinstance(c, dict) else c) == "vow_of_enmity" for c in comp_conds
            ):
                comp_conds.append({"condition": "vow_of_enmity", "duration": 1})
                added_vow = True
            try:
                atk_res = combat_manager.resolve_attack(comp, target, attack=atk, combat_state=cs)
            finally:
                if added_vow:
                    comp["active_conditions"] = [
                        c for c in comp.get("active_conditions", [])
                        if (c.get("condition") if isinstance(c, dict) else c) != "vow_of_enmity"
                    ]
            bonus_note = ""
            if atk_res.get("hit") and skill.get("bonus_damage"):
                b_dmg = max(1, state_manager._roll_dice(str(skill["bonus_damage"])))
                thp = target.setdefault("hp", {"current": 10, "max": 10})
                b_dmg = state_manager._apply_damage_to_target(target, b_dmg, str(skill.get("bonus_damage_type") or ""))
                atk_res["target_downed"] = thp["current"] <= 0
                atk_res["damage"] = int(atk_res.get("damage", 0) or 0) + b_dmg
                atk_res["target_hp_after"] = thp["current"]
                b_type = str(skill.get("bonus_damage_type") or "")
                bonus_note = f" (ดาเมจเสริม +{b_dmg}{f' {b_type}' if b_type else ''})"
            msgs = [format_combat_event_th(atk_res)[0] + bonus_note]
            bp = combat_manager.check_and_trigger_boss_phase(target, cs)
            if bp and (bp.get("narration") or bp.get("message_th")):
                msgs.append(str(bp.get("narration") or bp.get("message_th")))
            skills_used[cid] = int(skills_used.get(cid, 0) or 0) + 1
            actions_used[cid] = 1
            last_roll_dto = _extract_last_roll([atk_res])
            msg_th = " · ".join(m for m in msgs if m)
            outcome = combat_manager.check_combat_end(cs, world)
            if outcome == "player_victory":
                return _finalize_victory(char_name, player, world, cs, last_message_th=msg_th, last_roll=last_roll_dto)

        elif effect_kind == "spell_bolt":
            target = _find_enemy(cs, req.target_id, require_alive=True)
            if not target:
                raise HTTPException(status_code=400, detail="ไม่พบศัตรูที่ยังมีชีวิต")
            cast_stat = str(skill.get("cast_stat") or "INT")
            cast_mod = max(0, state_manager.get_modifier(int(stats.get(cast_stat, 10) or 10)))
            base_dmg = str(skill.get("damage") or "1d8")
            dmg_formula = f"{base_dmg}+{cast_mod}" if cast_mod > 0 else base_dmg
            atk = {
                "name": sk_name,
                "attack_bonus": prof + cast_mod,
                "damage": dmg_formula,
                "damage_type": str(skill.get("damage_type") or "force"),
                "applies_condition": skill.get("applies_condition"),
                "ranged": True,
                "spell": True,
            }
            atk_res = combat_manager.resolve_attack(comp, target, attack=atk, combat_state=cs)
            msgs = [format_combat_event_th(atk_res)[0]]
            bp = combat_manager.check_and_trigger_boss_phase(target, cs)
            if bp and (bp.get("narration") or bp.get("message_th")):
                msgs.append(str(bp.get("narration") or bp.get("message_th")))
            skills_used[cid] = int(skills_used.get(cid, 0) or 0) + 1
            actions_used[cid] = 1
            last_roll_dto = _extract_last_roll([atk_res])
            msg_th = " · ".join(m for m in msgs if m)
            outcome = combat_manager.check_combat_end(cs, world)
            if outcome == "player_victory":
                return _finalize_victory(char_name, player, world, cs, last_message_th=msg_th, last_roll=last_roll_dto)

        elif effect_kind == "flurry":
            target = _find_enemy(cs, req.target_id, require_alive=True)
            if not target:
                raise HTTPException(status_code=400, detail="ไม่พบศัตรูที่ยังมีชีวิต")
            dex_mod = max(0, state_manager.get_modifier(int(stats.get("DEX", 10) or 10)))
            base_atks = comp.get("attacks") if isinstance(comp.get("attacks"), list) else []
            flurry_atk = copy.deepcopy(base_atks[0]) if (base_atks and isinstance(base_atks[0], dict)) else {
                "name": "Unarmed Strike",
                "attack_bonus": prof + dex_mod,
                "damage": f"1d6+{dex_mod}" if dex_mod > 0 else "1d6",
                "damage_type": "bludgeoning",
            }
            flurry_atk["ranged"] = False
            _require_range(cs, comp, target, flurry_atk)
            results = []
            msgs = []
            for _ in range(2):
                if int((target.get("hp") or {}).get("current", 0) or 0) <= 0:
                    alt = _find_enemy(cs, None, require_alive=True)
                    if not alt:
                        break
                    if not combat_manager.approach_for_attack(cs, comp, alt, flurry_atk):
                        break
                    target = alt
                atk_res = combat_manager.resolve_attack(comp, target, attack=flurry_atk, combat_state=cs)
                results.append(atk_res)
                msgs.append(format_combat_event_th(atk_res)[0])
                bp = combat_manager.check_and_trigger_boss_phase(target, cs)
                if bp and (bp.get("narration") or bp.get("message_th")):
                    msgs.append(str(bp.get("narration") or bp.get("message_th")))
            skills_used[cid] = int(skills_used.get(cid, 0) or 0) + 1
            actions_used[cid] = 1
            last_roll_dto = _extract_last_roll(results)
            msg_th = " · ".join(m for m in msgs if m)
            outcome = combat_manager.check_combat_end(cs, world)
            if outcome == "player_victory":
                return _finalize_victory(char_name, player, world, cs, last_message_th=msg_th, last_roll=last_roll_dto)

        else:
            raise HTTPException(status_code=400, detail="รูปแบบสกิลสหายไม่ถูกต้อง")

    elif action_type == "revive_player":
        p_hp = player_c.setdefault("hp", {"current": 0, "max": 10})
        if int(p_hp.get("current", 0) or 0) > 0:
            raise HTTPException(status_code=400, detail="ผู้เล่นยังมีสติอยู่ ไม่จำเป็นต้องพยุงฟื้นสติ")
        p_max = max(1, int(p_hp.get("max", 10) or 10))
        player_name = str(player_c.get("name") or char_name)
        inv = player.setdefault("inventory", [])
        pot_entry = next(
            (e for e in inv if isinstance(e, dict) and str(e.get("item_id") or "") == "healing_potion" and int(e.get("quantity", 1) or 0) > 0),
            None,
        )
        if req.revive_method == "potion" and pot_entry is None:
            raise HTTPException(status_code=400, detail="ไม่มียาฟื้นฟู")
        if pot_entry is not None and req.revive_method != "help":
            new_qty = int(pot_entry.get("quantity", 1) or 1) - 1
            if new_qty <= 0:
                inv.remove(pot_entry)
            else:
                pot_entry["quantity"] = new_qty
            healed = max(2, state_manager._roll_dice("2d4+2"))
            p_hp["current"] = min(p_max, healed)
            msg_th = f"{comp_name} ป้อน Healing Potion ปลุก {player_name} ฟื้นคืนสติ (+{p_hp['current']} HP)!"
        else:
            p_hp["current"] = 1
            msg_th = f"{comp_name} รีบเข้ามาพยุง {player_name} ฟื้นคืนสติ (1 HP)!"
        player_c["death_saves"] = {"success": 0, "fail": 0}
        player_c["status"] = "normal"
        cs["player_stabilized"] = False
        _sync_combat_to_player(player, cs)
        actions_used[cid] = 1

    else:
        raise HTTPException(status_code=400, detail="รูปแบบคำสั่งสหายไม่ถูกต้อง (attack / heal / defend / class_skill / revive_player)")

    _persist_combat_session(char_name, player, world)
    return CombatActionResponse(
        ok=True,
        message_th=msg_th,
        combat_ended=False,
        outcome=None,
        combat=serialize_combat_state(char_name, player, world),
        last_roll=last_roll_dto,
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/end-turn", response_model=CombatActionResponse)
def end_combat_turn() -> CombatActionResponse:
    char_name, player, world = _require_session()
    cs = _require_active_combat(world)
    player_c = _rebind_player_combatant(player, cs)

    if player_c["hp"]["current"] <= 0:
        raise HTTPException(status_code=400, detail="กรุณาทอย Death Save")
    res_round = combat_manager.resolve_round(cs, world_state=world, manual_death_save=True)
    round_summary = serialize_round_summary(res_round)
    outcome = res_round.get("combat_outcome")

    if outcome == "player_victory":
        return _finalize_victory(char_name, player, world, cs, last_message_th=round_summary.paragraph)
    if outcome == "player_defeat":
        return _finalize_defeat(char_name, player, world, cs, player_c, last_message_th=round_summary.paragraph)

    if int((player_c.get("hp") or {}).get("current", 0) or 0) <= 0:
        cs["_player_was_downed"] = True

    cs["last_round_summary"] = round_summary.model_dump()
    _persist_combat_session(char_name, player, world)
    return CombatActionResponse(
        ok=True,
        message_th=round_summary.paragraph,
        combat_ended=False,
        outcome=None,
        combat=serialize_combat_state(char_name, player, world),
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/death-save", response_model=CombatActionResponse)
def roll_death_save() -> CombatActionResponse:
    """D10: Dedicated Death Save endpoint calling state_manager.resolve_death_save() directly."""
    char_name, player, world = _require_session()
    cs = _require_active_combat(world)
    player_c = _rebind_player_combatant(player, cs)

    if int((player_c.get("hp") or {}).get("current", 0) or 0) > 0:
        raise HTTPException(status_code=400, detail="ตัวละครยังมี HP มากกว่า 0 ไม่ต้องทอย Death Save")

    cs["_player_was_downed"] = True

    # If already stabilized earlier, advance companion + enemy turns or end combat to avoid soft-lock
    if cs.get("player_stabilized"):
        living_companions = [
            c for c in (cs.get("companions") or [])
            if isinstance(c, dict) and int((c.get("hp") or {}).get("current", 0) or 0) > 0
        ]
        if not living_companions:
            return _finalize_defeat(
                char_name,
                player,
                world,
                cs,
                player_c,
                last_message_th="อาการเสถียรแล้ว แต่ไม่มีพันธมิตรเหลือช่วยต่อสู้",
            )
        _, outcome = _advance_death_save_round(cs, world, player_c)
        round_para = str((cs.get("last_round_summary") or {}).get("paragraph") or "")
        msg_th = f"ผ่านรอบขณะอาการเสถียรแล้ว · {round_para}" if round_para else "ผ่านรอบขณะอาการเสถียรแล้ว"
        if outcome == "player_victory":
            return _finalize_victory(char_name, player, world, cs, last_message_th=msg_th)
        _persist_combat_session(char_name, player, world)
        return CombatActionResponse(
            ok=True,
            message_th=msg_th,
            combat_ended=False,
            combat=serialize_combat_state(char_name, player, world),
            state=serialize_scene_state(char_name, player, world),
        )

    ds_res = state_manager.resolve_death_save(player_c)
    ds_dto = serialize_death_save_roll(ds_res)
    cs["last_death_save"] = ds_dto.model_dump()

    # Case 1: 3 fails -> non-permanent defeat outcome (D1)
    if ds_res.get("exhausted"):
        return _finalize_defeat(
            char_name,
            player,
            world,
            cs,
            player_c,
            last_message_th=ds_dto.message_th,
            death_save_roll=ds_dto,
        )

    # Case 2: Nat 20 -> revived at 1 HP immediately!
    if ds_res.get("critical"):
        cs["player_stabilized"] = False
        cs["actions_used"] = 0
        cs["bonus_actions_used"] = 0
        cs["extra_actions_granted"] = 0
        cs["companion_actions_used"] = {}
        cs["companion_movement_used_ft"] = {}
        cs["round"] = int(cs.get("round", 1) or 1) + 1
        _persist_combat_session(char_name, player, world)
        return CombatActionResponse(
            ok=True,
            message_th=ds_dto.message_th,
            combat_ended=False,
            death_save_roll=ds_dto,
            combat=serialize_combat_state(char_name, player, world),
            state=serialize_scene_state(char_name, player, world),
        )

    # Case 3: 3 successes -> stabilized (HP stays 0)
    if ds_res.get("stabilized"):
        cs["player_stabilized"] = True

    # Advance living companions (skipping manually commanded ones) + enemies against living companions
    _, outcome = _advance_death_save_round(cs, world, player_c)
    if outcome == "player_victory":
        return _finalize_victory(char_name, player, world, cs, last_message_th=ds_dto.message_th)

    _persist_combat_session(char_name, player, world)
    return CombatActionResponse(
        ok=True,
        message_th=ds_dto.message_th,
        combat_ended=False,
        death_save_roll=ds_dto,
        combat=serialize_combat_state(char_name, player, world),
        state=serialize_scene_state(char_name, player, world),
    )
