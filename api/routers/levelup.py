"""
api/routers/levelup.py — Phase 6 Level Up Modal routes (D4: Lv.4 ASI / BG3 Feat choice).

Rules enforced:
- D4: Subclass is already selected at Lv.1 (NO Lv.3 subclass picker here).
- Validates ASI cap of 20 strictly before applying so requests exceeding 20 are rejected cleanly.
"""

from fastapi import APIRouter, HTTPException

import state_manager
from api.routers.scene import _require_session
from api.schemas import (
    LearnSpellRequest,
    LevelUpChoiceRequest,
    LevelUpChoiceResponse,
    LevelUpStatusDTO,
    SwapSpellRequest,
)
from api.serializers import serialize_levelup_status, serialize_scene_state

router = APIRouter(prefix="/api/levelup", tags=["levelup"])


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


@router.get("", response_model=LevelUpStatusDTO)
def get_levelup_status() -> LevelUpStatusDTO:
    char_name, player, world = _require_session()
    leveled = state_manager.sync_companions_level(world, int(player.get("level", 1) or 1))
    if leveled:
        _persist(char_name, player, world)
    return serialize_levelup_status(char_name, player, world)


@router.post("/apply", response_model=LevelUpChoiceResponse)
def apply_levelup_choice(req: LevelUpChoiceRequest) -> LevelUpChoiceResponse:
    char_name, player, world = _require_session()
    pending = int(player.get("pending_level_up_choices", 0) or 0)
    if pending <= 0:
        raise HTTPException(status_code=400, detail="ไม่มีตัวเลือกเลเวลอัปที่รอเลือกในขณะนี้")

    choice_type = (req.choice_type or "").strip().lower()
    if choice_type == "asi":
        stats = player.get("stats") if isinstance(player.get("stats"), dict) else {}
        s1 = (req.stat_1 or "").strip().upper()
        s2 = (req.stat_2 or "").strip().upper() if req.stat_2 else s1
        if not s1 or s1 not in stats:
            raise HTTPException(status_code=400, detail="กรุณาเลือกค่าสถานะที่ถูกต้อง")
        if s2 == s1:
            cur_val = int(stats.get(s1, 10) or 10)
            if cur_val + 2 > 20:
                raise HTTPException(status_code=400, detail=f"ไม่สามารถเพิ่ม {s1} +2 ได้ เพราะเกินเพดาน 20")
        else:
            if s2 not in stats:
                raise HTTPException(status_code=400, detail="กรุณาเลือกค่าสถานะที่สองที่ถูกต้อง")
            if int(stats.get(s1, 10) or 10) + 1 > 20:
                raise HTTPException(status_code=400, detail=f"ไม่สามารถเพิ่ม {s1} +1 ได้ เพราะเกินเพดาน 20")
            if int(stats.get(s2, 10) or 10) + 1 > 20:
                raise HTTPException(status_code=400, detail=f"ไม่สามารถเพิ่ม {s2} +1 ได้ เพราะเกินเพดาน 20")
        ok, msg = state_manager.apply_feat_or_asi(
            player,
            "asi",
            stat_1=s1,
            stat_2=(s2 if s2 != s1 else None),
        )
    elif choice_type == "feat":
        ok, msg = state_manager.apply_feat_or_asi(
            player,
            "feat",
            feat_id=(req.feat_id or "").strip().lower(),
        )
    else:
        raise HTTPException(status_code=400, detail="ประเภทตัวเลือกไม่ถูกต้อง (รองรับ 'asi' หรือ 'feat')")

    if not ok:
        raise HTTPException(status_code=400, detail=msg)

    leveled = state_manager.sync_companions_level(world, int(player.get("level", 1) or 1))
    if leveled:
        names = ", ".join(f"{c['name']} Lv.{c['new_level']}" for c in leveled)
        msg = f"{msg} · สหายอัปเลเวลตาม: {names}"

    _persist(char_name, player, world)
    levelup_dto = serialize_levelup_status(char_name, player, world)
    scene_dto = serialize_scene_state(char_name, player, world)
    return LevelUpChoiceResponse(
        ok=True,
        message_th=msg,
        levelup=levelup_dto,
        state=scene_dto,
    )


@router.post("/learn-spell", response_model=LevelUpChoiceResponse)
def learn_levelup_spell(req: LearnSpellRequest) -> LevelUpChoiceResponse:
    char_name, player, world = _require_session()
    ok, msg = state_manager.pick_levelup_spell(
        player,
        spell_id=req.spell_id,
        is_cantrip=bool(req.is_cantrip),
    )
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    _persist(char_name, player, world)
    return LevelUpChoiceResponse(
        ok=True,
        message_th=msg,
        levelup=serialize_levelup_status(char_name, player, world),
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/swap-spell", response_model=LevelUpChoiceResponse)
def swap_levelup_spell(req: SwapSpellRequest) -> LevelUpChoiceResponse:
    char_name, player, world = _require_session()
    ok, msg = state_manager.swap_levelup_spell(
        player,
        forget_spell_id=req.forget_spell_id,
        learn_spell_id=req.learn_spell_id,
    )
    if not ok:
        raise HTTPException(status_code=400, detail=msg)
    _persist(char_name, player, world)
    return LevelUpChoiceResponse(
        ok=True,
        message_th=msg,
        levelup=serialize_levelup_status(char_name, player, world),
        state=serialize_scene_state(char_name, player, world),
    )
