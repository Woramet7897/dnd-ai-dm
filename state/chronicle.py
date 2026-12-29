"""
state/chronicle.py — Rolling Campaign Chronicle for 100+ turn long-term memory.

Keeps prompt size strictly O(1) even after hundreds of turns by summarizing older
narrative_log slices into chapters and compacting old chapters into grand_summary.
"""

from typing import Any, Dict, List, Tuple

AUTO_SUMMARIZE_TURNS = 8
AUTO_SUMMARIZE_MESSAGE_INTERVAL = AUTO_SUMMARIZE_TURNS * 2  # legacy export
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


def _action_indexes(world):
    # Match the filtered message indexes used by the chronicle cursor.
    messages = (e for e in world.get("narrative_log") or [] if isinstance(e, dict))
    return [i for i, e in enumerate(messages) if e.get("role") == "user"]


def unsummarized_turn_count(world):
    cursor = ensure_campaign_chronicle(world)["last_summarized_log_index"]
    return sum(i >= cursor for i in _action_indexes(world))


def chapter_turn_range(world, start, end):
    """Convert an exclusive message slice to inclusive player turn numbers."""
    actions = _action_indexes(world)
    first = sum(i < start for i in actions)
    # An older save may resume in the middle of a reply.
    if start in actions:
        first += 1
    first = max(1, first)
    return first, max(first, sum(i < end for i in actions))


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
    if 0 < end_idx < len(log) and log[end_idx].get("role") != "user":
        # Keep a reply and its companion dialogue with the action that caused it.
        boundary = next((i for i in range(end_idx - 1, start_idx, -1)
                         if log[i].get("role") == "user"), None)
        if boundary is not None:
            end_idx = boundary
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
    """Extra party dialogue and scene descriptions do not advance the turn clock."""
    return unsummarized_turn_count(world_state) >= AUTO_SUMMARIZE_TURNS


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
    if not clean:
        return
    n = max(0, min(int(compacted_count), len(chron["chapters"])))
    if n:
        facts = list(chron.get("archived_facts") or [])
        for chapter in chron["chapters"][:n]:
            for fact in chapter.get("key_facts") or []:
                text = " ".join(str(fact).split())[:180]
                if text and text not in facts:
                    facts.append(text)
        # Preserve agreements separately from the rolling list of recent facts.
        agreements = [f for f in facts if important(f)][:12]
        chron["archived_facts"] = list(dict.fromkeys(agreements + facts[-36:]))
        chron["chapters"] = chron["chapters"][n:]
    chron["grand_summary"] = clean


def important(text):
    return any(k in text.lower() for k in ("สัญญา", "ตกลง", "ส่วนแบ่ง", "หนี้", "สาบาน",
                                           "promise", "deal", "oath", "debt", "%", "50/50"))


def clip(text, limit):
    text = " ".join(str(text or "").split())
    if limit < 1:
        return ""
    return text if len(text) <= limit else text[:limit-1] + "…"


def build_chronicle_prompt_block(world_state: Dict[str, Any], max_chars: int = 1800) -> str:
    """Reserve space for recent events, earlier history and facts independently."""
    if not isinstance(world_state, dict) or max_chars < 1:
        return ""
    chron = world_state.get("campaign_chronicle")
    if not isinstance(chron, dict):
        return ""
    recent = [c for c in reversed((chron.get("chapters") or [])[-6:]) if isinstance(c, dict)]
    archive = chron.get("archived_facts") or []
    topics = [str(c.get("name") or "").lower() for c in
              (world_state.get("party") or {}).get("companions") or [] if isinstance(c, dict)]
    topics.extend(str(i).lower() for i in world_state.get("scene_npcs") or [])
    def relevance(f):
        return (any(t and t in f.lower() for t in topics), important(f))
    past = sorted(archive, key=relevance, reverse=True)
    facts = list(dict.fromkeys(str(f) for c in recent for f in c.get("key_facts") or [] if f))
    sections = []

    def add(label, text, share):
        if text:
            sections.append((label + text, int(max_chars * share)))

    def chapter_line(c):
        return f"[เทิร์น {c.get('turn_start', 1)}–{c.get('turn_end', 1)}] {c.get('summary') or ''}"
    if recent:
        add("", chapter_line(recent[0]), .25)
    add("[สรุประยะยาว] ", chron.get("grand_summary"), .26)
    add("[ข้อเท็จจริง/เบาะแสสำคัญ] ", " · ".join(facts[:15]), .24)
    add("[บันทึกเก่า ตรวจสอบกับสถานะล่าสุด] ", " · ".join(past[:8]), .22)
    # Give unused space back to the most recent section first.
    left = max_chars - sum(min(len(text), quota) + 1 for text, quota in sections)
    parts = []
    for text, quota in sections:
        extra = min(max(0, left), max(0, len(text) - quota))
        parts.append(clip(text, quota + extra))
        left -= extra
    for chapter in recent[1:]:
        parts.append(chapter_line(chapter))
    return "\n".join(parts)[:max_chars].strip()
