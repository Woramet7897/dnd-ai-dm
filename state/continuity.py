"""A read-only view of unfinished goals and recent play for the scene and narrator."""
from state.chronicle import clip


def open_goals(world):
    quests = world.get("quest_log") or {}
    today = int((world.get("game_time") or {}).get("day") or 1)
    goals = []
    for category in ("main", "side"):
        for quest in quests.get(category) or []:
            if not isinstance(quest, dict) or quest.get("status", "active") not in ("active", "accepted"):
                continue
            due = quest.get("due_day")
            if not isinstance(due, int):
                due = None
            if due and due < today and quest.get("board_contract"):
                continue
            title = clip(quest.get("title") or quest.get("id"), 60)
            steps = quest.get("objectives") or []
            next_step = ""
            for step in steps:
                if isinstance(step, str):
                    next_step = step
                elif isinstance(step, dict) and not step.get("done"):
                    next_step = step.get("description") or step.get("text")
                if next_step:
                    break
            if not next_step:
                next_step = "ตรวจการส่งภารกิจ" if steps else quest.get("description")
            if not title and not next_step:
                continue
            deadline = ("วันนี้วันสุดท้าย" if due == today else f"ถึงวันที่ {due}") if due else ""
            label = "หลัก" if category == "main" else "เสริม"
            line = " · ".join(s for s in (deadline, label, title, clip(next_step, 95) if title != next_step else "") if s)
            priority = 0 if due == today else 1 if category == "main" else 2
            goals.append(((priority, due or 10**9), line))
    return [line for _, line in sorted(goals, key=lambda g: g[0])[:3]]


def recent_events(world):
    lines = []
    for entry in reversed(world.get("narrative_log") or []):
        if not isinstance(entry, dict) or entry.get("role", "assistant") != "assistant":
            continue
        text = str(entry.get("content") or "").strip()
        if text and not text.startswith(("Loaded save for", "[System:")):
            excerpt = clip(text, 180)
            if excerpt not in lines:
                lines.append(excerpt)
        if len(lines) == 2:
            break
    return lines


def continuity_context(world):
    goals = open_goals(world)
    chron = world.get("campaign_chronicle") or {}
    chapters = chron.get("chapters") or []
    recent = chapters[-1].get("summary") if chapters and isinstance(chapters[-1], dict) else ""
    lines = []
    if goals:
        lines.append("Active goals (current state takes precedence): " + " / ".join(goals))
    if recent or chron.get("grand_summary"):
        lines.append("Earlier events, do not replay: " + clip(recent or chron["grand_summary"], 180))
    return "\n".join(lines) + "\n" if lines else ""
