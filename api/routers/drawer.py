"""
api/routers/drawer.py — Phase 3 endpoints for the 4-tab character Drawer (inventory & spells).
"""

from fastapi import APIRouter, HTTPException

import state_manager
from api.schemas import (
    CastSpellRequest,
    DrawerActionResponse,
    InventoryItemRequest,
    PartyDismissRequest,
    PartyStoryRequest,
    PartyEquipRequest,
    PartyUnequipRequest,
)
from api.serializers import is_spell_castable_out_of_combat, serialize_scene_state
from api.session_store import session_store

router = APIRouter(prefix="/api", tags=["drawer"])


def _require_session():
    char_name, player, world = session_store.get_session()
    if not char_name or not isinstance(player, dict) or not isinstance(world, dict):
        raise HTTPException(status_code=400, detail="ยังไม่มีเซสชันตัวละครที่เปิดอยู่")
    return char_name, player, world


def _persist(char_name: str, player, world) -> None:
    state_manager.save_game_pair(char_name, player, world)


@router.post("/inventory/equip", response_model=DrawerActionResponse)
def equip_inventory_item(req: InventoryItemRequest) -> DrawerActionResponse:
    char_name, player, world = _require_session()
    ok, msg = state_manager.equip_item(req.item_id, player, world_state=world)
    if not ok:
        raise HTTPException(status_code=400, detail=msg or "ไม่สามารถสวมใส่ไอเทมได้")
    _persist(char_name, player, world)
    return DrawerActionResponse(
        ok=True,
        message="สวมใส่ไอเทมแล้ว",
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/inventory/unequip", response_model=DrawerActionResponse)
def unequip_inventory_item(req: InventoryItemRequest) -> DrawerActionResponse:
    char_name, player, world = _require_session()
    ok, msg = state_manager.unequip_item(req.item_id, player)
    if not ok:
        raise HTTPException(status_code=400, detail=msg or "ไม่สามารถถอดไอเทมได้")
    _persist(char_name, player, world)
    return DrawerActionResponse(
        ok=True,
        message="ถอดไอเทมแล้ว",
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/inventory/use", response_model=DrawerActionResponse)
def use_inventory_item(req: InventoryItemRequest) -> DrawerActionResponse:
    char_name, player, world = _require_session()
    ok, msg, info = state_manager.use_consumable(
        req.item_id, player, world_state=world, from_drawer=True
    )
    if not ok:
        raise HTTPException(status_code=400, detail=msg or "ไม่สามารถใช้ไอเทมได้")
    _persist(char_name, player, world)
    healed = info.get("healed") if isinstance(info, dict) else None
    text = f"ใช้ไอเทมแล้ว (ฟื้นฟู {healed} HP)" if healed else (msg or "ใช้ไอเทมแล้ว")
    return DrawerActionResponse(
        ok=True,
        message=text,
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/inventory/drop", response_model=DrawerActionResponse)
def drop_inventory_item(req: InventoryItemRequest) -> DrawerActionResponse:
    char_name, player, world = _require_session()
    ok, msg = state_manager.drop_item(req.item_id, player, quantity=max(1, req.quantity))
    if not ok:
        raise HTTPException(status_code=400, detail=msg or "ไม่สามารถทิ้งไอเทมได้")
    _persist(char_name, player, world)
    return DrawerActionResponse(
        ok=True,
        message=msg or "ทิ้งไอเทมแล้ว",
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/inventory/identify", response_model=DrawerActionResponse)
def identify_inventory_item(req: InventoryItemRequest) -> DrawerActionResponse:
    char_name, player, world = _require_session()
    chk = state_manager.resolve_check("INT", "medium", player, skill="Arcana")
    ok = state_manager.identify_item(player, req.item_id, chk["total"], world_state=world)
    _persist(char_name, player, world)
    if ok:
        msg = f"ตรวจสอบสำเร็จ! (ทอย {chk['total']} vs DC {chk['dc']})"
    else:
        msg = f"ยังไม่สามารถระบุตัวตนไอเทมได้ (ทอย {chk['total']} vs DC {chk['dc']})"
    return DrawerActionResponse(
        ok=ok,
        message=msg,
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/spells/cast", response_model=DrawerActionResponse)
def cast_drawer_spell(req: CastSpellRequest) -> DrawerActionResponse:
    char_name, player, world = _require_session()
    spell_cat = state_manager.get_spell_catalog(world)
    spell = spell_cat.get(req.spell_id)
    if not isinstance(spell, dict):
        raise HTTPException(status_code=404, detail=f"ไม่พบเวทมนตร์ '{req.spell_id}'")

    castable, reason = is_spell_castable_out_of_combat(spell)
    if not castable:
        raise HTTPException(status_code=400, detail=reason or "เวทนี้ใช้ได้เฉพาะในการต่อสู้")

    if req.spell_id not in (player.get("known_spells") or []):
        raise HTTPException(status_code=400, detail="ตัวละครยังไม่รู้จักเวทนี้")

    if (world.get("combat_state") or {}).get("status") == "active":
        raise HTTPException(400, "ใช้เมนูเวทในสนามรบ")
    target = player
    if req.target_id and req.target_id != "player":
        if spell.get("type") != "heal" or spell.get("target_type") not in ("single_ally", "self_or_ally"):
            raise HTTPException(400, "เวทนี้เลือกผู้รับไม่ได้")
        target = next((c for c in (world.get("party") or {}).get("companions", [])
                       if c.get("id") == req.target_id), None)
        if not target:
            raise HTTPException(400, "ไม่พบผู้รับเวทในปาร์ตี้")
    res = state_manager.cast_spell(
        caster=player,
        target=target,
        spell_id=req.spell_id,
        character_state=player,
        world_state=world,
        upcast_level=req.upcast_level,
    )
    if not res.get("success"):
        raise HTTPException(status_code=400, detail=str(res.get("reason") or "ร่ายเวทไม่สำเร็จ"))

    _persist(char_name, player, world)
    sp_name = str(spell.get("name") or req.spell_id)
    healed = res.get("healed")
    msg = f"ร่าย {sp_name} แล้ว (ฟื้นฟู {healed} HP)" if healed else f"ร่าย {sp_name} แล้ว"
    return DrawerActionResponse(
        ok=True,
        message=msg,
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/spells/drop-concentration", response_model=DrawerActionResponse)
def drop_concentration() -> DrawerActionResponse:
    char_name, player, world = _require_session()
    player["concentration"] = None
    _persist(char_name, player, world)
    return DrawerActionResponse(
        ok=True,
        message="เลิกสมาธิเวทมนตร์แล้ว",
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/party/story", response_model=DrawerActionResponse)
def choose_story(req: PartyStoryRequest) -> DrawerActionResponse:
    from state.journeys import choose
    char_name, player, world = _require_session()
    if any(world.get(key) for key in ("combat_state", "pending_check", "pending_narration", "pending_state_extraction")):
        raise HTTPException(409, "จบเทิร์นก่อนคุยเรื่องส่วนตัว")
    comp = next((c for c in (world.get("party") or {}).get("companions", [])
                 if c.get("id") == req.companion_id), None)
    if not comp:
        raise HTTPException(404, "สหายไม่อยู่ในปาร์ตี้")
    try:
        msg = choose(world, comp, req.action)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    _persist(char_name, player, world)
    return DrawerActionResponse(ok=True, message=msg, state=serialize_scene_state(char_name, player, world))


@router.post("/party/dismiss", response_model=DrawerActionResponse)
def dismiss_party_companion(req: PartyDismissRequest) -> DrawerActionResponse:
    char_name, player, world = _require_session()
    try:
        state_manager.dismiss_companion(req.npc_id, world)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    state_manager.get_party_bond_bonuses(world, player)
    _persist(char_name, player, world)
    return DrawerActionResponse(
        ok=True,
        message="ปลดสหายออกจากปาร์ตี้แล้ว",
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/party/equip", response_model=DrawerActionResponse)
def equip_party_companion_item(req: PartyEquipRequest) -> DrawerActionResponse:
    char_name, player, world = _require_session()
    ok, msg = state_manager.equip_item_on_companion(req.companion_id, req.item_id, player, world)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    _persist(char_name, player, world)
    return DrawerActionResponse(
        ok=True,
        message=msg,
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/party/unequip", response_model=DrawerActionResponse)
def unequip_party_companion_item(req: PartyUnequipRequest) -> DrawerActionResponse:
    char_name, player, world = _require_session()
    ok, msg = state_manager.unequip_item_from_companion(req.companion_id, req.slot, player, world)
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    _persist(char_name, player, world)
    return DrawerActionResponse(
        ok=True,
        message=msg,
        state=serialize_scene_state(char_name, player, world),
    )
