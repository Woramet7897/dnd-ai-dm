"""
llm/generator.py — Narrative generation, state update extraction, and camp companion dialogue.
"""

import json
import logging
import re
import time
from typing import Any, Dict, Iterator, List, Optional, Tuple

from llm.prompts import (
    DEFAULT_ACTION_SUGGESTIONS,
    DEFAULT_NUM_CTX,
    EXTRACTION_INSTRUCTION,
    SINGLE_PASS_DIRECTIVE,
    SUGGESTIONS_DIRECTIVE,
    SUGGESTIONS_EMPTY_NOTICE,
    assemble_system_prompt,
    extract_and_strip_single_pass,
    extract_and_strip_suggestions,
    format_llm_history,
    parse_single_pass_with_status,
    parse_suggestions_with_status,
)

logger = logging.getLogger("llm_handler")


def _classify_exception(exc: Exception) -> str:
    """Classify runtime exception into 'timeout', 'auth', 'quota', 'not_found', 'network', or 'other'."""
    err_type = getattr(exc, "error_type", None)
    if isinstance(err_type, str) and err_type:
        return err_type
    status_code = getattr(exc, "status_code", None)
    msg = str(exc).lower()
    if status_code == 404 or "not found" in msg or "404" in msg:
        return "not_found"
    if isinstance(exc, TimeoutError) or "timeout" in msg or "timed out" in msg:
        return "timeout"
    if status_code in (401, 403) or "401" in msg or "403" in msg or "api key" in msg or "unauthorized" in msg:
        return "auth"
    if status_code == 429 or "429" in msg or "quota" in msg or "rate limit" in msg:
        return "quota"
    if isinstance(exc, ConnectionError) or "connection" in msg or "refused" in msg or "network" in msg or "failed to connect" in msg:
        return "network"
    return "other"


class NarrativeStreamFilter:
    """
    Incremental prose stream filter that:
    1) suppresses <think>...</think> reasoning blocks emitted by reasoning models, and
    2) withholds trailing markdown JSON fences (` ``` ` or `{"suggestions"`)
    so streamed prose never leaks raw JSON or reasoning tokens to the UI.
    """

    _FENCE_RE = re.compile(
        r"(?:```|\{\s*\"(?:suggestions|state_updates)\")",
        flags=re.IGNORECASE,
    )
    _THINK_OPEN_RE = re.compile(r"<think>", flags=re.IGNORECASE)
    _THINK_CLOSE_RE = re.compile(r"</think>", flags=re.IGNORECASE)
    _HOLDBACK_CHARS = 28

    def __init__(self) -> None:
        self._pending = ""
        self._fence_hit = False
        self._in_think = False
        self.full_raw_text = ""

    def _strip_think_incremental(self, text: str) -> str:
        """Consume <think>...</think> blocks incrementally, returning safe non-think prose."""
        out_parts: List[str] = []
        buf = text
        while buf:
            if self._in_think:
                m_close = self._THINK_CLOSE_RE.search(buf)
                if m_close:
                    self._in_think = False
                    buf = buf[m_close.end():].lstrip("\r\n")
                else:
                    # Keep only a tiny tail in case </think> splits across chunks
                    return ""
            else:
                m_open = self._THINK_OPEN_RE.search(buf)
                if m_open:
                    out_parts.append(buf[:m_open.start()])
                    self._in_think = True
                    buf = buf[m_open.end():]
                else:
                    out_parts.append(buf)
                    break
        return "".join(out_parts)

    def feed(self, text_delta: str) -> str:
        if not text_delta:
            return ""
        self.full_raw_text += text_delta
        if self._fence_hit:
            return ""

        self._pending += text_delta

        # Strip completed or ongoing <think> blocks before fence detection
        if self._in_think or "<" in self._pending:
            cleaned = self._strip_think_incremental(self._pending)
            if self._in_think:
                # Hold minimal tail for split </think>
                self._pending = self._pending[-8:] if len(self._pending) > 8 else self._pending
                return cleaned
            self._pending = cleaned

        m = self._FENCE_RE.search(self._pending)
        if m:
            self._fence_hit = True
            safe_prefix = self._pending[:m.start()]
            self._pending = ""
            return safe_prefix

        if len(self._pending) > self._HOLDBACK_CHARS:
            emit_len = len(self._pending) - self._HOLDBACK_CHARS
            out = self._pending[:emit_len]
            self._pending = self._pending[emit_len:]
            return out
        return ""

    def flush(self) -> str:
        if self._fence_hit or self._in_think or not self._pending:
            self._pending = ""
            return ""
        m = self._FENCE_RE.search(self._pending)
        out = self._pending[:m.start()] if m else self._pending
        self._pending = ""
        return re.sub(r"`+\s*$", "", out)


def generate_narrative_response(
    user_input: str,
    player_state: Dict[str, Any],
    world_state: Dict[str, Any],
    history: Optional[List[Dict[str, str]]] = None,
    lore_entries: Optional[List[Any]] = None,
    companions_present: Optional[List[Dict[str, Any]]] = None,
    roll_result: Optional[str] = None,
    round_result: Optional[str] = None,
    include_suggestions: bool = True,
    single_pass: bool = False,
    model: str = "llama3",
    num_ctx: int = DEFAULT_NUM_CTX,
    client: Optional[Any] = None,
    ollama_model: Optional[str] = None,
    allow_fallback_narrative: bool = True,
) -> Dict[str, Any]:
    """
    Generate narrative response from Cloud engines (Groq/Gemini) or local Ollama.
    Streams/returns plain text narrative with NO JSON leakage.
    """
    import llm_handler
    system_prompt, tier_costs, dropped_logs = assemble_system_prompt(
        player_state=player_state,
        world_state=world_state,
        lore_entries=lore_entries,
        companions_present=companions_present,
        num_ctx=num_ctx,
    )

    content_parts = []
    if roll_result:
        content_parts.append(roll_result.strip())
    if round_result:
        content_parts.append(round_result.strip())
    if user_input and user_input.strip():
        content_parts.append(user_input.strip())

    user_content = "\n\n".join(content_parts) if content_parts else "The scene continues."
    if single_pass:
        user_content += SINGLE_PASS_DIRECTIVE
    elif include_suggestions:
        user_content += SUGGESTIONS_DIRECTIVE

    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(format_llm_history(history, max_turns=6))
    messages.append({"role": "user", "content": user_content})

    options = {"num_ctx": num_ctx, "temperature": 0.7}

    effective_model = llm_handler.resolve_model(model, client=client)
    effective_fallback_model = llm_handler.resolve_model(ollama_model, client=client) if ollama_model else llm_handler.resolve_model(None, client=client)
    logger.debug(f"Calling LLM narrative model='{effective_model}', num_ctx={num_ctx}, msg_count={len(messages)}.")
    start_t = time.time()
    primary_cloud_error: Optional[Dict[str, Any]] = None
    attempted_engine = "mock" if client is not None else llm_handler.get_active_engine()

    try:
        if client is not None:
            response = client.chat(model=effective_model, messages=messages, options=options)
            raw_text = response.get("message", {}).get("content", "")
            metrics = {
                "eval_count": response.get("eval_count", 0),
                "prompt_eval_count": response.get("prompt_eval_count", 0),
                "eval_duration": response.get("eval_duration", 0),
                "total_duration": response.get("total_duration", 0),
                "elapsed_seconds": time.time() - start_t,
            }
        elif llm_handler.get_active_engine() == "openai_compat" and llm_handler.get_openai_compat_api_key():
            oai_messages = [{"role": "system", "content": system_prompt}]
            for h in format_llm_history(history, max_turns=12):
                oai_messages.append({"role": h.get("role", "user"), "content": h.get("content", "")})
            oai_messages.append({"role": "user", "content": user_content})
            oai_cfg = llm_handler.load_openai_compat_config()
            oai_m = oai_cfg.get("model") or llm_handler.DEFAULT_OPENAI_COMPAT_MODEL
            o_text, o_metrics = llm_handler.call_openai_compat_api(
                messages=oai_messages,
                model=oai_m,
                temperature=0.7,
            )
            if o_text is not None:
                raw_text = o_text
                metrics = o_metrics
            else:
                primary_cloud_error = {
                    "engine": "openai_compat",
                    "type": o_metrics.get("error_type", "other"),
                    "message": o_metrics.get("error", "OpenAI-Compatible API failed"),
                }
                logger.warning(f"OpenAI-Compatible API call failed ({o_metrics.get('error')}). Attempting fallback...")
                attempted_engine = "ollama"
                import ollama  # type: ignore
                response = ollama.chat(model=effective_fallback_model, messages=messages, options=options)
                raw_text = response.get("message", {}).get("content", "")
                metrics = {
                    "eval_count": response.get("eval_count", 0),
                    "prompt_eval_count": response.get("prompt_eval_count", 0),
                    "eval_duration": response.get("eval_duration", 0),
                    "total_duration": response.get("total_duration", 0),
                    "elapsed_seconds": time.time() - start_t,
                }
        elif llm_handler.get_active_engine() == "groq" and llm_handler.get_groq_api_key():
            groq_messages = [{"role": "system", "content": system_prompt}]
            for h in format_llm_history(history, max_turns=12):
                groq_messages.append({"role": h.get("role", "user"), "content": h.get("content", "")})
            groq_messages.append({"role": "user", "content": user_content})

            groq_cfg = llm_handler.load_groq_config()
            cached_models = llm_handler._groq_models_cache.get("models", [])
            if model and (model in cached_models or model in llm_handler.GROQ_AVAILABLE_MODELS):
                groq_m = model
            else:
                groq_m = groq_cfg.get("model") or llm_handler.DEFAULT_GROQ_MODEL
            g_text, g_metrics = llm_handler.call_groq_api(
                messages=groq_messages,
                model=groq_m,
                temperature=0.7,
            )
            if g_text is not None:
                raw_text = g_text
                metrics = g_metrics
            else:
                primary_cloud_error = {
                    "engine": "groq",
                    "type": g_metrics.get("error_type", "other"),
                    "message": g_metrics.get("error", "Groq API failed"),
                }
                logger.warning(f"Groq API call failed ({g_metrics.get('error')}). Attempting fallback...")
                attempted_engine = "ollama"
                import ollama  # type: ignore
                response = ollama.chat(model=effective_fallback_model, messages=messages, options=options)
                raw_text = response.get("message", {}).get("content", "")
                metrics = {
                    "eval_count": response.get("eval_count", 0),
                    "prompt_eval_count": response.get("prompt_eval_count", 0),
                    "eval_duration": response.get("eval_duration", 0),
                    "total_duration": response.get("total_duration", 0),
                    "elapsed_seconds": time.time() - start_t,
                }
        elif llm_handler.get_active_engine() == "gemini" and llm_handler.get_gemini_api_key():
            gemini_contents = []
            for h in format_llm_history(history, max_turns=12):
                g_role = "model" if h.get("role") == "assistant" else "user"
                gemini_contents.append({"role": g_role, "parts": [{"text": h.get("content", "")}]})
            gemini_contents.append({"role": "user", "parts": [{"text": user_content}]})

            g_text, g_metrics = llm_handler.call_gemini_api(
                contents=gemini_contents,
                system_instruction=system_prompt,
                temperature=0.7,
            )
            if g_text is not None:
                raw_text = g_text
                metrics = g_metrics
            else:
                primary_cloud_error = {
                    "engine": "gemini",
                    "type": g_metrics.get("error_type", "other"),
                    "message": g_metrics.get("error", "Gemini API failed"),
                }
                logger.warning("Gemini API call failed or timed out. Attempting fallback...")
                attempted_engine = "ollama"
                import ollama  # type: ignore
                response = ollama.chat(model=effective_fallback_model, messages=messages, options=options)
                raw_text = response.get("message", {}).get("content", "")
                metrics = {
                    "eval_count": response.get("eval_count", 0),
                    "prompt_eval_count": response.get("prompt_eval_count", 0),
                    "eval_duration": response.get("eval_duration", 0),
                    "total_duration": response.get("total_duration", 0),
                    "elapsed_seconds": time.time() - start_t,
                }
        else:
            attempted_engine = "ollama"
            import ollama  # type: ignore
            ollama_target = effective_fallback_model if (ollama_model or effective_model in llm_handler.KNOWN_SHUTDOWN_MODELS or "gemini" in effective_model or "qwen/" in effective_model) else effective_model
            response = ollama.chat(model=ollama_target, messages=messages, options=options)
            raw_text = response.get("message", {}).get("content", "")
            metrics = {
                "eval_count": response.get("eval_count", 0),
                "prompt_eval_count": response.get("prompt_eval_count", 0),
                "eval_duration": response.get("eval_duration", 0),
                "total_duration": response.get("total_duration", 0),
                "elapsed_seconds": time.time() - start_t,
            }

        elapsed = time.time() - start_t
        raw_text = re.sub(r"<think>[\s\S]*?</think>", "", raw_text, flags=re.IGNORECASE).strip()
        if single_pass:
            clean_narrative, suggestions, raw_suggestions, suggestions_status, single_pass_updates = parse_single_pass_with_status(
                raw_text, world_state=world_state, player_state=player_state
            )
        elif include_suggestions:
            clean_narrative, suggestions, raw_suggestions, suggestions_status = parse_suggestions_with_status(raw_text)
            single_pass_updates = None
        else:
            clean_narrative = raw_text.strip()
            suggestions = list(DEFAULT_ACTION_SUGGESTIONS)
            raw_suggestions = []
            suggestions_status = "disabled"
            single_pass_updates = None

        suggestions_notice = (
            SUGGESTIONS_EMPTY_NOTICE if suggestions_status in ("missing", "malformed") else None
        )

        logger.info(
            f"Narrative response complete in {elapsed:.2f}s "
            f"(eval_count={metrics['eval_count']}, prompt_eval_count={metrics['prompt_eval_count']}, "
            f"eval_duration={metrics['eval_duration']})."
        )

        return {
            "ok": True,
            "is_fallback": False,
            "error_info": None,
            "narrative": clean_narrative,
            "metrics": metrics,
            "token_costs": tier_costs,
            "dropped_tiers": dropped_logs,
            "suggestions": suggestions,
            "raw_suggestions": raw_suggestions,
            "suggestions_status": suggestions_status,
            "suggestions_notice": suggestions_notice,
            "single_pass_updates": single_pass_updates,
        }

    except Exception as e:
        elapsed = time.time() - start_t
        err_msg = llm_handler._redact(str(e))
        err_type = _classify_exception(e)
        logger.error(f"Narrative LLM call failed after {elapsed:.2f}s ({err_type}): {err_msg}")
        fallback_text = (
            f"The Dungeon Master pauses for a moment, pondering the turn... (Ollama error: {err_msg})\n\n"
            f"💡 *คำแนะนำ: หากไม่ได้ติดตั้ง Ollama ในเครื่อง กรุณาเปิดแถบเมนูด้านซ้าย **🤖 Dungeon Master AI** "
            f"แล้วใส่ API Key ของ **🚀 Groq Cloud** หรือ **⚡ Google Gemini** เพื่อใช้งาน AI ผ่าน Cloud*"
        )
        error_info = {
            "type": err_type,
            "message": err_msg,
            "engine": attempted_engine,
            "retryable": err_type != "auth",
            "primary_error": primary_cloud_error,
        }
        return {
            "ok": False,
            "is_fallback": True,
            "error_info": error_info,
            "fallback_message": fallback_text,
            "narrative": fallback_text if allow_fallback_narrative else "",
            "metrics": {"eval_count": 0, "prompt_eval_count": 0, "eval_duration": 0, "elapsed_seconds": elapsed},
            "token_costs": tier_costs,
            "dropped_tiers": dropped_logs,
            "suggestions": list(DEFAULT_ACTION_SUGGESTIONS),
            "raw_suggestions": [],
            "suggestions_status": "missing",
            "suggestions_notice": SUGGESTIONS_EMPTY_NOTICE,
            "error": err_msg,
        }


def stream_narrative_response(
    user_input: str,
    player_state: Dict[str, Any],
    world_state: Dict[str, Any],
    history: Optional[List[Dict[str, str]]] = None,
    lore_entries: Optional[List[Any]] = None,
    companions_present: Optional[List[Dict[str, Any]]] = None,
    roll_result: Optional[str] = None,
    round_result: Optional[str] = None,
    include_suggestions: bool = True,
    single_pass: bool = False,
    model: str = "llama3",
    num_ctx: int = DEFAULT_NUM_CTX,
    client: Optional[Any] = None,
    ollama_model: Optional[str] = None,
    stop_event: Optional[Any] = None,
    engine_override: Optional[str] = None,
) -> Iterator[Dict[str, Any]]:
    """
    Stream DM narrative chunks incrementally without leaking trailing JSON blocks,
    preserving Thai multi-byte UTF-8 integrity and supporting mid-stream cancellation via stop_event.
    """
    import llm_handler

    system_prompt, tier_costs, dropped_logs = assemble_system_prompt(
        player_state=player_state,
        world_state=world_state,
        lore_entries=lore_entries,
        companions_present=companions_present,
        num_ctx=num_ctx,
    )

    content_parts = []
    if roll_result:
        content_parts.append(roll_result.strip())
    if round_result:
        content_parts.append(round_result.strip())
    if user_input and user_input.strip():
        content_parts.append(user_input.strip())

    user_content = "\n\n".join(content_parts) if content_parts else "The scene continues."
    if single_pass:
        user_content += SINGLE_PASS_DIRECTIVE
    elif include_suggestions:
        user_content += SUGGESTIONS_DIRECTIVE

    messages = [{"role": "system", "content": system_prompt}]
    messages.extend(format_llm_history(history, max_turns=6))
    messages.append({"role": "user", "content": user_content})

    options = {"num_ctx": num_ctx, "temperature": 0.7}
    effective_model = llm_handler.resolve_model(model, client=client)
    effective_fallback_model = (
        llm_handler.resolve_model(ollama_model, client=client)
        if ollama_model
        else llm_handler.resolve_model(None, client=client)
    )

    start_t = time.time()
    ttft_seconds: Optional[float] = None
    stream_filter = NarrativeStreamFilter()
    emitted_parts: List[str] = []
    chosen_eng = (engine_override or "").strip().lower() or llm_handler.get_active_engine()
    attempted_engine = "mock" if client is not None else chosen_eng

    def _get_engine_model(eng: str) -> str:
        if eng == "openai_compat":
            return str(llm_handler.load_openai_compat_config().get("model") or llm_handler.DEFAULT_OPENAI_COMPAT_MODEL)
        if eng == "groq":
            return str(llm_handler.load_groq_config().get("model") or llm_handler.DEFAULT_GROQ_MODEL)
        if eng == "gemini":
            return str(llm_handler.load_gemini_config().get("model") or llm_handler.DEFAULT_GEMINI_MODEL)
        return effective_fallback_model

    def _stream_single_engine(eng: str) -> Iterator[str]:
        if eng == "openai_compat" and llm_handler.get_openai_compat_api_key():
            oai_msgs = [{"role": "system", "content": system_prompt}]
            for h in format_llm_history(history, max_turns=12):
                oai_msgs.append({"role": h.get("role", "user"), "content": h.get("content", "")})
            oai_msgs.append({"role": "user", "content": user_content})
            oai_cfg = llm_handler.load_openai_compat_config()
            oai_m = oai_cfg.get("model") or llm_handler.DEFAULT_OPENAI_COMPAT_MODEL
            yield from llm_handler.stream_openai_compat_api(
                messages=oai_msgs, model=oai_m, temperature=0.7, stop_event=stop_event
            )
            return

        if eng == "groq" and llm_handler.get_groq_api_key():
            groq_msgs = [{"role": "system", "content": system_prompt}]
            for h in format_llm_history(history, max_turns=12):
                groq_msgs.append({"role": h.get("role", "user"), "content": h.get("content", "")})
            groq_msgs.append({"role": "user", "content": user_content})
            groq_cfg = llm_handler.load_groq_config()
            groq_m = groq_cfg.get("model") or llm_handler.DEFAULT_GROQ_MODEL
            yield from llm_handler.stream_groq_api(
                messages=groq_msgs, model=groq_m, temperature=0.7, stop_event=stop_event
            )
            return

        if eng == "gemini" and llm_handler.get_gemini_api_key():
            gem_contents = []
            for h in format_llm_history(history, max_turns=12):
                g_role = "model" if h.get("role") == "assistant" else "user"
                gem_contents.append({"role": g_role, "parts": [{"text": h.get("content", "")}]})
            gem_contents.append({"role": "user", "parts": [{"text": user_content}]})
            yield from llm_handler.stream_gemini_api(
                contents=gem_contents, system_instruction=system_prompt, temperature=0.7, stop_event=stop_event
            )
            return

        import ollama  # type: ignore
        ollama_target = (
            effective_fallback_model
            if (ollama_model or effective_model in llm_handler.KNOWN_SHUTDOWN_MODELS or "gemini" in effective_model or "qwen/" in effective_model)
            else effective_model
        )
        for chunk in ollama.chat(model=ollama_target, messages=messages, options=options, stream=True):
            if stop_event is not None and stop_event.is_set():
                return
            if isinstance(chunk, dict):
                txt = chunk.get("message", {}).get("content", "")
            else:
                msg_obj = getattr(chunk, "message", None)
                txt = getattr(msg_obj, "content", "") if msg_obj is not None else ""
            if txt:
                yield str(txt)

    def _run_stream_with_filter(delta_iter: Iterator[str]) -> Iterator[Dict[str, Any]]:
        nonlocal ttft_seconds
        for delta in delta_iter:
            if stop_event is not None and stop_event.is_set():
                yield {
                    "type": "stopped",
                    "ok": False,
                    "partial_narrative": "".join(emitted_parts).strip(),
                }
                return
            safe_chunk = stream_filter.feed(delta)
            if safe_chunk:
                if ttft_seconds is None:
                    ttft_seconds = time.time() - start_t
                emitted_parts.append(safe_chunk)
                yield {"type": "chunk", "text": safe_chunk}

    try:
        if client is not None:
            resp_or_iter = client.chat(model=effective_model, messages=messages, options=options)
            def _client_iter() -> Iterator[str]:
                if isinstance(resp_or_iter, dict):
                    yield str(resp_or_iter.get("message", {}).get("content", ""))
                else:
                    for item in resp_or_iter:
                        if isinstance(item, dict):
                            yield str(item.get("message", {}).get("content", ""))
                        else:
                            msg_obj = getattr(item, "message", None)
                            yield str(getattr(msg_obj, "content", "") or "")
            for ev in _run_stream_with_filter(_client_iter()):
                yield ev
                if ev.get("type") == "stopped":
                    return
        else:
            if (not engine_override) and chosen_eng in ("openai_compat", "groq", "gemini"):
                candidates = llm_handler.get_cloud_failover_chain(chosen_eng)
            else:
                candidates = [chosen_eng]

            for idx, cand in enumerate(candidates):
                attempted_engine = cand
                stream_filter = NarrativeStreamFilter()
                try:
                    for ev in _run_stream_with_filter(_stream_single_engine(cand)):
                        yield ev
                        if ev.get("type") == "stopped":
                            return
                    break
                except Exception as cand_exc:
                    err_t = _classify_exception(cand_exc)
                    has_next = (idx + 1) < len(candidates)
                    if (
                        has_next
                        and (not emitted_parts)
                        and err_t in ("quota", "timeout", "server_error", "network")
                    ):
                        next_cand = candidates[idx + 1]
                        next_model = _get_engine_model(next_cand)
                        reason = llm_handler._redact(str(cand_exc))
                        logger.warning(f"Cloud failover: {cand} failed ({err_t}) -> switching to {next_cand} ({next_model})")
                        yield {
                            "type": "failover",
                            "from_engine": cand,
                            "to_engine": next_cand,
                            "to_model": next_model,
                            "reason": reason,
                        }
                        continue
                    raise

        if stop_event is not None and stop_event.is_set():
            yield {
                "type": "stopped",
                "ok": False,
                "partial_narrative": "".join(emitted_parts).strip(),
            }
            return

        tail_chunk = stream_filter.flush()
        if tail_chunk:
            if ttft_seconds is None:
                ttft_seconds = time.time() - start_t
            emitted_parts.append(tail_chunk)
            yield {"type": "chunk", "text": tail_chunk}

        raw_text = re.sub(r"<think>[\s\S]*?</think>", "", stream_filter.full_raw_text, flags=re.IGNORECASE).strip()
        if single_pass:
            clean_narrative, padded_suggs, raw_suggs, sugg_status, sp_updates = parse_single_pass_with_status(
                raw_text, world_state=world_state, player_state=player_state
            )
        elif include_suggestions:
            clean_narrative, padded_suggs, raw_suggs, sugg_status = parse_suggestions_with_status(raw_text)
            sp_updates = None
        else:
            clean_narrative = raw_text.strip()
            padded_suggs = list(DEFAULT_ACTION_SUGGESTIONS)
            raw_suggs = []
            sugg_status = "disabled"
            sp_updates = None

        notice = SUGGESTIONS_EMPTY_NOTICE if sugg_status in ("missing", "malformed") else None
        yield {
            "type": "done",
            "ok": True,
            "narrative": clean_narrative,
            "suggestions": padded_suggs,
            "raw_suggestions": raw_suggs,
            "suggestions_status": sugg_status,
            "suggestions_notice": notice,
            "single_pass_updates": sp_updates,
            "token_costs": tier_costs,
            "dropped_tiers": dropped_logs,
            "metrics": {
                "elapsed_seconds": time.time() - start_t,
                "ttft_seconds": ttft_seconds,
                "engine": attempted_engine,
            },
        }
    except Exception as exc:
        err_msg = llm_handler._redact(str(exc))
        err_type = _classify_exception(exc)
        err_engine = getattr(exc, "engine", attempted_engine)
        yield {
            "type": "error",
            "ok": False,
            "error_info": {
                "type": err_type,
                "message": err_msg,
                "engine": err_engine,
                "retryable": err_type != "auth",
            },
        }


def is_combat_active(world_state: Optional[Dict[str, Any]], combat_active: Optional[bool] = None) -> bool:
    """Check if combat is currently active (Spec 9b-6: extraction call skipped during combat)."""
    if combat_active is not None:
        return combat_active
    if isinstance(world_state, dict):
        cs = world_state.get("combat_state")
        if isinstance(cs, dict) and cs.get("status") == "active":
            return True
    return False


def extract_state_updates(
    narrative_text: str,
    user_input: str,
    world_state: Optional[Dict[str, Any]] = None,
    player_state: Optional[Dict[str, Any]] = None,
    combat_active: Optional[bool] = None,
    model: str = "llama3",
    num_ctx: int = DEFAULT_NUM_CTX,
    client: Optional[Any] = None,
    ollama_model: Optional[str] = None,
) -> Dict[str, Any]:
    """Perform extraction call to parse JSON state updates from narrative + player action."""
    import llm_handler
    import validation
    if is_combat_active(world_state, combat_active):
        logger.debug("extract_state_updates: combat is active (spec 9b-6) — skipping extraction API call entirely.")
        return {}

    extraction_prompt = (
        f"{EXTRACTION_INSTRUCTION}\n\n"
        f"Player Action: {user_input}\n"
        f"DM Narrative: {narrative_text}"
    )

    messages = [{"role": "user", "content": extraction_prompt}]
    options = {"num_ctx": num_ctx, "temperature": 0.1}

    effective_model = llm_handler.resolve_model(model, client=client)
    effective_fallback_model = llm_handler.resolve_model(ollama_model, client=client) if ollama_model else llm_handler.resolve_model(None, client=client)
    logger.debug(f"Calling LLM extraction model='{effective_model}', num_ctx={num_ctx}.")
    start_t = time.time()

    def do_call(msgs: List[Dict[str, str]], force_ollama: bool = False) -> Tuple[Optional[Dict[str, Any]], Dict[str, Any]]:
        m: Dict[str, Any] = {}
        try:
            if client is not None:
                resp = client.chat(model=effective_model, messages=msgs, format="json", options=options)
                m = {
                    "eval_count": resp.get("eval_count", 0),
                    "prompt_eval_count": resp.get("prompt_eval_count", 0),
                    "eval_duration": resp.get("eval_duration", 0),
                    "total_duration": resp.get("total_duration", 0),
                    "engine": "client",
                }
                content = resp.get("message", {}).get("content", "")
            elif not force_ollama and llm_handler.get_active_engine() == "openai_compat" and llm_handler.get_openai_compat_api_key():
                oai_cfg = llm_handler.load_openai_compat_config()
                oai_m = oai_cfg.get("model") or llm_handler.DEFAULT_OPENAI_COMPAT_MODEL
                o_text, o_metrics = llm_handler.call_openai_compat_api(
                    messages=msgs,
                    model=oai_m,
                    temperature=0.1,
                    response_json=True,
                )
                if o_text is None:
                    # Retry once without response_format in case endpoint doesn't support JSON mode
                    o_text, o_metrics = llm_handler.call_openai_compat_api(
                        messages=msgs,
                        model=oai_m,
                        temperature=0.1,
                        response_json=False,
                    )
                m = o_metrics or {}
                if o_text is not None:
                    content = o_text
                else:
                    import ollama  # type: ignore
                    resp = ollama.chat(model=effective_fallback_model, messages=msgs, format="json", options=options)
                    m = {
                        "eval_count": resp.get("eval_count", 0),
                        "prompt_eval_count": resp.get("prompt_eval_count", 0),
                        "eval_duration": resp.get("eval_duration", 0),
                        "total_duration": resp.get("total_duration", 0),
                        "engine": "ollama",
                    }
                    content = resp.get("message", {}).get("content", "")
            elif not force_ollama and llm_handler.get_active_engine() == "groq" and llm_handler.get_groq_api_key():
                groq_cfg = llm_handler.load_groq_config()
                cached_models = llm_handler._groq_models_cache.get("models", [])
                if model and (model in cached_models or model in llm_handler.GROQ_AVAILABLE_MODELS):
                    groq_m = model
                else:
                    groq_m = groq_cfg.get("model") or llm_handler.DEFAULT_GROQ_MODEL
                g_text, g_metrics = llm_handler.call_groq_api(
                    messages=msgs,
                    model=groq_m,
                    temperature=0.1,
                    response_json=True,
                )
                m = g_metrics or {}
                if g_text is not None:
                    content = g_text
                else:
                    import ollama  # type: ignore
                    resp = ollama.chat(model=effective_fallback_model, messages=msgs, format="json", options=options)
                    m = {
                        "eval_count": resp.get("eval_count", 0),
                        "prompt_eval_count": resp.get("prompt_eval_count", 0),
                        "eval_duration": resp.get("eval_duration", 0),
                        "total_duration": resp.get("total_duration", 0),
                        "engine": "ollama",
                    }
                    content = resp.get("message", {}).get("content", "")
            elif not force_ollama and llm_handler.get_active_engine() == "gemini" and llm_handler.get_gemini_api_key():
                g_prompt = msgs[-1].get("content", "")
                g_text, g_metrics = llm_handler.call_gemini_api(
                    contents=[{"role": "user", "parts": [{"text": g_prompt}]}],
                    temperature=0.1,
                    response_mime_type="application/json",
                )
                m = g_metrics or {}
                if g_text is not None:
                    content = g_text
                else:
                    import ollama  # type: ignore
                    resp = ollama.chat(model=effective_fallback_model, messages=msgs, format="json", options=options)
                    m = {
                        "eval_count": resp.get("eval_count", 0),
                        "prompt_eval_count": resp.get("prompt_eval_count", 0),
                        "eval_duration": resp.get("eval_duration", 0),
                        "total_duration": resp.get("total_duration", 0),
                        "engine": "ollama",
                    }
                    content = resp.get("message", {}).get("content", "")
            else:
                import ollama  # type: ignore
                ollama_target = effective_fallback_model if (ollama_model or force_ollama or effective_model in llm_handler.KNOWN_SHUTDOWN_MODELS or "gemini" in effective_model or "qwen/" in effective_model) else effective_model
                resp = ollama.chat(model=ollama_target, messages=msgs, format="json", options=options)
                m = {
                    "eval_count": resp.get("eval_count", 0),
                    "prompt_eval_count": resp.get("prompt_eval_count", 0),
                    "eval_duration": resp.get("eval_duration", 0),
                    "total_duration": resp.get("total_duration", 0),
                    "engine": "ollama",
                }
                content = resp.get("message", {}).get("content", "")

            cleaned_content = re.sub(r"<think>[\s\S]*?</think>", "", str(content or ""), flags=re.IGNORECASE).strip()
            m_fence = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", cleaned_content, flags=re.DOTALL)
            if m_fence:
                cleaned_content = m_fence.group(1).strip()
            parsed = json.loads(cleaned_content)
            if not isinstance(parsed, dict):
                parsed = {}
            return parsed, m
        except Exception as ex:
            err_m = dict(m) if m else {}
            err_m["error"] = str(ex)
            return None, err_m

    raw_dict, metrics1 = do_call(messages)

    if raw_dict is None:
        was_gemini = metrics1.get("engine") == "gemini"
        if was_gemini:
            logger.warning(
                f"Extraction attempt 1 via Gemini failed to parse valid JSON ({metrics1.get('error')}). "
                "Skipping second Gemini call to prevent double-billing quota; attempting local Ollama fallback retry..."
            )
        else:
            logger.warning(f"Extraction attempt 1 failed to parse valid JSON ({metrics1.get('error')}). Retrying once...")

        messages.append({
            "role": "user",
            "content": "CRITICAL ERROR: Your previous response was not valid JSON. Output ONLY a raw, valid JSON object matching the requested schema. No markdown, no prose.",
        })
        raw_dict, metrics2 = do_call(messages, force_ollama=was_gemini)
        if raw_dict is None:
            logger.error(f"Extraction attempt 2 failed after retry ({metrics2.get('error')}). Falling back to empty update.")
            return {}

    elapsed = time.time() - start_t
    logger.info(
        f"Extraction complete in {elapsed:.2f}s "
        f"(eval_count={metrics1.get('eval_count', 0)}, prompt_eval_count={metrics1.get('prompt_eval_count', 0)})."
    )

    try:
        cleaned = validation.validate_extraction_output(raw_dict, world_state=world_state, player_state=player_state)
        return cleaned
    except Exception as ex:
        logger.error(f"validate_extraction_output failed: {ex}")
        return {}


def generate_camp_dialogue(
    companion_id: str,
    memory_manager: Any,
    player_state: Dict[str, Any],
    world_state: Optional[Dict[str, Any]] = None,
    client: Optional[Any] = None,
    model: str = "llama3",
    num_ctx: int = DEFAULT_NUM_CTX,
    use_live_llm: Optional[bool] = None,
    ollama_model: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Spec Module D §2 / Phase 14.2:
    Generate camp companion dialogue reacting to recent notable events.
    """
    import llm_handler
    if world_state is not None:
        import dungeon_manager
        if not dungeon_manager.is_camp_context(world_state):
            logger.debug(
                f"generate_camp_dialogue: not in camp/rest context "
                f"(combat={bool(world_state.get('combat_state'))}, loc={world_state.get('current_location')}). Returning None."
            )
            return None

    lore_entries = []
    if memory_manager is not None:
        try:
            if hasattr(memory_manager, "get_relevant_lore"):
                lore_entries = memory_manager.get_relevant_lore(
                    f"notable events encounters adventure {companion_id}",
                    n_results=3,
                )
            elif callable(memory_manager):
                lore_entries = memory_manager(
                    f"notable events encounters adventure {companion_id}",
                    n_results=3,
                )
        except Exception as ex:
            logger.warning(f"generate_camp_dialogue: get_relevant_lore call failed: {ex}")
            lore_entries = []

    extracted_lore: List[str] = []
    if isinstance(lore_entries, list):
        for entry in lore_entries:
            if isinstance(entry, dict) and "text" in entry:
                extracted_lore.append(str(entry["text"]).strip())
            elif isinstance(entry, str):
                extracted_lore.append(entry.strip())

    if extracted_lore:
        lore_text = " ".join(extracted_lore).strip()
    else:
        lore_text = "We have survived perilous battles and traveled through dangerous lands together."

    companion_name = companion_id.replace("_", " ").title()
    if world_state and isinstance(world_state, dict):
        party_comps = world_state.get("party", {}).get("companions", [])
        for c in party_comps:
            if isinstance(c, dict) and (c.get("id") == companion_id or c.get("name") == companion_id):
                companion_name = c.get("name", companion_name)
                break

    camp_prompt = (
        f"You are the companion {companion_name} resting at camp with the party.\n"
        f"Reflect on these recent events:\n"
        f"{lore_text}\n\n"
        f"Generate a brief campfire reaction or thought from {companion_name}, along with 3 player response options:\n"
        f"- agree: Player agrees with or supports {companion_name}\n"
        f"- disagree: Player challenges or disagrees with {companion_name}\n"
        f"- neutral: Player gives a calm or practical non-committal response\n\n"
        f"Respond strictly in JSON format with schema:\n"
        f"{{\n"
        f'  "statement": "<companion speech at camp reflecting on the events>",\n'
        f'  "topic": "<short summary of discussion topic>",\n'
        f'  "options": {{\n'
        f'    "agree": "<player agreement response>",\n'
        f'    "disagree": "<player disagreement response>",\n'
        f'    "neutral": "<player neutral response>"\n'
        f'  }}\n'
        f"}}"
    )

    messages = [{"role": "user", "content": camp_prompt}]
    options = {"temperature": 0.7, "num_ctx": num_ctx}

    effective_model = llm_handler.resolve_model(model, client=client)
    effective_fallback_model = llm_handler.resolve_model(ollama_model, client=client) if ollama_model else llm_handler.resolve_model(None, client=client)
    parsed_json = None

    if client is not None:
        try:
            resp = client.chat(model=effective_model, messages=messages, format="json", options=options)
            content = resp.get("message", {}).get("content", "")
            parsed_json = json.loads(content)
        except Exception as ex:
            logger.warning(f"generate_camp_dialogue: client chat failed: {ex}")
            try:
                m = re.search(r"\{[\s\S]*\}", content)
                if m:
                    parsed_json = json.loads(m.group(0))
            except Exception:
                parsed_json = None
    elif use_live_llm is False:
        parsed_json = None
    else:
        engine = llm_handler.get_active_engine()
        if engine == "groq" and llm_handler.get_groq_api_key():
            groq_cfg = llm_handler.load_groq_config()
            cached_models = llm_handler._groq_models_cache.get("models", [])
            if model and (model in cached_models or model in llm_handler.GROQ_AVAILABLE_MODELS):
                groq_m = model
            else:
                groq_m = groq_cfg.get("model") or llm_handler.DEFAULT_GROQ_MODEL
            g_text, g_metrics = llm_handler.call_groq_api(
                messages,
                model=groq_m,
                temperature=0.7,
                response_json=True,
                api_key=llm_handler.get_groq_api_key(),
            )
            if g_text:
                try:
                    parsed_json = json.loads(g_text)
                except Exception:
                    m = re.search(r"\{[\s\S]*\}", g_text)
                    if m:
                        try:
                            parsed_json = json.loads(m.group(0))
                        except Exception:
                            parsed_json = None
            if parsed_json is None:
                try:
                    import ollama
                    resp = ollama.chat(model=effective_fallback_model, messages=messages, format="json", options=options)
                    content = resp.get("message", {}).get("content", "")
                    parsed_json = json.loads(content)
                except Exception as ex:
                    logger.debug(f"generate_camp_dialogue: ollama fallback failed: {ex}")
                    parsed_json = None

        elif engine == "gemini" and llm_handler.get_gemini_api_key():
            cfg = llm_handler.load_gemini_config()
            gemini_m = model if (model and "gemini" in model) else (cfg.get("model") or llm_handler.DEFAULT_GEMINI_MODEL)
            gemini_messages = [{"role": "user", "parts": [{"text": camp_prompt}]}]
            g_text, g_metrics = llm_handler.call_gemini_api(
                gemini_messages,
                model=gemini_m,
                temperature=0.7,
                response_mime_type="application/json",
                api_key=llm_handler.get_gemini_api_key(),
            )
            if g_text:
                try:
                    parsed_json = json.loads(g_text)
                except Exception:
                    m = re.search(r"\{[\s\S]*\}", g_text)
                    if m:
                        try:
                            parsed_json = json.loads(m.group(0))
                        except Exception:
                            parsed_json = None
            if parsed_json is None:
                try:
                    import ollama
                    resp = ollama.chat(model=effective_fallback_model, messages=messages, format="json", options=options)
                    content = resp.get("message", {}).get("content", "")
                    parsed_json = json.loads(content)
                except Exception as ex:
                    logger.debug(f"generate_camp_dialogue: ollama fallback failed: {ex}")
                    parsed_json = None

        else:
            try:
                import ollama
                ollama_target = effective_fallback_model if (ollama_model or model in llm_handler.KNOWN_SHUTDOWN_MODELS or "gemini" in model or "qwen/" in model) else llm_handler.resolve_model(model)
                resp = ollama.chat(model=ollama_target, messages=messages, format="json", options=options)
                content = resp.get("message", {}).get("content", "")
                parsed_json = json.loads(content)
            except Exception as ex:
                logger.debug(f"generate_camp_dialogue: ollama call failed: {ex}")
                parsed_json = None

    if isinstance(parsed_json, dict) and "statement" in parsed_json:
        statement = str(parsed_json.get("statement", "")).strip() or f"Resting by the fire brings to mind: {lore_text}"
        topic = str(parsed_json.get("topic", "")).strip() or (lore_text[:50] + "..." if len(lore_text) > 50 else lore_text)
        opts = parsed_json.get("options")
        if not isinstance(opts, dict):
            opts = {}
        agree_opt = str(opts.get("agree", "")).strip() or "I agree with you. We made the right call."
        disagree_opt = str(opts.get("disagree", "")).strip() or "I disagree. We should have approached that differently."
        neutral_opt = str(opts.get("neutral", "")).strip() or "What's done is done. We must look forward."

        return {
            "companion_id": companion_id,
            "companion_name": companion_name,
            "statement": statement,
            "topic": topic,
            "options": {
                "agree": agree_opt,
                "disagree": disagree_opt,
                "neutral": neutral_opt,
            },
        }

    statement = (
        f"Sitting by the fire, I keep thinking about what happened: {lore_text}. "
        f"Do you think we handled that the right way?"
    )
    topic = lore_text[:60] + "..." if len(lore_text) > 60 else lore_text
    return {
        "companion_id": companion_id,
        "companion_name": companion_name,
        "statement": statement,
        "topic": topic,
        "options": {
            "agree": "You're right to think on it. I believe we did what was necessary.",
            "disagree": "I think we made a mistake there, and we should be honest about it.",
            "neutral": "We survived it, and that's what counts. We need our rest for tomorrow.",
        },
    }


def generate_notice_board_with_llm(
    player_state: Dict[str, Any],
    world_state: Dict[str, Any],
    model: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    Generate 3 fresh, story-aware Thai tavern notice board quests (bounty, delivery, rumor)
    using the active Cloud-First failover chain (openai_compat -> groq -> gemini) or Ollama.
    Raises RuntimeError with redacted message on failure (never fabricates fallback prose).
    """
    import dungeon_manager
    import llm_handler

    all_rooms = sorted(dungeon_manager._all_known_room_ids(world_state))
    room_lines = []
    for rid in all_rooms:
        r_obj = dungeon_manager._get_room(rid, world_state) or {}
        enc = ", ".join(r_obj.get("encounter_table") or [])
        npcs = ", ".join(r_obj.get("npcs") or [])
        room_lines.append(
            f"- {rid} ({r_obj.get('name', rid)}, type={r_obj.get('type', 'wilderness')})"
            + (f" monsters=[{enc}]" if enc else "")
            + (f" npcs=[{npcs}]" if npcs else "")
        )
    recent_log = [
        f"{m.get('role', 'assistant')}: {str(m.get('content') or '')[:220]}"
        for m in (world_state.get("narrative_log") or [])[-4:]
        if isinstance(m, dict)
    ]
    tone = world_state.get("campaign_tone", "classic fantasy")
    prompt = (
        "สร้างประกาศภารกิจบนกระดานข่าวหมู่บ้าน 3 รายการเป็นภาษาไทยล้วน (ห้ามหลุดภาษาจีน/เวียดนาม) "
        "ให้เข้ากับเนื้อเรื่องล่าสุดและโทนแคมเปญนี้:\n"
        f"โทน: {tone}\n"
        f"ผู้เล่น: Lv.{player_state.get('level', 1)} {player_state.get('class', 'Adventurer')}\n"
        "สถานที่ที่ใช้ได้ (ใช้ room_id / monster_id / npc_id ให้ตรง):\n"
        + "\n".join(room_lines[:15])
        + ("\nเหตุการณ์ล่าสุด:\n" + "\n".join(recent_log) if recent_log else "")
        + "\n\nตอบเป็น JSON ล้วนเท่านั้น ตามรูปแบบนี้:\n"
        '{"quests": [\n'
        '  {"type": "bounty", "title": "...", "description": "...", "target_room_id": "<id>", "target_monster": "<monster_id>", "reward_gold": 50},\n'
        '  {"type": "delivery", "title": "...", "description": "...", "target_room_id": "<id>", "target_npc": "<npc_id>", "target_item": "herbs"|"rations", "reward_gold": 25},\n'
        '  {"type": "rumor", "title": "...", "description": "...", "target_room_id": "<id>"}\n'
        "]}"
    )

    active_eng = llm_handler.get_active_engine()
    chain = llm_handler.get_cloud_failover_chain(active_eng)
    if not chain:
        chain = [active_eng]
    last_err = "ไม่มี AI engine ที่พร้อมใช้งาน"

    for eng in chain:
        try:
            raw_text = None
            metrics: Any = None
            if eng == "openai_compat" and llm_handler.get_openai_compat_api_key():
                cfg = llm_handler.load_openai_compat_config()
                used_model = (model if eng == active_eng and model else None) or cfg.get("model") or llm_handler.DEFAULT_OPENAI_COMPAT_MODEL
                raw_text, metrics = llm_handler.call_openai_compat_api(
                    messages=[{"role": "user", "content": prompt}],
                    model=used_model,
                    temperature=0.7,
                    response_json=True,
                )
            elif eng == "groq" and llm_handler.get_groq_api_key():
                cfg = llm_handler.load_groq_config()
                used_model = (model if eng == active_eng and model else None) or cfg.get("model") or llm_handler.DEFAULT_GROQ_MODEL
                raw_text, metrics = llm_handler.call_groq_api(
                    messages=[{"role": "user", "content": prompt}],
                    model=used_model,
                    temperature=0.7,
                    response_json=True,
                )
            elif eng == "gemini" and llm_handler.get_gemini_api_key():
                raw_text, metrics = llm_handler.call_gemini_api(
                    contents=[{"role": "user", "parts": [{"text": prompt}]}],
                    temperature=0.7,
                    response_mime_type="application/json",
                )
            elif eng == "ollama":
                import ollama  # type: ignore
                resp = ollama.chat(
                    model=llm_handler.resolve_model(model),
                    messages=[{"role": "user", "content": prompt}],
                    format="json",
                )
                raw_text = resp.get("message", {}).get("content", "")
            if not raw_text:
                if isinstance(metrics, dict) and metrics.get("error"):
                    last_err = llm_handler._redact(str(metrics["error"]))
                continue

            cleaned = re.sub(r"<think>[\s\S]*?</think>", "", str(raw_text), flags=re.IGNORECASE).strip()
            m_fence = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", cleaned, flags=re.DOTALL)
            if m_fence:
                cleaned = m_fence.group(1).strip()
            data = json.loads(cleaned)
            quests = data.get("quests") if isinstance(data, dict) else (data if isinstance(data, list) else None)
            if isinstance(quests, list) and quests:
                return quests[:3]
            last_err = "AI ส่งรูปแบบ JSON ของกระดานภารกิจไม่ถูกต้อง"
        except Exception as exc:
            last_err = llm_handler._redact(str(exc)) or type(exc).__name__

    raise RuntimeError(last_err)


def ask_dm_out_of_character(
    question: str,
    player_state: Dict[str, Any],
    world_state: Dict[str, Any],
    ooc_history: Optional[List[Dict[str, str]]] = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Out-of-Character (OOC) Narrator / DM hint assistant — strictly READ-ONLY.
    Answers player questions about clues, options, mechanics, or D&D 5e rules
    in natural Thai without advancing the story, inventing new events, rolling dice,
    or mutating any game state. Raises RuntimeError on failure (no fallback prose).
    """
    import dungeon_manager
    import llm_handler

    q_clean = str(question or "").strip()
    if not q_clean:
        raise ValueError("กรุณาพิมพ์คำถามที่ต้องการถาม DM")

    room = dungeon_manager.get_current_room(world_state) or {}
    exits = [
        f"{d}->{dest}"
        for d, dest in (room.get("exits") or {}).items()
        if dest
    ]
    interactive_objs = [
        str(o.get("name") or o.get("id") or "")
        for o in (room.get("interactive_objects") or [])
        if isinstance(o, dict) and not o.get("used")
    ]
    scene_npcs = list(world_state.get("scene_npcs") or room.get("npcs") or [])
    companions = [
        str(c.get("name") or c.get("id") or "")
        for c in ((world_state.get("party") or {}).get("companions") or [])
        if isinstance(c, dict)
    ]

    active_quests: List[str] = []
    seen_q: set = set()

    def _add_q(title: Any) -> None:
        t = str(title or "").strip()
        if t and t not in seen_q:
            seen_q.add(t)
            active_quests.append(t)

    nb = world_state.get("notice_board") or {}
    if isinstance(nb, dict):
        for entry in nb.get("entries") or []:
            if isinstance(entry, dict) and entry.get("status") == "accepted":
                _add_q(entry.get("title") or "ภารกิจ")
    q_log = world_state.get("quest_log")
    if isinstance(q_log, dict):
        for bucket in ("main", "side"):
            entries = q_log.get(bucket) or []
            if isinstance(entries, list):
                for q in entries:
                    if isinstance(q, dict) and str(q.get("status") or "").lower() in ("active", "accepted", "in_progress"):
                        _add_q(q.get("title") or q.get("name") or "ภารกิจ")
    for q in world_state.get("quests") or []:
        if isinstance(q, dict) and str(q.get("status") or "").lower() in ("active", "accepted", "in_progress"):
            _add_q(q.get("title") or q.get("name") or "ภารกิจ")

    recent_log = [
        f"- {m.get('role', 'assistant')}: {str(m.get('content') or '')[:350]}"
        for m in (world_state.get("narrative_log") or [])[-6:]
        if isinstance(m, dict) and str(m.get("content") or "").strip()
    ]

    hp = player_state.get("hp") if isinstance(player_state.get("hp"), dict) else {}
    context_lines = [
        f"สถานที่ปัจจุบัน: {room.get('name', world_state.get('current_location', '-'))} ({room.get('type', 'town')})",
        f"รายละเอียดฉาก: {str(room.get('description') or '')[:260]}",
        f"ทางออก: {', '.join(exits) if exits else 'ไม่มี'}",
    ]
    if interactive_objs:
        context_lines.append(f"วัตถุที่โต้ตอบได้: {', '.join(interactive_objs)}")
    if scene_npcs:
        context_lines.append(f"NPC ในฉาก: {', '.join(str(n) for n in scene_npcs)}")
    if companions:
        context_lines.append(f"สมาชิกปาร์ตี้: {', '.join(companions)}")
    context_lines.append(
        f"ตัวละครผู้เล่น: {player_state.get('name', 'Hero')} "
        f"Lv.{player_state.get('level', 1)} {player_state.get('race', '')} {player_state.get('class', '')} "
        f"{player_state.get('subclass') or ''} "
        f"HP {hp.get('current', 0)}/{hp.get('max', 0)} AC {player_state.get('ac', 10)}"
    )
    profs = player_state.get("proficient_skills") or []
    if profs:
        context_lines.append(f"ทักษะที่ชำนาญ: {', '.join(str(s) for s in profs)}")
    spells = player_state.get("known_spells") or []
    if spells:
        context_lines.append(f"เวทที่มี: {', '.join(str(s) for s in spells[:12])}")
    if active_quests:
        context_lines.append(f"ภารกิจที่กำลังทำ: {', '.join(active_quests)}")
    try:
        from state.chronicle import build_chronicle_prompt_block
        chron_block = build_chronicle_prompt_block(world_state, max_chars=900)
        if chron_block:
            context_lines.append("ความจำระยะยาวของแคมเปญ:\n" + chron_block)
    except Exception:
        pass
    if recent_log:
        context_lines.append("เหตุการณ์ล่าสุดในฉาก:\n" + "\n".join(recent_log))

    system_prompt = (
        "คุณคือ 'ผู้บรรยาย / Dungeon Master (โหมดนอกบท OOC)' คล้ายเสียงผู้บรรยายใน Baldur's Gate 3\n"
        "กติกาสำคัญ (ห้ามฝ่าฝืน):\n"
        "1. ตอบเป็นภาษาไทยธรรมชาติเท่านั้น (ห้ามหลุดภาษาจีน/เวียดนาม/อังกฤษยาวๆ)\n"
        "2. โหมดนี้เป็น **Read-Only นอกบท** — ห้ามดำเนินเนื้อเรื่องต่อ ห้ามสร้างเหตุการณ์ใหม่ "
        "ห้ามสวมบทบาท NPC พูดโต้ตอบ และห้ามทอยเต๋า\n"
        "3. ช่วยตอบคำถามผู้เล่น ให้คำใบ้ (Hint) สรุปเบาะแสที่มี หรืออธิบายกติกา D&D 5e / ทักษะ / เวทที่น่าใช้กับฉากนี้\n"
        "4. อย่าสปอยล์ความลับที่ยังไม่ถูกเปิดเผยในเนื้อเรื่อง หากผู้เล่นขอ hint ให้บอกแนวทางแบบพอดี\n"
        "5. ตอบกระชับ ชัดเจน อ่านง่าย (ไม่เกิน ~220 คำ)\n\n"
        "บริบทฉากปัจจุบัน:\n" + "\n".join(context_lines)
    )

    messages: List[Dict[str, str]] = [{"role": "system", "content": system_prompt}]
    for item in (ooc_history or [])[-4:]:
        if not isinstance(item, dict):
            continue
        r = str(item.get("role") or "user")
        if r not in ("user", "assistant"):
            r = "user"
        c = str(item.get("content") or "").strip()
        if c:
            messages.append({"role": r, "content": c[:500]})
    messages.append({"role": "user", "content": q_clean})

    active_eng = llm_handler.get_active_engine()
    chain = llm_handler.get_cloud_failover_chain(active_eng)
    if not chain:
        chain = [active_eng]
    last_err = "ไม่มี AI engine ที่พร้อมใช้งาน"

    for eng in chain:
        try:
            raw_text = None
            metrics: Any = None
            used_model = ""
            if eng == "openai_compat" and llm_handler.get_openai_compat_api_key():
                cfg = llm_handler.load_openai_compat_config()
                used_model = (model if eng == active_eng and model else None) or cfg.get("model") or llm_handler.DEFAULT_OPENAI_COMPAT_MODEL
                raw_text, metrics = llm_handler.call_openai_compat_api(
                    messages=messages,
                    model=used_model,
                    temperature=0.5,
                )
            elif eng == "groq" and llm_handler.get_groq_api_key():
                cfg = llm_handler.load_groq_config()
                used_model = (model if eng == active_eng and model else None) or cfg.get("model") or llm_handler.DEFAULT_GROQ_MODEL
                raw_text, metrics = llm_handler.call_groq_api(
                    messages=messages,
                    model=used_model,
                    temperature=0.5,
                )
            elif eng == "gemini" and llm_handler.get_gemini_api_key():
                cfg = llm_handler.load_gemini_config() if hasattr(llm_handler, "load_gemini_config") else {}
                used_model = str(cfg.get("model") or getattr(llm_handler, "DEFAULT_GEMINI_MODEL", "gemini-2.5-flash"))
                gemini_contents = [
                    {"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                    for m in messages
                    if m["role"] != "system"
                ]
                raw_text, metrics = llm_handler.call_gemini_api(
                    contents=gemini_contents,
                    system_instruction=system_prompt,
                    temperature=0.5,
                )
            elif eng == "ollama":
                import ollama  # type: ignore
                used_model = llm_handler.resolve_model(model)
                resp = ollama.chat(model=used_model, messages=messages)
                raw_text = resp.get("message", {}).get("content", "")
            if not raw_text:
                if isinstance(metrics, dict) and metrics.get("error"):
                    last_err = llm_handler._redact(str(metrics["error"]))
                continue

            cleaned = re.sub(r"<think>[\s\S]*?</think>", "", str(raw_text), flags=re.IGNORECASE).strip()
            if cleaned:
                return {"answer": cleaned, "engine": eng, "model": used_model}
            last_err = "AI ส่งคำตอบว่างเปล่า"
        except Exception as exc:
            last_err = llm_handler._redact(str(exc)) or type(exc).__name__

    raise RuntimeError(last_err)


def _call_json_failover(
    prompt: str,
    model: Optional[str] = None,
    temperature: float = 0.3,
) -> Dict[str, Any]:
    """Call active Cloud-First failover chain expecting a JSON object; raises RuntimeError on failure."""
    import llm_handler

    active_eng = llm_handler.get_active_engine()
    chain = llm_handler.get_cloud_failover_chain(active_eng)
    if not chain:
        chain = [active_eng]
    last_err = "ไม่มี AI engine ที่พร้อมใช้งาน"

    for eng in chain:
        try:
            raw_text = None
            metrics: Any = None
            if eng == "openai_compat" and llm_handler.get_openai_compat_api_key():
                cfg = llm_handler.load_openai_compat_config()
                used_model = (model if eng == active_eng and model else None) or cfg.get("model") or llm_handler.DEFAULT_OPENAI_COMPAT_MODEL
                raw_text, metrics = llm_handler.call_openai_compat_api(
                    messages=[{"role": "user", "content": prompt}],
                    model=used_model,
                    temperature=temperature,
                    response_json=True,
                )
            elif eng == "groq" and llm_handler.get_groq_api_key():
                cfg = llm_handler.load_groq_config()
                used_model = (model if eng == active_eng and model else None) or cfg.get("model") or llm_handler.DEFAULT_GROQ_MODEL
                raw_text, metrics = llm_handler.call_groq_api(
                    messages=[{"role": "user", "content": prompt}],
                    model=used_model,
                    temperature=temperature,
                    response_json=True,
                )
            elif eng == "gemini" and llm_handler.get_gemini_api_key():
                raw_text, metrics = llm_handler.call_gemini_api(
                    contents=[{"role": "user", "parts": [{"text": prompt}]}],
                    temperature=temperature,
                    response_mime_type="application/json",
                )
            elif eng == "ollama":
                import ollama  # type: ignore
                resp = ollama.chat(
                    model=llm_handler.resolve_model(model),
                    messages=[{"role": "user", "content": prompt}],
                    format="json",
                )
                raw_text = resp.get("message", {}).get("content", "")

            if not raw_text:
                if isinstance(metrics, dict) and metrics.get("error"):
                    last_err = llm_handler._redact(str(metrics["error"]))
                continue

            cleaned = re.sub(r"<think>[\s\S]*?</think>", "", str(raw_text), flags=re.IGNORECASE).strip()
            m_fence = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", cleaned, flags=re.DOTALL)
            if m_fence:
                cleaned = m_fence.group(1).strip()
            data = json.loads(cleaned)
            if isinstance(data, dict):
                return data
            last_err = "AI ส่งรูปแบบ JSON ไม่ถูกต้อง"
        except Exception as exc:
            last_err = llm_handler._redact(str(exc)) or type(exc).__name__

    raise RuntimeError(last_err)


def summarize_campaign_segment(
    entries: List[Dict[str, str]],
    existing_grand_summary: str,
    player_state: Dict[str, Any],
    world_state: Dict[str, Any],
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """Summarize a slice of narrative_log into compact Thai summary + key facts JSON."""
    if not entries:
        raise RuntimeError("ไม่มีข้อความใหม่ให้สรุป")

    transcript_lines = []
    for e in entries[-24:]:
        role = "ผู้เล่น" if e.get("role") == "user" else "DM"
        txt = str(e.get("content") or "").strip()[:400]
        if txt:
            transcript_lines.append(f"{role}: {txt}")

    p_name = str(player_state.get("name") or "นักผจญภัย")
    prev_block = f"สรุปเหตุการณ์ก่อนหน้า:\n{existing_grand_summary[:500]}\n\n" if existing_grand_summary else ""
    prompt = (
        f"สรุปเหตุการณ์ช่วงนี้ของแคมเปญ D&D 5e ตัวละครหลักชื่อ {p_name} เป็นภาษาไทยล้วน (ห้ามหลุดภาษาจีน/เวียดนาม)\n"
        f"เก็บรายละเอียดสำคัญที่จะต้องจำไว้เล่นต่ออีก 100+ เทิร์น เช่น ข้อตกลง/ส่วนแบ่งกับสหาย ชื่อ NPC เบาะแส ความลับ คำสัญญา ภารกิจ และสถานที่\n\n"
        f"{prev_block}"
        f"เหตุการณ์ช่วงนี้:\n" + "\n".join(transcript_lines) + "\n\n"
        'ตอบเป็น JSON ล้วนเท่านั้น:\n{"summary": "<สรุป 2-4 ประโยค>", "key_facts": ["<ข้อเท็จจริงสั้นๆ ข้อ 1>", "<ข้อ 2>", "...สูงสุด 8 ข้อ"]}'
    )
    data = _call_json_failover(prompt, model=model, temperature=0.3)
    summary = str(data.get("summary") or "").strip()
    raw_facts = data.get("key_facts") if isinstance(data.get("key_facts"), list) else []
    key_facts = [str(f).strip() for f in raw_facts if str(f).strip()][:10]
    if not summary:
        raise RuntimeError("AI ส่งคำสรุปว่างเปล่า")
    return {"summary": summary, "key_facts": key_facts}


def compact_campaign_chapters(
    chapters: List[Dict[str, Any]],
    existing_grand_summary: str,
    model: Optional[str] = None,
) -> str:
    """Compact oldest chronicle chapters into a tighter grand_summary (O(1) memory growth)."""
    ch_lines = []
    for ch in chapters:
        if not isinstance(ch, dict):
            continue
        facts = "; ".join(str(f) for f in (ch.get("key_facts") or [])[:6])
        ch_lines.append(
            f"- เทิร์น {ch.get('turn_start', 1)}–{ch.get('turn_end', 1)}: {ch.get('summary', '')}"
            + (f" [{facts}]" if facts else "")
        )
    prev_block = f"สรุปหลักเดิม:\n{existing_grand_summary[:600]}\n\n" if existing_grand_summary else ""
    prompt = (
        "รวมและย่อบันทึกเหตุการณ์เก่าของแคมเปญ D&D 5e เป็นภาษาไทยล้วนให้กระชับที่สุด (ไม่เกิน 6 ประโยค) "
        "โดยห้ามทิ้งข้อตกลงสำคัญ ความสัมพันธ์กับ NPC/สหาย เบาะแสหลัก และสถานะเควส:\n\n"
        f"{prev_block}"
        "บันทึกที่ต้องรวม:\n" + "\n".join(ch_lines) + "\n\n"
        'ตอบเป็น JSON ล้วนเท่านั้น:\n{"grand_summary": "<สรุปรวมภาษาไทย>"}'
    )
    data = _call_json_failover(prompt, model=model, temperature=0.2)
    merged = str(data.get("grand_summary") or data.get("summary") or "").strip()
    if not merged:
        raise RuntimeError("AI ส่งสรุปรวมว่างเปล่า")
    return merged


def generate_campfire_cutscene(
    companion_id: str,
    player_state: Dict[str, Any],
    world_state: Dict[str, Any],
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Generate a Thai campfire cutscene conversation for an active party companion using
    the Cloud-First failover chain. Raises RuntimeError on failure (no fake fallback prose).
    """
    import state_manager

    companions = (world_state.get("party") or {}).get("companions") or []
    comp = next(
        (c for c in companions if isinstance(c, dict) and str(c.get("id") or "") == str(companion_id)),
        None,
    )
    if comp is None:
        raise ValueError(f"ไม่พบสหาย '{companion_id}' ในปาร์ตี้")

    comp_name = str(comp.get("name") or companion_id)
    comp_role = str(comp.get("role") or "")
    persona = str(comp.get("persona_seed") or "")
    app_info = state_manager.get_companion_approval(world_state, companion_id)
    approval = int(app_info.get("approval", comp.get("approval", 50)) or 50)
    secret_hint = ""
    if approval >= 65 and comp.get("secret"):
        secret_hint = f"ความลับที่คุณเริ่มไว้ใจพอจะเกริ่นได้: {comp['secret']}\n"

    chron_block = state_manager.build_chronicle_prompt_block(world_state, max_chars=900)
    recent_lines = [
        f"- {m.get('role', 'assistant')}: {str(m.get('content') or '')[:260]}"
        for m in (world_state.get("narrative_log") or [])[-6:]
        if isinstance(m, dict) and str(m.get("content") or "").strip()
    ]
    p_name = str(player_state.get("name") or "นักผจญภัย")

    prompt = (
        f"สวมบทบาทเป็น '{comp_name}' ({comp_role}) กำลังนั่งคุยกับ '{p_name}' รอบกองไฟตอนพักแคมป์\n"
        f"บุคลิก: {persona}\n"
        f"ระดับความสนิทปัจจุบัน: {approval}/100\n"
        f"{secret_hint}"
        + (f"ความจำแคมเปญที่ผ่านมา:\n{chron_block}\n\n" if chron_block else "")
        + ("เหตุการณ์ล่าสุด:\n" + "\n".join(recent_lines) + "\n\n" if recent_lines else "")
        + "เขียนบทสนทนาภาษาไทยล้วนที่เป็นธรรมชาติ (ห้ามหลุดภาษาจีน/เวียดนาม) สั้นกระชับแต่มีอารมณ์ "
        "พร้อมตัวเลือกคำตอบของผู้เล่น 4 แบบ:\n"
        "- comfort: คำตอบที่เข้าใจลึกซึ้ง/ปลอบโยน/แสดงความผูกพัน (+10)\n"
        "- agree: คำตอบที่เห็นด้วย/สนับสนุน (+5)\n"
        "- neutral: คำตอบที่สงบ/วางตัวเป็นกลาง (+0)\n"
        "- disagree: คำตอบที่ท้าทาย/คัดค้าน (-5)\n\n"
        "ตอบเป็น JSON ล้วนเท่านั้น:\n"
        '{"topic": "<หัวข้อสั้นๆ>", "statement": "<คำพูด 2-4 ประโยคพร้อมท่าทาง>", '
        '"options": {"comfort": "<...>", "agree": "<...>", "neutral": "<...>", "disagree": "<...>"}}'
    )

    data = _call_json_failover(prompt, model=model, temperature=0.7)
    statement = str(data.get("statement") or "").strip()
    if not statement:
        raise RuntimeError("AI ส่งบทสนทนารอบกองไฟว่างเปล่า")
    topic = str(data.get("topic") or "คุยรอบกองไฟ").strip()
    raw_opts = data.get("options") if isinstance(data.get("options"), dict) else {}
    defaults = {
        "comfort": "ฉันเข้าใจความรู้สึกของเธอ และจะอยู่ข้างเธอเสมอ",
        "agree": "ฉันเห็นด้วยกับเธอ เราจะลุยไปด้วยกัน",
        "neutral": "พักผ่อนให้เต็มที่เถอะ พรุ่งนี้ค่อยว่ากันใหม่",
        "disagree": "ฉันคิดว่าเรื่องนี้เธอมองแง่ร้ายเกินไปนะ",
    }
    options = {
        k: (str(raw_opts.get(k) or "").strip() or defaults[k])
        for k in ("comfort", "agree", "neutral", "disagree")
    }
    return {
        "companion_id": str(companion_id),
        "companion_name": comp_name,
        "topic": topic,
        "statement": statement,
        "options": options,
    }
