"""Day boundaries, rotating NPC locations, and decisions recorded in the world save."""
from dungeon.world_living import adjust_faction_reputation, is_npc_active_at_period

DURATIONS = {"delivery": 3, "bounty": 5}
PATROLS = {"old_bridge": "สะพานหินเก่า", "forest_edge": "ชายป่าธอร์นวูด"}
_PERIODS = ("morning", "afternoon", "evening", "night")
_LABELS = ("เช้า", "บ่าย", "เย็น", "กลางคืน")
_TOWN = "town_riverside"
_INN = "drunken_dragon_tavern"
# The tavern also serves villagers in the square during breakfast.
_ROUTES = {
    "captain_valdis": (_TOWN, _TOWN, "town_jail", None),
    "travelling_merchant": ("crossroads", "old_bridge", _INN, None),
    "old_herbalist": (_TOWN, "forest_edge", None, None),
    "innkeeper_mira": (_INN, _INN, _INN, _INN),
    "bard_lorien": (None, _INN, _INN, _INN),
    "hooded_stranger": (None, None, _INN, _INN),
    "forgemaster_thrain": ("silverpeak_outpost",) * 3 + (None,),
    "scholar_vael": ("silverpeak_outpost", "silverpeak_outpost", "silverpeak_outpost", None),
}


def day(world):
    return int((world.get("game_time") or {}).get("day") or 1)


def active_patrol(world):
    patrol = world.get("guard_patrol") or {}
    if patrol.get("until_day", 0) > day(world):
        return patrol.get("location")
    return None


def _record(world, text):
    journal = world.setdefault("world_news", [])
    journal.append(f"วันที่ {day(world)} · {text}")
    del journal[:-8]
    world.setdefault("narrative_log", []).append(dict(role="assistant", content=text))


def patrol_state(world):
    current = active_patrol(world)
    score = int((world.get("faction_reputation") or {}).get("riverside_guard", 0))
    if current:
        return f"ยามประจำ{PATROLS[current]} พักได้โดยไม่ถูกซุ่มโจมตีจนถึงเช้าวันที่ {world['guard_patrol']['until_day']}", False
    if world.get("current_location") != _TOWN:
        return "", False
    return f"ชื่อเสียงกับยาม {score}/10 · เลือกหนึ่งพื้นที่ให้ยามคุ้มกันเวลาพักถึงเช้าวันที่ {day(world)+2}", score >= 10


def send_patrol(world, location):
    if location not in PATROLS or not patrol_state(world)[1]:
        raise ValueError("ยังส่งยามไม่ได้ ต้องมีชื่อเสียงกับยามอย่างน้อย 10 และไม่มีหน่วยออกตรวจอยู่")
    world["guard_patrol"] = dict(location=location, until_day=day(world)+2)
    text = patrol_state(world)[0]
    _record(world, text)
    return text


def _at(world, npc_id, location, index):
    if npc_id == "innkeeper_mira" and location == _TOWN and index == 0:
        return True
    if npc_id == "captain_valdis" and index == 1 and active_patrol(world):
        return active_patrol(world) == location
    return _ROUTES[npc_id][index] == location


def present(world, npc_id, location=None):
    from rules import _get_npc_catalog
    if not isinstance(npc_id, str):
        return False
    location = location or world.get("current_location")
    if not location:
        return True
    if any(c.get("id") == npc_id for c in (world.get("party") or {}).get("companions", [])):
        return True
    period = (world.get("game_time") or {}).get("period", "morning")
    for c in (world.get("party") or {}).get("former_companions", []):
        if c.get("id") == npc_id and c.get("dismissed_at_period") == [day(world), period]:
            return location == c.get("last_location")
    if npc_id in _ROUTES and period in _PERIODS:
        return _at(world, npc_id, location, _PERIODS.index(period))
    data = _get_npc_catalog().get(npc_id) or (world.get("generated_npcs") or {}).get(npc_id)
    return data is None or is_npc_active_at_period(data, period)


def inhabitants(world, room):
    loc = room.get("id") or world.get("current_location")
    ids = list(room.get("npcs") or [])
    if loc:
        ids.extend(k for k in _ROUTES if k not in ids)
        ids.extend(c["id"] for c in (world.get("party") or {}).get("former_companions", [])
                   if c.get("id") and c["id"] not in ids and c.get("last_location") == loc
                   and c.get("dismissed_at_period") == [day(world), (world.get("game_time") or {}).get("period", "morning")])
    return [k for k in ids if present(world, k, loc)]


def timetable(world):
    from rules import _get_npc_catalog
    loc = world.get("current_location")
    party = {c.get("id") for c in (world.get("party") or {}).get("companions", [])}
    result = []
    for key in _ROUTES:
        if key in party:
            continue
        times = [label for i, label in enumerate(_LABELS) if _at(world, key, loc, i)]
        if loc and times:
            name = _get_npc_catalog().get(key, {}).get("name", key)
            result.append(f"{name} · {' / '.join(times)}")
    return result


def deadline_label(q, world):
    if q.get("status") == "available" and q.get("type") in DURATIONS:
        return f"มีเวลา {DURATIONS[q['type']]} วันนับรวมวันที่รับ"
    due = q.get("due_day")
    if not due or q.get("status") not in ("accepted", "active"):
        return ""
    warning = "วันนี้วันสุดท้าย · " if due == day(world) else ""
    return f"{warning}ส่งก่อนเช้าวันที่ {due+1}"


def urgent(world):
    return [q["title"] for q in (world.get("quest_log") or {}).get("side", [])
            if q.get("status") == "active" and q.get("due_day") == day(world)]


def update_calendar(world):
    today = day(world)
    patrol = world.get("guard_patrol")
    if patrol and not active_patrol(world):
        world.pop("guard_patrol")
        _record(world, "หน่วยลาดตระเวนกลับหมู่บ้านแล้ว ระวังการซุ่มโจมตีเมื่อพักนอกเมือง")
    quests = (world.get("quest_log") or {}).get("side") or []
    for q in quests:
        due = q.get("due_day")
        if not q.get("board_contract") or q.get("status") != "active" or not due or today <= due:
            continue
        q["status"] = "expired"
        for row in (world.get("notice_board") or {}).get("entries") or []:
            if row.get("id") == q["id"]:
                row["status"] = "expired"
        faction = "merchants_guild" if q.get("type") == "delivery" else "riverside_guard"
        event = adjust_faction_reputation(world, faction, -3, q["title"])
        _record(world, f"หมดเวลาทำภารกิจ {q['title']} · ชื่อเสียงกับ{event['name_th']} เหลือ {event['new_score']}")
    if isinstance(world.get("scene_npcs"), list):
        world["scene_npcs"] = [k for k in world["scene_npcs"] if present(world, k)]


def calendar_context(world):
    notes = (world.get("world_news") or [])[-3:]
    due = urgent(world)
    current = patrol_state(world)[0] if active_patrol(world) else ""
    if not notes and not due and not current:
        return ""
    return ("Recent world history, do not replay: " + " / ".join(notes) +
            "\nCurrent patrol: " + (current or "none") + ". Due today: " + ", ".join(due) + "\n")[:750]
