"""
api/routers/town.py — Phase 5 Town Shops & Tavern Notice Board (/town).
Enforces §7 context gating, D12 mediation request button, and D13 rumor cards.
"""

from fastapi import APIRouter, HTTPException

import character_creator
import dungeon_manager
import state_manager
from api import llm_service
from api.activity import require_activity
from api.routers.scene import _require_session
from api.schemas import TownActionResponse, TownHaggleRequest, TownShopTradeRequest, TownStateDTO
from api.serializers import (
    _item_display_name,
    compute_room_service_flags,
    serialize_scene_state,
    serialize_town_state,
)

router = APIRouter(prefix="/api/town", tags=["town"])


def _persist(char_name: str, player, world) -> None:
    state_manager.save_game_pair(char_name, player, world)


def _require_town_open(world, require_board: bool = False):
    room = dungeon_manager.get_current_room(world) or {}
    svc = compute_room_service_flags(room)
    if not svc["can_access_town_services"]:
        raise HTTPException(status_code=400, detail="พื้นที่นี้ไม่มีร้านค้าหรือกระดานภารกิจ")
    if require_board and not svc["has_notice_board"]:
        raise HTTPException(status_code=400, detail="พื้นที่นี้ไม่มีกระดานภารกิจ")
    return room


@router.post("/patrol/{location}", response_model=TownActionResponse)
def dispatch_patrol(location: str) -> TownActionResponse:
    from dungeon.calendar_events import send_patrol
    char_name, player, world = _require_session()
    require_activity(player, world)
    _require_town_open(world, require_board=True)
    try:
        message = send_patrol(world, location)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    _persist(char_name, player, world)
    return TownActionResponse(ok=True, message_th=message, town=serialize_town_state(char_name, player, world),
                              state=serialize_scene_state(char_name, player, world))


@router.get("", response_model=TownStateDTO)
def get_town_state() -> TownStateDTO:
    char_name, player, world = _require_session()
    return serialize_town_state(char_name, player, world)


@router.post("/shops/{shop_id}/buy", response_model=TownActionResponse)
def buy_from_shop(shop_id: str, req: TownShopTradeRequest) -> TownActionResponse:
    char_name, player, world = _require_session()
    require_activity(player, world)
    room = _require_town_open(world)
    if shop_id not in (room.get("shops") or []):
        raise HTTPException(status_code=404, detail=f"ไม่พบร้านค้า '{shop_id}' ในพื้นที่นี้")

    ok, msg = state_manager.buy_item(req.item_id, shop_id, player, world)
    if not ok:
        raise HTTPException(status_code=400, detail=msg or "ไม่สามารถซื้อไอเทมได้")
    _persist(char_name, player, world)
    item_cat = character_creator._load_catalog("item_catalog.json")
    i_name = _item_display_name(req.item_id, item_cat)
    return TownActionResponse(
        ok=True,
        message_th=f"ซื้อ {i_name} เรียบร้อยแล้ว",
        town=serialize_town_state(char_name, player, world),
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/shops/{shop_id}/sell", response_model=TownActionResponse)
def sell_to_shop(shop_id: str, req: TownShopTradeRequest) -> TownActionResponse:
    char_name, player, world = _require_session()
    require_activity(player, world)
    room = _require_town_open(world)
    if shop_id not in (room.get("shops") or []):
        raise HTTPException(status_code=404, detail=f"ไม่พบร้านค้า '{shop_id}' ในพื้นที่นี้")

    ok, msg = state_manager.sell_item(req.item_id, shop_id, player, world)
    if not ok:
        raise HTTPException(status_code=400, detail=msg or "ไม่สามารถขายไอเทมได้")
    _persist(char_name, player, world)
    item_cat = character_creator._load_catalog("item_catalog.json")
    i_name = _item_display_name(req.item_id, item_cat)
    return TownActionResponse(
        ok=True,
        message_th=f"ขาย {i_name} เรียบร้อยแล้ว",
        town=serialize_town_state(char_name, player, world),
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/shops/{shop_id}/haggle", response_model=TownActionResponse)
def haggle_with_shop(shop_id: str, req: TownHaggleRequest) -> TownActionResponse:
    """BG3 / 5e shop haggling via Persuasion, Deception, or Intimidation."""
    char_name, player, world = _require_session()
    require_activity(player, world)
    room = _require_town_open(world)
    if shop_id not in (room.get("shops") or []):
        raise HTTPException(status_code=404, detail=f"ไม่พบร้านค้า '{shop_id}' ในพื้นที่นี้")
    res = state_manager.attempt_shop_haggle(shop_id, player, world, skill=req.skill)
    if res.get("already_haggled") or res.get("closed"):
        raise HTTPException(status_code=400, detail=str(res.get("message") or "เจรจาต่อรองไปแล้วในวันนี้"))
    _persist(char_name, player, world)
    msg_plain = str(res.get("message") or "ดำเนินการต่อรองราคาแล้ว").replace("**", "")
    return TownActionResponse(
        ok=True,
        message_th=msg_plain,
        town=serialize_town_state(char_name, player, world),
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/board/ai-refresh", response_model=TownActionResponse)
def ai_refresh_notice_board() -> TownActionResponse:
    """Ask the active LLM engine to invent 3 fresh story-aware Thai notice board quests."""
    char_name, player, world = _require_session()
    require_activity(player, world)
    _require_town_open(world, require_board=True)
    try:
        raw_quests = llm_service.generate_api_board_quests(player, world)
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"AI สร้างภารกิจใหม่ไม่สำเร็จ: {str(exc) or 'unknown error'}",
        ) from exc
    dungeon_manager.apply_ai_notice_board_entries(world, raw_quests)
    _persist(char_name, player, world)
    return TownActionResponse(
        ok=True,
        message_th="AI สร้างประกาศภารกิจใหม่เรียบร้อยแล้ว",
        town=serialize_town_state(char_name, player, world),
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/board/mediation", response_model=TownActionResponse)
def request_mediation_quest() -> TownActionResponse:
    """D12: Create/show mediation quest on the Notice Board (player accepts explicitly)."""
    char_name, player, world = _require_session()
    require_activity(player, world)
    _require_town_open(world, require_board=True)
    med = dungeon_manager.post_mediation_quest(world)
    _persist(char_name, player, world)
    return TownActionResponse(
        ok=True,
        message_th=f"ประกาศงานไกล่เกลี่ยบนกระดานแล้ว: {med.get('title', 'Mediation')}",
        town=serialize_town_state(char_name, player, world),
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/board/{quest_id}/accept", response_model=TownActionResponse)
def accept_board_quest(quest_id: str) -> TownActionResponse:
    char_name, player, world = _require_session()
    require_activity(player, world)
    _require_town_open(world, require_board=True)
    res = dungeon_manager.accept_notice_board_quest(world, quest_id)
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("message") or "ไม่สามารถรับภารกิจนี้ได้")
    _persist(char_name, player, world)
    title = (res.get("quest") or {}).get("title") or quest_id
    return TownActionResponse(
        ok=True,
        message_th=f"รับภารกิจแล้ว: {title}",
        town=serialize_town_state(char_name, player, world),
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/board/{quest_id}/complete", response_model=TownActionResponse)
def complete_board_quest(quest_id: str, ending: str = "claim") -> TownActionResponse:
    char_name, player, world = _require_session()
    require_activity(player, world)
    _require_town_open(world, require_board=True)
    res = dungeon_manager.complete_notice_board_quest(world, quest_id, player, ending=ending)
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=res.get("message") or "ไม่สามารถส่งมอบภารกิจได้")
    _persist(char_name, player, world)
    reward = int(res.get("reward_gold", 0) or 0)
    return TownActionResponse(
        ok=True,
        message_th=res.get("outcome") or f"ส่งมอบภารกิจสำเร็จ! ได้รับ {reward} G",
        town=serialize_town_state(char_name, player, world),
        state=serialize_scene_state(char_name, player, world),
    )
