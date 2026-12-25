"""
api/routers/settings.py — Phase 5 LLM Engine Settings & collapsible Debug Check (/settings).

Security Rules:
- NEVER return raw API keys; expose only *_has_api_key booleans.
- Debug check lives strictly here behind collapsible "เครื่องมือขั้นสูง" on /settings (§7).
"""

import os
import re
import time

from fastapi import APIRouter, HTTPException

import llm_handler
import state_manager
from api.routers.engine import get_configured_engine, get_engine_status, probe_ollama_tags
from api.schemas import (
    DebugCheckRequest,
    DebugCheckResponse,
    LlmConsoleRequest,
    LlmConsoleResponse,
    LlmSettingsDTO,
    OpenAICompatPresetDTO,
    TestLlmResponse,
    UpdateLlmSettingsRequest,
)
from api.serializers import build_nat_badge
from api.session_store import session_store

router = APIRouter(prefix="/api", tags=["settings"])


def _build_settings_dto() -> LlmSettingsDTO:
    eng_status = get_engine_status()
    configured = get_configured_engine()
    active = llm_handler.get_active_engine()

    ollama_ok, ollama_models = probe_ollama_tags(timeout_sec=0.4)
    ollama_model = (
        os.environ.get("OLLAMA_MODEL", "").strip()
        or (ollama_models[0] if ollama_models else llm_handler.DEFAULT_MODEL)
    )

    gem_cfg = llm_handler.load_gemini_config()
    gem_model = str(gem_cfg.get("model") or llm_handler.DEFAULT_GEMINI_MODEL)
    gem_models = list(getattr(llm_handler, "GEMINI_AVAILABLE_MODELS", [llm_handler.DEFAULT_GEMINI_MODEL]))
    if gem_model not in gem_models:
        gem_models.insert(0, gem_model)
    gem_stat = llm_handler.get_gemini_status()

    grq_cfg = llm_handler.load_groq_config()
    grq_model = str(grq_cfg.get("model") or llm_handler.DEFAULT_GROQ_MODEL)
    grq_models = list(getattr(llm_handler, "GROQ_AVAILABLE_MODELS", [llm_handler.DEFAULT_GROQ_MODEL]))
    if grq_model not in grq_models:
        grq_models.insert(0, grq_model)
    grq_stat = llm_handler.get_groq_status()

    oai_cfg = llm_handler.load_openai_compat_config()
    oai_preset = str(oai_cfg.get("preset") or llm_handler.DEFAULT_OPENAI_COMPAT_PRESET).strip().lower()
    if oai_preset not in llm_handler.OPENAI_COMPAT_PRESETS:
        oai_preset = llm_handler.DEFAULT_OPENAI_COMPAT_PRESET
    preset_info = llm_handler.OPENAI_COMPAT_PRESETS[oai_preset]
    oai_base_url = str(oai_cfg.get("base_url") or preset_info.get("base_url") or llm_handler.DEFAULT_OPENAI_COMPAT_BASE_URL)
    oai_model = str(oai_cfg.get("model") or llm_handler.DEFAULT_OPENAI_COMPAT_MODEL)
    oai_models = list(preset_info.get("models") or [])
    if oai_model and oai_model not in oai_models:
        oai_models.insert(0, oai_model)
    oai_stat = llm_handler.get_openai_compat_status()
    oai_presets_dto = [
        OpenAICompatPresetDTO(
            id=pid,
            label=str(pinfo.get("label") or pid),
            base_url=str(pinfo.get("base_url") or ""),
            models=list(pinfo.get("models") or []),
        )
        for pid, pinfo in llm_handler.OPENAI_COMPAT_PRESETS.items()
    ]
    prefs = llm_handler.load_llm_preferences()

    return LlmSettingsDTO(
        configured_engine=configured,
        active_engine=active,
        ready=eng_status.ready,
        status_label=eng_status.status_label,
        ollama_model=ollama_model,
        ollama_reachable=ollama_ok,
        ollama_models=ollama_models,
        gemini_model=gem_model,
        gemini_models=gem_models,
        gemini_has_api_key=bool(llm_handler.get_gemini_api_key()),
        gemini_cooldown_seconds=int(gem_stat.get("cooldown_seconds_remaining", 0) or 0),
        gemini_disabled_reason=gem_stat.get("disabled_reason"),
        groq_model=grq_model,
        groq_models=grq_models,
        groq_has_api_key=bool(llm_handler.get_groq_api_key()),
        groq_cooldown_seconds=int(grq_stat.get("cooldown_seconds_remaining", 0) or 0),
        groq_disabled_reason=grq_stat.get("disabled_reason"),
        openai_compat_preset=oai_preset,
        openai_compat_base_url=oai_base_url,
        openai_compat_model=oai_model,
        openai_compat_models=oai_models,
        openai_compat_has_api_key=bool(llm_handler.get_openai_compat_api_key()),
        openai_compat_cooldown_seconds=int(oai_stat.get("cooldown_seconds_remaining", 0) or 0),
        openai_compat_disabled_reason=oai_stat.get("disabled_reason"),
        openai_compat_presets=oai_presets_dto,
        single_pass_enabled=bool(prefs.get("single_pass_enabled", True)),
        auto_failover=bool(prefs.get("auto_failover", True)),
        failover_order=list(prefs.get("failover_order", ["openai_compat", "groq", "gemini", "ollama"])),
        content_mode=str(prefs.get("content_mode", "standard")),
        thai_language_strict=bool(prefs.get("thai_language_strict", True)),
    )


@router.get("/settings/llm", response_model=LlmSettingsDTO)
def get_llm_settings() -> LlmSettingsDTO:
    return _build_settings_dto()


@router.put("/settings/llm", response_model=LlmSettingsDTO)
def update_llm_settings(req: UpdateLlmSettingsRequest) -> LlmSettingsDTO:
    engine = (req.engine or "").strip().lower()
    if engine not in ("ollama", "gemini", "groq", "openai_compat"):
        raise HTTPException(status_code=400, detail="Engine ต้องเป็น openai_compat, groq, gemini หรือ ollama เท่านั้น")

    clean_model = (req.model or "").strip() or None
    clean_key = (req.api_key or "").strip() or None
    clean_base_url = (req.base_url or "").strip() or None
    clean_preset = (req.preset or "").strip().lower() or None

    if engine == "ollama":
        if clean_model:
            os.environ["OLLAMA_MODEL"] = clean_model
        llm_handler.set_active_engine("ollama")
    elif engine == "openai_compat":
        existing_key = llm_handler.get_openai_compat_api_key() or ""
        target_key = clean_key if clean_key is not None else existing_key
        cfg = llm_handler.load_openai_compat_config()
        target_preset = clean_preset or str(cfg.get("preset") or llm_handler.DEFAULT_OPENAI_COMPAT_PRESET)
        if target_preset not in llm_handler.OPENAI_COMPAT_PRESETS:
            target_preset = "custom"
        preset_url = str(llm_handler.OPENAI_COMPAT_PRESETS[target_preset].get("base_url") or "")
        target_base_url = clean_base_url or preset_url or str(cfg.get("base_url") or llm_handler.DEFAULT_OPENAI_COMPAT_BASE_URL)
        target_model = clean_model or str(cfg.get("model") or llm_handler.DEFAULT_OPENAI_COMPAT_MODEL)
        llm_handler.save_openai_compat_config(
            api_key=target_key,
            model=target_model,
            base_url=target_base_url,
            preset=target_preset,
            engine="openai_compat",
        )
        llm_handler.reset_openai_compat_state()
        llm_handler.set_active_engine("openai_compat")
    elif engine == "gemini":
        existing_key = llm_handler.get_gemini_api_key() or ""
        target_key = clean_key if clean_key is not None else existing_key
        cfg = llm_handler.load_gemini_config()
        target_model = clean_model or str(cfg.get("model") or llm_handler.DEFAULT_GEMINI_MODEL)
        if clean_key is not None or clean_model is not None:
            saved = llm_handler.save_gemini_config(
                api_key=target_key,
                model=target_model,
                engine="gemini",
                reset_state=True,
            )
            if not saved:
                raise HTTPException(status_code=400, detail="ชื่อโมเดลไม่ถูกต้อง ไม่สามารถบันทึกได้")
        else:
            llm_handler.set_active_engine("gemini")
    elif engine == "groq":
        existing_key = llm_handler.get_groq_api_key() or ""
        target_key = clean_key if clean_key is not None else existing_key
        cfg = llm_handler.load_groq_config()
        target_model = clean_model or str(cfg.get("model") or llm_handler.DEFAULT_GROQ_MODEL)
        if clean_key is not None or clean_model is not None:
            llm_handler.save_groq_config(
                api_key=target_key,
                model=target_model,
                engine="groq",
            )
            llm_handler.reset_groq_state()
        llm_handler.set_active_engine("groq")

    pref_updates = {}
    if req.single_pass_enabled is not None:
        pref_updates["single_pass_enabled"] = req.single_pass_enabled
    if req.auto_failover is not None:
        pref_updates["auto_failover"] = req.auto_failover
    if req.failover_order is not None:
        pref_updates["failover_order"] = req.failover_order
    if req.content_mode is not None:
        if req.content_mode not in ("standard", "mature"):
            raise HTTPException(status_code=400, detail="content_mode ต้องเป็น 'standard' หรือ 'mature'")
        pref_updates["content_mode"] = req.content_mode
    if req.thai_language_strict is not None:
        pref_updates["thai_language_strict"] = req.thai_language_strict
    if pref_updates:
        llm_handler.save_llm_preferences(**pref_updates)

    return _build_settings_dto()


@router.post("/settings/llm/test", response_model=TestLlmResponse)
def test_llm_connection() -> TestLlmResponse:
    configured = get_configured_engine()
    t0 = time.time()

    if configured == "ollama":
        ok, models = probe_ollama_tags(timeout_sec=1.5)
        model = os.environ.get("OLLAMA_MODEL", "").strip() or (models[0] if models else llm_handler.DEFAULT_MODEL)
        ms = int((time.time() - t0) * 1000)
        if not ok:
            return TestLlmResponse(
                ok=False,
                engine="ollama",
                model=model,
                message_th="ติดต่อ Ollama ไม่ได้ · ตรวจสอบว่าเปิดโปรแกรม Ollama แล้ว",
                latency_ms=ms,
            )
        if model not in models:
            return TestLlmResponse(
                ok=False,
                engine="ollama",
                model=model,
                message_th=f"Ollama ทำงานอยู่ แต่ไม่พบโมเดล {model}",
                latency_ms=ms,
            )
        return TestLlmResponse(
            ok=True,
            engine="ollama",
            model=model,
            message_th=f"เชื่อมต่อ Ollama สำเร็จ · พร้อมใช้ {model}",
            latency_ms=ms,
        )

    if configured == "openai_compat":
        cfg = llm_handler.load_openai_compat_config()
        model = str(cfg.get("model") or llm_handler.DEFAULT_OPENAI_COMPAT_MODEL)
        base_url = str(cfg.get("base_url") or llm_handler.DEFAULT_OPENAI_COMPAT_BASE_URL)
        key = llm_handler.get_openai_compat_api_key()
        if not key:
            return TestLlmResponse(
                ok=False,
                engine="openai_compat",
                model=model,
                message_th="ยังไม่ได้ตั้งค่า API key ของ OpenAI-Compatible",
                latency_ms=int((time.time() - t0) * 1000),
            )
        _, info = llm_handler.call_openai_compat_api(
            [{"role": "user", "content": "Reply with OK"}],
            model=model,
            base_url=base_url,
            api_key=key,
            bypass_state=True,
        )
        ms = int((time.time() - t0) * 1000)
        if info.get("error"):
            return TestLlmResponse(
                ok=False,
                engine="openai_compat",
                model=model,
                message_th=f"เชื่อมต่อไม่สำเร็จ: {llm_handler._redact(info['error'], key)[:180]}",
                latency_ms=ms,
            )
        return TestLlmResponse(
            ok=True,
            engine="openai_compat",
            model=model,
            message_th=f"เชื่อมต่อสำเร็จ ({model})",
            latency_ms=ms,
        )

    if configured == "gemini":
        cfg = llm_handler.load_gemini_config()
        model = str(cfg.get("model") or llm_handler.DEFAULT_GEMINI_MODEL)
        key = llm_handler.get_gemini_api_key()
        if not key:
            return TestLlmResponse(
                ok=False,
                engine="gemini",
                model=model,
                message_th="ยังไม่ได้ตั้งค่า API key ของ Gemini",
                latency_ms=int((time.time() - t0) * 1000),
            )
        _, info = llm_handler.call_gemini_api(
            [{"role": "user", "content": "Reply with OK"}],
            model=model,
            api_key=key,
            bypass_state=True,
        )
        ms = int((time.time() - t0) * 1000)
        if info.get("error"):
            return TestLlmResponse(
                ok=False,
                engine="gemini",
                model=model,
                message_th=f"เชื่อมต่อ Gemini ไม่สำเร็จ: {llm_handler._redact(info['error'], key)[:180]}",
                latency_ms=ms,
            )
        return TestLlmResponse(
            ok=True,
            engine="gemini",
            model=model,
            message_th=f"เชื่อมต่อ Gemini สำเร็จ ({model})",
            latency_ms=ms,
        )

    # groq
    cfg = llm_handler.load_groq_config()
    model = str(cfg.get("model") or llm_handler.DEFAULT_GROQ_MODEL)
    key = llm_handler.get_groq_api_key()
    if not key:
        return TestLlmResponse(
            ok=False,
            engine="groq",
            model=model,
            message_th="ยังไม่ได้ตั้งค่า API key ของ Groq",
            latency_ms=int((time.time() - t0) * 1000),
        )
    _, info = llm_handler.call_groq_api(
        [{"role": "user", "content": "Reply with OK"}],
        model=model,
        api_key=key,
        bypass_state=True,
    )
    ms = int((time.time() - t0) * 1000)
    if info.get("error"):
        return TestLlmResponse(
            ok=False,
            engine="groq",
            model=model,
            message_th=f"เชื่อมต่อ Groq ไม่สำเร็จ: {llm_handler._redact(info['error'], key)[:180]}",
            latency_ms=ms,
        )
    return TestLlmResponse(
        ok=True,
        engine="groq",
        model=model,
        message_th=f"เชื่อมต่อ Groq สำเร็จ ({model})",
        latency_ms=ms,
    )


@router.post("/settings/llm/console", response_model=LlmConsoleResponse)
def run_llm_console(req: LlmConsoleRequest) -> LlmConsoleResponse:
    """
    In-game AI Playground / Test Console:
    - Uses game DM system prompt (with optional content_mode / thai_language_strict preview overrides
      WITHOUT writing to disk or mutating saves).
    - Always runs with bypass_state=True so sandbox tests never trigger cooldown/disable on active gameplay.
    - Strips <think>...</think> blocks and redacts API keys on error.
    """
    prompt = (req.prompt or "").strip()
    if not prompt:
        raise HTTPException(status_code=400, detail="กรุณาพิมพ์ข้อความทดสอบ")

    engine = (req.engine or get_configured_engine() or "ollama").strip().lower()
    if engine not in ("openai_compat", "groq", "gemini", "ollama"):
        raise HTTPException(status_code=400, detail="Engine ต้องเป็น openai_compat, groq, gemini หรือ ollama")

    if req.content_mode is not None and req.content_mode not in ("standard", "mature"):
        raise HTTPException(status_code=400, detail="content_mode ต้องเป็น 'standard' หรือ 'mature'")

    # Resolve target model & system prompt
    if req.use_game_prompt:
        _, player, world = session_store.get_session()
        sample_player = player if isinstance(player, dict) else {
            "name": "Adventurer",
            "race": "Human",
            "class": "Fighter",
            "level": 1,
            "background": "Soldier",
        }
        sample_world = world if isinstance(world, dict) else {
            "current_location": "town_riverside",
            "game_time": {"day": 1, "period": "evening"},
        }
        prefs_override = {}
        if req.content_mode is not None:
            prefs_override["content_mode"] = req.content_mode
        if req.thai_language_strict is not None:
            prefs_override["thai_language_strict"] = req.thai_language_strict
        system_prompt, _, _ = llm_handler.assemble_system_prompt(
            player_state=sample_player,
            world_state=sample_world,
            prefs_override=prefs_override or None,
        )
        if req.custom_system_prompt and req.custom_system_prompt.strip():
            system_prompt = f"{system_prompt}\n\n{req.custom_system_prompt.strip()}"
    else:
        system_prompt = (req.custom_system_prompt or "ตอบเป็นภาษาไทยธรรมชาติ เป็นกันเอง").strip()

    prompt_preview = system_prompt[:600] + ("..." if len(system_prompt) > 600 else "")
    trimmed_history = [
        {"role": ("assistant" if m.role == "assistant" else "user"), "content": str(m.content or "")}
        for m in (req.history or [])[-20:]
        if str(m.content or "").strip()
    ]
    messages = [{"role": "system", "content": system_prompt}, *trimmed_history, {"role": "user", "content": prompt}]

    t0 = time.time()
    raw_text = None
    info = {}
    target_model = (req.model or "").strip()

    if engine == "openai_compat":
        cfg = llm_handler.load_openai_compat_config()
        target_model = target_model or str(cfg.get("model") or llm_handler.DEFAULT_OPENAI_COMPAT_MODEL)
        target_url = (req.base_url or cfg.get("base_url") or llm_handler.DEFAULT_OPENAI_COMPAT_BASE_URL).strip()
        key = llm_handler.get_openai_compat_api_key()
        if not key:
            return LlmConsoleResponse(
                ok=False,
                engine=engine,
                model=target_model,
                error_th="ยังไม่ได้ตั้งค่า API key ของ OpenAI-Compatible (ใส่คีย์แล้วกดบันทึกก่อนทดสอบ)",
                latency_ms=int((time.time() - t0) * 1000),
                system_prompt_preview=prompt_preview,
            )
        raw_text, info = llm_handler.call_openai_compat_api(
            messages=messages,
            model=target_model,
            base_url=target_url,
            api_key=key,
            bypass_state=True,
        )
    elif engine == "groq":
        cfg = llm_handler.load_groq_config()
        target_model = target_model or str(cfg.get("model") or llm_handler.DEFAULT_GROQ_MODEL)
        key = llm_handler.get_groq_api_key()
        if not key:
            return LlmConsoleResponse(
                ok=False,
                engine=engine,
                model=target_model,
                error_th="ยังไม่ได้ตั้งค่า API key ของ Groq",
                latency_ms=int((time.time() - t0) * 1000),
                system_prompt_preview=prompt_preview,
            )
        raw_text, info = llm_handler.call_groq_api(
            messages=messages,
            model=target_model,
            api_key=key,
            bypass_state=True,
        )
    elif engine == "gemini":
        cfg = llm_handler.load_gemini_config()
        target_model = target_model or str(cfg.get("model") or llm_handler.DEFAULT_GEMINI_MODEL)
        key = llm_handler.get_gemini_api_key()
        if not key:
            return LlmConsoleResponse(
                ok=False,
                engine=engine,
                model=target_model,
                error_th="ยังไม่ได้ตั้งค่า API key ของ Gemini",
                latency_ms=int((time.time() - t0) * 1000),
                system_prompt_preview=prompt_preview,
            )
        contents = [
            {"role": ("model" if m["role"] == "assistant" else "user"), "parts": [{"text": m["content"]}]}
            for m in trimmed_history
        ]
        contents.append({"role": "user", "parts": [{"text": prompt}]})
        raw_text, info = llm_handler.call_gemini_api(
            contents=contents,
            system_instruction=system_prompt,
            model=target_model,
            api_key=key,
            bypass_state=True,
        )
    else:
        target_model = target_model or str(llm_handler.resolve_model())
        try:
            import ollama  # type: ignore
            resp = ollama.chat(model=target_model, messages=messages)
            raw_text = str(resp.get("message", {}).get("content", "") or "")
            info = {
                "prompt_eval_count": int(resp.get("prompt_eval_count", 0) or 0),
                "eval_count": int(resp.get("eval_count", 0) or 0),
            }
        except Exception as exc:
            raw_text = None
            info = {"error": str(exc)}

    ms = int((time.time() - t0) * 1000)
    if raw_text is None or info.get("error"):
        err_clean = llm_handler._redact(info.get("error") or "เรียกโมเดลไม่สำเร็จ")[:260]
        return LlmConsoleResponse(
            ok=False,
            engine=engine,
            model=target_model,
            error_th=f"ทดสอบไม่สำเร็จ: {err_clean}",
            latency_ms=ms,
            system_prompt_preview=prompt_preview,
        )

    clean_reply = re.sub(r"<think>[\s\S]*?</think>", "", str(raw_text), flags=re.IGNORECASE).strip()
    return LlmConsoleResponse(
        ok=True,
        engine=engine,
        model=target_model,
        reply=clean_reply,
        latency_ms=ms,
        prompt_tokens=int(info.get("prompt_eval_count", 0) or 0),
        completion_tokens=int(info.get("eval_count", 0) or 0),
        system_prompt_preview=prompt_preview,
    )


@router.post("/debug/check", response_model=DebugCheckResponse)
def run_debug_check(req: DebugCheckRequest) -> DebugCheckResponse:
    _, player, _ = session_store.get_session()
    target_state = player if isinstance(player, dict) else {
        "stats": {"STR": 10, "DEX": 10, "CON": 10, "INT": 10, "WIS": 10, "CHA": 10},
        "proficiency_bonus": 2,
        "proficient_skills": [],
    }
    res = state_manager.resolve_check(
        stat=req.stat,
        difficulty=req.difficulty,
        state=target_state,
        advantage=req.advantage,
        skill=req.skill or None,
    )
    crit = bool(res.get("critical", False))
    fumb = bool(res.get("fumble", False))
    return DebugCheckResponse(
        stat=str(res.get("stat") or req.stat),
        skill=req.skill or None,
        dc=int(res.get("dc", 10) or 10),
        roll=int(res.get("roll", 1) or 1),
        modifier=int(res.get("modifier", 0) or 0),
        proficiency=int(res.get("proficiency", 0) or 0),
        total=int(res.get("total", 1) or 1),
        success=bool(res.get("success", False)),
        critical=crit,
        fumble=fumb,
        nat_badge=build_nat_badge(crit, fumb),
    )
