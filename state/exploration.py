"""Opening geography, visible clues and bounded continuity notes for narration."""


def start_scenario(world, premise):
    import dungeon_manager as dm
    text = premise.lower()
    def mentions(*words):
        return any(w in text for w in words)

    for key, words in [("night", ("กลางคืน", "เที่ยงคืน", "ยามค่ำ", "กลางดึก", "night")),
                       ("evening", ("เย็น", "พลบค่ำ", "sunset")), ("afternoon", ("บ่าย", "afternoon"))]:
        if mentions(*words):
            world["game_time"]["period"] = key
            break
    for key, words in [("storm", ("พายุ", "storm")), ("rain", ("ฝนตก", "สายฝน", "rain")),
                       ("fog", ("หมอก", "fog")), ("cloudy", ("เมฆมาก", "cloudy"))]:
        if mentions(*words):
            world["weather"] = key
            break

    if mentions("คาราวาน", "กองเกวียน", "caravan") and mentions("โจมตี", "ปล้น", "ซุ่ม", "ambush", "attack"):
        rid = "opening_camp"
        room = dict(id=rid, name="ซากคาราวานริมป่า", type="wilderness", is_safe=False,
                    description="เกวียนเสียหายจอดขวางทาง เศษสัมภาระกระจายอยู่ริมทางเดินไปชายป่า",
                    exits=dict(west="forest_edge", east=None, north=None, south=None),
                    encounter_table=["goblin_scout"])
        ok, reason = dm.register_new_location(room, world)
        if not ok:
            raise ValueError(reason)
        world["scene_clues"] = {rid: ["ซากเกวียนขวางทาง", "สัมภาระกระจัดกระจาย"]}
    else:
        rid = next((key for key, terms in [
            ("drunken_dragon_tavern", ("โรงเตี๊ยม", "โรงเหล้า", "tavern")),
            ("old_bridge", ("สะพานเก่า", "old bridge")), ("ancient_crypt", ("สุสานโบราณ", "ancient crypt")),
            ("forest_clearing", ("กลางป่า", "ในป่า", "ป่าลึก", "forest")),
        ] if mentions(*terms)), "town_riverside")
    world.update(current_location=rid, visited_rooms=[rid])


def remember_scene(world, updates):
    loc = world.get("current_location")
    if "observations" in updates:
        world.setdefault("scene_clues", {})[loc] = updates["observations"]
    for note in updates.get("npc_facts") or []:
        records = world.setdefault("npc_facts", {})
        key = note["id"]
        records[key] = [v for v in records.get(key, []) if v != note["fact"]][-3:] + [note["fact"]]


def scene_context(world):
    import dungeon_manager as dm
    loc = world.get("current_location")
    if not loc:
        return ""
    room = dm.get_current_room(world) or {}
    lines = [f"Current place: {room.get('name', loc)} ({loc}). Exits: {room.get('exits', {})}"]
    clues = (world.get("scene_clues") or {}).get(loc, [])
    if clues:
        lines.append("Visible here: " + " · ".join(clues))
    party = world.get("party") or {}
    present = [c.get("id") for c in party.get("companions", [])] + list(world.get("scene_npcs") or [])
    former = [str(c.get("name") or c.get("id")) for c in party.get("former_companions", [])[-5:]]
    if former:
        lines.append("No longer in party: " + ", ".join(former))
    records = world.get("npc_facts") or {}
    for cid in dict.fromkeys(present + list(reversed(records))):
        if cid in records:
            lines.append(f"Past facts specific to {cid}: " + " / ".join(records[cid]))
    lines.append("Continue from the latest action. Do not replay past scenes or give private knowledge to other NPCs.")
    return "\n".join(lines)[:1300] + "\n"


def exploration_options(world, room):
    import dungeon_manager as dm
    labels = {"north": "เหนือ", "east": "ตะวันออก", "south": "ใต้", "west": "ตะวันตก"}
    exits = []
    for d, rid in (room.get("exits") or {}).items():
        dest = dm._get_room(rid, world) if rid else None
        if dest and d in labels:
            exits.append(labels[d] + " · " + str(dest.get("name_th") or dest.get("name") or rid))
    return exits
