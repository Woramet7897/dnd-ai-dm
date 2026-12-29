"""
api/routers/travel.py — Phase 5 Travel routes & room movement (/travel).
"""

from fastapi import APIRouter, HTTPException

import dungeon_manager
import state_manager
from api.activity import require_activity
from api.routers.scene import _require_session
from api.schemas import TravelMoveRequest, TravelMoveResponse, TravelStateDTO
from api.serializers import serialize_scene_state, serialize_travel_state

router = APIRouter(prefix="/api/travel", tags=["travel"])


def _persist(char_name: str, player, world) -> None:
    cs = world.get("combat_state")
    player_c = cs.get("player_combatant") if isinstance(cs, dict) else None
    saved_ref = player_c.pop("_player_state", None) if isinstance(player_c, dict) else None
    try:
        state_manager.save_game_pair(char_name, player, world)
    finally:
        if isinstance(player_c, dict) and saved_ref is not None:
            player_c["_player_state"] = saved_ref


@router.get("", response_model=TravelStateDTO)
def get_travel_state() -> TravelStateDTO:
    char_name, player, world = _require_session()
    return serialize_travel_state(char_name, player, world)


@router.post("/move", response_model=TravelMoveResponse)
def move_to_direction(req: TravelMoveRequest) -> TravelMoveResponse:
    char_name, player, world = _require_session()
    require_activity(player, world)

    from dungeon.calendar_events import day
    from dungeon.road import encounter, resolve
    departure_day = day(world)
    room_id = dungeon_manager.get_available_exits(world).get(req.direction)
    event = encounter(world, dungeon_manager._get_room(room_id, world)) if room_id else None
    if req.choice not in ("pass", "assist", "trade"):
        raise HTTPException(400, "ไม่พบตัวเลือกนี้")
    if (req.event_id or req.choice != "pass") and (not event or event["id"] != req.event_id):
        raise HTTPException(409, "เหตุการณ์เปลี่ยนไปแล้ว กรุณาเปิดแผนที่ใหม่")
    world.pop("last_trap_event", None)
    ok, msg, dest = dungeon_manager.move_player(req.direction, world, character_state=player)
    if not ok or not isinstance(dest, dict):
        raise HTTPException(status_code=400, detail=msg or "ไม่สามารถเดินทางไปยังทิศทางนั้นได้")

    result = resolve(world, player, event, req.choice, departure_day)
    dest_name = str(dest.get("name") or dest.get("id") or "")
    dest_desc = str(dest.get("description") or "").strip()
    trap_evt = world.get("last_trap_event")
    trap_msg = str(trap_evt.get("message_th")) if isinstance(trap_evt, dict) and trap_evt.get("message_th") else None
    # Clear stale scene_npcs & suggestions from the previous room/NPC conversation
    world.pop("scene_npcs", None)
    world["action_suggestions"] = []
    world["suggestions_status"] = "missing"
    log_txt = f"เดินทางมาถึง {dest_name}" + (f"\n\n{dest_desc}" if dest_desc else "")
    if result:
        log_txt += f"\n\n{result}"
    if trap_msg:
        log_txt += f"\n\n[กับดัก] {trap_msg}"
    world.setdefault("narrative_log", []).append({
        "role": "assistant",
        "content": log_txt,
    })
    _persist(char_name, player, world)

    combat_started = isinstance(world.get("combat_state"), dict) and world["combat_state"].get("status") == "active"
    return TravelMoveResponse(
        ok=True,
        message_th=(f"เดินทางถึง {dest_name} แล้ว · {trap_msg}" if trap_msg else f"เดินทางถึง {dest_name} แล้ว"),
        destination_name=dest_name,
        combat_started=combat_started,
        last_trap_message=trap_msg,
        travel=serialize_travel_state(char_name, player, world),
        state=serialize_scene_state(char_name, player, world),
    )
