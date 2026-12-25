"""
api/routers/prison.py — Phase 6 Prison / Captivity (D9) & Wanted Guards routes (/prison).

Rules enforced:
- D9: NO pay_bounty inside the cell (crime_cell mode). Players must serve time or attempt lockpick escape.
- D10: Crime cell lockpick escape is direct roll result (no RollModal reroll).
  Combat defeat captivity escape (DEX DC 15) supports Heroic Inspiration reroll.
- Zero Streamlit / ui/ imports.
"""

from typing import Optional

from fastapi import APIRouter, HTTPException

import dungeon_manager
import state_manager
from api.routers.scene import _require_session
from api.schemas import PrisonActionResponse, PrisonRollResultDTO, PrisonStateDTO
from api.serializers import format_gsc, serialize_prison_state, serialize_scene_state

router = APIRouter(prefix="/api/prison", tags=["prison"])


def _persist(char_name: str, player, world) -> None:
    cs = world.get("combat_state")
    player_c = cs.get("player_combatant") if isinstance(cs, dict) else None
    saved_ref = player_c.pop("_player_state", None) if isinstance(player_c, dict) else None
    try:
        state_manager.save_world(char_name, world)
        state_manager.save_character(char_name, player)
    finally:
        if isinstance(player_c, dict) and saved_ref is not None:
            player_c["_player_state"] = saved_ref


def _clear_stale_suggestions(world) -> None:
    world["action_suggestions"] = []
    world["suggestions_status"] = "missing"


def _append_log(world, content: str) -> None:
    world.setdefault("narrative_log", []).append({
        "role": "assistant",
        "content": content,
    })


@router.get("", response_model=PrisonStateDTO)
def get_prison_state() -> PrisonStateDTO:
    char_name, player, world = _require_session()
    return serialize_prison_state(char_name, player, world)


@router.post("/serve", response_model=PrisonActionResponse)
def serve_prison_sentence() -> PrisonActionResponse:
    char_name, player, world = _require_session()
    current = serialize_prison_state(char_name, player, world)
    if current.mode != "crime_cell":
        raise HTTPException(status_code=400, detail="ตัวละครไม่ได้ถูกคุมขังจากคดีอาญา")

    res = state_manager.serve_prison_time(player, world_state=world)
    days_served = int(res.get("days_served", 1) or 1)
    fine_paid = int(res.get("fine_paid", 0) or 0)
    returned = int(res.get("items_returned_count", 0) or 0)
    forfeited = int(res.get("stolen_forfeited_count", 0) or 0)

    msg = f"คุณชดใช้โทษครบ {days_served} วัน"
    if fine_paid > 0:
        msg += f" · ชำระค่าปรับ {format_gsc(fine_paid, 0, 0)}"
    msg += f" · ได้รับทรัพย์สินคืน {returned} ชิ้น"
    if forfeited > 0:
        msg += f" · ถูกริบของที่ขโมย {forfeited} ชิ้น"
    msg += " และถูกปล่อยตัวกลับสู่เมือง"

    _clear_stale_suggestions(world)
    _append_log(world, msg)
    _persist(char_name, player, world)

    prison_dto = serialize_prison_state(char_name, player, world)
    scene_dto = serialize_scene_state(char_name, player, world)
    return PrisonActionResponse(
        ok=True,
        action="serve",
        freed=True,
        imprisoned=False,
        message_th=msg,
        roll=None,
        prison=prison_dto,
        state=scene_dto,
    )


@router.post("/lockpick", response_model=PrisonActionResponse)
def attempt_lockpick() -> PrisonActionResponse:
    char_name, player, world = _require_session()
    current = serialize_prison_state(char_name, player, world)
    if current.mode != "crime_cell":
        raise HTTPException(status_code=400, detail="ตัวละครไม่ได้ถูกคุมขังในห้องขัง")

    res = state_manager.attempt_lockpick_escape(player, world_state=world)
    success = bool(res.get("success"))
    step = str(res.get("step") or "")

    roll_dto: Optional[PrisonRollResultDTO] = None
    if res.get("roll") is not None:
        raw_roll = int(res.get("roll", 0) or 0)
        total = int(res.get("total", raw_roll) or raw_roll)
        dc = int(res.get("dc", 14) or 14)
        label_th = (
            "สะเดาะกุญแจ (Sleight of Hand)"
            if step == "lockpick"
            else "ลอบหนีผ่านยาม (Stealth)"
        )
        roll_dto = PrisonRollResultDTO(
            label_th=label_th,
            step=step,
            raw_roll=raw_roll,
            modifier=total - raw_roll,
            total=total,
            dc=dc,
            success=success,
            critical=(raw_roll == 20),
            fumble=(raw_roll == 1),
        )

    if success:
        recovered = int(res.get("recovered_count", 0) or 0)
        msg = (
            f"สะเดาะกุญแจ (DC 14) และลอบผ่านยาม (DC 13) สำเร็จ! "
            f"ชิงทรัพย์สินคืนได้ทั้งหมด {recovered} ชิ้นและหลบหนีออกมาได้"
        )
        _clear_stale_suggestions(world)
        _append_log(world, msg)
    elif step == "lockpick":
        days_left = int(res.get("prison_days_left", player.get("prison_days_left", 1)) or 1)
        msg = (
            f"สะเดาะกุญแจไม่สำเร็จ (ได้ {roll_dto.total if roll_dto else '-'} vs DC 14) "
            f"เสียงดังทำให้ผู้คุมเพิ่มโทษอีก 1 วัน (เหลือ {days_left} วัน)"
        )
    else:
        days_left = int(res.get("prison_days_left", player.get("prison_days_left", 1)) or 1)
        msg = (
            f"ไขกุญแจออกได้แต่ลอบผ่านยามไม่พ้น (ได้ {roll_dto.total if roll_dto else '-'} vs DC 13) "
            f"ถูกจับกลับเข้าห้องขังและเพิ่มโทษอีก 1 วัน (เหลือ {days_left} วัน)"
        )

    _persist(char_name, player, world)
    prison_dto = serialize_prison_state(char_name, player, world)
    scene_dto = serialize_scene_state(char_name, player, world)
    return PrisonActionResponse(
        ok=True,
        action="lockpick",
        freed=success,
        imprisoned=False,
        message_th=msg,
        roll=roll_dto,
        prison=prison_dto,
        state=scene_dto,
    )


@router.post("/escape", response_model=PrisonActionResponse)
def attempt_combat_captive_escape() -> PrisonActionResponse:
    char_name, player, world = _require_session()
    current = serialize_prison_state(char_name, player, world)
    if current.mode != "combat_captive":
        raise HTTPException(status_code=400, detail="ตัวละครไม่ได้อยู่ในสถานะถูกจับเป็นเชลยจากการต่อสู้")

    esc_res = state_manager.resolve_check("DEX", "hard", player)
    time_res = dungeon_manager.advance_time(world, steps=1, character_state=player)
    if isinstance(time_res, dict) and time_res.get("period_changed"):
        state_manager.handle_period_change(world, player)

    raw_roll = int(esc_res.get("roll", 0) or 0)
    total = int(esc_res.get("total", raw_roll) or raw_roll)
    dc = int(esc_res.get("dc", 15) or 15)
    modifier = total - raw_roll
    success = bool(esc_res.get("success"))

    if success:
        player["status"] = "normal"
        safe_room = dungeon_manager.find_nearest_visited_safe_room(world)
        world["current_location"] = safe_room
        world.pop("pending_escape_reroll", None)
        _clear_stale_suggestions(world)
        msg = "คุณหลบหนีจากการถูกจับกุมสำเร็จ และย้อนกลับไปยังจุดปลอดภัยล่าสุด!"
        _append_log(world, msg)
    else:
        if state_manager.get_inspiration(player) > 0:
            world["pending_escape_reroll"] = {
                "stat": "DEX",
                "difficulty": "hard",
                "dc": dc,
                "modifier": int(esc_res.get("modifier", 0) or 0),
                "proficiency": int(esc_res.get("proficiency", 0) or 0),
                "bonus": int(esc_res.get("bonus", 0) or 0),
                "original_roll": raw_roll,
                "original_total": total,
                "skill": None,
                "kind": "escape",
            }
            msg = (
                f"หลบหนีไม่สำเร็จ (ได้ {total} vs DC {dc}) — "
                "สามารถใช้แต้มแรงบันดาลใจ (Heroic Inspiration) เพื่อทอยซ้ำได้"
            )
        else:
            world.pop("pending_escape_reroll", None)
            msg = f"หลบหนีไม่สำเร็จ (ได้ {total} vs DC {dc}) · เวลาผ่านไป 1 ช่วง"

    _persist(char_name, player, world)
    roll_dto = PrisonRollResultDTO(
        label_th="หลบหนี (DEX)",
        step="escape",
        raw_roll=raw_roll,
        modifier=modifier,
        total=total,
        dc=dc,
        success=success,
        critical=(raw_roll == 20),
        fumble=(raw_roll == 1),
    )
    prison_dto = serialize_prison_state(char_name, player, world)
    scene_dto = serialize_scene_state(char_name, player, world)
    return PrisonActionResponse(
        ok=True,
        action="escape",
        freed=success,
        imprisoned=False,
        message_th=msg,
        roll=roll_dto,
        prison=prison_dto,
        state=scene_dto,
    )


@router.post("/escape/reroll", response_model=PrisonActionResponse)
def reroll_combat_captive_escape() -> PrisonActionResponse:
    char_name, player, world = _require_session()
    current = serialize_prison_state(char_name, player, world)
    if current.mode != "combat_captive":
        raise HTTPException(status_code=400, detail="ตัวละครไม่ได้อยู่ในสถานะถูกจับเป็นเชลยจากการต่อสู้")

    pending = world.get("pending_escape_reroll")
    if not isinstance(pending, dict):
        raise HTTPException(status_code=400, detail="ไม่มีผลการทอยหลบหนีที่รอทอยซ้ำ")
    if state_manager.get_inspiration(player) <= 0:
        raise HTTPException(status_code=400, detail="ไม่มีแต้มแรงบันดาลใจ (Heroic Inspiration) เพียงพอ")

    state_manager.spend_inspiration(player)
    reroll_die = int(state_manager._roll_d20())
    original_roll = int(pending.get("original_roll", 1) or 1)
    final_die = max(original_roll, reroll_die)
    mod = int(pending.get("modifier", 0) or 0)
    prof = int(pending.get("proficiency", 0) or 0)
    bonus = int(pending.get("bonus", 0) or 0)
    dc = int(pending.get("dc", 15) or 15)
    total_mod = mod + prof + bonus
    new_total = final_die + total_mod
    is_crit = (final_die == 20)
    is_fumble = (final_die == 1)
    success = True if is_crit else (False if is_fumble else (new_total >= dc))

    world.pop("pending_escape_reroll", None)
    if success:
        player["status"] = "normal"
        safe_room = dungeon_manager.find_nearest_visited_safe_room(world)
        world["current_location"] = safe_room
        _clear_stale_suggestions(world)
        msg = (
            f"ใช้แรงบันดาลใจทอยซ้ำได้ {reroll_die} (เลือกค่าสูงสุด {final_die} · รวม {new_total} vs DC {dc}) — "
            "หลบหนีสำเร็จ!"
        )
        _append_log(world, msg)
    else:
        msg = (
            f"ใช้แรงบันดาลใจทอยซ้ำได้ {reroll_die} (เลือกค่าสูงสุด {final_die} · รวม {new_total} vs DC {dc}) — "
            "ยังไม่สามารถหลบหนีได้"
        )

    _persist(char_name, player, world)
    roll_dto = PrisonRollResultDTO(
        label_th="หลบหนีซ้ำด้วยแรงบันดาลใจ (DEX)",
        step="escape_reroll",
        raw_roll=final_die,
        modifier=total_mod,
        total=new_total,
        dc=dc,
        success=success,
        critical=is_crit,
        fumble=is_fumble,
        reroll_die=reroll_die,
        final_die=final_die,
    )
    prison_dto = serialize_prison_state(char_name, player, world)
    scene_dto = serialize_scene_state(char_name, player, world)
    return PrisonActionResponse(
        ok=True,
        action="escape_reroll",
        freed=success,
        imprisoned=False,
        message_th=msg,
        roll=roll_dto,
        prison=prison_dto,
        state=scene_dto,
    )


@router.post("/guard-persuade", response_model=PrisonActionResponse)
def attempt_guard_persuade() -> PrisonActionResponse:
    char_name, player, world = _require_session()
    current = serialize_prison_state(char_name, player, world)
    if current.mode != "wanted_guards":
        raise HTTPException(status_code=400, detail="ไม่มีทหารยามกำลังติดตามจับกุมในขณะนี้")

    res = state_manager.attempt_guard_persuasion(player, world_state=world)
    raw_roll = int(res.get("roll", 0) or 0)
    total = int(res.get("total", raw_roll) or raw_roll)
    dc = int(res.get("dc", 15) or 15)
    success = bool(res.get("success"))
    arrested = bool(res.get("arrested"))

    if success:
        msg = f"เจรจาสำเร็จ! (ได้ {total} vs DC {dc}) ทหารยามยอมปล่อยตัวพร้อมตักเตือน"
    else:
        days = int(player.get("prison_days_left", 1) or 1)
        msg = (
            f"เจรจาล้มเหลว (ได้ {total} vs DC {dc})! "
            f"ทหารยามจับกุมและคุมขังคุณเป็นเวลา {days} วัน พร้อมริบของเข้าห้องหลักฐาน"
        )
        _clear_stale_suggestions(world)
        _append_log(world, msg)

    _persist(char_name, player, world)
    roll_dto = PrisonRollResultDTO(
        label_th="เจรจากับทหารยาม (Persuasion)",
        step="guard_persuade",
        raw_roll=raw_roll,
        modifier=total - raw_roll,
        total=total,
        dc=dc,
        success=success,
        critical=(raw_roll == 20),
        fumble=(raw_roll == 1),
    )
    prison_dto = serialize_prison_state(char_name, player, world)
    scene_dto = serialize_scene_state(char_name, player, world)
    return PrisonActionResponse(
        ok=True,
        action="guard_persuade",
        freed=False,
        imprisoned=arrested,
        message_th=msg,
        roll=roll_dto,
        prison=prison_dto,
        state=scene_dto,
    )


@router.post("/pay-bounty", response_model=PrisonActionResponse)
def pay_active_bounty() -> PrisonActionResponse:
    char_name, player, world = _require_session()
    crime_st = player.get("crime_state") if isinstance(player.get("crime_state"), dict) else {}
    # D9: strictly block paying bounty while inside a prison cell
    if player.get("status") == "captive" or bool(crime_st.get("imprisoned")) or bool(world.get("is_imprisoned")):
        raise HTTPException(
            status_code=400,
            detail="ไม่สามารถจ่ายค่าหัวได้ขณะอยู่ในห้องขัง ต้องชดใช้โทษหรือลองสะเดาะกุญแจหนี",
        )

    current = serialize_prison_state(char_name, player, world)
    if current.mode != "wanted_guards":
        raise HTTPException(status_code=400, detail="ไม่มีค่าหัวที่ต้องชำระในขณะนี้")

    bounty_before = int(player.get("bounty", 0) or 0)
    ok, raw_msg = state_manager.pay_bounty(player)
    if not ok:
        raise HTTPException(status_code=400, detail=raw_msg)

    msg = f"ชำระค่าหัว {format_gsc(bounty_before, 0, 0)} เรียบร้อยแล้ว สถานะหมายหัวถูกยกเลิก"
    _append_log(world, msg)
    _persist(char_name, player, world)

    prison_dto = serialize_prison_state(char_name, player, world)
    scene_dto = serialize_scene_state(char_name, player, world)
    return PrisonActionResponse(
        ok=True,
        action="pay_bounty",
        freed=True,
        imprisoned=False,
        message_th=msg,
        roll=None,
        prison=prison_dto,
        state=scene_dto,
    )
