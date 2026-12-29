"""
api/routers/npcs.py — Phase 5 NPC dialogue (/npc/:id) and Pickpocket (D2, D10).

Mandatory Rule:
All LLM narration MUST route through api/routers/scene.py -> api/llm_service.py.
"""

import copy

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from starlette.background import BackgroundTask

import state_manager
from api.routers.scene import _require_free_turn, _require_session, _stream_turn_events, _summarize_after_turn, _turn_transition
from api.schemas import (
    NpcPageStateDTO,
    NpcPartyActionResponse,
    NpcTalkRequest,
    PickpocketRequest,
    PickpocketResponse,
)
from api.serializers import (
    _item_display_name,
    _resolve_npc_dict,
    serialize_npc_detail,
    serialize_npc_page_state,
    serialize_scene_state,
)
import character_creator

router = APIRouter(prefix="/api/npcs", tags=["npcs"])


def _require_present(world, npc_id):
    from dungeon.calendar_events import present
    if not present(world, npc_id):
        raise HTTPException(409, "ตอนนี้ NPC ไม่ได้อยู่ที่นี่ ดูตารางเวลาในหน้าฉาก")


def _persist(char_name: str, player, world) -> None:
    cs = world.get("combat_state")
    player_c = cs.get("player_combatant") if isinstance(cs, dict) else None
    saved_ref = player_c.pop("_player_state", None) if isinstance(player_c, dict) else None
    try:
        state_manager.save_game_pair(char_name, player, world)
    finally:
        if isinstance(player_c, dict) and saved_ref is not None:
            player_c["_player_state"] = saved_ref


@router.get("/{npc_id}", response_model=NpcPageStateDTO)
def get_npc_page(npc_id: str) -> NpcPageStateDTO:
    char_name, player, world = _require_session()
    _require_present(world, npc_id)
    dto = serialize_npc_page_state(npc_id, char_name, player, world)
    if dto is None:
        raise HTTPException(status_code=404, detail=f"ไม่พบ NPC '{npc_id}'")
    return dto


@router.post("/{npc_id}/talk")
@_turn_transition
def talk_to_npc(npc_id: str, req: NpcTalkRequest) -> StreamingResponse:
    char_name, player, world = _require_session()
    _require_present(world, npc_id)
    npc_data = _resolve_npc_dict(npc_id, world)
    if npc_data is None:
        raise HTTPException(status_code=404, detail=f"ไม่พบ NPC '{npc_id}'")

    msg = (req.message or "").strip()
    if not msg:
        raise HTTPException(status_code=400, detail="กรุณาพิมพ์ข้อความที่จะพูดกับ NPC")

    npc_name = str(npc_data.get("name") or npc_id.replace("_", " ").title())
    framed_input = f"พูดคุยกับ {npc_name}: {msg}"
    _require_free_turn(world)
    # Direct dialogue brings the addressed resident into the current scene.
    scene = world.get("scene_npcs")
    if not isinstance(scene, list) or npc_id not in scene:
        world["scene_npcs"] = [*(scene if isinstance(scene, list) else []), npc_id]
    state_manager.confirm_pending_action(char_name, player, world, action_text=framed_input, save=True)
    return StreamingResponse(
        _stream_turn_events(char_name, player, world, user_input=framed_input,
                            pending=world["pending_narration"]),
        media_type="text/event-stream",
        background=BackgroundTask(_summarize_after_turn, char_name, player, world),
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/{npc_id}/pickpocket", response_model=PickpocketResponse)
def pickpocket_npc(npc_id: str, req: PickpocketRequest) -> PickpocketResponse:
    """D10: Rolls & mutates state immediately — returns roll card DTO (no RollModal reroll)."""
    char_name, player, world = _require_session()
    if isinstance(world.get("combat_state"), dict) and world["combat_state"].get("status") == "active":
        raise HTTPException(status_code=400, detail="ไม่สามารถล้วงกระเป๋าขณะต่อสู้ได้")

    _require_present(world, npc_id)
    npc_source = _resolve_npc_dict(npc_id, world)
    if npc_source is None:
        raise HTTPException(status_code=404, detail=f"ไม่พบ NPC '{npc_id}'")

    # Clone static NPC into world["generated_npcs"] so mutations persist per-save without polluting global catalog
    gen_npcs = world.setdefault("generated_npcs", {})
    if npc_id not in gen_npcs:
        gen_npcs[npc_id] = copy.deepcopy(npc_source)
    target_npc = gen_npcs[npc_id]

    item_id = str(req.item_id or "").strip()
    if not item_id:
        raise HTTPException(status_code=400, detail="กรุณาเลือกทองหรือไอเทมที่จะขโมย")

    if item_id == "gold":
        if int(target_npc.get("gold", 0) or 0) <= 0:
            raise HTTPException(status_code=400, detail="NPC นี้ไม่มีทองให้ขโมยแล้ว")
    else:
        has_it = any(
            isinstance(it, dict) and str(it.get("item_id")) == item_id and int(it.get("quantity", 1) or 0) > 0
            for it in (target_npc.get("inventory") or [])
        )
        if not has_it:
            raise HTTPException(status_code=400, detail="NPC นี้ไม่มีไอเทมที่เลือก")

    pp_res = state_manager.attempt_pickpocket(player, target_npc, item_id, world_state=world)
    raw_roll = int(pp_res.get("roll", 1) or 1)
    total = int(pp_res.get("total", raw_roll) or raw_roll)
    dc = int(pp_res.get("dc", 13) or 13)
    mod = total - raw_roll
    success = bool(pp_res.get("success", False))
    npc_name = str(target_npc.get("name") or npc_id)

    item_cat = character_creator._load_catalog("item_catalog.json")
    stolen_name = None
    if success:
        stolen_name = "ถุงทอง" if item_id == "gold" else _item_display_name(item_id, item_cat)
        msg_th = f"ล้วงกระเป๋า {npc_name} สำเร็จ! ได้รับ {stolen_name} (ทอย {raw_roll}{mod:+d} = {total} vs DC {dc})"
    else:
        from state.social import remember
        remember(world, npc_id, "theft")
        b_added = int(pp_res.get("bounty_added", 0) or 0)
        msg_th = f"ถูกจับได้ขณะล้วงกระเป๋า {npc_name}! ค่าหัวเพิ่ม +{b_added} G (รวม {int(pp_res.get('bounty', 0))} G)"

    world.setdefault("narrative_log", []).append({
        "role": "assistant",
        "content": msg_th,
    })
    _persist(char_name, player, world)

    updated_npc = serialize_npc_detail(npc_id, player, world)
    return PickpocketResponse(
        ok=True,
        success=success,
        roll=raw_roll,
        modifier=mod,
        total=total,
        dc=dc,
        critical=(raw_roll == 20),
        fumble=(raw_roll == 1),
        item_stolen_name=stolen_name,
        is_wanted=bool(pp_res.get("is_wanted", False)),
        bounty=int(pp_res.get("bounty", 0) or 0),
        bounty_added=int(pp_res.get("bounty_added", 0) or 0),
        guard_confrontation=bool(pp_res.get("guard_confrontation", False)),
        message_th=msg_th,
        npc=updated_npc,
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/{npc_id}/recruit", response_model=NpcPartyActionResponse)
def recruit_npc_to_party(npc_id: str) -> NpcPartyActionResponse:
    char_name, player, world = _require_session()
    if isinstance(world.get("combat_state"), dict) and world["combat_state"].get("status") == "active":
        raise HTTPException(status_code=400, detail="ไม่สามารถชวนเข้าปาร์ตี้ขณะต่อสู้ได้")

    _require_present(world, npc_id)
    npc_source = _resolve_npc_dict(npc_id, world)
    if npc_source is None:
        raise HTTPException(status_code=404, detail=f"ไม่พบ NPC '{npc_id}'")

    from state.companions import prepare_recruit
    comp_data = prepare_recruit(npc_id, npc_source)
    res = state_manager.recruit_companion(comp_data, world, player_level=int(player.get("level") or 1))
    status = res.get("status")
    if status == "party_full":
        raise HTTPException(
            status_code=400,
            detail=f"ปาร์ตี้เต็มแล้ว (สูงสุด {state_manager.MAX_PARTY_COMPANIONS} คน)",
        )

    state_manager.sync_companions_level(world, int(player.get("level") or 1))
    state_manager.get_party_bond_bonuses(world, player)
    _persist(char_name, player, world)
    npc_name = str(comp_data.get("name") or npc_id)
    msg_th = (
        f"{npc_name} อยู่ในปาร์ตี้แล้ว"
        if status == "already_in_party"
        else f"ชวน {npc_name} เข้าปาร์ตี้เรียบร้อยแล้ว"
    )
    updated_npc = serialize_npc_detail(npc_id, player, world)
    return NpcPartyActionResponse(
        ok=True,
        message_th=msg_th,
        npc=updated_npc,
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/{npc_id}/dismiss", response_model=NpcPartyActionResponse)
def dismiss_npc_from_party(npc_id: str) -> NpcPartyActionResponse:
    char_name, player, world = _require_session()
    try:
        state_manager.dismiss_companion(npc_id, world)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    state_manager.get_party_bond_bonuses(world, player)
    _persist(char_name, player, world)
    npc_source = _resolve_npc_dict(npc_id, world) or {}
    npc_name = str(npc_source.get("name") or npc_id)
    updated_npc = serialize_npc_detail(npc_id, player, world)
    return NpcPartyActionResponse(
        ok=True,
        message_th=f"ปลด {npc_name} ออกจากปาร์ตี้แล้ว",
        npc=updated_npc,
        state=serialize_scene_state(char_name, player, world),
    )
