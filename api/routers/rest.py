"""
api/routers/rest.py — Phase 5 Rest preview, Short Rest, and Long Rest (/rest).
Enforces D3 (deterministic preview_rest_time & ambush rates matching ui/dialogs.py).
"""

import random

from fastapi import APIRouter, HTTPException

import combat_manager
import dungeon_manager
import state_manager
from api.routers.scene import _require_session
from api.schemas import RestActionResponse, RestPreviewDTO
from api.serializers import (
    LONG_REST_AMBUSH_PCT,
    SHORT_REST_AMBUSH_PCT,
    serialize_rest_preview,
    serialize_scene_state,
)

router = APIRouter(prefix="/api/rest", tags=["rest"])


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


def _maybe_trigger_ambush(current_room, world, player, chance: float, check_town: bool) -> str | None:
    cleared = set(world.get("cleared_rooms") or [])
    if check_town:
        is_unsafe = bool(
            current_room
            and (not current_room.get("is_safe"))
            and (current_room.get("type") != "town")
            and (current_room.get("id") not in cleared)
        )
    else:
        is_unsafe = bool(
            current_room
            and (not current_room.get("is_safe"))
            and (current_room.get("id") not in cleared)
        )
    enc_table = current_room.get("encounter_table", ["wolf"]) if current_room else ["wolf"]
    if is_unsafe and random.random() < chance and enc_table:
        ambush_enemy = random.choice(enc_table)
        combat_manager.start_combat([ambush_enemy], player, world)
        return str(ambush_enemy).replace("_", " ").title()
    return None


@router.get("/preview", response_model=RestPreviewDTO)
def get_rest_preview() -> RestPreviewDTO:
    char_name, player, world = _require_session()
    return serialize_rest_preview(char_name, player, world)


@router.post("/short", response_model=RestActionResponse)
def take_short_rest() -> RestActionResponse:
    char_name, player, world = _require_session()
    if isinstance(world.get("combat_state"), dict) and world["combat_state"].get("status") == "active":
        raise HTTPException(status_code=400, detail="ไม่สามารถพักผ่อนได้ขณะต่อสู้")

    room = dungeon_manager.get_current_room(world)
    enemy_name = _maybe_trigger_ambush(room, world, player, chance=SHORT_REST_AMBUSH_PCT / 100.0, check_town=True)
    if enemy_name:
        msg_th = f"ถูกซุ่มโจมตีระหว่างพักสั้น! {enemy_name} พุ่งเข้าจู่โจม!"
        world.setdefault("narrative_log", []).append({"role": "assistant", "content": msg_th})
        _persist(char_name, player, world)
        return RestActionResponse(
            ok=True,
            message_th=msg_th,
            ambushed=True,
            preview=serialize_rest_preview(char_name, player, world),
            state=serialize_scene_state(char_name, player, world),
        )

    state_manager.perform_short_rest(player, world)
    msg_th = "พักสั้นเสร็จสิ้น ฟื้นฟูพลังชีวิตและรีชาร์จความสามารถแล้ว"
    world.setdefault("narrative_log", []).append({"role": "assistant", "content": msg_th})
    _persist(char_name, player, world)
    return RestActionResponse(
        ok=True,
        message_th=msg_th,
        ambushed=False,
        preview=serialize_rest_preview(char_name, player, world),
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/long", response_model=RestActionResponse)
def take_long_rest() -> RestActionResponse:
    char_name, player, world = _require_session()
    if isinstance(world.get("combat_state"), dict) and world["combat_state"].get("status") == "active":
        raise HTTPException(status_code=400, detail="ไม่สามารถพักผ่อนได้ขณะต่อสู้")

    room = dungeon_manager.get_current_room(world)
    enemy_name = _maybe_trigger_ambush(room, world, player, chance=LONG_REST_AMBUSH_PCT / 100.0, check_town=False)
    if enemy_name:
        msg_th = f"ถูกซุ่มโจมตีกลางดึก! {enemy_name} บุกเข้าโจมตีแคมป์ของคุณ!"
        world.setdefault("narrative_log", []).append({"role": "assistant", "content": msg_th})
        _persist(char_name, player, world)
        return RestActionResponse(
            ok=True,
            message_th=msg_th,
            ambushed=True,
            preview=serialize_rest_preview(char_name, player, world),
            state=serialize_scene_state(char_name, player, world),
        )

    state_manager.long_rest(world, player)
    day = int((world.get("game_time") or {}).get("day", 1) or 1)
    msg_th = f"พักยาวเสร็จสิ้น ฟื้นฟูเต็มที่แล้ว · เช้าวันที่ {day}"
    world.setdefault("narrative_log", []).append({"role": "assistant", "content": msg_th})
    _persist(char_name, player, world)
    return RestActionResponse(
        ok=True,
        message_th=msg_th,
        ambushed=False,
        preview=serialize_rest_preview(char_name, player, world),
        state=serialize_scene_state(char_name, player, world),
    )
