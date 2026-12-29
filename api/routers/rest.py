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
from state import camp
from api import llm_service
from api.activity import require_activity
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
        state_manager.save_game_pair(char_name, player, world)
    finally:
        if isinstance(player_c, dict) and saved_ref is not None:
            player_c["_player_state"] = saved_ref


def _maybe_trigger_ambush(current_room, world, player, chance: float, check_town: bool) -> str | None:
    from dungeon.calendar_events import active_patrol
    if world.get("current_location") and active_patrol(world) == world.get("current_location"):
        return None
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


def _guarded_chance(world, watch_id, base):
    if not watch_id:
        return base / 100
    guard = next((g for g in camp.watches(world) if g["id"] == watch_id), None)
    if not guard:
        raise HTTPException(400, "สหายคนนี้ไม่พร้อมเข้าเวร")
    return max(0, base - guard["reduction"]) / 100


def _activity(first=None, second=None):
    name, player, world = _require_session()
    require_activity(player, world)
    preview = serialize_rest_preview(name, player, world)
    if first is None:
        if not preview.camp.can_forage:
            raise HTTPException(400, "เก็บผักป่าได้นอกเมืองวันละครั้ง")
        msg = camp.forage(player, world)
    else:
        counts = camp.supplies(player)
        for iid in (first, second):
            if iid not in camp.INGREDIENTS or counts[iid] <= 0:
                raise HTTPException(400, "วัตถุดิบไม่ถูกต้องหรือมีไม่พอ")
            counts[iid] -= 1
        result = state_manager.cook_meal(player, first, second)
        check = result["survival_check"]
        msg = f"Survival {check['total']} (DC 12) · "
        msg += "ได้สตูว์ 1 หม้อและ HP ชั่วคราว 5" if result["success"] else "อาหารไหม้ เสียวัตถุดิบทั้งคู่"
    world.setdefault("narrative_log", []).append({"role": "assistant", "content": msg})
    _persist(name, player, world)
    return RestActionResponse(ok=True, message_th=msg, ambushed=False,
                              preview=serialize_rest_preview(name, player, world),
                              state=serialize_scene_state(name, player, world))


@router.post("/cook", response_model=RestActionResponse)
def cook(first: str, second: str):
    return _activity(first, second)


@router.post("/forage", response_model=RestActionResponse)
def forage():
    return _activity()


@router.post("/short", response_model=RestActionResponse)
def take_short_rest(watch_id: str = "") -> RestActionResponse:
    char_name, player, world = _require_session()
    require_activity(player, world)

    room = dungeon_manager.get_current_room(world)
    enemy_name = _maybe_trigger_ambush(room, world, player, chance=_guarded_chance(world, watch_id, SHORT_REST_AMBUSH_PCT), check_town=True)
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

    meal_due = room and room.get("type") != "town" and state_manager.preview_rest_time(world)["short_rest_after"]["period_changed"]
    state_manager.perform_short_rest(player, world)
    msg_th = "พักสั้นเสร็จสิ้น ฟื้นฟูพลังชีวิตและรีชาร์จความสามารถแล้ว"
    if meal_due and "exhausted" in player.get("active_conditions", []):
        msg_th += " · เสบียงไม่พอ คุณอ่อนล้า"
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
def take_long_rest(watch_id: str = "") -> RestActionResponse:
    char_name, player, world = _require_session()
    require_activity(player, world)

    room = dungeon_manager.get_current_room(world)
    enemy_name = _maybe_trigger_ambush(room, world, player, chance=_guarded_chance(world, watch_id, LONG_REST_AMBUSH_PCT), check_town=True)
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
    msg_th = f"พักยาวเสร็จสิ้น ฟื้น HP เต็ม · เช้าวันที่ {day}"
    if "exhausted" in player.get("active_conditions", []):
        msg_th += " · เสบียงไม่พอ คุณอ่อนล้า"
    world.setdefault("narrative_log", []).append({"role": "assistant", "content": msg_th})
    _persist(char_name, player, world)
    return RestActionResponse(
        ok=True,
        message_th=msg_th,
        ambushed=False,
        preview=serialize_rest_preview(char_name, player, world),
        state=serialize_scene_state(char_name, player, world),
    )


def _check_camp_day(world, cid):
    comp = state_manager.get_companion_record(world, cid)
    if not comp:
        raise HTTPException(404, "ไม่พบสหายในปาร์ตี้")
    if (comp.get("hp") or {}).get("current", 1) <= 0:
        raise HTTPException(409, "สหายหมดสติอยู่ ต้องรักษาก่อนคุย")
    info = state_manager.get_companion_approval(world, cid)
    day = (world.get("game_time") or {}).get("day", 1)
    if info.get("last_camp_day") == day:
        raise HTTPException(409, "วันนี้คุยกับสหายคนนี้แล้ว ลองใหม่ในวันถัดไป")
    return info, day


@router.post("/camp-talk", response_model=CampTalkResponse)
def start_camp_dialogue(req: CampTalkRequest) -> CampTalkResponse:
    """Generate a Thai campfire cutscene dialogue for an active companion (502 on LLM error)."""
    char_name, player, world = _require_session()
    require_activity(player, world)

    cid = (req.companion_id or "").strip()
    if not cid:
        raise HTTPException(status_code=400, detail="กรุณาระบุสหายที่ต้องการคุยด้วย")
    _check_camp_day(world, cid)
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

    from state.journeys import story_view
    comp = state_manager.get_companion_record(world, cid)
    if comp and story_view(world, comp)["stage"] == "camp":
        raw_dlg["journey"] = "journey_" + cid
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
    require_activity(player, world)

    cid = (req.companion_id or "").strip()
    resp_type = (req.response_type or "neutral").strip().lower()
    if resp_type not in ("comfort", "agree", "neutral", "disagree"):
        raise HTTPException(status_code=400, detail="ประเภทคำตอบไม่ถูกต้อง")

    active_map = world.get("active_camp_dialogue") if isinstance(world.get("active_camp_dialogue"), dict) else {}
    if not isinstance(active_map.get(cid), dict) or not state_manager.get_companion_record(world, cid):
        raise HTTPException(status_code=400, detail="ไม่มีบทสนทนาที่รอคำตอบจากสหายคนนี้")
    info, day = _check_camp_day(world, cid)
    dlg_data = active_map.pop(cid)

    res = state_manager.respond_to_camp_dialogue(cid, resp_type, world, dialogue_data=dlg_data)
    info["last_camp_day"] = day
    from state.journeys import close_conversation
    member = next((c for c in world["party"]["companions"] if c.get("id") == cid), None)
    ending = close_conversation(world, member, dlg_data, resp_type) if member else ""
    state_manager.get_party_bond_bonuses(world, player)
    delta = int(res.get("approval_change", 0) or 0)
    new_app = int(res.get("new_approval", 50))
    pq_id = f"personal_{cid}"
    side_list = (world.get("quest_log") or {}).get("side") if isinstance(world.get("quest_log"), dict) else []
    pq = next((q for q in (side_list or []) if isinstance(q, dict) and q.get("id") == pq_id), None)
    pq_title = str(pq.get("title")) if isinstance(pq, dict) and pq.get("title") else None

    comp_name = (dlg_data or {}).get("companion_name") or cid
    msg_th = f"คุยรอบกองไฟกับ {comp_name} เสร็จสิ้น (ความสนิท {delta:+d} → {new_app}/100)"
    if ending:
        msg_th += " · " + ending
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
