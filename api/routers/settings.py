"""
api/routers/settings.py — Phase 5 LLM Engine Settings & collapsible Debug Check (/settings).

Security Rules:
- NEVER return raw API keys; expose only *_has_api_key booleans.
- Debug check lives strictly here behind collapsible "เครื่องมือขั้นสูง" on /settings (§7).
"""

import os
import time

from fastapi import APIRouter, HTTPException

import llm_handler
import state_manager
from api.routers.engine import get_configured_engine, get_engine_status, probe_ollama_tags
from api.schemas import (
    DebugCheckRequest,
    DebugCheckResponse,
    LlmSettingsDTO,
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
    )


@router.get("/settings/llm", response_model=LlmSettingsDTO)
def get_llm_settings() -> LlmSettingsDTO:
    return _build_settings_dto()


@router.put("/settings/llm", response_model=LlmSettingsDTO)
def update_llm_settings(req: UpdateLlmSettingsRequest) -> LlmSettingsDTO:
    engine = (req.engine or "").strip().lower()
    if engine not in ("ollama", "gemini", "groq"):
        raise HTTPException(status_code=400, detail="Engine ต้องเป็น ollama, gemini หรือ groq เท่านั้น")

    clean_model = (req.model or "").strip() or None
    clean_key = (req.api_key or "").strip() or None

    if engine == "ollama":
        if clean_model:
            os.environ["OLLAMA_MODEL"] = clean_model
        llm_handler.set_active_engine("ollama")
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
