"""
api/routers/scene.py — Phase 3 main scene state, RollModal check lifecycle,
SSE narrative streaming, stop/retry, and retry-state (D8).

Mandatory Rule:
All LLM narration and state extraction MUST route through api/llm_service.py.
"""

import copy
from functools import wraps
import json
import logging
from starlette.background import BackgroundTask
import threading
import time
from typing import Any, Dict, Iterator, List, Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

import check_manager
import combat_manager
import dungeon_manager
import llm_handler
import state_manager
import validation
from api import llm_service
from api.schemas import (
    AskDmRequest,
    AskDmResponse,
    BeginCheckRequest,
    DrawerActionResponse,
    PendingCheckResultDTO,
    PrepareCheckRequest,
    PrepareCheckResponse,
    SceneActionRequest,
    SceneStateDTO,
    SceneUndoResponse,
)
from api.serializers import (
    SUGGESTIONS_EMPTY_NOTICE_TH,
    _build_check_preview_dto,
    get_available_check_bonuses,
    get_check_roller_options,
    serialize_pending_check,
    serialize_scene_choices,
    serialize_scene_state,
)
from api.session_store import safe_deepcopy_world, session_store
from state.checks import companion_check_actor

router = APIRouter(prefix="/api", tags=["scene"])

LONG_WAIT_THRESHOLD_SECONDS = 8.0  # D19 provisional threshold

_stream_lock = threading.Lock()
_turn_lock = threading.Lock()


def _turn_transition(handler):
    """Serialize the check + mutation, never the deferred SSE or LLM work."""
    @wraps(handler)
    def locked(*args, **kwargs):
        with _turn_lock:
            return handler(*args, **kwargs)
    return locked


def _require_free_turn(world, *, resume=False):
    if world.get("pending_state_extraction"):
        raise HTTPException(409, "กรุณาลองอัปเดตสถานะของเทิร์นก่อนหน้าอีกครั้ง")
    if isinstance(world.get("pending_check"), dict):
        raise HTTPException(409, "มีผลทอยรอยืนยันอยู่ กรุณากลับไปยืนยันผลเดิม")
    pending = world.get("pending_narration")
    if resume:
        if not isinstance(pending, dict) or not any(
            pending.get(k) for k in ("user_input", "roll_result", "round_result")
        ):
            raise HTTPException(409, "ไม่มีเรื่องที่รอเล่า กรุณาโหลดฉากอีกครั้ง")
    elif pending:
        raise HTTPException(409, "มีการกระทำรอเล่า กรุณาเลือกเล่าต่อก่อนเริ่มคำสั่งใหม่")


_active_stop_event: Optional[threading.Event] = None


def _require_session():
    char_name, player, world = session_store.get_session()
    if not char_name or not isinstance(player, dict) or not isinstance(world, dict):
        raise HTTPException(status_code=400, detail="ยังไม่มีเซสชันตัวละครที่เปิดอยู่")
    return char_name, player, world


def _get_active_model() -> str:
    engine = llm_handler.resolve_turn_engine()
    if engine == "openai_compat":
        return str(llm_handler.load_openai_compat_config().get("model") or llm_handler.DEFAULT_OPENAI_COMPAT_MODEL)
    if engine == "groq":
        return str(llm_handler.load_groq_config().get("model") or llm_handler.DEFAULT_GROQ_MODEL)
    if engine == "gemini":
        return str(llm_handler.load_gemini_config().get("model") or llm_handler.DEFAULT_GEMINI_MODEL)
    return str(llm_handler.resolve_model())


def _sse_event(payload: Dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


_summary_lock = threading.Lock()


def _summarize_after_turn(char_name, player, world):
    """Do provider work after SSE ends. Discard stale summaries after undo/load."""
    if not _summary_lock.acquire(blocking=False):
        return
    try:
        if world.get("pending_state_extraction") or world.get("pending_narration") or world.get("combat_state"):
            return
        snapshot = safe_deepcopy_world(world)
        if not state_manager.should_auto_summarize(snapshot):
            return
        old_chronicle = copy.deepcopy(world.get("campaign_chronicle"))
        _maybe_auto_summarize_chronicle(copy.deepcopy(player), snapshot, _get_active_model())
        if session_store.get_session()[2] is not world or world.get("combat_state"):
            return
        if world.get("campaign_chronicle") != old_chronicle or world.get("narrative_log") != snapshot.get("narrative_log"):
            return
        if snapshot.get("campaign_chronicle") != old_chronicle:
            world["campaign_chronicle"] = snapshot["campaign_chronicle"]
            world["session_recap"] = snapshot.get("session_recap", "")
            state_manager.save_world(char_name, world)
    finally:
        _summary_lock.release()


def _maybe_auto_summarize_chronicle(
    player: Dict[str, Any],
    world: Dict[str, Any],
    active_model: str,
) -> None:
    """Safely auto-summarize older narrative slices every 8 player turns (never breaks live narration)."""
    try:
        if not state_manager.should_auto_summarize(world):
            return
        entries, start_idx, end_idx = state_manager.get_unsummarized_entries(world)
        if not entries:
            return
        chron = state_manager.ensure_campaign_chronicle(world)
        res = llm_service.summarize_api_campaign_chapter(
            entries=entries,
            existing_grand_summary=str(chron.get("grand_summary") or ""),
            player_state=player,
            world_state=world,
            model=active_model,
        )
        turn_start = max(1, (start_idx // 2) + 1)
        turn_end = max(turn_start, end_idx // 2)
        state_manager.append_chronicle_chapter(
            world,
            res.get("summary", ""),
            res.get("key_facts", []),
            turn_start=turn_start,
            turn_end=turn_end,
            end_index=end_idx,
        )
        if state_manager.should_compact_chapters(world):
            batch = chron["chapters"][: state_manager.COMPACT_BATCH_SIZE]
            merged = llm_service.compact_api_campaign_chapters(
                batch,
                existing_grand_summary=str(chron.get("grand_summary") or ""),
                model=active_model,
            )
            state_manager.apply_compacted_grand_summary(world, merged, state_manager.COMPACT_BATCH_SIZE)
    except Exception:
        logging.getLogger(__name__).warning("Chronicle summary deferred until a later turn")


def _apply_extracted_updates(
    player: Dict[str, Any],
    world: Dict[str, Any],
    ext_res: Dict[str, Any],
) -> None:
    if not isinstance(ext_res, dict):
        return
    if isinstance(ext_res.get("world_updates"), dict) and ext_res["world_updates"].get("new_location"):
        ok, reason = dungeon_manager.register_new_location(ext_res["world_updates"]["new_location"], world)
        if not ok:
            raise ValueError(reason)
    if isinstance(ext_res.get("state_updates"), dict):
        state_manager.apply_state_updates(ext_res["state_updates"], player, world_state=world)
    if isinstance(ext_res.get("quest_updates"), dict):
        state_manager.apply_quest_updates(ext_res["quest_updates"], world, player_state=player)
    if isinstance(ext_res.get("scene_npcs"), list):
        world["scene_npcs"] = list(ext_res["scene_npcs"])
    memory = ext_res.get("npc_memory")
    if isinstance(memory, dict):
        from state.social import remember
        details = next((f["fact"] for f in ext_res.get("npc_facts") or []
                        if f.get("id") == memory["npc_id"]), "")
        remember(world, memory["npc_id"], memory["kind"], details[:80])
    if isinstance(ext_res.get("npc_relationship_change"), dict):
        state_manager.apply_npc_relationship_change(ext_res["npc_relationship_change"], world)
        state_manager.get_party_bond_bonuses(world, player)
    if isinstance(ext_res.get("combat_start"), dict) and ext_res["combat_start"].get("enemies"):
        if (world.get("pending_state_extraction") or {}).get("epilogue"):
            return
        if not combat_manager.start_combat(ext_res["combat_start"]["enemies"], player, world):
            raise ValueError("เริ่มการต่อสู้ไม่ได้")


def _finish_extraction(char_name, player, world, staged, updates, model):
    """Apply one pending turn on a copy so a failed retry cannot duplicate rewards."""
    pending = world["pending_state_extraction"]
    actor = copy.deepcopy(player)
    if updates is None:
        updates = llm_service.extract_api_state_updates(
            narrative_text=pending["narrative"], user_input=pending.get("user_input") or "",
            world_state=staged, player_state=actor, model=model,
        )
    if not isinstance(updates, dict):
        raise ValueError("AI ส่งข้อมูลสถานะไม่ครบ")
    if world.get("pending_state_extraction") is not pending:
        raise RuntimeError("เทิร์นนี้ถูกประมวลผลแล้ว")
    _apply_extracted_updates(actor, staged, updates)
    from state.exploration import remember_scene
    remember_scene(staged, updates)
    from state.journeys import react_to_turn
    if not pending.get("epilogue"):
        react_to_turn(staged, updates, pending.get("check_data"))
    moved = staged.get("current_location") != world.get("current_location")
    validation.reconcile_scene_npcs_with_narrative(
        staged, pending["narrative"], user_input=pending.get("user_input") or "",
        extracted_scene_npcs=updates.get("scene_npcs"),
        newly_generated_ids=[k for k in (staged.get("generated_npcs") or {})
                             if k not in (world.get("generated_npcs") or {})],
        prev_scene_npcs=[] if moved else world.get("scene_npcs"), player_state=actor,
    )
    if staged.get("opening_scenario"):
        staged["opening_narrated"] = True
    staged.pop("pending_state_extraction", None)
    combatant = (staged.get("combat_state") or {}).get("player_combatant")
    if combatant:
        combatant.pop("_player_state", None)
    if session_store.get_session()[2] is not world:
        raise RuntimeError("เซสชันเปลี่ยนระหว่างอัปเดตสถานะ")
    state_manager.save_game_pair(char_name, actor, staged)
    player.clear()
    player.update(actor)
    world.clear()
    world.update(staged)
    if combatant:
        combatant["_player_state"] = player


def _stream_turn_events(
    char_name: str,
    player: Dict[str, Any],
    world: Dict[str, Any],
    user_input: str,
    pending: Dict[str, Any],
    roll_result_str: Optional[str] = None,
    round_result_str: Optional[str] = None,
) -> Iterator[str]:
    global _active_stop_event
    stop_ev = threading.Event()
    # A deferred response must not cancel or narrate a later turn.
    with _stream_lock:
        stale = world.get("pending_narration") is not pending or session_store.get_session()[2] is not world
        if not stale:
            if _active_stop_event is not None:
                _active_stop_event.set()
            _active_stop_event = stop_ev
    if stale:
        yield _sse_event({"type": "stopped", "partial_narrative": "",
                          "state": serialize_scene_state(char_name, player, world).model_dump()})
        return

    start_t = time.time()
    long_wait_emitted = False
    active_engine = llm_handler.resolve_turn_engine()
    active_model = _get_active_model()

    initial_status = "loading_model" if active_engine == "ollama" else "narrating"
    yield _sse_event({
        "type": "status",
        "status": initial_status,
        "elapsed_s": 0.0,
        "engine": active_engine,
        "model": active_model,
    })

    # Use the confirmed roll on both initial narration and retry. Keep the raw
    # pending action intact so retries cannot accumulate actor prefixes.
    check = pending.get("check_data")
    actor_name = companion_check_actor(check)
    if actor_name:
        roll_result_str = state_manager.format_roll_result_tag(check)
        outcome = "สำเร็จ" if check.get("success") else "ไม่สำเร็จ"
        user_input = f"ผู้ลงมือคือ {actor_name} (สหายในปาร์ตี้) ตามคำขอ «{user_input}» ผลทอย{outcome}"

    history = [
        {"role": str(e.get("role") or "assistant"), "content": str(e.get("content") or "")}
        for e in (world.get("narrative_log") or [])[-12:]
        if isinstance(e, dict)
    ]

    clean_narrative = ""
    raw_suggs: List[str] = []
    sugg_status = "missing"
    sugg_notice: Optional[str] = SUGGESTIONS_EMPTY_NOTICE_TH
    sp_updates: Optional[Dict[str, Any]] = None
    stream_done = False

    prefs = llm_handler.load_llm_preferences()
    use_single_pass = bool(prefs.get("single_pass_enabled", True))
    # Single-pass validation registers generated entities on this isolated world.
    draft = safe_deepcopy_world(world)

    try:
        for ev in llm_service.stream_api_narrative(
            user_input=user_input,
            player_state=player,
            world_state=draft,
            history=history,
            roll_result=roll_result_str,
            round_result=round_result_str,
            include_suggestions=True,
            single_pass=use_single_pass,
            model=active_model,
            stop_event=stop_ev,
        ):
            elapsed = round(time.time() - start_t, 1)
            ev_type = ev.get("type")

            if (not long_wait_emitted) and (elapsed >= LONG_WAIT_THRESHOLD_SECONDS) and ev_type == "chunk":
                long_wait_emitted = True
                yield _sse_event({
                    "type": "status",
                    "status": "long_wait",
                    "elapsed_s": elapsed,
                    "engine": active_engine,
                    "model": active_model,
                })

            if ev_type == "failover":
                active_engine = str(ev.get("to_engine") or active_engine)
                active_model = str(ev.get("to_model") or active_model)
                yield _sse_event({
                    "type": "status",
                    "status": "narrating",
                    "elapsed_s": elapsed,
                    "engine": active_engine,
                    "model": active_model,
                })
                continue

            if ev_type == "chunk":
                if initial_status == "loading_model":
                    initial_status = "narrating"
                    yield _sse_event({
                        "type": "status",
                        "status": "narrating",
                        "elapsed_s": elapsed,
                        "engine": active_engine,
                        "model": active_model,
                    })
                yield _sse_event({"type": "chunk", "text": str(ev.get("text") or "")})

            elif ev_type == "stopped":
                # Keep pending_narration intact so user can click "เล่าใหม่"
                yield _sse_event({
                    "type": "stopped",
                    "partial_narrative": str(ev.get("partial_narrative") or ""),
                    "state": serialize_scene_state(char_name, player, world).model_dump(),
                })
                return

            elif ev_type == "error":
                # Keep pending_narration intact so user can click "ลองใหม่" without re-rolling
                err_info = dict(ev.get("error_info") or {})
                err_info["stage"] = "narration"
                yield _sse_event({
                    "type": "error",
                    "error_info": err_info,
                    "state": serialize_scene_state(char_name, player, world).model_dump(),
                })
                return

            elif ev_type == "done":
                clean_narrative = str(ev.get("narrative") or "").strip()
                raw_suggs = [str(s) for s in (ev.get("raw_suggestions") or [])]
                sugg_status = str(ev.get("suggestions_status") or "missing")
                if sugg_status == "ok" and not raw_suggs:
                    sugg_status = "missing"
                sugg_notice = SUGGESTIONS_EMPTY_NOTICE_TH if sugg_status != "ok" else None
                if ev.get("single_pass_updates") is not None and isinstance(ev.get("single_pass_updates"), dict):
                    sp_updates = ev.get("single_pass_updates")
                stream_done = True

        if stop_ev.is_set() or session_store.get_session()[2] is not world:
            yield _sse_event({"type": "stopped", "partial_narrative": clean_narrative,
                              "state": serialize_scene_state(char_name, player, world).model_dump()})
            return
        if not stream_done or not clean_narrative:
            yield _sse_event({
                "type": "error",
                "error_info": {
                    "type": "invalid_response",
                    "message": "การสตรีมเนื้อเรื่องจบลงก่อนสมบูรณ์",
                    "engine": active_engine,
                    "retryable": True,
                    "stage": "narration",
                },
                "state": serialize_scene_state(char_name, player, world).model_dump(),
            })
            return

        with _stream_lock:
            stale = stop_ev.is_set() or world.get("pending_narration") is not pending
            if not stale:
                # Persist completed narration + D8 pending_state_extraction before running extraction
                log = world.setdefault("narrative_log", [])
                if user_input:
                    log.append({"role": "user", "content": user_input})
                if clean_narrative:
                    log.append({"role": "assistant", "content": clean_narrative})

                world["pending_state_extraction"] = {
                    "check_data": check,
                    "user_input": user_input,
                    "narrative": clean_narrative,
                    "epilogue": (round_result_str or "").startswith("[System: Post-Combat Outcome]"),
                }
                world["action_suggestions"] = raw_suggs if sugg_status == "ok" else []
                world["suggestions_status"] = sugg_status
                state_manager.clear_pending_narration(char_name, player, world, save=True)
        if stale:
            yield _sse_event({"type": "stopped", "partial_narrative": "",
                              "state": serialize_scene_state(char_name, player, world).model_dump()})
            return

        if sp_updates is None:
            yield _sse_event({
                "type": "status", "status": "updating_state",
                "elapsed_s": round(time.time() - start_t, 1),
                "engine": active_engine, "model": active_model,
            })
        try:
            staged = safe_deepcopy_world(world)
            if sp_updates is not None:
                for key in (
                    "generated_npcs", "generated_items", "generated_monsters", "generated_spells",
                    "dynamic_rooms", "dynamic_world_events", "world_event_flags", "notice_board",
                ):
                    if key in draft:
                        staged[key] = draft[key]
            _finish_extraction(char_name, player, world, staged, sp_updates, active_model)
        except Exception as exc:
            yield _sse_event({
                "type": "error",
                "error_info": {
                    "type": "invalid_response",
                    "message": llm_handler._redact(str(exc)) or "อัปเดตสถานะเกมไม่สำเร็จ",
                    "engine": active_engine, "retryable": True, "stage": "state_update",
                },
                "state": serialize_scene_state(char_name, player, world).model_dump(),
            })
            return

        state_dto = serialize_scene_state(char_name, player, world)
        yield _sse_event({
            "type": "done",
            "suggestions": [c.model_dump() for c in state_dto.choices],
            "suggestions_status": sugg_status,
            "suggestions_notice": sugg_notice,
            "state": state_dto.model_dump(),
        })
    finally:
        with _stream_lock:
            if _active_stop_event is stop_ev:
                _active_stop_event = None


@router.get("/state", response_model=SceneStateDTO)
def get_scene_state() -> SceneStateDTO:
    char_name, player, world = _require_session()
    return serialize_scene_state(char_name, player, world)


@router.post("/scene/check/prepare", response_model=PrepareCheckResponse)
def prepare_check(req: PrepareCheckRequest) -> PrepareCheckResponse:
    _, player, world = _require_session()
    action_text = (req.action_text or "").strip()
    spec = check_manager.detect_action_skill_check(
        action_text, player_state=player, is_freeform=req.is_freeform
    )
    insp_cur = state_manager.get_inspiration(player)
    insp_max = int(player.get("max_inspiration", state_manager.MAX_INSPIRATION) or state_manager.MAX_INSPIRATION)
    if not spec:
        return PrepareCheckResponse(
            requires_check=False,
            action_text=action_text,
            check=None,
            bonus_options=[],
            inspiration_current=insp_cur,
            inspiration_max=insp_max,
        )
    preview = _build_check_preview_dto(spec, player)
    return PrepareCheckResponse(
        requires_check=True,
        action_text=action_text,
        check=preview,
        bonus_options=get_available_check_bonuses(player, spec),
        roller_options=get_check_roller_options(
            player, world, spec, preview.chance_pct, preview.total_modifier
        ),
        inspiration_current=insp_cur,
        inspiration_max=insp_max,
    )


@router.post("/scene/check/begin", response_model=PendingCheckResultDTO)
@_turn_transition
def begin_check(req: BeginCheckRequest) -> PendingCheckResultDTO:
    char_name, player, world = _require_session()
    roller_state = None
    roller_id = None
    roller_name = None
    if req.roller_id and req.roller_id != "player":
        comp_rec = state_manager.get_companion_record(world, req.roller_id)
        if not comp_rec or not isinstance(comp_rec.get("stats"), dict) or (comp_rec.get("hp") or {}).get("current", 1) <= 0:
            raise HTTPException(status_code=400, detail="สหายคนนั้นไม่อยู่ในปาร์ตี้หรือไม่มีข้อมูลสเตตัสสำหรับทอยเต๋า")
        roller_state = state_manager.build_companion_check_state(comp_rec, int(player.get("level", 1) or 1))
        roller_id = req.roller_id
        roller_name = str(comp_rec.get("name") or req.roller_id)
    bonus_ids = list(req.bonus_ids or [])
    use_bardic = "bardic_inspiration" in bonus_ids
    use_guidance = "guidance" in bonus_ids
    if use_guidance and not any(b.id == "guidance" for b in get_available_check_bonuses(player, {})):
        raise HTTPException(status_code=400, detail="ไม่มี Guidance สำหรับการทอยครั้งนี้")
    if use_bardic:
        cond_set = {
            (c.get("condition") or c.get("name")) if isinstance(c, dict) else str(c)
            for c in (player.get("active_conditions") or [])
        }
        bi = player.get("bardic_inspiration") or (player.get("class_resources") or {}).get("bardic_inspiration")
        bi_cur = int(bi.get("current", 0) or 0) if isinstance(bi, dict) else 0
        if bi_cur <= 0 and "bardic_inspired" not in cond_set:
            raise HTTPException(status_code=400, detail="แรงบันดาลใจกวี (Bardic Inspiration) หมดแล้ว")
    legacy_bonus_dice = None if (use_bardic or use_guidance) else req.bonus_dice
    # Validate the requested roller and bonuses before reporting a turn conflict.
    _require_free_turn(world)
    session_store.push_undo_snapshot(req.action_text or "ทอยเต๋า")
    state_manager.begin_pending_check(
        player_state=player,
        world_state=world,
        action_text=req.action_text,
        stat=req.stat,
        difficulty=req.difficulty,
        advantage=(False if roller_state else req.advantage),
        bonus_dice=legacy_bonus_dice,
        skill=req.skill,
        use_bardic_inspiration=use_bardic,
        use_guidance=use_guidance,
        dc_adjustment=req.dc_adjustment,
        dc_adjustment_reason=req.dc_adjustment_reason,
        roller_state=roller_state,
        roller_id=roller_id,
        roller_name=roller_name,
    )
    if isinstance(world.get("pending_check"), dict):
        world["pending_check"]["previous_roll"] = None
    dto = serialize_pending_check(world.get("pending_check"), player)
    if dto is None:
        raise HTTPException(status_code=500, detail="เริ่มทอยเต๋าไม่สำเร็จ")
    state_manager.save_game_pair(char_name, player, world)
    return dto


@router.post("/scene/check/reroll", response_model=PendingCheckResultDTO)
@_turn_transition
def reroll_check() -> PendingCheckResultDTO:
    char_name, player, world = _require_session()
    pending = world.get("pending_check")
    if not isinstance(pending, dict) or not isinstance(pending.get("result"), dict):
        raise HTTPException(status_code=400, detail="ไม่มีการทอยเต๋าที่รอยืนยันอยู่ในขณะนี้")
    if pending["result"].get("success"):
        raise HTTPException(400, "ทอยผ่านแล้ว ไม่ต้องใช้แรงบันดาลใจ")
    old_roll = int(pending["result"].get("roll", 1) or 1)
    reroll_res = state_manager.reroll_pending_check(player, world)
    if not reroll_res.get("rerolled"):
        raise HTTPException(status_code=400, detail=str(reroll_res.get("reason") or "ทอยซ้ำไม่สำเร็จ"))
    if isinstance(world.get("pending_check"), dict):
        world["pending_check"]["previous_roll"] = old_roll
    dto = serialize_pending_check(world.get("pending_check"), player)
    if dto is None:
        raise HTTPException(status_code=500, detail="ทอยซ้ำไม่สำเร็จ")
    state_manager.save_game_pair(char_name, player, world)
    return dto


@router.post("/scene/check/confirm", response_model=SceneStateDTO)
@_turn_transition
def confirm_check() -> SceneStateDTO:
    char_name, player, world = _require_session()
    if not isinstance(world.get("pending_check"), dict):
        raise HTTPException(status_code=400, detail="ไม่มีผลการทอยเต๋าที่รอยืนยัน")
    state_manager.confirm_pending_action(char_name, player, world, save=True)
    return serialize_scene_state(char_name, player, world)


@router.post("/scene/action")
@_turn_transition
def scene_action_stream(req: SceneActionRequest):
    char_name, player, world = _require_session()

    _require_free_turn(world, resume=req.use_pending_narration)
    if req.use_pending_narration:
        pn = world["pending_narration"]
        user_input = str(pn.get("user_input") or "").strip()
        roll_result_str = pn.get("roll_result")
        round_result_str = pn.get("round_result")
    else:
        user_input = (req.user_input or "").strip()
        if not user_input:
            raise HTTPException(status_code=400, detail="กรุณาระบุการกระทำ")
        roll_result_str = None
        round_result_str = None
        session_store.push_undo_snapshot(user_input)
        state_manager.confirm_pending_action(
            char_name,
            player,
            world,
            action_text=user_input,
            save=True,
        )

    return StreamingResponse(
        _stream_turn_events(
            char_name=char_name,
            player=player,
            world=world,
            user_input=user_input,
            pending=world["pending_narration"],
            roll_result_str=roll_result_str,
            round_result_str=round_result_str,
        ),
        media_type="text/event-stream",
        background=BackgroundTask(_summarize_after_turn, char_name, player, world),
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/scene/retry")
@_turn_transition
def scene_retry_stream():
    char_name, player, world = _require_session()
    pn = world.get("pending_narration")
    if not isinstance(pn, dict) or not (pn.get("user_input") or pn.get("roll_result") or pn.get("round_result")):
        raise HTTPException(status_code=400, detail="ไม่มีการกระทำที่ค้างการเล่าเรื่อง")
    return StreamingResponse(
        _stream_turn_events(
            char_name=char_name,
            player=player,
            world=world,
            user_input=str(pn.get("user_input") or ""),
            pending=pn,
            roll_result_str=pn.get("roll_result"),
            round_result_str=pn.get("round_result"),
        ),
        background=BackgroundTask(_summarize_after_turn, char_name, player, world),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/scene/stop")
def stop_scene_stream():
    with _stream_lock:
        if _active_stop_event is not None:
            _active_stop_event.set()
    return {"stopped": True}


@router.post("/scene/retry-state", response_model=DrawerActionResponse)
def retry_state_extraction() -> DrawerActionResponse:
    """D8: Re-run ONLY state extraction using persisted pending_state_extraction."""
    char_name, player, world = _require_session()
    pse = world.get("pending_state_extraction")
    if not isinstance(pse, dict) or not pse.get("narrative"):
        raise HTTPException(status_code=400, detail="ไม่มีข้อมูลเนื้อเรื่องที่ค้างการอัปเดตสถานะ")
    try:
        _finish_extraction(char_name, player, world, safe_deepcopy_world(world), None, _get_active_model())
    except Exception as exc:
        err_msg = llm_handler._redact(str(exc))
        raise HTTPException(status_code=502, detail=err_msg or "อัปเดตสถานะเกมไม่สำเร็จ") from exc

    return DrawerActionResponse(
        ok=True,
        message="อัปเดตสถานะเกมสำเร็จแล้ว",
        state=serialize_scene_state(char_name, player, world),
    )


@router.post("/scene/ask-dm", response_model=AskDmResponse)
def ask_dm_ooc(req: AskDmRequest) -> AskDmResponse:
    """Read-only Out-of-Character Narrator / Hint Q&A (does NOT mutate state or advance narrative)."""
    _, player, world = _require_session()
    question = (req.question or "").strip()
    if not question:
        raise HTTPException(status_code=400, detail="กรุณาพิมพ์คำถามที่ต้องการถาม DM")

    player_ro = copy.deepcopy(player)
    world_ro = safe_deepcopy_world(world)
    ooc_hist = [
        {"role": str(item.role or "user"), "content": str(item.content or "")}
        for item in (req.history or [])
        if str(item.content or "").strip()
    ]
    try:
        res = llm_service.ask_api_dm_ooc(
            question=question,
            player_state=player_ro,
            world_state=world_ro,
            ooc_history=ooc_hist,
            model=_get_active_model(),
        )
    except Exception as exc:
        err_msg = llm_handler._redact(str(exc))
        raise HTTPException(status_code=502, detail=err_msg or "ถาม DM ไม่สำเร็จ") from exc

    return AskDmResponse(
        ok=True,
        answer=str(res.get("answer") or ""),
        engine=str(res.get("engine") or ""),
        model=str(res.get("model") or ""),
    )


@router.post("/scene/undo", response_model=SceneUndoResponse)
def undo_scene_turn() -> SceneUndoResponse:
    """Restore player & world state from the most recent turn snapshot (up to 5 turns)."""
    _require_session()
    with _stream_lock:
        if _active_stop_event is not None:
            _active_stop_event.set()
    popped = session_store.pop_undo_snapshot()
    if popped is None:
        raise HTTPException(status_code=400, detail="ยังไม่มีเทิร์นก่อนหน้าให้ย้อนกลับ")
    char_name, restored_player, restored_world, label = popped
    state_manager.save_game_pair(char_name, restored_player, restored_world)
    msg = (
        f"ย้อนกลับก่อนการกระทำ: {label}"
        if label
        else "ย้อนกลับ 1 เทิร์นเรียบร้อยแล้ว"
    )
    return SceneUndoResponse(
        ok=True,
        message=msg,
        restored_action=label or None,
        state=serialize_scene_state(char_name, restored_player, restored_world),
    )


@router.post("/chronicle/summarize", response_model=DrawerActionResponse)
def summarize_chronicle_now() -> DrawerActionResponse:
    """Summarize the next batch of narrative turns, preserving any backlog."""
    char_name, player, world = _require_session()
    previous = copy.deepcopy(world.get("campaign_chronicle"))
    draft = safe_deepcopy_world(world)
    entries, start_idx, end_idx = state_manager.get_unsummarized_entries(draft, keep_recent=0)
    if not entries:
        raise HTTPException(status_code=400, detail="ยังไม่มีข้อความใหม่ที่ต้องสรุปในบันทึก")

    chron = state_manager.ensure_campaign_chronicle(draft)
    active_model = _get_active_model()
    try:
        res = llm_service.summarize_api_campaign_chapter(
            entries=entries,
            existing_grand_summary=str(chron.get("grand_summary") or ""),
            player_state=player,
            world_state=draft,
            model=active_model,
        )
        turn_start = max(1, (start_idx // 2) + 1)
        turn_end = max(turn_start, end_idx // 2)
        state_manager.append_chronicle_chapter(
            draft,
            res.get("summary", ""),
            res.get("key_facts", []),
            turn_start=turn_start,
            turn_end=turn_end,
            end_index=end_idx,
        )
        if state_manager.should_compact_chapters(draft):
            batch = chron["chapters"][: state_manager.COMPACT_BATCH_SIZE]
            merged = llm_service.compact_api_campaign_chapters(
                batch,
                existing_grand_summary=str(chron.get("grand_summary") or ""),
                model=active_model,
            )
            state_manager.apply_compacted_grand_summary(draft, merged, state_manager.COMPACT_BATCH_SIZE)
    except Exception as exc:
        err_msg = llm_handler._redact(str(exc))
        raise HTTPException(status_code=502, detail=err_msg or "สรุปเนื้อเรื่องไม่สำเร็จ") from exc

    if (session_store.get_session()[2] is not world or world.get("campaign_chronicle") != previous
            or draft.get("narrative_log") != world.get("narrative_log")):
        raise HTTPException(409, "ข้อมูลเปลี่ยนระหว่างสรุป กรุณาเปิดบันทึกและลองอีกครั้ง")
    world["campaign_chronicle"] = draft["campaign_chronicle"]
    world["session_recap"] = draft.get("session_recap", "")
    state_manager.save_world(char_name, world)
    return DrawerActionResponse(
        ok=True,
        message=f"สรุปบันทึกเทิร์น {turn_start}–{turn_end} เรียบร้อยแล้ว",
        state=serialize_scene_state(char_name, player, world),
    )
