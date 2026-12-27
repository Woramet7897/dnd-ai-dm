"""
state/chronicle.py — Rolling Campaign Chronicle for 100+ turn long-term memory.

Keeps prompt size strictly O(1) even after hundreds of turns by summarizing older
narrative_log slices into chapters and compacting old chapters into grand_summary.
"""

from typing import Any, Dict, List, Tuple

AUTO_SUMMARIZE_MESSAGE_INTERVAL = 16  # 8 player turns (user + assistant pairs)
KEEP_RECENT_MESSAGES = 6
MAX_UNCOMPACTED_CHAPTERS = 8
COMPACT_BATCH_SIZE = 4


def ensure_campaign_chronicle(world_state: Dict[str, Any]) -> Dict[str, Any]:
    """Ensure world_state['campaign_chronicle'] exists with canonical shape."""
    chron = world_state.get("campaign_chronicle")
    if not isinstance(chron, dict):
        chron = {
            "chapters": [],
            "grand_summary": "",
            "last_summarized_log_index": 0,
        }
        world_state["campaign_chronicle"] = chron
    if not isinstance(chron.get("chapters"), list):
        chron["chapters"] = []
    if not isinstance(chron.get("grand_summary"), str):
        chron["grand_summary"] = str(chron.get("grand_summary") or "")
    try:
        idx = int(chron.get("last_summarized_log_index", 0) or 0)
    except (TypeError, ValueError):
        idx = 0
    log_len = len(world_state.get("narrative_log") or [])
    chron["last_summarized_log_index"] = max(0, min(idx, log_len))
    return chron


def get_unsummarized_entries(
    world_state: Dict[str, Any],
    keep_recent: int = KEEP_RECENT_MESSAGES,
) -> Tuple[List[Dict[str, str]], int, int]:
    """
    Return (entries, start_index, end_index) from narrative_log that haven't been summarized yet,
    leaving `keep_recent` messages untouched for active conversation continuity.
    """
    chron = ensure_campaign_chronicle(world_state)
    log = [e for e in (world_state.get("narrative_log") or []) if isinstance(e, dict)]
    start_idx = int(chron["last_summarized_log_index"])
    end_idx = min(start_idx + 24, len(log) - max(0, int(keep_recent)))
    if end_idx <= start_idx:
        return [], start_idx, start_idx
    slice_entries: List[Dict[str, str]] = []
    for entry in log[start_idx:end_idx]:
        content = str(entry.get("content") or "").strip()
        if not content or content.startswith("Loaded save for"):
            continue
        slice_entries.append({
            "role": str(entry.get("role") or "assistant"),
            "content": content,
        })
    return slice_entries, start_idx, end_idx


def append_chronicle_chapter(
    world_state: Dict[str, Any],
    summary: str,
    key_facts: List[str],
    turn_start: int,
    turn_end: int,
    end_index: int,
) -> Dict[str, Any]:
    """Append a summarized chapter and advance last_summarized_log_index + session_recap."""
    chron = ensure_campaign_chronicle(world_state)
    clean_sum = str(summary or "").strip()
    clean_facts = []
    seen = set()
    for f in (key_facts or []):
        t = str(f or "").strip()
        if t and t not in seen:
            seen.add(t)
            clean_facts.append(t)
    chapter_num = len(chron["chapters"]) + 1
    chapter = {
        "id": f"ch_{chapter_num}_{end_index}",
        "turn_start": max(1, int(turn_start)),
        "turn_end": max(int(turn_start), int(turn_end)),
        "summary": clean_sum,
        "key_facts": clean_facts[:12],
    }
    chron["chapters"].append(chapter)
    chron["last_summarized_log_index"] = int(end_index)
    if clean_sum:
        world_state["session_recap"] = clean_sum
    return chapter


def should_auto_summarize(world_state: Dict[str, Any]) -> bool:
    """True when enough new messages have accumulated beyond KEEP_RECENT_MESSAGES."""
    chron = ensure_campaign_chronicle(world_state)
    log_len = len(world_state.get("narrative_log") or [])
    return (log_len - int(chron["last_summarized_log_index"])) >= AUTO_SUMMARIZE_MESSAGE_INTERVAL


def should_compact_chapters(world_state: Dict[str, Any]) -> bool:
    """True when uncompacted chapter count exceeds MAX_UNCOMPACTED_CHAPTERS."""
    chron = ensure_campaign_chronicle(world_state)
    return len(chron["chapters"]) > MAX_UNCOMPACTED_CHAPTERS


def apply_compacted_grand_summary(
    world_state: Dict[str, Any],
    new_grand_summary: str,
    compacted_count: int = COMPACT_BATCH_SIZE,
) -> None:
    """Replace oldest `compacted_count` chapters with updated grand_summary."""
    chron = ensure_campaign_chronicle(world_state)
    clean = str(new_grand_summary or "").strip()
    if clean:
        chron["grand_summary"] = clean
    n = max(0, min(int(compacted_count), len(chron["chapters"])))
    if n > 0:
        chron["chapters"] = chron["chapters"][n:]


def build_chronicle_prompt_block(world_state: Dict[str, Any], max_chars: int = 1800) -> str:
    """
    Build a strictly bounded Thai memory summary block for Tier 3 system prompts & OOC DM.
    Guaranteed <= max_chars even at 500+ turns.
    """
    if not isinstance(world_state, dict):
        return ""
    chron = world_state.get("campaign_chronicle")
    if not isinstance(chron, dict):
        return ""

    parts: List[str] = []
    grand = str(chron.get("grand_summary") or "").strip()
    if grand:
        parts.append(f"[สรุประยะยาว] {grand}")

    chapters = chron.get("chapters") or []
    recent_chapters = [c for c in chapters[-6:] if isinstance(c, dict)]
    for ch in recent_chapters:
        s = str(ch.get("summary") or "").strip()
        if s:
            parts.append(f"[เทิร์น {ch.get('turn_start', 1)}–{ch.get('turn_end', 1)}] {s}")

    facts: List[str] = []
    seen_f = set()
    for ch in reversed(recent_chapters):
        for f in (ch.get("key_facts") or []):
            ft = str(f or "").strip()
            if ft and ft not in seen_f:
                seen_f.add(ft)
                facts.append(ft)
            if len(facts) >= 15:
                break
        if len(facts) >= 15:
            break
    if facts:
        fact_block = "[ข้อเท็จจริง/เบาะแสสำคัญ] " + " · ".join(facts)
        parts.insert(0, fact_block[:max_chars // 2])

    block = "\n".join(parts).strip()
    if not block:
        return ""
    if len(block) > max_chars:
        return block[: max_chars - 3].rstrip() + "..."
    return block
