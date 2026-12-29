"""Local witnesses, lasting impressions and advice before choices."""
from state.party_story import outlook

EVENTS = {
    "help": "เจ้าช่วยเหลือข้า",
    "lie": "ข้าจับได้ว่าเจ้าโกหก",
    "promise": "เจ้าให้คำสัญญากับข้า",
    "kept": "เจ้ารักษาสัญญา",
    "broken": "เจ้าผิดสัญญา",
    "theft": "ข้าจับได้ว่าเจ้าล้วงกระเป๋า",
}


def witnesses(world):
    import dungeon_manager
    from dungeon.calendar_events import inhabitants, present
    from rules import _get_npc_catalog
    world = world or {}
    room = dungeon_manager.get_current_room(world) or {}
    scene = world.get("scene_npcs")
    ids = scene if isinstance(scene, list) else inhabitants(world, room)
    generated = world.get("generated_npcs") or {}
    catalog = _get_npc_catalog()
    party = {c.get("id") for c in (world.get("party") or {}).get("companions") or []}
    return {i: (generated.get(i) or catalog.get(i) or {}).get("name", i)
            for i in ids if isinstance(i, str) and i not in party and present(world, i)
            and (i in generated or i in catalog)}


def remember(world, npc_id, kind, detail=""):
    from dungeon.calendar_events import day
    if kind not in EVENTS or not isinstance(npc_id, str) or not npc_id:
        return
    book = world.setdefault("npc_memories", {}).setdefault(npc_id, {})
    if kind in ("kept", "broken"):
        book.pop("promise", None)
    book.pop(kind, None)
    book[kind] = f"วันที่ {day(world)} · {EVENTS[kind]}" + (f" ({detail})" if detail else "")


def memories(world, npc_id):
    return list(((world.get("npc_memories") or {}).get(npc_id) or {}).values())


def advice(world, lines):
    voices = {}
    for c in (world.get("party") or {}).get("companions") or []:
        if not c.get("name") or (c.get("hp") or {}).get("current", 1) <= 0 or c.get("_out_of_fight"):
            continue
        mood = outlook(c)
        voices.setdefault(mood, f"{c['name']} “{lines[mood]}”")
        if len(voices) == 2:
            break
    return list(voices.values())


def relief_advice(world):
    return advice(world, {
        "brave": "ให้หมู่บ้านเก็บเงินไว้ซื้อของเถอะ พวกเขาเสียมามากแล้ว",
        "cautious": "รับค่าจ้างไว้ก่อน เรายังต้องซื้อยาและเสบียง",
        "steady": "ถ้าคิดจะซื้อของหลายชิ้น ส่วนลดจากกองทุนอาจคุ้มกว่า",
    })

# One suggestion per decision, without rolling dice or changing approval on preview.
_SKILL_ADVICE = {
    "persuasion": ("ลองเจรจาก่อน ข้าจะยืนอยู่ข้างเจ้า", "คุยกันดี ๆ ก่อน เราไม่ต้องเสี่ยงปะทะ", "บอกเขาด้วยว่าเขาจะได้อะไร"),
    "deception": ("ข้าว่าเราควรพูดตรง ๆ", "ถ้าเขาจับได้ ครั้งหน้าเขาคงไม่เชื่อเรา", "อย่าแต่งเรื่องจนเราต้องจำกันหลายอย่าง"),
    "intimidation": ("แสดงให้เขารู้ว่าเราไม่กลัว", "ขู่เขาแล้วอาจไม่มีโอกาสคุยกันอีกนะ", "อย่าขู่ในสิ่งที่เราไม่กล้าทำ"),
    "insight": ("ถามตรง ๆ แล้วดูว่าเขาสบตาไหม", "ฟังให้ดีก่อนตกลงอะไร", "เทียบคำพูดของเขากับสิ่งที่เราเห็น"),
    "stealth": ("ข้าระวังหลังให้ เจ้านำไปเลย", "หลบให้พ้นสายตาไว้ก่อน", "ระวังเสียงโลหะกระทบกันด้วย"),
    "perception": ("มองหาทางเข้าไว้ ข้าจะคอยระวังภัย", "สำรวจรอบตัวก่อนขยับเถอะ", "ลองดูรอยบนพื้นก่อน"),
}


def advise_scene(world, choices):
    for choice in choices:
        lines = _SKILL_ADVICE.get(choice.check.skill_name.lower()) if choice.check else None
        if lines:
            voices = advice(world, dict(zip(("brave", "cautious", "steady"), lines)))
            if voices:
                choice.advice = voices[0]
            break
