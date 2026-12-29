"""
api/llm_service.py — Central LLM narrative gateway for all FastAPI endpoints.

Mandatory Rule (Phase 1B Rule #3):
Every FastAPI endpoint that requests narrative generation MUST call through this module
(or explicitly pass allow_fallback_narrative=False) so real LLM errors are never masked by fallback prose.
"""

from typing import Any, Dict, Iterator, List, Optional

import llm_handler


def generate_api_narrative(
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
    num_ctx: int = llm_handler.DEFAULT_NUM_CTX,
    client: Optional[Any] = None,
    ollama_model: Optional[str] = None,
) -> Dict[str, Any]:
    """Call generate_narrative_response with allow_fallback_narrative=False enforced."""
    return llm_handler.generate_narrative_response(
        user_input=user_input,
        player_state=player_state,
        world_state=world_state,
        history=history,
        lore_entries=lore_entries,
        companions_present=companions_present,
        roll_result=roll_result,
        round_result=round_result,
        include_suggestions=include_suggestions,
        single_pass=single_pass,
        model=model,
        num_ctx=num_ctx,
        client=client,
        ollama_model=ollama_model,
        allow_fallback_narrative=False,
    )


def stream_api_narrative(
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
    num_ctx: int = llm_handler.DEFAULT_NUM_CTX,
    client: Optional[Any] = None,
    ollama_model: Optional[str] = None,
    stop_event: Optional[Any] = None,
    engine_override: Optional[str] = None,
) -> Iterator[Dict[str, Any]]:
    """Stream narrative events for FastAPI SSE endpoints (structured errors, never fallback prose)."""
    return llm_handler.stream_narrative_response(
        user_input=user_input,
        player_state=player_state,
        world_state=world_state,
        history=history,
        lore_entries=lore_entries,
        companions_present=companions_present,
        roll_result=roll_result,
        round_result=round_result,
        include_suggestions=include_suggestions,
        single_pass=single_pass,
        model=model,
        num_ctx=num_ctx,
        client=client,
        ollama_model=ollama_model,
        stop_event=stop_event,
        engine_override=engine_override,
    )


def extract_api_state_updates(
    narrative_text: str,
    user_input: str,
    world_state: Optional[Dict[str, Any]] = None,
    player_state: Optional[Dict[str, Any]] = None,
    combat_active: Optional[bool] = None,
    model: str = "llama3",
    num_ctx: int = llm_handler.DEFAULT_NUM_CTX,
    client: Optional[Any] = None,
    ollama_model: Optional[str] = None,
) -> Dict[str, Any]:
    """Central extraction gateway for FastAPI scene endpoints."""
    return llm_handler.extract_state_updates(
        strict=True,
        narrative_text=narrative_text,
        user_input=user_input,
        world_state=world_state,
        player_state=player_state,
        combat_active=combat_active,
        model=model,
        num_ctx=num_ctx,
        client=client,
        ollama_model=ollama_model,
    )


def generate_api_board_quests(
    player_state: Dict[str, Any],
    world_state: Dict[str, Any],
    model: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Central gateway for AI-generated notice board quests (no silent fallback)."""
    return llm_handler.generate_notice_board_with_llm(
        player_state=player_state,
        world_state=world_state,
        model=model,
    )


def ask_api_dm_ooc(
    question: str,
    player_state: Dict[str, Any],
    world_state: Dict[str, Any],
    ooc_history: Optional[List[Dict[str, str]]] = None,
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """Central gateway for read-only Out-of-Character DM / Hint questions (no silent fallback)."""
    return llm_handler.ask_dm_out_of_character(
        question=question,
        player_state=player_state,
        world_state=world_state,
        ooc_history=ooc_history,
        model=model,
    )


def summarize_api_campaign_chapter(
    entries: List[Dict[str, str]],
    existing_grand_summary: str,
    player_state: Dict[str, Any],
    world_state: Dict[str, Any],
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """Central gateway for rolling campaign chronicle summarization (no silent fallback)."""
    return llm_handler.summarize_campaign_segment(
        entries=entries,
        existing_grand_summary=existing_grand_summary,
        player_state=player_state,
        world_state=world_state,
        model=model,
    )


def compact_api_campaign_chapters(
    chapters: List[Dict[str, Any]],
    existing_grand_summary: str,
    model: Optional[str] = None,
) -> str:
    """Central gateway for compacting oldest chronicle chapters into grand_summary."""
    return llm_handler.compact_campaign_chapters(
        chapters=chapters,
        existing_grand_summary=existing_grand_summary,
        model=model,
    )


def describe_api_battle(facts: Dict[str, Any], question: str = "") -> Dict[str, Any]:
    """Read-only structured combat narration with provider errors preserved."""
    try:
        return llm_handler.describe_battle(facts, question)
    except Exception as exc:
        raise RuntimeError(llm_handler._redact(str(exc)) or type(exc).__name__) from exc


def generate_api_camp_dialogue(
    companion_id: str,
    player_state: Dict[str, Any],
    world_state: Dict[str, Any],
    model: Optional[str] = None,
) -> Dict[str, Any]:
    """Central gateway for Thai campfire cutscene dialogue (no silent fallback)."""
    return llm_handler.generate_campfire_cutscene(
        companion_id=companion_id,
        player_state=player_state,
        world_state=world_state,
        model=model,
    )
