"""
api/routers/scene.py — Phase 3 main scene state, RollModal check lifecycle,
SSE narrative streaming, stop/retry, and retry-state (D8).

Mandatory Rule:
All LLM narration and state extraction MUST route through api/llm_service.py.
"""

import copy
import json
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

router = APIRouter(prefix="/api", tags=["scene"])

LONG_WAIT_THRESHOLD_SECONDS = 8.0  # D19 provisional threshold

_stream_lock = threading.Lock()
_active_stop_event: Optional[threading.Event] = None


def _require_session():
    char_name, player, world = session_store.get_session()
    if not char_name or not isinstance(player, dict) or not isinstance(world, dict):
        raise HTTPException(status_code=400, detail="ยังไม่มีเซสชันตัวละครที่เปิดอยู่")
    return char_name, player, world


def _get_active_model() -> str:
    engine = llm_handler.get_active_engine()
    if engine == "openai_compat":
        return str(llm_handler.load_openai_compat_config().get("model") or llm_handler.DEFAULT_OPENAI_COMPAT_MODEL)
    if engine == "groq":
        return str(llm_handler.load_groq_config().get("model") or llm_handler.DEFAULT_GROQ_MODEL)
    if engine == "gemini":
        return str(llm_handler.load_gemini_config().get("model") or llm_handler.DEFAULT_GEMINI_MODEL)
    return str(llm_handler.resolve_model())


def _sse_event(payload: Dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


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
        # Never block or fail a completed narration turn on background chronicle errors
        pass


def _apply_extracted_updates(
    player: Dict[str, Any],
    world: Dict[str, Any],
    ext_res: Dict[str, Any],
) -> None:
    if not isinstance(ext_res, dict):
        return
    if isinstance(ext_res.get("world_updates"), dict) and ext_res["world_updates"].get("new_location"):
        try:
            dungeon_manager.register_new_location(ext_res["world_updates"]["new_location"], world)
        except Exception:
            pass
    if isinstance(ext_res.get("state_updates"), dict):
        state_manager.apply_state_updates(ext_res["state_updates"], player, world_state=world)
    if isinstance(ext_res.get("quest_updates"), dict):
        state_manager.apply_quest_updates(ext_res["quest_updates"], world, player_state=player)
    if isinstance(ext_res.get("scene_npcs"), list):
        world["scene_npcs"] = list(ext_res["scene_npcs"])
    if isinstance(ext_res.get("npc_relationship_change"), dict):
        state_manager.apply_npc_relationship_change(ext_res["npc_relationship_change"], world)
    if isinstance(ext_res.get("combat_start"), dict) and ext_res["combat_start"].get("enemies"):
        try:
            combat_manager.start_combat(ext_res["combat_start"]["enemies"], player, world)
        except Exception:
            pass


def _stream_turn_events(
    char_name: str,
    player: Dict[str, Any],
    world: Dict[str, Any],
    user_input: str,
    roll_result_str: Optional[str] = None,
    round_result_str: Optional[str] = None,
) -> Iterator[str]:
    global _active_stop_event
    stop_ev = threading.Event()
    with _stream_lock:
        if _active_stop_event is not None:
            _active_stop_event.set()
        _active_stop_event = stop_ev

    start_t = time.time()
    long_wait_emitted = False
    active_engine = llm_handler.get_active_engine()
    active_model = _get_active_model()

    initial_status = "loading_model" if active_engine == "ollama" else "narrating"
    yield _sse_event({
        "type": "status",
        "status": initial_status,
        "elapsed_s": 0.0,
        "engine": active_engine,
        "model": active_model,
    })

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
    before_gen_ids = set((world.get("generated_npcs") or {}).keys()) if isinstance(world.get("generated_npcs"), dict) else set()
    prev_scene_npcs = list(world["scene_npcs"]) if isinstance(world.get("scene_npcs"), list) else None

    try:
        for ev in llm_service.stream_api_narrative(
            user_input=user_input,
            player_state=player,
            world_state=world,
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

        if not stream_done:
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

        # Persist completed narration + D8 pending_state_extraction before running extraction
        log = world.setdefault("narrative_log", [])
        if user_input:
            log.append({"role": "user", "content": user_input})
        if clean_narrative:
            log.append({"role": "assistant", "content": clean_narrative})

        world["pending_state_extraction"] = {
            "user_input": user_input,
            "narrative": clean_narrative,
        }
        world["action_suggestions"] = raw_suggs if sugg_status == "ok" else []
        world["suggestions_status"] = sugg_status
        state_manager.clear_pending_narration(char_name, player, world, save=True)

        # Stage 2: Single-Pass skips extra LLM extraction call (50% fewer calls!); otherwise extract separately
        if use_single_pass and sp_updates is not None:
            _apply_extracted_updates(player, world, sp_updates)
            newly_gen_ids = [
                gid for gid in (world.get("generated_npcs") or {})
                if gid not in before_gen_ids
            ]
            validation.reconcile_scene_npcs_with_narrative(
                world,
                clean_narrative,
                user_input=user_input,
                extracted_scene_npcs=sp_updates.get("scene_npcs"),
                newly_generated_ids=newly_gen_ids,
                prev_scene_npcs=prev_scene_npcs,
                player_state=player,
            )
            world.pop("pending_state_extraction", None)
            _maybe_auto_summarize_chronicle(player, world, active_model)
            state_manager.save_character(char_name, player)
            state_manager.save_world(char_name, world)
        else:
            yield _sse_event({
                "type": "status",
                "status": "updating_state",
                "elapsed_s": round(time.time() - start_t, 1),
                "engine": active_engine,
                "model": active_model,
            })

            # Stage 2: State extraction (failure preserves pending_state_extraction for retry-state D8)
            try:
                ext_res = llm_service.extract_api_state_updates(
                    narrative_text=clean_narrative,
                    user_input=user_input,
                    world_state=world,
                    player_state=player,
                    model=active_model,
                )
                _apply_extracted_updates(player, world, ext_res)
                newly_gen_ids = [
                    gid for gid in (world.get("generated_npcs") or {})
                    if gid not in before_gen_ids
                ]
                validation.reconcile_scene_npcs_with_narrative(
                    world,
                    clean_narrative,
                    user_input=user_input,
                    extracted_scene_npcs=ext_res.get("scene_npcs") if isinstance(ext_res, dict) else None,
                    newly_generated_ids=newly_gen_ids,
                    prev_scene_npcs=prev_scene_npcs,
                    player_state=player,
                )
                world.pop("pending_state_extraction", None)
                _maybe_auto_summarize_chronicle(player, world, active_model)
                state_manager.save_character(char_name, player)
                state_manager.save_world(char_name, world)
            except Exception as exc:
                err_msg = llm_handler._redact(str(exc))
                yield _sse_event({
                    "type": "error",
                    "error_info": {
                        "type": "invalid_response",
                        "message": err_msg or "อัปเดตสถานะเกมไม่สำเร็จ",
                        "engine": active_engine,
                        "retryable": True,
                        "stage": "state_update",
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
def begin_check(req: BeginCheckRequest) -> PendingCheckResultDTO:
    _, player, world = _require_session()
    roller_state = None
    roller_id = None
    roller_name = None
    if req.roller_id and req.roller_id != "player":
        comp_rec = state_manager.get_companion_record(world, req.roller_id)
        if comp_rec is None or not isinstance(comp_rec.get("stats"), dict):
            raise HTTPException(status_code=400, detail="สหายคนนั้นไม่อยู่ในปาร์ตี้หรือไม่มีข้อมูลสเตตัสสำหรับทอยเต๋า")
        roller_state = state_manager.build_companion_check_state(comp_rec, int(player.get("level", 1) or 1))
        roller_id = req.roller_id
        roller_name = str(comp_rec.get("name") or req.roller_id)
    bonus_ids = list(req.bonus_ids or [])
    use_bardic = "bardic_inspiration" in bonus_ids
    use_guidance = "guidance" in bonus_ids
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
    if not isinstance(world.get("pending_check"), dict):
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
    return dto


@router.post("/scene/check/reroll", response_model=PendingCheckResultDTO)
def reroll_check() -> PendingCheckResultDTO:
    _, player, world = _require_session()
    pending = world.get("pending_check")
    if not isinstance(pending, dict) or not isinstance(pending.get("result"), dict):
        raise HTTPException(status_code=400, detail="ไม่มีการทอยเต๋าที่รอยืนยันอยู่ในขณะนี้")
    old_roll = int(pending["result"].get("roll", 1) or 1)
    reroll_res = state_manager.reroll_pending_check(player, world)
    if not reroll_res.get("rerolled"):
        raise HTTPException(status_code=400, detail=str(reroll_res.get("reason") or "ทอยซ้ำไม่สำเร็จ"))
    if isinstance(world.get("pending_check"), dict):
        world["pending_check"]["previous_roll"] = old_roll
    dto = serialize_pending_check(world.get("pending_check"), player)
    if dto is None:
        raise HTTPException(status_code=500, detail="ทอยซ้ำไม่สำเร็จ")
    return dto


@router.post("/scene/check/confirm", response_model=SceneStateDTO)
def confirm_check() -> SceneStateDTO:
    char_name, player, world = _require_session()
    if not isinstance(world.get("pending_check"), dict):
        raise HTTPException(status_code=400, detail="ไม่มีผลการทอยเต๋าที่รอยืนยัน")
    state_manager.confirm_pending_action(char_name, player, world, save=True)
    return serialize_scene_state(char_name, player, world)


@router.post("/scene/action")
def scene_action_stream(req: SceneActionRequest):
    char_name, player, world = _require_session()

    if req.use_pending_narration and isinstance(world.get("pending_narration"), dict):
        pn = world["pending_narration"]
        user_input = str(pn.get("user_input") or req.user_input or "").strip()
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
            roll_result_str=roll_result_str,
            round_result_str=round_result_str,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/scene/retry")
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
            roll_result_str=pn.get("roll_result"),
            round_result_str=pn.get("round_result"),
        ),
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
    before_gen_ids = set((world.get("generated_npcs") or {}).keys()) if isinstance(world.get("generated_npcs"), dict) else set()
    prev_scene_npcs = list(world["scene_npcs"]) if isinstance(world.get("scene_npcs"), list) else None
    try:
        ext_res = llm_service.extract_api_state_updates(
            narrative_text=str(pse.get("narrative") or ""),
            user_input=str(pse.get("user_input") or ""),
            world_state=world,
            player_state=player,
            model=_get_active_model(),
        )
        _apply_extracted_updates(player, world, ext_res)
        newly_gen_ids = [
            gid for gid in (world.get("generated_npcs") or {})
            if gid not in before_gen_ids
        ]
        validation.reconcile_scene_npcs_with_narrative(
            world,
            str(pse.get("narrative") or ""),
            user_input=str(pse.get("user_input") or ""),
            extracted_scene_npcs=ext_res.get("scene_npcs") if isinstance(ext_res, dict) else None,
            newly_generated_ids=newly_gen_ids,
            prev_scene_npcs=prev_scene_npcs,
            player_state=player,
        )
        world.pop("pending_state_extraction", None)
        state_manager.save_character(char_name, player)
        state_manager.save_world(char_name, world)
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
    state_manager.save_character(char_name, restored_player)
    state_manager.save_world(char_name, restored_world)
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
    """Manually summarize all unsummarized narrative turns into the Campaign Chronicle (502 on LLM error)."""
    char_name, player, world = _require_session()
    entries, start_idx, end_idx = state_manager.get_unsummarized_entries(world, keep_recent=0)
    if not entries:
        raise HTTPException(status_code=400, detail="ยังไม่มีข้อความใหม่ที่ต้องสรุปในบันทึก")

    chron = state_manager.ensure_campaign_chronicle(world)
    active_model = _get_active_model()
    try:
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
    except Exception as exc:
        err_msg = llm_handler._redact(str(exc))
        raise HTTPException(status_code=502, detail=err_msg or "สรุปเนื้อเรื่องไม่สำเร็จ") from exc

    state_manager.save_world(char_name, world)
    return DrawerActionResponse(
        ok=True,
        message=f"สรุปบันทึกเทิร์น {turn_start}–{turn_end} เรียบร้อยแล้ว",
        state=serialize_scene_state(char_name, player, world),
    )
