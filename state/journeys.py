"""Optional companion journeys and reactions to committed exploration turns."""
from state.party_story import outlook, remember


# Title, destination, invitation and subject for the closing camp conversation.
_ROUTES = {
    "caravan": ("เส้นทางที่ยังค้างใจ", "old_bridge", "ไปดูสะพานหินเก่ากับข้าหน่อยได้ไหม ข้าอยากหาทางพาขบวนสินค้าข้ามอย่างปลอดภัย",
                "จุดเสี่ยงบนสะพานและสิ่งที่อยากทำต่างออกไปในขบวนหน้า"),
    "scholar": ("บันทึกใต้เงาไม้", "whispering_grove", "ไปฟังเสียงในป่ากระซิบด้วยกันไหม ข้าอยากรู้ว่าเจ้าจะได้ยินเหมือนข้าหรือเปล่า",
                "เสียงในป่ากระซิบและความหมายที่ต่างคนได้ยิน"),
    "scout": ("รอยเท้าที่ทางแยก", "crossroads", "ข้าอยากไปดูทางแยกฝุ่นคลุ้ง ลองช่วยข้าอ่านรอยเท้าที่นั่นหน่อยสิ",
              "รอยเท้าที่ทางแยกและเส้นทางที่อยากเลือกต่อไป"),
    "brave": ("คนที่ต้องปกป้อง", "forest_edge", "ไปเดินตรวจชายป่ากับข้าที ข้าอยากรู้ว่าคนเดินทางจะขอความช่วยเหลือได้จากที่ไหน",
              "การปกป้องคนเดินทางโดยไม่เสี่ยงเกินจำเป็น"),
    "cautious": ("ทางกลับบ้าน", "old_bridge", "มาช่วยข้าหาทางถอยแถวสะพานหินเก่าหน่อย ข้าไม่อยากให้ใครติดอยู่กลางสะพาน",
                 "ทางหนีทีไล่และคนที่ไว้ใจให้ระวังหลัง"),
    "steady": ("โต๊ะว่างข้างเตาผิง", "drunken_dragon_tavern", "แวะโรงเตี๊ยมมังกรเมากับข้าหน่อยเถอะ ข้าอยากนั่งฟังเรื่องของคนที่นั่น",
               "ความหมายของบ้านและสิ่งที่อยากกลับไปหา"),
}

_REACTIONS = {
    "mercy": ("ดีแล้วที่เจ้าให้โอกาสเขาอีกครั้ง", "แต่ถ้าเขากลับมาเล่นงานเรา ใครจะเป็นคนเฝ้าระวังล่ะ", "ข้าหวังว่าเขาจะเห็นค่าของโอกาสนี้"),
    "threat": ("คำขู่ใช้หยุดคนได้ แต่อย่าให้มันกลายเป็นนิสัยเลย", "เขาอาจไปตามพวกมา เราควรเลี่ยงทางเดิม", "ข้าอยากรู้ว่าเขาคงพูดอะไรถ้าเราไม่ขู่"),
    "protect": ("ถ้าเจ้าจะยืนขวาง ข้าก็จะยืนข้างเจ้า", "ข้าจะช่วยดูทางหนีให้ คราวหน้าบอกกันก่อนนะ", "วันนี้มีคนได้กลับบ้านเพราะเจ้า"),
    "deceive": ("ถ้าต้องสบตาเขาอีก เจ้าจะยังพูดแบบเดิมได้ไหม", "เอาล่ะ เราควรจำให้ได้ว่าบอกอะไรเขาไป", "ข้าไม่อยากให้เราต้องโกหกกันเองด้วย"),
}
_SKILLS = {"persuasion":"เจรจา", "sleight of hand":"ใช้มือให้คล่อง", "stealth":"ลอบผ่าน",
           "arcana":"ตรวจเวท", "survival":"ตามรอย", "investigation":"สืบหาเบาะแส", "insight":"อ่านใจคน"}


def _route(comp):
    role = str(comp.get("role") or "").lower()
    cls = str(comp.get("class_name") or comp.get("class") or "").lower()
    if any(k in role for k in ("caravan", "คาราวาน", "กองเกวียน")):
        return "caravan"
    if cls in ("wizard", "druid", "sorcerer", "warlock"):
        return "scholar"
    if cls in ("ranger", "rogue"):
        return "scout"
    return outlook(comp)


def _quest(world, cid):
    if not cid:
        return None
    return next((q for q in (world.get("quest_log") or {}).get("side") or []
                 if isinstance(q, dict) and q.get("journey_partner") == cid), None)


def _awake(c):
    return (c.get("hp") or {}).get("current", 1) > 0


def story_view(world, comp):
    cid = comp.get("id")
    info = (world.get("companions_approval") or {}).get(cid, {})
    approval = info.get("approval", comp.get("approval", 50))
    q = _quest(world, cid)
    route = q["route"] if q else _route(comp)
    title, _, invite, subject = _ROUTES[route]
    stage = ("done" if q["status"] == "completed" else "camp" if q["objectives"][0]["done"] else "travel") if q else (
        "offer" if approval >= 65 else "locked")
    relation = info.get("relationship", "companions")
    today = (world.get("game_time") or {}).get("day", 1)
    pending = info.get("invitation") or ""
    available = _awake(comp) and (stage == "offer" or info.get("last_camp_day") != today)
    text = {"offer": invite, "camp": "คุยรอบกองไฟเรื่อง" + subject,
            "done": info.get("journey_ending", "เราทำเรื่องนี้สำเร็จด้วยกัน"),
            "travel": q["objectives"][0]["description"] if q else "",
            "locked": "สนิท 65 เพื่อรับคำชวนออกเดินทาง"}[stage]
    return dict(stage=stage, title=title, text=text, relationship=relation,
                invitation=(text if stage in ("offer", "camp") else pending) if available else "",
                can_romance=stage == "done" and approval >= 90,
                temperament={"brave":"กล้าเผชิญหน้า","cautious":"ระมัดระวัง","steady":"สุขุม"}[outlook(comp)])


def visit(world):
    for c in (world.get("party") or {}).get("companions") or []:
        q = _quest(world, c.get("id"))
        if not q or q["status"] != "active" or not _awake(c):
            continue
        if world.get("current_location") == q["destination"] and not q["objectives"][0]["done"]:
            # An old conversation cannot resolve a newly reached objective.
            (world.get("active_camp_dialogue") or {}).pop(c["id"], None)
            q["objectives"][0]["done"] = True
            remember(c, "เราไปด้วยกันแล้ว ข้ามีเรื่องอยากเล่าตอนพัก")


def choose(world, comp, action):
    from state.companions import get_companion_approval
    cid, name = comp["id"], comp["name"]
    view = story_view(world, comp)
    if not _awake(comp):
        raise ValueError("สหายยังหมดสติอยู่")
    if action == "accept":
        if view["stage"] != "offer":
            raise ValueError("ไม่มีคำชวนที่รอตอบรับ")
        import dungeon_manager
        key = _route(comp)
        title, dest, _, subject = _ROUTES[key]
        room = dungeon_manager._get_room(dest, world)
        world.setdefault("quest_log", {}).setdefault("side", []).append(dict(
            id="journey_" + cid, journey_partner=cid, route=key, destination=dest,
            title=f"{title} · {name}", giver=name, status="active",
            objectives=[dict(description=f"ไปที่ {room['name']} พร้อม {name}", done=False),
                        dict(description="คุยรอบกองไฟเรื่อง" + subject, done=False)]))
        visit(world)
        message = f"รับคำชวนของ {name} ไปที่ {room['name']}"
    else:
        if action not in ("friendship", "romance") or view["stage"] != "done" or (
                action == "romance" and not view["can_romance"]):
            raise ValueError("ยังไม่ถึงเงื่อนไขความสัมพันธ์นี้")
        if action == view["relationship"]:
            raise ValueError("เลือกความสัมพันธ์นี้แล้ว")
        get_companion_approval(world, cid)["relationship"] = action
        message = f"คุณกับ {name} ตกลง" + ("ลองคบหากัน" if action == "romance" else "เป็นเพื่อนสนิทกัน")
    world.setdefault("narrative_log", []).append(dict(role="assistant", content=message))
    return message


def close_conversation(world, comp, dialogue, response):
    from state.companions import get_companion_approval
    cid = comp["id"]
    info = get_companion_approval(world, cid)
    info.pop("invitation", None)
    q = _quest(world, cid)
    if not q or q["status"] != "active" or not q["objectives"][0]["done"] or dialogue.get("journey") != q["id"]:
        return ""
    q["objectives"][1]["done"] = True
    q["status"] = "completed"
    ending = {"comfort":"ข้าโล่งใจที่มีเจ้ารับฟัง", "agree":"คราวหน้าเราลองทำตามแผนนี้ด้วยกันนะ",
              "neutral":"ข้าขอเวลาไตร่ตรองสิ่งที่เราคุยกันอีกหน่อย",
              "disagree":"ถึงเราจะเห็นต่าง ข้าก็ดีใจที่เจ้าพูดตรง ๆ"}[response]
    info["journey_ending"] = ending
    remember(comp, ending)
    return f"จบภารกิจ {q['title']} · {ending}"


def react_to_turn(world, updates, check):
    from state.companions import get_companion_approval
    active = [c for c in (world.get("party") or {}).get("companions") or [] if c.get("id") and _awake(c)]
    lines = {}

    def speak(c, text):
        if text in (c.get("memories") or [])[-2:]:
            return
        remember(c, text)
        lines.setdefault(c["id"], [c["name"]]).append(text)

    actor = None
    if check and check.get("roller_id"):
        actor = next((c for c in active if c["id"] == check["roller_id"]), None)
        if actor:
            skill = _SKILLS.get(str(check.get("skill")).lower(), "ลงมือ")
            speak(actor, f"ขอบใจที่ให้ข้า{skill}แทน " + ("เราทำได้แล้ว" if check.get("success") else "คราวนี้ข้าพลาดไป"))
    moment = updates.get("party_moment")
    if isinstance(moment, str) and moment in _REACTIONS:
        voices = set()
        # Merge the lead's reaction with their check, leaving room for a different outlook.
        for c in sorted(active, key=lambda member: member is not actor):
            mood = outlook(c)
            if mood in voices or len(lines) >= 2:
                continue
            voices.add(mood)
            speak(c, _REACTIONS[moment][("brave", "cautious", "steady").index(mood)])
            if moment in ("mercy", "deceive", "threat"):
                info = get_companion_approval(world, c["id"])
                info["invitation"] = {"mercy":"ข้าอยากคุยเรื่องที่เจ้าปล่อยเขาไป",
                                      "deceive":"ข้าขอคุยเรื่องที่เราปิดบังไว้ได้ไหม",
                                      "threat":"เรื่องที่เจ้าขู่เขา ข้ายังติดใจอยู่"}[moment]
    if lines:
        exchange = "\n".join(f"{name} “{' '.join(words)}”" for name, *words in lines.values())
        world.setdefault("narrative_log", []).append(dict(role="assistant", content=exchange))


def prompt_context(world, comp):
    view = story_view(world, comp)
    relation = {"romance":"กำลังคบหากัน", "friendship":"เพื่อนสนิท", "companions":"เพื่อนร่วมทาง"}[view["relationship"]]
    subject = view["invitation"] or (view["text"] if view["stage"] != "locked" else "")
    return f"{view['temperament']} · {relation} · {subject} · " + " / ".join(
        str(m)[:100] for m in (comp.get("memories") or [])[-3:])
