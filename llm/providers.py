"""
llm/providers.py — Cloud (Groq LPU, Google Gemini Flash) and Local (Ollama) LLM provider clients,
credential redaction, rate-limit cooldown management, and model resolution.
"""

import codecs
import datetime
import json
import logging
import math
import os
import re
import time
import zoneinfo
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

logger = logging.getLogger("llm_handler")

MODEL_NAME_PATTERN = re.compile(r"^[a-z0-9][a-z0-9.\-]*$")


def _redact(text: Any, key: Optional[str] = None) -> str:
    """Redact Gemini and Groq API keys and URL query parameters containing keys."""
    if text is None:
        return ""
    import llm_handler
    s = str(text)
    keys_to_redact = set()
    if key and str(key).strip():
        keys_to_redact.add(str(key).strip())
    gem_key = llm_handler.get_gemini_api_key()
    if gem_key and str(gem_key).strip():
        keys_to_redact.add(str(gem_key).strip())
    groq_key = llm_handler.get_groq_api_key()
    if groq_key and str(groq_key).strip():
        keys_to_redact.add(str(groq_key).strip())
    oai_key = llm_handler.get_openai_compat_api_key()
    if oai_key and str(oai_key).strip():
        keys_to_redact.add(str(oai_key).strip())

    for k in keys_to_redact:
        s = s.replace(k, "[REDACTED_API_KEY]")

    s = re.sub(r"([?&]key=)[^&\s'\"]+", r"\1[REDACTED_API_KEY]", s)
    s = re.sub(r"(Bearer\s+)[^&\s'\"]+", r"\1[REDACTED_API_KEY]", s)
    return s


def reset_gemini_state() -> None:
    """Reset Gemini runtime cooldown and session disabled state (for testing and UI reset)."""
    import llm_handler
    llm_handler._gemini_cooldown_until = 0.0
    llm_handler._gemini_session_disabled = False
    llm_handler._gemini_disabled_reason = None
    llm_handler._gemini_last_error_type = None


def get_pacific_date_str() -> str:
    """Return current date in US Pacific time (YYYY-MM-DD) where quota resets at midnight."""
    try:
        zi = zoneinfo.ZoneInfo("America/Los_Angeles")
        return datetime.datetime.now(zi).strftime("%Y-%m-%d")
    except Exception:
        tz_pacific = datetime.timezone(datetime.timedelta(hours=-7))
        return datetime.datetime.now(tz_pacific).strftime("%Y-%m-%d")


def get_gemini_daily_calls() -> int:
    """Retrieve number of successful Gemini calls today (Pacific time)."""
    import llm_handler
    cfg = llm_handler.load_gemini_config()
    daily = cfg.get("daily_calls", {})
    today_pt = llm_handler.get_pacific_date_str()
    if daily.get("date") == today_pt:
        return int(daily.get("count", 0))
    return 0


def _update_gemini_config_fields(**fields: Any) -> bool:
    """
    Safely update non-credential metadata fields (e.g. daily_calls, user_daily_limit)
    in data/gemini_config.json without touching api_key, model, or engine.
    """
    import llm_handler
    protected_fields = {"api_key", "model", "engine"}
    fields_to_write = {k: v for k, v in fields.items() if k not in protected_fields}
    if not fields_to_write:
        return False

    cfg_path = llm_handler.GEMINI_CONFIG_PATH
    existing_data: Dict[str, Any] = {}
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                content = f.read()
            parsed = json.loads(content)
            if not isinstance(parsed, dict):
                logger.warning("Gemini config file is not a valid JSON dictionary. Skipping metadata update to preserve file.")
                return False
            existing_data = parsed
        except Exception as ex:
            logger.warning(f"Gemini config file exists but is corrupt/unreadable: {ex}. Skipping metadata update to preserve file.")
            return False

    existing_data.update(fields_to_write)
    try:
        os.makedirs(os.path.dirname(cfg_path), exist_ok=True)
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(existing_data, f, indent=2)
        return True
    except Exception as ex:
        logger.warning(f"Failed to update Gemini config fields: {ex}")
        return False


def increment_gemini_daily_calls() -> int:
    """Increment successful Gemini call count for current Pacific date and persist."""
    import llm_handler
    today_pt = llm_handler.get_pacific_date_str()
    count = llm_handler.get_gemini_daily_calls() + 1
    daily_data = {"date": today_pt, "count": count}
    _update_gemini_config_fields(daily_calls=daily_data)
    return count


def get_gemini_user_daily_limit() -> Optional[int]:
    """Retrieve user-configured daily Gemini call limit if set."""
    import llm_handler
    cfg = llm_handler.load_gemini_config()
    lim = cfg.get("user_daily_limit")
    if lim is not None and str(lim).isdigit() and int(lim) > 0:
        return int(lim)
    return None


def set_gemini_user_daily_limit(limit: Optional[int]) -> None:
    """Save user-configured daily Gemini call limit."""
    _update_gemini_config_fields(user_daily_limit=limit)


def get_gemini_status() -> Dict[str, Any]:
    """Expose current Gemini status for UI and monitoring."""
    import llm_handler
    now = time.time()
    in_cooldown = now < llm_handler._gemini_cooldown_until
    return {
        "engine": llm_handler.get_active_engine(),
        "cooldown_until": llm_handler._gemini_cooldown_until if in_cooldown else None,
        "cooldown_seconds_remaining": int(llm_handler._gemini_cooldown_until - now) if in_cooldown else 0,
        "session_disabled": llm_handler._gemini_session_disabled,
        "disabled_reason": llm_handler._gemini_disabled_reason,
        "last_error_type": llm_handler._gemini_last_error_type,
        "calls_today": llm_handler.get_gemini_daily_calls(),
    }


def load_gemini_config() -> Dict[str, Any]:
    """Load local Gemini API configuration if present, substituting shutdown models."""
    import llm_handler
    cfg_path = llm_handler.GEMINI_CONFIG_PATH
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            saved_model = cfg.get("model")
            if saved_model in llm_handler.KNOWN_SHUTDOWN_MODELS:
                logger.warning(
                    f"Configured model '{saved_model}' is shut down. "
                    f"Substituting default '{llm_handler.DEFAULT_GEMINI_MODEL}'."
                )
                cfg["model"] = llm_handler.DEFAULT_GEMINI_MODEL
            return cfg
        except Exception:
            return {}
    return {}


def save_gemini_config(
    api_key: str,
    model: str = "gemini-3.6-flash",
    engine: str = "gemini",
    reset_state: bool = True,
    **kwargs: Any,
) -> bool:
    """Save Gemini API configuration locally in data/gemini_config.json."""
    import llm_handler
    clean_model = model.strip() if model else llm_handler.DEFAULT_GEMINI_MODEL
    if not MODEL_NAME_PATTERN.match(clean_model):
        logger.warning(
            f"Model name '{clean_model}' does not match allowed pattern. "
            "Configuration was not saved."
        )
        return False
    cfg_path = llm_handler.GEMINI_CONFIG_PATH
    try:
        os.makedirs(os.path.dirname(cfg_path), exist_ok=True)
        existing = {}
        if os.path.exists(cfg_path):
            try:
                with open(cfg_path, "r", encoding="utf-8") as f:
                    existing = json.load(f)
            except Exception:
                existing = {}
        existing["api_key"] = api_key.strip()
        existing["model"] = clean_model
        existing["engine"] = engine.strip()
        for k, v in kwargs.items():
            existing[k] = v
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(existing, f, indent=2)
        if reset_state:
            reset_gemini_state()
        return True
    except Exception as ex:
        logger.error(f"Failed to save Gemini config: {ex}")
        return False


def get_gemini_api_key() -> Optional[str]:
    """Retrieve Gemini API Key from environment or local config file."""
    import llm_handler
    env_k = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if env_k and env_k.strip():
        return env_k.strip()
    cfg = llm_handler.load_gemini_config()
    cfg_k = cfg.get("api_key")
    if cfg_k and str(cfg_k).strip():
        return str(cfg_k).strip()
    return None


def load_groq_config() -> Dict[str, Any]:
    """Load Groq API configuration from data/groq_config.json."""
    import llm_handler
    cfg_path = llm_handler.GROQ_CONFIG_PATH
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            return {}
    return {}


def reset_groq_state() -> None:
    """Reset Groq runtime cooldown and session disabled state (for testing and UI reset)."""
    import llm_handler
    llm_handler._groq_cooldown_until = 0.0
    llm_handler._groq_session_disabled = False
    llm_handler._groq_disabled_reason = None
    llm_handler._groq_last_error_type = None


def get_groq_status() -> Dict[str, Any]:
    """Expose current Groq status for UI and monitoring."""
    import llm_handler
    now = time.time()
    in_cooldown = now < llm_handler._groq_cooldown_until
    return {
        "engine": llm_handler.get_active_engine(),
        "cooldown_until": llm_handler._groq_cooldown_until if in_cooldown else None,
        "cooldown_seconds_remaining": int(llm_handler._groq_cooldown_until - now) if in_cooldown else 0,
        "session_disabled": llm_handler._groq_session_disabled,
        "disabled_reason": llm_handler._groq_disabled_reason,
        "last_error_type": llm_handler._groq_last_error_type,
    }


def set_active_engine(engine: str) -> None:
    """Safely switch active engine by updating ONLY the 'engine' field in config files."""
    import llm_handler
    clean_eng = str(engine).lower().strip()

    try:
        grq_data: Dict[str, Any] = {}
        if os.path.exists(llm_handler.GROQ_CONFIG_PATH):
            with open(llm_handler.GROQ_CONFIG_PATH, "r", encoding="utf-8") as f:
                parsed = json.load(f)
                if isinstance(parsed, dict):
                    grq_data = parsed
        grq_data["engine"] = clean_eng
        os.makedirs(os.path.dirname(llm_handler.GROQ_CONFIG_PATH), exist_ok=True)
        with open(llm_handler.GROQ_CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(grq_data, f, indent=2)
    except Exception as ex:
        logger.error(f"set_active_engine: failed to update Groq config: {ex}")

    try:
        gem_data: Dict[str, Any] = {}
        if os.path.exists(llm_handler.GEMINI_CONFIG_PATH):
            with open(llm_handler.GEMINI_CONFIG_PATH, "r", encoding="utf-8") as f:
                parsed = json.load(f)
                if isinstance(parsed, dict):
                    gem_data = parsed
        gem_data["engine"] = clean_eng
        os.makedirs(os.path.dirname(llm_handler.GEMINI_CONFIG_PATH), exist_ok=True)
        with open(llm_handler.GEMINI_CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(gem_data, f, indent=2)
    except Exception as ex:
        logger.error(f"set_active_engine: failed to update Gemini config: {ex}")

    if clean_eng == "openai_compat" or os.path.exists(llm_handler.OPENAI_COMPAT_CONFIG_PATH):
        try:
            oai_data: Dict[str, Any] = {}
            if os.path.exists(llm_handler.OPENAI_COMPAT_CONFIG_PATH):
                with open(llm_handler.OPENAI_COMPAT_CONFIG_PATH, "r", encoding="utf-8") as f:
                    parsed = json.load(f)
                    if isinstance(parsed, dict):
                        oai_data = parsed
            oai_data["engine"] = clean_eng
            os.makedirs(os.path.dirname(llm_handler.OPENAI_COMPAT_CONFIG_PATH), exist_ok=True)
            with open(llm_handler.OPENAI_COMPAT_CONFIG_PATH, "w", encoding="utf-8") as f:
                json.dump(oai_data, f, indent=2)
        except Exception as ex:
            logger.error(f"set_active_engine: failed to update OpenAI-Compatible config: {ex}")


def get_groq_available_models(api_key: Optional[str] = None) -> List[str]:
    """Retrieve list of active text models from Groq API or return default list (cached for 10 min)."""
    import llm_handler
    now = time.time()
    key = api_key or llm_handler.get_groq_api_key()

    cache = llm_handler._groq_models_cache
    if cache.get("models") and now < cache.get("expires_at", 0.0):
        if not key or cache.get("key") == key:
            return list(cache["models"])

    import requests
    if key:
        try:
            resp = requests.get(
                "https://api.groq.com/openai/v1/models",
                headers={"Authorization": f"Bearer {key}"},
                timeout=5,
            )
            if resp.status_code == 200:
                data = resp.json()
                models = [
                    m["id"] for m in data.get("data", [])
                    if isinstance(m, dict) and "id" in m and not m["id"].startswith("whisper")
                ]
                if models:
                    sorted_models = sorted(models)
                    llm_handler._groq_models_cache = {
                        "models": sorted_models,
                        "expires_at": now + 600,
                        "key": key,
                    }
                    return sorted_models
            else:
                logger.warning(_redact(f"Failed to fetch Groq models (HTTP {resp.status_code}): {resp.text[:200]}", key))
        except Exception as ex:
            logger.debug(_redact(f"get_groq_available_models failed: {ex}", key))

    return list(llm_handler.GROQ_AVAILABLE_MODELS)


def save_groq_config(
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    engine: Optional[str] = None,
    **kwargs: Any,
) -> bool:
    """Save Groq API configuration locally in data/groq_config.json."""
    import llm_handler
    cfg_path = llm_handler.GROQ_CONFIG_PATH
    try:
        os.makedirs(os.path.dirname(cfg_path), exist_ok=True)
        existing = llm_handler.load_groq_config()
        if api_key is not None:
            existing["api_key"] = api_key.strip()
        if model is not None:
            existing["model"] = model.strip()
        if engine is not None:
            existing["engine"] = engine.strip()
        for k, v in kwargs.items():
            existing[k] = v
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(existing, f, indent=2)
        return True
    except Exception as ex:
        logger.error(f"Failed to save Groq config: {ex}")
        return False


def get_groq_api_key() -> Optional[str]:
    """Retrieve Groq API Key from environment or local config file."""
    import llm_handler
    env_k = os.environ.get("GROQ_API_KEY")
    if env_k and env_k.strip():
        return env_k.strip()
    cfg = llm_handler.load_groq_config()
    cfg_k = cfg.get("api_key")
    if cfg_k and str(cfg_k).strip():
        return str(cfg_k).strip()
    return None


def get_active_engine() -> str:
    """Return active LLM engine: 'openai_compat', 'groq', 'gemini' or 'ollama'."""
    import llm_handler
    now = time.time()
    env_e = os.environ.get("LLM_ENGINE")
    if env_e:
        engine = env_e.lower().strip()
        if engine == "openai_compat":
            if not llm_handler._openai_compat_session_disabled and now >= llm_handler._openai_compat_cooldown_until:
                return "openai_compat"
            return "ollama"
        if engine == "groq":
            if not llm_handler._groq_session_disabled and now >= llm_handler._groq_cooldown_until:
                return "groq"
            return "ollama"
        elif engine == "gemini":
            if not llm_handler._gemini_session_disabled and now >= llm_handler._gemini_cooldown_until:
                return "gemini"
            return "ollama"
        return engine

    oai_cfg = llm_handler.load_openai_compat_config()
    if oai_cfg.get("engine") == "openai_compat" and llm_handler.get_openai_compat_api_key():
        if not llm_handler._openai_compat_session_disabled and now >= llm_handler._openai_compat_cooldown_until:
            return "openai_compat"

    groq_cfg = llm_handler.load_groq_config()
    if groq_cfg.get("engine") == "groq" and llm_handler.get_groq_api_key():
        if not llm_handler._groq_session_disabled and now >= llm_handler._groq_cooldown_until:
            return "groq"

    cfg = llm_handler.load_gemini_config()
    if cfg.get("engine") == "gemini" and llm_handler.get_gemini_api_key():
        if not llm_handler._gemini_session_disabled and now >= llm_handler._gemini_cooldown_until:
            return "gemini"

    return "ollama"


def _groq_max_tokens(model: str, is_stream: bool = False, response_json: bool = False) -> int:
    """Keep Groq qwen3 requests strictly under the 1,000 OTPM free-tier output ceiling."""
    if "qwen3" in (model or "").lower():
        return 600 if response_json else 850
    return 2048 if is_stream else 4096


def _parse_groq_short_wait_seconds(body_text: str, headers: Any = None) -> Optional[float]:
    """Return short per-minute wait seconds (<= 12s) from Groq 429 responses, or None for daily/long limits."""
    low = (body_text or "").lower()
    if "per day" in low or "tpd" in low or "rpd" in low:
        return None
    m = re.search(r"try again in\s+(\d+(?:\.\d+)?)s", body_text or "", flags=re.IGNORECASE)
    if m:
        try:
            val = float(m.group(1))
            if val > 0:
                return val
        except ValueError:
            pass
    if headers is not None:
        raw_ra = headers.get("retry-after") or headers.get("Retry-After")
        if raw_ra is not None:
            try:
                val = float(raw_ra)
                if 0 < val <= 12.0:
                    return val
            except (ValueError, TypeError):
                pass
    return None


def call_groq_api(
    messages: List[Dict[str, str]],
    model: Optional[str] = None,
    temperature: float = 0.7,
    response_json: bool = False,
    api_key: Optional[str] = None,
    bypass_state: bool = False,
) -> Tuple[Optional[str], Dict[str, Any]]:
    """Call Groq Cloud REST API directly using requests."""
    import llm_handler
    now = time.time()

    if not bypass_state:
        if llm_handler._groq_session_disabled:
            return None, {
                "error": f"Groq disabled for this session: {llm_handler._groq_disabled_reason or 'Error'}",
                "error_type": "disabled",
                "elapsed_seconds": 0.0,
            }
        if now < llm_handler._groq_cooldown_until:
            remaining = int(llm_handler._groq_cooldown_until - now)
            return None, {
                "error": f"Groq quota cooldown active ({remaining}s remaining)",
                "error_type": "cooldown",
                "elapsed_seconds": 0.0,
            }

    import requests
    key = api_key or llm_handler.get_groq_api_key()
    if not key:
        return None, {"error": "Missing Groq API Key", "error_type": "auth", "elapsed_seconds": 0.0}

    cfg = llm_handler.load_groq_config()
    chosen_model = model or cfg.get("model") or llm_handler.DEFAULT_GROQ_MODEL
    url = "https://api.groq.com/openai/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
    }
    payload: Dict[str, Any] = {
        "model": chosen_model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": _groq_max_tokens(chosen_model, is_stream=False, response_json=response_json),
    }
    if response_json:
        payload["response_format"] = {"type": "json_object"}

    start_t = time.time()
    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=25)
        if resp.status_code == 429:
            first_text = _redact(resp.text or "", key)
            short_wait = _parse_groq_short_wait_seconds(first_text, resp.headers)
            if short_wait is not None and 0 < short_wait <= 12.0:
                sleep_s = min(short_wait + 0.35, 12.5)
                logger.info(
                    f"Groq short OTPM/TPM burst limit (retry in {short_wait:.2f}s). "
                    f"Waiting {sleep_s:.2f}s and retrying once with reduced max_tokens."
                )
                time.sleep(sleep_s)
                payload["max_tokens"] = min(int(payload["max_tokens"]), 650)
                resp = requests.post(url, json=payload, headers=headers, timeout=25)

        elapsed = time.time() - start_t
        if resp.status_code != 200:
            resp_text = resp.text or ""
            resp_text = _redact(resp_text, key)
            truncated_body = resp_text[:300] + "..." if len(resp_text) > 300 else resp_text
            err_msg = _redact(f"HTTP {resp.status_code}: {truncated_body}", key)

            if resp.status_code == 429:
                error_type = "quota"
            elif resp.status_code in (401, 403):
                error_type = "auth"
            elif resp.status_code == 404 or "model_not_found" in resp_text:
                error_type = "not_found"
            elif resp.status_code >= 500:
                error_type = "server_error"
            else:
                error_type = "other"

            if bypass_state:
                logger.warning(_redact(f"Groq connection test failed ({error_type}, HTTP {resp.status_code}): {truncated_body}", key))
            else:
                if error_type == "quota":
                    parsed_wait = _parse_groq_short_wait_seconds(resp_text, resp.headers)
                    if parsed_wait is not None and parsed_wait > 0:
                        cooldown_secs = int(math.ceil(parsed_wait)) + 1
                    else:
                        retry_header = resp.headers.get("retry-after") or resp.headers.get("Retry-After")
                        try:
                            cooldown_secs = int(retry_header) if retry_header else 60
                        except (ValueError, TypeError):
                            cooldown_secs = 60
                    llm_handler._groq_cooldown_until = time.time() + cooldown_secs
                    llm_handler._groq_last_error_type = "quota"
                    logger.warning(_redact(f"Groq rate limit exceeded (HTTP 429). Cooldown activated for {cooldown_secs}s. Falling back to Ollama.", key))
                elif error_type == "auth":
                    llm_handler._groq_session_disabled = True
                    llm_handler._groq_disabled_reason = "Authentication failed (Invalid Groq API key)"
                    llm_handler._groq_last_error_type = "auth"
                    logger.error(_redact(f"Groq authentication failed (HTTP {resp.status_code}): {truncated_body}. Groq disabled for this session.", key))
                elif error_type == "not_found":
                    llm_handler._groq_session_disabled = True
                    llm_handler._groq_disabled_reason = f"Model '{chosen_model}' not found (HTTP 404)"
                    llm_handler._groq_last_error_type = "not_found"
                    logger.error(_redact(f"Groq model '{chosen_model}' not found (HTTP 404). Groq disabled for this session.", key))
                else:
                    llm_handler._groq_last_error_type = error_type
                    logger.error(_redact(f"Groq API returned error: {err_msg}", key))

            return None, {"error": _redact(err_msg, key), "error_type": error_type, "elapsed_seconds": elapsed}

        data = resp.json()
        choices = data.get("choices", [])
        if not choices:
            return "", {"elapsed_seconds": elapsed}
        text = choices[0].get("message", {}).get("content", "")
        usage = data.get("usage", {})
        metrics = {
            "eval_count": usage.get("completion_tokens", 0),
            "prompt_eval_count": usage.get("prompt_tokens", 0),
            "eval_duration": 0,
            "total_duration": 0,
            "elapsed_seconds": elapsed,
            "engine": "groq",
            "model": chosen_model,
        }
        return text, metrics
    except Exception as ex:
        elapsed = time.time() - start_t
        redacted_ex = _redact(str(ex), key)
        if isinstance(ex, requests.exceptions.Timeout):
            error_type = "timeout"
            logger.warning(_redact(f"Groq API call timed out after {elapsed:.2f}s. Falling back to Ollama.", key))
        elif isinstance(ex, requests.exceptions.RequestException):
            error_type = "network"
            logger.error(_redact(f"Groq API network error after {elapsed:.2f}s: {redacted_ex}. Falling back to Ollama.", key))
        else:
            error_type = "other"
            logger.error(_redact(f"Groq API call failed after {elapsed:.2f}s: {redacted_ex}", key))
        return None, {"error": redacted_ex, "error_type": error_type, "elapsed_seconds": elapsed}


def is_saved_groq_pair(api_key: Optional[str], model: Optional[str]) -> bool:
    """Check if the given (api_key, model) matches the currently configured / active Groq pair."""
    import llm_handler
    cfg = llm_handler.load_groq_config()
    configured_key = (llm_handler.get_groq_api_key() or "").strip()
    configured_model = (cfg.get("model") or llm_handler.DEFAULT_GROQ_MODEL).strip()

    test_k = (api_key or "").strip()
    test_m = (model or llm_handler.DEFAULT_GROQ_MODEL).strip()
    return (test_k == configured_key) and (test_m == configured_model)


def test_groq_connection(api_key: str, model: Optional[str] = None) -> Tuple[bool, str]:
    """Test Groq API connectivity with a simple ping prompt."""
    import llm_handler
    if not api_key or not api_key.strip():
        return False, "Groq API Key ว่างเปล่า"
    chosen_model = model or llm_handler.DEFAULT_GROQ_MODEL
    msgs = [{"role": "user", "content": "Reply with 'OK' only."}]
    txt, metrics = llm_handler.call_groq_api(
        messages=msgs,
        model=chosen_model,
        api_key=api_key.strip(),
        bypass_state=True,
    )
    if txt is not None:
        if is_saved_groq_pair(api_key, chosen_model):
            reset_groq_state()
        elapsed = metrics.get("elapsed_seconds", 0)
        return True, _redact(f"เชื่อมต่อ Groq สำเร็จใน {elapsed:.2f}s! ({chosen_model})", api_key)
    err = metrics.get("error", "Unknown error")
    if "404" in err or "model_not_found" in err:
        available = llm_handler.get_groq_available_models(api_key=api_key.strip())
        if available:
            return False, _redact(f"ไม่พบโมเดล '{chosen_model}' ในบัญชีนี้ โมเดลที่ใช้ได้คือ: {', '.join(available[:4])}", api_key)
    return False, _redact(f"เชื่อมต่อไม่สำเร็จ: {err}", api_key)


def call_gemini_api(
    contents: List[Dict[str, Any]],
    system_instruction: Optional[str] = None,
    temperature: float = 0.7,
    response_mime_type: Optional[str] = None,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    bypass_state: bool = False,
) -> Tuple[Optional[str], Dict[str, Any]]:
    """Call Google Gemini REST API directly using requests."""
    import llm_handler
    import requests

    now = time.time()
    if not bypass_state:
        if llm_handler._gemini_session_disabled:
            return None, {
                "error": _redact(f"Gemini is disabled for this session: {llm_handler._gemini_disabled_reason}", api_key),
                "error_type": llm_handler._gemini_last_error_type or "other",
                "elapsed_seconds": 0.0,
            }
        if now < llm_handler._gemini_cooldown_until:
            rem = int(llm_handler._gemini_cooldown_until - now)
            return None, {
                "error": _redact(f"Gemini quota cooldown active ({rem}s remaining)", api_key),
                "error_type": "quota",
                "elapsed_seconds": 0.0,
            }

    key = api_key or llm_handler.get_gemini_api_key()
    if not key:
        if not bypass_state:
            llm_handler._gemini_last_error_type = "auth"
        return None, {"error": "Missing Gemini API Key", "error_type": "auth", "elapsed_seconds": 0.0}

    cfg = llm_handler.load_gemini_config()
    chosen_model = model or cfg.get("model") or llm_handler.DEFAULT_GEMINI_MODEL
    if chosen_model in llm_handler.KNOWN_SHUTDOWN_MODELS:
        logger.warning(
            _redact(
                f"Requested model '{chosen_model}' is shut down. "
                f"Substituting default '{llm_handler.DEFAULT_GEMINI_MODEL}'.",
                key,
            )
        )
        chosen_model = llm_handler.DEFAULT_GEMINI_MODEL
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{chosen_model}:generateContent"

    payload: Dict[str, Any] = {
        "contents": contents,
        "generationConfig": {
            "temperature": temperature,
            "maxOutputTokens": 4096,
        }
    }
    if system_instruction:
        payload["systemInstruction"] = {
            "parts": [{"text": system_instruction}]
        }
    if response_mime_type:
        payload["generationConfig"]["responseMimeType"] = response_mime_type

    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": key,
    }

    start_t = time.time()
    try:
        resp = requests.post(
            url,
            json=payload,
            headers=headers,
            timeout=25
        )
        elapsed = time.time() - start_t
        if resp.status_code != 200:
            resp_text = resp.text or ""
            resp_text = _redact(resp_text, key)
            truncated_body = resp_text[:300] + "..." if len(resp_text) > 300 else resp_text
            err_msg = _redact(f"HTTP {resp.status_code}: {truncated_body}", key)

            if resp.status_code == 429 or "RESOURCE_EXHAUSTED" in resp_text:
                error_type = "quota"
            elif resp.status_code in (401, 403) or "PERMISSION_DENIED" in resp_text or "API_KEY_INVALID" in resp_text:
                error_type = "auth"
            elif resp.status_code == 404:
                error_type = "not_found"
            else:
                error_type = "other"

            if bypass_state:
                logger.warning(
                    _redact(
                        f"Gemini connection test failed ({error_type}, HTTP {resp.status_code}): {truncated_body}",
                        key,
                    )
                )
            else:
                if error_type == "quota":
                    llm_handler._gemini_cooldown_until = time.time() + llm_handler.GEMINI_COOLDOWN_SECONDS
                    llm_handler._gemini_last_error_type = "quota"
                    logger.warning(
                        _redact(
                            f"Gemini quota exhausted (HTTP {resp.status_code}). "
                            f"Cooldown activated for {llm_handler.GEMINI_COOLDOWN_SECONDS}s. Falling back to Ollama.",
                            key,
                        )
                    )
                elif error_type == "auth":
                    llm_handler._gemini_session_disabled = True
                    llm_handler._gemini_disabled_reason = "Authentication failed (Invalid API key)"
                    llm_handler._gemini_last_error_type = "auth"
                    logger.error(
                        _redact(
                            f"Gemini authentication failed (HTTP {resp.status_code}): {truncated_body}. "
                            "Gemini has been disabled for this session. Please check your API key at https://aistudio.google.com/app/apikey",
                            key,
                        )
                    )
                elif error_type == "not_found":
                    llm_handler._gemini_session_disabled = True
                    llm_handler._gemini_disabled_reason = (
                        f"Model '{chosen_model}' not found or project lacks access (HTTP 404). "
                        "Choose another model and press 'ทดสอบ'."
                    )
                    llm_handler._gemini_last_error_type = "not_found"
                    logger.error(
                        _redact(
                            f"Gemini model '{chosen_model}' not found (HTTP 404). "
                            "Model may be shut down or the API key's project may not have access to this model. "
                            "Gemini has been disabled for this session. Please choose an active model in AI settings and press 'ทดสอบ' (Test) to reactivate.",
                            key,
                        )
                    )
                else:
                    llm_handler._gemini_last_error_type = "other"
                    logger.error(_redact(f"Gemini API returned error: {err_msg}", key))

            return None, {"error": _redact(err_msg, key), "error_type": error_type, "elapsed_seconds": elapsed}

        data = resp.json()
        candidates = data.get("candidates", [])
        if not candidates:
            if bypass_state:
                logger.warning("Gemini connection test failed: No candidates returned by Gemini")
            else:
                llm_handler._gemini_last_error_type = "other"
            return None, {"error": "No candidates returned by Gemini", "error_type": "other", "elapsed_seconds": elapsed}

        first_cand = candidates[0]
        text = first_cand.get("content", {}).get("parts", [{}])[0].get("text", "")
        usage = data.get("usageMetadata", {})
        calls_today = llm_handler.get_gemini_daily_calls() if bypass_state else llm_handler.increment_gemini_daily_calls()
        metrics = {
            "eval_count": usage.get("candidatesTokenCount", 0),
            "prompt_eval_count": usage.get("promptTokenCount", 0),
            "eval_duration": 0,
            "total_duration": 0,
            "elapsed_seconds": elapsed,
            "engine": "gemini",
            "model": chosen_model,
            "calls_today": calls_today,
        }
        return text, metrics
    except Exception as ex:
        elapsed = time.time() - start_t
        redacted_ex = _redact(str(ex), key)
        if isinstance(ex, requests.Timeout):
            error_type = "timeout"
        elif isinstance(ex, (requests.ConnectionError, requests.RequestException)):
            error_type = "network"
        else:
            error_type = "other"

        if bypass_state:
            logger.warning(
                _redact(
                    f"Gemini connection test failed ({error_type}): {redacted_ex}",
                    key,
                )
            )
        else:
            llm_handler._gemini_last_error_type = error_type
            if error_type == "timeout":
                logger.warning(
                    _redact(
                        f"Gemini API call timed out after {elapsed:.2f}s: {redacted_ex}. "
                        "Falling back to Ollama without cooldown.",
                        key,
                    )
                )
            elif error_type == "network":
                logger.error(
                    _redact(
                        f"Gemini API network error after {elapsed:.2f}s: {redacted_ex}. "
                        "Falling back to Ollama.",
                        key,
                    )
                )
            else:
                logger.error(_redact(f"Gemini API call failed after {elapsed:.2f}s: {redacted_ex}", key))

        return None, {"error": redacted_ex, "error_type": error_type, "elapsed_seconds": elapsed}


def is_saved_gemini_pair(api_key: Optional[str], model: Optional[str]) -> bool:
    """Check if the given (api_key, model) matches the currently configured / active pair."""
    import llm_handler
    cfg = llm_handler.load_gemini_config()
    configured_key = (llm_handler.get_gemini_api_key() or "").strip()
    configured_model = (cfg.get("model") or llm_handler.DEFAULT_GEMINI_MODEL).strip()

    test_k = (api_key or "").strip()
    test_m = (model or llm_handler.DEFAULT_GEMINI_MODEL).strip()
    return (test_k == configured_key) and (test_m == configured_model)


def test_gemini_connection(api_key: str, model: str = "gemini-3.6-flash") -> Tuple[bool, str]:
    """Test Gemini API connectivity with a simple ping prompt."""
    import llm_handler
    res, metrics = llm_handler.call_gemini_api(
        contents=[{"role": "user", "parts": [{"text": "Reply with 'OK' only."}]}],
        api_key=api_key,
        model=model,
        temperature=0.1,
        bypass_state=True,
    )
    if res is not None:
        if is_saved_gemini_pair(api_key, model):
            reset_gemini_state()

        elapsed = metrics.get("elapsed_seconds", 0)
        return True, f"เชื่อมต่อสำเร็จใน {elapsed:.2f}s! ({model})"
    return False, metrics.get("error", "Unknown error")


def get_installed_models(client: Optional[Any] = None) -> List[str]:
    """Retrieve list of locally installed model names from Ollama (returns [] if Ollama is not running/installed)."""
    try:
        if client is not None:
            if hasattr(client, "list") and callable(client.list):
                res = client.list()
            else:
                return []
        else:
            import ollama
            res = ollama.list()

        models = []
        raw_list = getattr(res, "models", None)
        if raw_list is None and isinstance(res, dict):
            raw_list = res.get("models", [])
        if raw_list:
            for m in raw_list:
                name = getattr(m, "model", None) or getattr(m, "name", None)
                if not name and isinstance(m, dict):
                    name = m.get("model") or m.get("name")
                if name:
                    models.append(str(name))
        return models
    except Exception:
        return []


def resolve_model(model: Optional[str] = None, client: Optional[Any] = None) -> str:
    """Resolve model to use across Ollama or mock clients."""
    import llm_handler
    if client is not None:
        return model if model else llm_handler.DEFAULT_MODEL

    env_m = os.environ.get("OLLAMA_MODEL")
    if env_m:
        return env_m

    if model and model != "llama3" and model != llm_handler.DEFAULT_MODEL:
        return model

    installed = llm_handler.get_installed_models()
    if installed:
        if "llama3" in installed or "llama3:latest" in installed:
            return "llama3"
        typhoon_candidates = [m for m in installed if "typhoon2-8b" in m or "typhoon" in m]
        if typhoon_candidates:
            return typhoon_candidates[0]
        qwen_candidates = [m for m in installed if "qwen" in m.lower()]
        if qwen_candidates:
            return qwen_candidates[0]
        return installed[0]

    return model if model else llm_handler.DEFAULT_MODEL


class LLMProviderError(RuntimeError):
    """Structured LLM provider error preserving error_type and engine name."""

    def __init__(self, message: str, error_type: str = "other", engine: str = "ollama"):
        super().__init__(message)
        self.error_type = error_type
        self.engine = engine


def decode_utf8_byte_stream(byte_chunks: Iterable[bytes]) -> Iterator[str]:
    """
    Decode raw UTF-8 byte chunks incrementally using Python's incremental UTF-8 decoder.
    Prevents 3-byte Thai UTF-8 sequences (e.g. 0xE0 0xB8 ...) from splitting mid-character across TCP frames.
    """
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    for chunk in byte_chunks:
        if not chunk:
            continue
        text = decoder.decode(chunk, final=False)
        if text:
            yield text
    tail = decoder.decode(b"", final=True)
    if tail:
        yield tail


def iter_sse_data_lines(byte_chunks: Iterable[bytes], *, include_done: bool = False) -> Iterator[str]:
    """Yield decoded SSE 'data:' payload strings from raw byte chunks safely using incremental UTF-8 decoding."""
    buf = ""
    for piece in decode_utf8_byte_stream(byte_chunks):
        buf += piece
        while "\n" in buf:
            line, buf = buf.split("\n", 1)
            line = line.rstrip("\r")
            if line.startswith("data:"):
                payload = line[5:].strip()
                if payload and (include_done or payload != "[DONE]"):
                    yield payload
    rem = buf.strip()
    if rem.startswith("data:"):
        payload = rem[5:].strip()
        if payload and (include_done or payload != "[DONE]"):
            yield payload


def _chat_deltas(resp, engine, stop_event, require_terminal):
    finished = False
    for data in iter_sse_data_lines(resp.raw.stream(256, decode_content=True), include_done=True):
        if stop_event is not None and stop_event.is_set():
            return
        if data == "[DONE]":
            return
        obj = json.loads(data)
        if obj.get("error"):
            raise LLMProviderError("Provider stream error", error_type="server_error", engine=engine)
        choices = obj.get("choices") or []
        if not choices:
            continue
        reason = choices[0].get("finish_reason")
        if reason and reason != "stop":
            raise LLMProviderError(f"Stream interrupted ({reason})", error_type="invalid_response", engine=engine)
        finished = finished or reason == "stop"
        delta = (choices[0].get("delta") or {}).get("content")
        if delta:
            yield str(delta)
    if require_terminal and not finished:
        raise LLMProviderError("Stream ended prematurely", error_type="network", engine=engine)


def stream_groq_api(
    messages: List[Dict[str, str]],
    model: Optional[str] = None,
    temperature: float = 0.7,
    api_key: Optional[str] = None,
    stop_event: Optional[Any] = None,
    require_terminal: bool = False,
) -> Iterator[str]:
    """Stream text deltas from Groq Chat Completions SSE API with incremental UTF-8 decoding."""
    import llm_handler
    import requests

    now = time.time()
    if llm_handler._groq_session_disabled:
        raise LLMProviderError(
            _redact(f"Groq is disabled for this session: {llm_handler._groq_disabled_reason}", api_key),
            error_type=llm_handler._groq_last_error_type or "other",
            engine="groq",
        )
    if now < llm_handler._groq_cooldown_until:
        rem = int(llm_handler._groq_cooldown_until - now)
        raise LLMProviderError(f"Groq rate-limit cooldown active ({rem}s remaining)", error_type="quota", engine="groq")

    key = api_key or llm_handler.get_groq_api_key()
    if not key:
        raise LLMProviderError("Missing Groq API Key", error_type="auth", engine="groq")

    cfg = llm_handler.load_groq_config()
    chosen_model = model or cfg.get("model") or llm_handler.DEFAULT_GROQ_MODEL
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {key}",
    }
    payload = {
        "model": chosen_model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": _groq_max_tokens(chosen_model, is_stream=True),
        "frequency_penalty": 0.35,
        "presence_penalty": 0.3,
        "stream": True,
    }

    try:
        for attempt in range(2):
            with requests.post(
                "https://api.groq.com/openai/v1/chat/completions",
                json=payload,
                headers=headers,
                stream=True,
                timeout=(10, 30),
            ) as resp:
                if resp.status_code == 400 and attempt == 0 and "penalty" in resp.text.lower():
                    payload = {k: v for k, v in payload.items() if k not in ("frequency_penalty", "presence_penalty")}
                    continue
                if resp.status_code == 429 and attempt == 0:
                    body_first = _redact(resp.text or "", key)
                    short_wait = _parse_groq_short_wait_seconds(body_first, resp.headers)
                    if short_wait is not None and 0 < short_wait <= 12.0:
                        sleep_s = min(short_wait + 0.35, 12.5)
                        logger.info(
                            f"Groq stream short OTPM/TPM burst limit (retry in {short_wait:.2f}s). "
                            f"Waiting {sleep_s:.2f}s and retrying once."
                        )
                        if stop_event is not None:
                            if stop_event.wait(sleep_s):
                                return
                        else:
                            time.sleep(sleep_s)
                        payload["max_tokens"] = min(int(payload["max_tokens"]), 650)
                        continue

                if resp.status_code != 200:
                    body = _redact(resp.text or "", key)[:300]
                    if resp.status_code == 429:
                        err_t = "quota"
                        parsed_wait = _parse_groq_short_wait_seconds(body, resp.headers)
                        cooldown_secs = int(math.ceil(parsed_wait)) + 1 if parsed_wait else 60
                        llm_handler._groq_cooldown_until = time.time() + cooldown_secs
                    elif resp.status_code in (401, 403):
                        err_t = "auth"
                        llm_handler._groq_session_disabled = True
                        llm_handler._groq_disabled_reason = "Authentication failed (Invalid Groq API key)"
                    elif resp.status_code == 404:
                        err_t = "not_found"
                    else:
                        err_t = "other"
                    llm_handler._groq_last_error_type = err_t
                    raise LLMProviderError(f"HTTP {resp.status_code}: {body}", error_type=err_t, engine="groq")

                yield from _chat_deltas(resp, "groq", stop_event, require_terminal)
                return
    except LLMProviderError:
        raise
    except Exception as ex:
        redacted = _redact(str(ex), key)
        if isinstance(ex, requests.exceptions.Timeout):
            raise LLMProviderError(redacted, error_type="timeout", engine="groq") from ex
        if isinstance(ex, requests.exceptions.RequestException):
            raise LLMProviderError(redacted, error_type="network", engine="groq") from ex
        raise LLMProviderError(redacted, error_type="other", engine="groq") from ex


def stream_gemini_api(
    contents: List[Dict[str, Any]],
    system_instruction: Optional[str] = None,
    temperature: float = 0.7,
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    stop_event: Optional[Any] = None,
) -> Iterator[str]:
    """Stream text deltas from Google Gemini SSE endpoint with incremental UTF-8 decoding."""
    import llm_handler
    import requests

    now = time.time()
    if llm_handler._gemini_session_disabled:
        raise LLMProviderError(
            _redact(f"Gemini is disabled for this session: {llm_handler._gemini_disabled_reason}", api_key),
            error_type=llm_handler._gemini_last_error_type or "other",
            engine="gemini",
        )
    if now < llm_handler._gemini_cooldown_until:
        rem = int(llm_handler._gemini_cooldown_until - now)
        raise LLMProviderError(f"Gemini quota cooldown active ({rem}s remaining)", error_type="quota", engine="gemini")

    key = api_key or llm_handler.get_gemini_api_key()
    if not key:
        raise LLMProviderError("Missing Gemini API Key", error_type="auth", engine="gemini")

    cfg = llm_handler.load_gemini_config()
    chosen_model = model or cfg.get("model") or llm_handler.DEFAULT_GEMINI_MODEL
    if chosen_model in llm_handler.KNOWN_SHUTDOWN_MODELS:
        chosen_model = llm_handler.DEFAULT_GEMINI_MODEL

    url = f"https://generativelanguage.googleapis.com/v1beta/models/{chosen_model}:streamGenerateContent?alt=sse"
    payload: Dict[str, Any] = {
        "contents": contents,
        "generationConfig": {"temperature": temperature, "maxOutputTokens": 4096},
    }
    if system_instruction:
        payload["systemInstruction"] = {"parts": [{"text": system_instruction}]}
    headers = {"Content-Type": "application/json", "x-goog-api-key": key}

    try:
        with requests.post(url, json=payload, headers=headers, stream=True, timeout=(10, 30)) as resp:
            if resp.status_code != 200:
                body = _redact(resp.text or "", key)[:300]
                if resp.status_code == 429 or "RESOURCE_EXHAUSTED" in body:
                    err_t = "quota"
                    llm_handler._gemini_cooldown_until = time.time() + llm_handler.GEMINI_COOLDOWN_SECONDS
                elif resp.status_code in (401, 403) or "API_KEY_INVALID" in body:
                    err_t = "auth"
                    llm_handler._gemini_session_disabled = True
                    llm_handler._gemini_disabled_reason = "Authentication failed (Invalid API key)"
                elif resp.status_code == 404:
                    err_t = "not_found"
                else:
                    err_t = "other"
                llm_handler._gemini_last_error_type = err_t
                raise LLMProviderError(f"HTTP {resp.status_code}: {body}", error_type=err_t, engine="gemini")

            llm_handler.increment_gemini_daily_calls()
            finished = False
            for data_str in iter_sse_data_lines(resp.raw.stream(256, decode_content=True)):
                if stop_event is not None and stop_event.is_set():
                    return
                obj = json.loads(data_str)
                if obj.get("error"):
                    raise LLMProviderError("Gemini stream error", error_type="server_error", engine="gemini")
                for candidate in obj.get("candidates") or []:
                    reason = candidate.get("finishReason")
                    if reason and reason != "STOP":
                        raise LLMProviderError(f"Gemini stopped ({reason})", error_type="invalid_response", engine="gemini")
                    finished = finished or reason == "STOP"
                    for part in (candidate.get("content") or {}).get("parts") or []:
                        if part.get("text") and not part.get("thought"):
                            yield str(part["text"])
            if not finished:
                raise LLMProviderError("Gemini stream ended prematurely", error_type="network", engine="gemini")
    except LLMProviderError:
        raise
    except Exception as ex:
        redacted = _redact(str(ex), key)
        if isinstance(ex, requests.Timeout):
            raise LLMProviderError(redacted, error_type="timeout", engine="gemini") from ex
        if isinstance(ex, (requests.ConnectionError, requests.RequestException)):
            raise LLMProviderError(redacted, error_type="network", engine="gemini") from ex
        raise LLMProviderError(redacted, error_type="other", engine="gemini") from ex


# ── D21: OpenAI-Compatible Provider & Cloud-First Preferences / Failover ────

DEFAULT_LLM_PREFERENCES: Dict[str, Any] = {
    "single_pass_enabled": True,
    "auto_failover": True,
    "failover_order": ["openai_compat", "groq", "gemini", "ollama"],
    "content_mode": "standard",  # "standard" | "mature"
    "thai_language_strict": True,
}

_VALID_ENGINES = ("openai_compat", "groq", "gemini", "ollama")


def _normalize_openai_compat_url(base_url: str) -> str:
    """Normalize an OpenAI-compatible base URL into its /chat/completions endpoint."""
    clean = (base_url or "").strip().rstrip("/")
    if not clean:
        return ""
    if clean.endswith("/chat/completions"):
        return clean
    return f"{clean}/chat/completions"


def load_openai_compat_config() -> Dict[str, Any]:
    """Load OpenAI-Compatible API config from data/openai_compat_config.json."""
    import llm_handler
    cfg_path = llm_handler.OPENAI_COMPAT_CONFIG_PATH
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
        except Exception:
            return {}
    return {}


def save_openai_compat_config(
    api_key: Optional[str] = None,
    model: Optional[str] = None,
    base_url: Optional[str] = None,
    preset: Optional[str] = None,
    engine: Optional[str] = None,
    **kwargs: Any,
) -> bool:
    """Save OpenAI-Compatible API configuration locally in data/openai_compat_config.json."""
    import llm_handler
    cfg_path = llm_handler.OPENAI_COMPAT_CONFIG_PATH
    try:
        os.makedirs(os.path.dirname(cfg_path), exist_ok=True)
        existing = llm_handler.load_openai_compat_config()
        if api_key is not None:
            existing["api_key"] = api_key.strip()
        if model is not None:
            existing["model"] = model.strip()
        if base_url is not None:
            existing["base_url"] = base_url.strip().rstrip("/")
        if preset is not None:
            existing["preset"] = preset.strip().lower()
        if engine is not None:
            existing["engine"] = engine.strip().lower()
        for k, v in kwargs.items():
            existing[k] = v
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(existing, f, indent=2)
        return True
    except Exception as ex:
        logger.error(f"Failed to save OpenAI-Compatible config: {ex}")
        return False


def get_openai_compat_api_key() -> Optional[str]:
    """Retrieve OpenAI-Compatible API key from env or local config file."""
    import llm_handler
    env_k = os.environ.get("OPENAI_COMPAT_API_KEY") or os.environ.get("OPENROUTER_API_KEY")
    if env_k and env_k.strip():
        return env_k.strip()
    cfg = llm_handler.load_openai_compat_config()
    cfg_k = cfg.get("api_key")
    if cfg_k and str(cfg_k).strip():
        return str(cfg_k).strip()
    return None


def reset_openai_compat_state() -> None:
    """Reset runtime cooldown and session disabled state for OpenAI-Compatible provider."""
    import llm_handler
    llm_handler._openai_compat_cooldown_until = 0.0
    llm_handler._openai_compat_session_disabled = False
    llm_handler._openai_compat_disabled_reason = None
    llm_handler._openai_compat_last_error_type = None


def get_openai_compat_status() -> Dict[str, Any]:
    """Expose current OpenAI-Compatible provider status for UI and monitoring."""
    import llm_handler
    now = time.time()
    in_cooldown = now < llm_handler._openai_compat_cooldown_until
    return {
        "engine": llm_handler.get_active_engine(),
        "cooldown_until": llm_handler._openai_compat_cooldown_until if in_cooldown else None,
        "cooldown_seconds_remaining": int(llm_handler._openai_compat_cooldown_until - now) if in_cooldown else 0,
        "session_disabled": llm_handler._openai_compat_session_disabled,
        "disabled_reason": llm_handler._openai_compat_disabled_reason,
        "last_error_type": llm_handler._openai_compat_last_error_type,
    }


def is_saved_openai_compat_pair(
    api_key: Optional[str],
    model: Optional[str],
    base_url: Optional[str] = None,
) -> bool:
    import llm_handler
    cfg = llm_handler.load_openai_compat_config()
    configured_key = (llm_handler.get_openai_compat_api_key() or "").strip()
    configured_model = (cfg.get("model") or llm_handler.DEFAULT_OPENAI_COMPAT_MODEL).strip()
    configured_url = (cfg.get("base_url") or llm_handler.DEFAULT_OPENAI_COMPAT_BASE_URL).strip().rstrip("/")
    test_k = (api_key or "").strip()
    test_m = (model or llm_handler.DEFAULT_OPENAI_COMPAT_MODEL).strip()
    test_u = (base_url or configured_url).strip().rstrip("/")
    return (test_k == configured_key) and (test_m == configured_model) and (test_u == configured_url)


def _openai_compat_headers(api_key: str, base_url: str) -> Dict[str, str]:
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    if "openrouter.ai" in (base_url or "").lower():
        headers["HTTP-Referer"] = "http://localhost:8000"
        headers["X-Title"] = "DnD 5e AI DM"
    return headers


def call_openai_compat_api(
    messages: List[Dict[str, str]],
    model: Optional[str] = None,
    base_url: Optional[str] = None,
    temperature: float = 0.7,
    response_json: bool = False,
    api_key: Optional[str] = None,
    bypass_state: bool = False,
) -> Tuple[Optional[str], Dict[str, Any]]:
    """Call an OpenAI-compatible /chat/completions endpoint (OpenRouter, Typhoon, DeepSeek, Custom)."""
    import llm_handler
    now = time.time()

    if not bypass_state:
        if llm_handler._openai_compat_session_disabled:
            return None, {
                "error": f"OpenAI-Compatible disabled for this session: {llm_handler._openai_compat_disabled_reason or 'Error'}",
                "error_type": "disabled",
                "elapsed_seconds": 0.0,
            }
        if now < llm_handler._openai_compat_cooldown_until:
            remaining = int(llm_handler._openai_compat_cooldown_until - now)
            return None, {
                "error": f"OpenAI-Compatible quota cooldown active ({remaining}s remaining)",
                "error_type": "cooldown",
                "elapsed_seconds": 0.0,
            }

    import requests
    cfg = llm_handler.load_openai_compat_config()
    key = api_key or llm_handler.get_openai_compat_api_key()
    if not key:
        return None, {"error": "Missing OpenAI-Compatible API Key", "error_type": "auth", "elapsed_seconds": 0.0}

    chosen_base = (base_url or cfg.get("base_url") or llm_handler.DEFAULT_OPENAI_COMPAT_BASE_URL).strip()
    url = _normalize_openai_compat_url(chosen_base)
    if not url:
        return None, {"error": "Missing OpenAI-Compatible Base URL", "error_type": "other", "elapsed_seconds": 0.0}

    chosen_model = (model or cfg.get("model") or llm_handler.DEFAULT_OPENAI_COMPAT_MODEL).strip()
    headers = _openai_compat_headers(key, chosen_base)
    payload: Dict[str, Any] = {
        "model": chosen_model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": _groq_max_tokens(chosen_model, response_json=response_json) if "api.groq.com" in url else 4096,
    }
    if response_json:
        payload["response_format"] = {"type": "json_object"}

    start_t = time.time()
    try:
        resp = requests.post(url, json=payload, headers=headers, timeout=30)
        elapsed = time.time() - start_t
        if resp.status_code != 200:
            resp_text = _redact(resp.text or "", key)
            truncated_body = resp_text[:300] + "..." if len(resp_text) > 300 else resp_text
            err_msg = _redact(f"HTTP {resp.status_code}: {truncated_body}", key)

            if resp.status_code == 429:
                error_type = "quota"
            elif resp.status_code in (401, 403):
                error_type = "auth"
            elif resp.status_code == 404 or "model_not_found" in resp_text.lower():
                error_type = "not_found"
            elif resp.status_code >= 500:
                error_type = "server_error"
            else:
                error_type = "other"

            if bypass_state:
                logger.warning(_redact(f"OpenAI-Compatible test failed ({error_type}, HTTP {resp.status_code}): {truncated_body}", key))
            else:
                if error_type == "quota":
                    retry_header = resp.headers.get("retry-after") or resp.headers.get("Retry-After")
                    try:
                        cooldown_secs = int(retry_header) if retry_header else 60
                    except (ValueError, TypeError):
                        cooldown_secs = 60
                    llm_handler._openai_compat_cooldown_until = time.time() + cooldown_secs
                    llm_handler._openai_compat_last_error_type = "quota"
                elif error_type == "auth":
                    llm_handler._openai_compat_session_disabled = True
                    llm_handler._openai_compat_disabled_reason = "Authentication failed (Invalid API key)"
                    llm_handler._openai_compat_last_error_type = "auth"
                elif error_type == "not_found":
                    llm_handler._openai_compat_session_disabled = True
                    llm_handler._openai_compat_disabled_reason = f"Model '{chosen_model}' not found (HTTP 404)"
                    llm_handler._openai_compat_last_error_type = "not_found"
                else:
                    llm_handler._openai_compat_last_error_type = error_type
                logger.error(_redact(f"OpenAI-Compatible API error: {err_msg}", key))

            return None, {"error": err_msg, "error_type": error_type, "elapsed_seconds": elapsed}

        data = resp.json()
        choices = data.get("choices", [])
        if not choices:
            return "", {"elapsed_seconds": elapsed, "engine": "openai_compat", "model": chosen_model}
        text = choices[0].get("message", {}).get("content", "")
        usage = data.get("usage", {})
        metrics = {
            "eval_count": usage.get("completion_tokens", 0),
            "prompt_eval_count": usage.get("prompt_tokens", 0),
            "eval_duration": 0,
            "total_duration": 0,
            "elapsed_seconds": elapsed,
            "engine": "openai_compat",
            "model": chosen_model,
        }
        return text, metrics
    except Exception as ex:
        elapsed = time.time() - start_t
        redacted_ex = _redact(str(ex), key)
        if isinstance(ex, requests.exceptions.Timeout):
            error_type = "timeout"
        elif isinstance(ex, requests.exceptions.RequestException):
            error_type = "network"
        else:
            error_type = "other"
        logger.error(_redact(f"OpenAI-Compatible API failed ({error_type}) after {elapsed:.2f}s: {redacted_ex}", key))
        return None, {"error": redacted_ex, "error_type": error_type, "elapsed_seconds": elapsed}


def stream_openai_compat_api(
    messages: List[Dict[str, str]],
    model: Optional[str] = None,
    base_url: Optional[str] = None,
    temperature: float = 0.7,
    api_key: Optional[str] = None,
    stop_event: Optional[Any] = None,
    require_terminal: bool = False,
) -> Iterator[str]:
    """Stream text deltas from an OpenAI-compatible SSE endpoint with safe incremental Thai UTF-8 decoding."""
    import llm_handler
    import requests

    now = time.time()
    if llm_handler._openai_compat_session_disabled:
        raise LLMProviderError(
            _redact(f"OpenAI-Compatible is disabled for this session: {llm_handler._openai_compat_disabled_reason}", api_key),
            error_type=llm_handler._openai_compat_last_error_type or "other",
            engine="openai_compat",
        )
    if now < llm_handler._openai_compat_cooldown_until:
        rem = int(llm_handler._openai_compat_cooldown_until - now)
        raise LLMProviderError(
            f"OpenAI-Compatible rate-limit cooldown active ({rem}s remaining)",
            error_type="quota",
            engine="openai_compat",
        )

    cfg = llm_handler.load_openai_compat_config()
    key = api_key or llm_handler.get_openai_compat_api_key()
    if not key:
        raise LLMProviderError("Missing OpenAI-Compatible API Key", error_type="auth", engine="openai_compat")

    chosen_base = (base_url or cfg.get("base_url") or llm_handler.DEFAULT_OPENAI_COMPAT_BASE_URL).strip()
    url = _normalize_openai_compat_url(chosen_base)
    if not url:
        raise LLMProviderError("Missing OpenAI-Compatible Base URL", error_type="other", engine="openai_compat")

    chosen_model = (model or cfg.get("model") or llm_handler.DEFAULT_OPENAI_COMPAT_MODEL).strip()
    headers = _openai_compat_headers(key, chosen_base)
    payload = {
        "model": chosen_model,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": _groq_max_tokens(chosen_model, is_stream=True) if "api.groq.com" in url else 2048,
        "frequency_penalty": 0.35,
        "presence_penalty": 0.3,
        "stream": True,
    }

    try:
        response = requests.post(url, json=payload, headers=headers, stream=True, timeout=(10, 35))
        if response.status_code == 400 and "penalty" in response.text.lower():
            response.close()
            payload = {k: v for k, v in payload.items() if k not in ("frequency_penalty", "presence_penalty")}
            response = requests.post(url, json=payload, headers=headers, stream=True, timeout=(10, 35))
        with response as resp:
            if resp.status_code != 200:
                body = _redact(resp.text or "", key)[:300]
                if resp.status_code == 429:
                    err_t = "quota"
                    llm_handler._openai_compat_cooldown_until = time.time() + 60
                elif resp.status_code in (401, 403):
                    err_t = "auth"
                    llm_handler._openai_compat_session_disabled = True
                    llm_handler._openai_compat_disabled_reason = "Authentication failed (Invalid API key)"
                elif resp.status_code == 404:
                    err_t = "not_found"
                elif resp.status_code >= 500:
                    err_t = "server_error"
                else:
                    err_t = "other"
                llm_handler._openai_compat_last_error_type = err_t
                raise LLMProviderError(f"HTTP {resp.status_code}: {body}", error_type=err_t, engine="openai_compat")

            yield from _chat_deltas(resp, "openai_compat", stop_event, require_terminal)
    except LLMProviderError:
        raise
    except Exception as ex:
        redacted = _redact(str(ex), key)
        if isinstance(ex, requests.exceptions.Timeout):
            raise LLMProviderError(redacted, error_type="timeout", engine="openai_compat") from ex
        if isinstance(ex, requests.exceptions.RequestException):
            raise LLMProviderError(redacted, error_type="network", engine="openai_compat") from ex
        raise LLMProviderError(redacted, error_type="other", engine="openai_compat") from ex


def test_openai_compat_connection(
    api_key: str,
    model: Optional[str] = None,
    base_url: Optional[str] = None,
) -> Tuple[bool, str]:
    import llm_handler
    if not api_key or not api_key.strip():
        return False, "API Key ว่างเปล่า"
    cfg = llm_handler.load_openai_compat_config()
    chosen_model = (model or cfg.get("model") or llm_handler.DEFAULT_OPENAI_COMPAT_MODEL).strip()
    chosen_base = (base_url or cfg.get("base_url") or llm_handler.DEFAULT_OPENAI_COMPAT_BASE_URL).strip()
    txt, metrics = llm_handler.call_openai_compat_api(
        messages=[{"role": "user", "content": "Reply with 'OK' only."}],
        model=chosen_model,
        base_url=chosen_base,
        api_key=api_key.strip(),
        bypass_state=True,
    )
    if txt is not None:
        if is_saved_openai_compat_pair(api_key, chosen_model, chosen_base):
            reset_openai_compat_state()
        elapsed = metrics.get("elapsed_seconds", 0)
        return True, _redact(f"เชื่อมต่อสำเร็จใน {elapsed:.2f}s! ({chosen_model})", api_key)
    err = metrics.get("error", "Unknown error")
    return False, _redact(f"เชื่อมต่อไม่สำเร็จ: {err}", api_key)


def load_llm_preferences() -> Dict[str, Any]:
    """Load non-secret D21 LLM preferences merged with safe defaults."""
    import llm_handler
    prefs = dict(DEFAULT_LLM_PREFERENCES)
    prefs["failover_order"] = list(DEFAULT_LLM_PREFERENCES["failover_order"])
    cfg_path = llm_handler.LLM_PREFERENCES_PATH
    if os.path.exists(cfg_path):
        try:
            with open(cfg_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                if isinstance(data.get("single_pass_enabled"), bool):
                    prefs["single_pass_enabled"] = data["single_pass_enabled"]
                if isinstance(data.get("auto_failover"), bool):
                    prefs["auto_failover"] = data["auto_failover"]
                if isinstance(data.get("thai_language_strict"), bool):
                    prefs["thai_language_strict"] = data["thai_language_strict"]
                if data.get("content_mode") in ("standard", "mature"):
                    prefs["content_mode"] = data["content_mode"]
                raw_order = data.get("failover_order")
                if isinstance(raw_order, list):
                    cleaned = [str(e).strip().lower() for e in raw_order if str(e).strip().lower() in _VALID_ENGINES]
                    if cleaned:
                        prefs["failover_order"] = cleaned
        except Exception:
            pass
    return prefs


def save_llm_preferences(**kwargs: Any) -> Dict[str, Any]:
    """Persist non-secret D21 LLM preferences to data/llm_preferences.json."""
    import llm_handler
    prefs = load_llm_preferences()
    if "single_pass_enabled" in kwargs and kwargs["single_pass_enabled"] is not None:
        prefs["single_pass_enabled"] = bool(kwargs["single_pass_enabled"])
    if "auto_failover" in kwargs and kwargs["auto_failover"] is not None:
        prefs["auto_failover"] = bool(kwargs["auto_failover"])
    if "thai_language_strict" in kwargs and kwargs["thai_language_strict"] is not None:
        prefs["thai_language_strict"] = bool(kwargs["thai_language_strict"])
    if "content_mode" in kwargs and kwargs["content_mode"] in ("standard", "mature"):
        prefs["content_mode"] = kwargs["content_mode"]
    if "failover_order" in kwargs and isinstance(kwargs["failover_order"], list):
        cleaned = [str(e).strip().lower() for e in kwargs["failover_order"] if str(e).strip().lower() in _VALID_ENGINES]
        if cleaned:
            prefs["failover_order"] = cleaned

    cfg_path = llm_handler.LLM_PREFERENCES_PATH
    try:
        os.makedirs(os.path.dirname(cfg_path), exist_ok=True)
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(prefs, f, indent=2, ensure_ascii=False)
    except Exception as ex:
        logger.error(f"Failed to save LLM preferences: {ex}")
    return prefs


def _is_cloud_provider_ready(engine: str) -> bool:
    import llm_handler
    now = time.time()
    if engine == "openai_compat":
        return bool(
            llm_handler.get_openai_compat_api_key()
            and not llm_handler._openai_compat_session_disabled
            and now >= llm_handler._openai_compat_cooldown_until
        )
    if engine == "groq":
        return bool(
            llm_handler.get_groq_api_key()
            and not llm_handler._groq_session_disabled
            and now >= llm_handler._groq_cooldown_until
        )
    if engine == "gemini":
        return bool(
            llm_handler.get_gemini_api_key()
            and not llm_handler._gemini_session_disabled
            and now >= llm_handler._gemini_cooldown_until
        )
    return False


def resolve_turn_engine() -> str:
    """Respect a cloud selection even when get_active_engine reports a cooldown."""
    import llm_handler
    active = llm_handler.get_active_engine()
    if active != "ollama":
        return active
    configured = os.environ.get("LLM_ENGINE", "").strip().lower()
    if not configured:
        for engine, load in (("openai_compat", llm_handler.load_openai_compat_config),
                             ("groq", llm_handler.load_groq_config),
                             ("gemini", llm_handler.load_gemini_config)):
            if load().get("engine") == engine:
                configured = engine
                break
    if configured in ("openai_compat", "groq", "gemini"):
        return next((e for e in llm_handler.get_cloud_failover_chain(configured)
                     if _is_cloud_provider_ready(e)), configured)
    return active


def get_cloud_failover_chain(primary_engine: Optional[str] = None) -> List[str]:
    """Return ordered list of cloud engines to try starting with primary_engine."""
    import llm_handler
    if not primary_engine:
        primary_engine = llm_handler.get_active_engine()
    prefs = llm_handler.load_llm_preferences()
    chain = [primary_engine]
    if not prefs.get("auto_failover", True):
        return chain
    for cand in prefs.get("failover_order", []):
        if cand in ("openai_compat", "groq", "gemini") and cand != primary_engine and cand not in chain:
            if _is_cloud_provider_ready(cand):
                chain.append(cand)
    return chain
