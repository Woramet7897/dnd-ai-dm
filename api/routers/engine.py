"""
api/routers/engine.py — Lightweight status check for the ACTUALLY configured engine (Ollama / Gemini / Groq).
STRICTLY zero LLM generation calls. Only probes Ollama when Ollama is the configured engine.
"""

import json
import os
import time
import urllib.request
from typing import List, Tuple

from fastapi import APIRouter

import llm_handler
from api.schemas import EngineStatusDTO

router = APIRouter(prefix="/api/engine", tags=["engine"])


def get_configured_engine() -> str:
    """
    Read the engine explicitly selected by the user ('openai_compat', 'ollama', 'gemini', or 'groq'),
    even when its API key is not yet set or is in cooldown (unlike get_active_engine() which falls back to ollama).
    """
    env_e = os.environ.get("LLM_ENGINE", "").strip().lower()
    if env_e in ("openai_compat", "ollama", "gemini", "groq"):
        return env_e

    gem_path = llm_handler.GEMINI_CONFIG_PATH
    grq_path = llm_handler.GROQ_CONFIG_PATH
    oai_path = llm_handler.OPENAI_COMPAT_CONFIG_PATH
    gem_cfg = llm_handler.load_gemini_config()
    grq_cfg = llm_handler.load_groq_config()
    oai_cfg = llm_handler.load_openai_compat_config()

    gem_eng = str(gem_cfg.get("engine") or "").strip().lower()
    grq_eng = str(grq_cfg.get("engine") or "").strip().lower()
    oai_eng = str(oai_cfg.get("engine") or "").strip().lower()

    candidates: List[Tuple[float, str]] = []
    if oai_eng in ("openai_compat", "ollama", "gemini", "groq"):
        mtime_oai = os.path.getmtime(oai_path) if os.path.isfile(oai_path) else 1.0
        candidates.append((mtime_oai, oai_eng))
    if gem_eng in ("openai_compat", "ollama", "gemini", "groq"):
        mtime_gem = os.path.getmtime(gem_path) if os.path.isfile(gem_path) else 1.0
        candidates.append((mtime_gem, gem_eng))
    if grq_eng in ("openai_compat", "ollama", "gemini", "groq"):
        mtime_grq = os.path.getmtime(grq_path) if os.path.isfile(grq_path) else 1.0
        candidates.append((mtime_grq, grq_eng))

    if candidates:
        candidates.sort(key=lambda item: item[0], reverse=True)
        return candidates[0][1]

    return "ollama"


def probe_ollama_tags(timeout_sec: float = 0.5) -> Tuple[bool, List[str]]:
    """
    Lightweight HTTP GET against local Ollama /api/tags (no LLM generation, will not spawn GUI tray app).
    """
    base_url = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434").rstrip("/")
    if not base_url.startswith("http"):
        base_url = f"http://{base_url}"
    url = f"{base_url}/api/tags"
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            if resp.status != 200:
                return False, []
            data = json.loads(resp.read().decode("utf-8", errors="replace"))
            models = []
            for m in data.get("models") or []:
                if isinstance(m, dict):
                    name = m.get("model") or m.get("name")
                    if name:
                        models.append(str(name))
            return True, models
    except Exception:
        return False, []


@router.get("/status", response_model=EngineStatusDTO)
def get_engine_status() -> EngineStatusDTO:
    # Optional dev-only mock override for screenshot verification without touching real config files
    mock_mode = os.environ.get("DND_DEV_MOCK_ENGINE_STATUS", "").strip().lower()
    if mock_mode == "ollama_ready":
        mock_model = os.environ.get("OLLAMA_MODEL", "").strip() or "gemma3:4b"
        return EngineStatusDTO(
            configured_engine="ollama",
            active_engine="ollama",
            active_model=mock_model,
            api_key_configured=False,
            ollama_reachable=True,
            ollama_models=[mock_model],
            ready=True,
            status_label=f"Ollama พร้อม · {mock_model}",
        )
    if mock_mode == "ollama_down":
        mock_model = os.environ.get("OLLAMA_MODEL", "").strip() or llm_handler.DEFAULT_MODEL
        return EngineStatusDTO(
            configured_engine="ollama",
            active_engine="ollama",
            active_model=mock_model,
            api_key_configured=False,
            ollama_reachable=False,
            ollama_models=[],
            ready=False,
            status_label="ติดต่อ Ollama ไม่ได้ · เปิดโปรแกรม Ollama หรือสลับ Engine",
        )
    if mock_mode == "gemini_nokey":
        return EngineStatusDTO(
            configured_engine="gemini",
            active_engine="ollama",
            active_model=llm_handler.DEFAULT_GEMINI_MODEL,
            api_key_configured=False,
            ollama_reachable=None,
            ollama_models=[],
            ready=False,
            status_label="Gemini · ยังไม่ได้ตั้ง API key",
        )

    configured = get_configured_engine()
    active_runtime = llm_handler.get_active_engine()
    now = time.time()

    if configured == "openai_compat":
        cfg = llm_handler.load_openai_compat_config()
        model = str(cfg.get("model") or llm_handler.DEFAULT_OPENAI_COMPAT_MODEL)
        preset = str(cfg.get("preset") or llm_handler.DEFAULT_OPENAI_COMPAT_PRESET)
        preset_short = {
            "openrouter": "OpenRouter",
            "typhoon": "Typhoon",
            "deepseek": "DeepSeek",
            "custom": "OpenAI-Compat",
        }.get(preset, "OpenAI-Compat")
        has_key = bool(llm_handler.get_openai_compat_api_key())
        if not has_key:
            return EngineStatusDTO(
                configured_engine="openai_compat",
                active_engine=active_runtime,
                active_model=model,
                api_key_configured=False,
                ollama_reachable=None,
                ollama_models=[],
                ready=False,
                status_label=f"{preset_short} · ยังไม่ได้ตั้ง API key",
            )
        if llm_handler._openai_compat_session_disabled:
            reason = llm_handler._openai_compat_disabled_reason or "API key ใช้ไม่ได้"
            return EngineStatusDTO(
                configured_engine="openai_compat",
                active_engine=active_runtime,
                active_model=model,
                api_key_configured=True,
                ollama_reachable=None,
                ollama_models=[],
                ready=False,
                status_label=f"{preset_short} · ตั้งค่าแล้ว ({reason})",
            )
        if now < llm_handler._openai_compat_cooldown_until:
            rem = max(1, int(llm_handler._openai_compat_cooldown_until - now))
            return EngineStatusDTO(
                configured_engine="openai_compat",
                active_engine=active_runtime,
                active_model=model,
                api_key_configured=True,
                ollama_reachable=None,
                ollama_models=[],
                ready=False,
                status_label=f"{preset_short} · ตั้งค่าแล้ว (พักโควตา {rem}s)",
            )
        return EngineStatusDTO(
            configured_engine="openai_compat",
            active_engine="openai_compat",
            active_model=model,
            api_key_configured=True,
            ollama_reachable=None,
            ollama_models=[],
            ready=True,
            status_label=f"{preset_short} · ตั้งค่าแล้ว ({model})",
        )

    if configured == "gemini":
        cfg = llm_handler.load_gemini_config()
        model = str(cfg.get("model") or llm_handler.DEFAULT_GEMINI_MODEL)
        has_key = bool(llm_handler.get_gemini_api_key())
        if not has_key:
            return EngineStatusDTO(
                configured_engine="gemini",
                active_engine=active_runtime,
                active_model=model,
                api_key_configured=False,
                ollama_reachable=None,
                ollama_models=[],
                ready=False,
                status_label="Gemini · ยังไม่ได้ตั้ง API key",
                )
        if llm_handler._gemini_session_disabled:
            reason = llm_handler._gemini_disabled_reason or "API key ใช้ไม่ได้"
            return EngineStatusDTO(
                configured_engine="gemini",
                active_engine=active_runtime,
                active_model=model,
                api_key_configured=True,
                ollama_reachable=None,
                ollama_models=[],
                ready=False,
                status_label=f"Gemini · ตั้งค่าแล้ว ({reason})",
                )
        if now < llm_handler._gemini_cooldown_until:
            rem = max(1, int(llm_handler._gemini_cooldown_until - now))
            return EngineStatusDTO(
                configured_engine="gemini",
                active_engine=active_runtime,
                active_model=model,
                api_key_configured=True,
                ollama_reachable=None,
                ollama_models=[],
                ready=False,
                status_label=f"Gemini · ตั้งค่าแล้ว (พักโควตา {rem}s)",
                )
        return EngineStatusDTO(
            configured_engine="gemini",
            active_engine="gemini",
            active_model=model,
            api_key_configured=True,
            ollama_reachable=None,
            ollama_models=[],
            ready=True,
            status_label=f"Gemini · ตั้งค่าแล้ว ({model})",
        )

    if configured == "groq":
        cfg = llm_handler.load_groq_config()
        model = str(cfg.get("model") or llm_handler.DEFAULT_GROQ_MODEL)
        has_key = bool(llm_handler.get_groq_api_key())
        if not has_key:
            return EngineStatusDTO(
                configured_engine="groq",
                active_engine=active_runtime,
                active_model=model,
                api_key_configured=False,
                ollama_reachable=None,
                ollama_models=[],
                ready=False,
                status_label="Groq · ยังไม่ได้ตั้ง API key",
                )
        if llm_handler._groq_session_disabled:
            reason = llm_handler._groq_disabled_reason or "API key ใช้ไม่ได้"
            return EngineStatusDTO(
                configured_engine="groq",
                active_engine=active_runtime,
                active_model=model,
                api_key_configured=True,
                ollama_reachable=None,
                ollama_models=[],
                ready=False,
                status_label=f"Groq · ตั้งค่าแล้ว ({reason})",
                )
        if now < llm_handler._groq_cooldown_until:
            rem = max(1, int(llm_handler._groq_cooldown_until - now))
            return EngineStatusDTO(
                configured_engine="groq",
                active_engine=active_runtime,
                active_model=model,
                api_key_configured=True,
                ollama_reachable=None,
                ollama_models=[],
                ready=False,
                status_label=f"Groq · ตั้งค่าแล้ว (พักโควตา {rem}s)",
                )
        return EngineStatusDTO(
            configured_engine="groq",
            active_engine="groq",
            active_model=model,
            api_key_configured=True,
            ollama_reachable=None,
            ollama_models=[],
            ready=True,
            status_label=f"Groq · ตั้งค่าแล้ว ({model})",
        )

    # Configured engine is local Ollama -> probe Ollama /api/tags
    ollama_ok, ollama_models = probe_ollama_tags(timeout_sec=0.5)
    preferred = os.environ.get("OLLAMA_MODEL") or (ollama_models[0] if ollama_models else llm_handler.DEFAULT_MODEL)

    if not ollama_ok:
        return EngineStatusDTO(
            configured_engine="ollama",
            active_engine="ollama",
            active_model=preferred,
            api_key_configured=False,
            ollama_reachable=False,
            ollama_models=[],
            ready=False,
            status_label="ติดต่อ Ollama ไม่ได้ · เปิดโปรแกรม Ollama หรือสลับ Engine",
        )

    if not ollama_models:
        return EngineStatusDTO(
            configured_engine="ollama",
            active_engine="ollama",
            active_model=preferred,
            api_key_configured=False,
            ollama_reachable=True,
            ollama_models=[],
            ready=False,
            status_label="Ollama เปิดอยู่ · ยังไม่มีโมเดลในเครื่อง",
        )

    return EngineStatusDTO(
        configured_engine="ollama",
        active_engine="ollama",
        active_model=preferred,
        api_key_configured=False,
        ollama_reachable=True,
        ollama_models=ollama_models,
        ready=True,
        status_label=f"Ollama พร้อม · {preferred}",
    )


@router.post("/reset-recommended", response_model=EngineStatusDTO)
def reset_recommended_engine() -> EngineStatusDTO:
    llm_handler.reset_openai_compat_state()
    llm_handler.reset_gemini_state()
    llm_handler.reset_groq_state()
    if llm_handler.get_openai_compat_api_key():
        llm_handler.set_active_engine("openai_compat")
    elif llm_handler.get_groq_api_key():
        llm_handler.set_active_engine("groq")
    elif llm_handler.get_gemini_api_key():
        llm_handler.set_active_engine("gemini")
    else:
        llm_handler.set_active_engine("ollama")
    return get_engine_status()
