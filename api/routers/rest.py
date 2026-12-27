"""
api/routers/rest.py — Phase 5 Rest preview, Short Rest, and Long Rest (/rest).
Enforces D3 (deterministic preview_rest_time & ambush rates matching ui/dialogs.py).
"""

import random

from fastapi import APIRouter, HTTPException

import combat_manager
import dungeon_manager
import llm_handler
import state_manager
from api import llm_service
from api.routers.scene import _get_active_model, _require_session
from api.schemas import (
    CampDialogueDTO,
    CampRespondRequest,
    CampRespondResponse,
    CampTalkRequest,
    CampTalkResponse,
    RestActionResponse,
    RestPreviewDTO,
)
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


@router.post("/camp-talk", response_model=CampTalkResponse)
def start_camp_dialogue(req: CampTalkRequest) -> CampTalkResponse:
    """Generate a Thai campfire cutscene dialogue for an active companion (502 on LLM error)."""
    char_name, player, world = _require_session()
    if isinstance(world.get("combat_state"), dict) and world["combat_state"].get("status") == "active":
        raise HTTPException(status_code=400, detail="ไม่สามารถคุยรอบกองไฟได้ขณะต่อสู้")

    cid = (req.companion_id or "").strip()
    if not cid:
        raise HTTPException(status_code=400, detail="กรุณาระบุสหายที่ต้องการคุยด้วย")
    try:
        raw_dlg = llm_service.generate_api_camp_dialogue(
            companion_id=cid,
            player_state=player,
            world_state=world,
            model=_get_active_model(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except Exception as exc:
        err_msg = llm_handler._redact(str(exc))
        raise HTTPException(status_code=502, detail=err_msg or "สร้างบทสนทนารอบกองไฟไม่สำเร็จ") from exc

    world.setdefault("active_camp_dialogue", {})[cid] = raw_dlg
    _persist(char_name, player, world)
    dto = CampDialogueDTO(
        companion_id=str(raw_dlg["companion_id"]),
        companion_name=str(raw_dlg["companion_name"]),
        topic=str(raw_dlg.get("topic") or "คุยรอบกองไฟ"),
        statement=str(raw_dlg.get("statement") or ""),
        options={str(k): str(v) for k, v in (raw_dlg.get("options") or {}).items()},
    )
    return CampTalkResponse(
        ok=True,
        dialogue=dto,
        preview=serialize_rest_preview(char_name, player, world),
    )


@router.post("/camp-respond", response_model=CampRespondResponse)
def respond_camp_dialogue(req: CampRespondRequest) -> CampRespondResponse:
    """Apply player response to a companion's campfire conversation and evaluate bond/quest unlocks."""
    char_name, player, world = _require_session()
    if isinstance(world.get("combat_state"), dict) and world["combat_state"].get("status") == "active":
        raise HTTPException(status_code=400, detail="ไม่สามารถตอบบทสนทนารอบกองไฟได้ขณะต่อสู้")

    cid = (req.companion_id or "").strip()
    resp_type = (req.response_type or "neutral").strip().lower()
    if resp_type not in ("comfort", "agree", "neutral", "disagree"):
        raise HTTPException(status_code=400, detail="ประเภทคำตอบไม่ถูกต้อง")

    active_map = world.get("active_camp_dialogue") if isinstance(world.get("active_camp_dialogue"), dict) else {}
    if not isinstance(active_map.get(cid), dict) or not state_manager.get_companion_record(world, cid):
        raise HTTPException(status_code=400, detail="ไม่มีบทสนทนาที่รอคำตอบจากสหายคนนี้")
    dlg_data = active_map.pop(cid)

    res = state_manager.respond_to_camp_dialogue(cid, resp_type, world, dialogue_data=dlg_data)
    delta = int(res.get("approval_change", 0) or 0)
    new_app = int(res.get("new_approval", 50))
    pq_id = f"personal_{cid}"
    side_list = (world.get("quest_log") or {}).get("side") if isinstance(world.get("quest_log"), dict) else []
    pq = next((q for q in (side_list or []) if isinstance(q, dict) and q.get("id") == pq_id), None)
    pq_title = str(pq.get("title")) if isinstance(pq, dict) and pq.get("title") else None

    comp_name = (dlg_data or {}).get("companion_name") or cid
    msg_th = f"คุยรอบกองไฟกับ {comp_name} เสร็จสิ้น (ความสนิท {delta:+d} → {new_app}/100)"
    if pq_title and new_app >= 75 and (new_app - delta) < 75:
        msg_th += f" · ปลดล็อกเควสส่วนตัว: {pq_title}!"
    world.setdefault("narrative_log", []).append({"role": "assistant", "content": msg_th})
    _persist(char_name, player, world)
    return CampRespondResponse(
        ok=True,
        message_th=msg_th,
        approval_change=delta,
        new_approval=new_app,
        secret_unlocked=bool(new_app >= 65),
        personal_quest_unlocked=bool(pq_title),
        personal_quest_title=pq_title,
        preview=serialize_rest_preview(char_name, player, world),
        state=serialize_scene_state(char_name, player, world),
    )
