"""
llm_handler.py — LLM Orchestration & Multi-Engine Routing Facade.

Modularized into the `llm/` package:
  - llm/providers.py : Cloud (Groq LPU, Google Gemini Flash) and Local (Ollama) provider clients
  - llm/prompts.py   : Tiered system prompt construction (Tiers 0-4), token budget, and single-pass parsing
  - llm/generator.py : Narrative response generation, state update extraction, and camp dialogue

All symbols and module-level runtime globals remain exposed on `llm_handler` for 100% backward compatibility.
"""

import logging
import os
from typing import Any, Dict, Optional

import paths
import validation

logger = logging.getLogger("llm_handler")
logger.setLevel(logging.DEBUG)
if not logger.handlers:
    _h = logging.StreamHandler()
    _h.setLevel(logging.DEBUG)
    _h.setFormatter(logging.Formatter("[LLM] %(levelname)s: %(message)s"))
    logger.addHandler(_h)

DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "llama3")
DEFAULT_NUM_CTX = 4096
MAX_PROMPT_RATIO = 0.70

GEMINI_CONFIG_PATH = os.path.join(paths.DATA_DIR, "gemini_config.json")
DEFAULT_GEMINI_MODEL = "gemini-3.6-flash"
KNOWN_SHUTDOWN_MODELS = {
    "gemini-2.0-flash",
    "gemini-2.0-flash-001",
    "gemini-2.0-flash-lite",
    "gemini-2.0-flash-lite-001",
}
GEMINI_COOLDOWN_SECONDS = 600

GROQ_CONFIG_PATH = os.path.join(paths.DATA_DIR, "groq_config.json")
DEFAULT_GROQ_MODEL = "qwen/qwen3.8-27b"
GROQ_AVAILABLE_MODELS = [
    "qwen/qwen3.8-27b",
    "openai/gpt-oss-120b",
    "openai/gpt-oss-20b",
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
]

OPENAI_COMPAT_CONFIG_PATH = os.path.join(paths.DATA_DIR, "openai_compat_config.json")
LLM_PREFERENCES_PATH = os.path.join(paths.DATA_DIR, "llm_preferences.json")
DEFAULT_OPENAI_COMPAT_PRESET = "openrouter"
DEFAULT_OPENAI_COMPAT_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_OPENAI_COMPAT_MODEL = "deepseek/deepseek-chat-v3-0324:free"
OPENAI_COMPAT_PRESETS: Dict[str, Dict[str, Any]] = {
    "openrouter": {
        "label": "OpenRouter (แนะนำ · ฟรี/ถูก หลายโมเดล · รองรับ 18+)",
        "base_url": "https://openrouter.ai/api/v1",
        "models": [
            "openrouter/free",
            "deepseek/deepseek-v3.2",
            "mistralai/mistral-nemo",
            "sao10k/l3.3-euryale-70b",
            "gryphe/mythomax-l2-13b",
            "deepseek/deepseek-chat-v3-0324:free",
        ],
    },
    "typhoon": {
        "label": "Typhoon API (SCB 10X · ภาษาไทยเฉพาะทาง)",
        "base_url": "https://api.opentyphoon.ai/v1",
        "models": [
            "typhoon-v2.1-12b-instruct",
            "typhoon-v2-70b-instruct",
        ],
    },
    "deepseek": {
        "label": "DeepSeek API (ภาษาไทยดี · ราคาประหยัด)",
        "base_url": "https://api.deepseek.com/v1",
        "models": [
            "deepseek-chat",
            "deepseek-reasoner",
        ],
    },
    "custom": {
        "label": "Custom OpenAI-Compatible (Together / Fireworks / LM Studio)",
        "base_url": "",
        "models": [],
    },
}

# Module-level state for Gemini, Groq & OpenAI-Compatible quota cooldown and session error tracking
_gemini_cooldown_until: float = 0.0
_gemini_session_disabled: bool = False
_gemini_disabled_reason: Optional[str] = None
_gemini_last_error_type: Optional[str] = None

_groq_cooldown_until: float = 0.0
_groq_session_disabled: bool = False
_groq_disabled_reason: Optional[str] = None
_groq_last_error_type: Optional[str] = None
_groq_models_cache: Dict[str, Any] = {"models": [], "expires_at": 0.0, "key": None}

_openai_compat_cooldown_until: float = 0.0
_openai_compat_session_disabled: bool = False
_openai_compat_disabled_reason: Optional[str] = None
_openai_compat_last_error_type: Optional[str] = None


# ── Re-export from llm/ submodules ────────────────────────────────────────────

from llm.providers import (
    DEFAULT_LLM_PREFERENCES,
    LLMProviderError,
    MODEL_NAME_PATTERN,
    _normalize_openai_compat_url,
    _redact,
    _update_gemini_config_fields,
    call_gemini_api,
    call_groq_api,
    call_openai_compat_api,
    decode_utf8_byte_stream,
    get_active_engine,
    resolve_turn_engine,
    get_cloud_failover_chain,
    get_gemini_api_key,
    get_gemini_daily_calls,
    get_gemini_status,
    get_gemini_user_daily_limit,
    get_groq_api_key,
    get_groq_available_models,
    get_groq_status,
    get_installed_models,
    get_openai_compat_api_key,
    get_openai_compat_status,
    get_pacific_date_str,
    increment_gemini_daily_calls,
    is_saved_gemini_pair,
    is_saved_groq_pair,
    is_saved_openai_compat_pair,
    iter_sse_data_lines,
    load_gemini_config,
    load_groq_config,
    load_llm_preferences,
    load_openai_compat_config,
    reset_gemini_state,
    reset_groq_state,
    reset_openai_compat_state,
    resolve_model,
    save_gemini_config,
    save_groq_config,
    save_llm_preferences,
    save_openai_compat_config,
    set_active_engine,
    set_gemini_user_daily_limit,
    stream_gemini_api,
    stream_groq_api,
    stream_openai_compat_api,
    test_gemini_connection,
    test_groq_connection,
    test_openai_compat_connection,
)

from llm.prompts import (
    CONDENSED_RULESET,
    DEFAULT_ACTION_SUGGESTIONS,
    EXTRACTION_INSTRUCTION,
    SINGLE_PASS_DIRECTIVE,
    SUGGESTIONS_DIRECTIVE,
    SUGGESTIONS_EMPTY_NOTICE,
    assemble_system_prompt,
    build_system_prompt_tiers,
    count_tokens,
    enforce_context_budget,
    extract_and_strip_single_pass,
    extract_and_strip_suggestions,
    format_llm_history,
    is_passive_exploration_turn,
    parse_single_pass_with_status,
    parse_suggestions_with_status,
)

from llm.generator import (
    describe_battle,
    NarrativeStreamFilter,
    ask_dm_out_of_character,
    compact_campaign_chapters,
    extract_state_updates,
    generate_camp_dialogue,
    generate_campfire_cutscene,
    generate_narrative_response,
    generate_notice_board_with_llm,
    is_combat_active,
    stream_narrative_response,
    summarize_campaign_segment,
)
