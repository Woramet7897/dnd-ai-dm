"""Read-only battlefield previews and validated environmental actions."""
from itertools import product
import re

from combat.actions import _get_skill_mod, resolve_shove, weapon_numbers
from combat.attack_rules import cover_tiles, attack_modifiers, attack_outcome, is_ranged_attack
from combat.conditions import _get_condition_set, apply_condition
from combat.grid import (TILE_FEET, approach_for_attack, get_reachable_tiles,
                         move_combatant, push_entity_away)
from rules import inspired_die


def _distance(a, b):
    return TILE_FEET * max(abs(a["x"] - b["x"]), abs(a["y"] - b["y"]))


def _simulation(cs):
    # Only positions, movement and elevation are mutated by approach/push.
    board = cs["battlemap"]
    return {**cs, "battlemap": {**board, "positions": dict(board["positions"])},
            "player_combatant": dict(cs["player_combatant"]),
            "companions": [dict(c) for c in cs.get("companions", [])],
            "enemies": [dict(e) for e in cs["enemies"]]}


def _hit_preview(cs, target, attack, remaining):
    sim = _simulation(cs)
    actor = sim["player_combatant"]
    if not approach_for_attack(sim, actor, target, attack, movement_ft=remaining):
        return None
    adv, dis, close = attack_modifiers(sim, actor, target, is_ranged_attack(attack))
    bonus, ac, threshold = weapon_numbers(actor, target, attack, sim)
    cond = _get_condition_set(actor)
    target_cond = _get_condition_set(target)
    bless = range(1, 5) if "blessed" in cond else [0]
    bard = range(1, int(inspired_die(actor)[2:]) + 1) if "bardic_inspired" in cond else [0]
    # Advantage/disadvantage are distributions of the chosen d20, before bonus dice.
    wins = 0
    for roll, d4, die in product(range(1, 21), bless, bard):
        if attack_outcome(roll, roll + bonus + d4 + die, ac, threshold, target_cond, close)[0]:
            wins += (2 * roll - 1) if adv else (41 - 2 * roll) if dis else 20
    cost = sim.get("movement_used_ft", 0) - cs.get("movement_used_ft", 0)
    mode = "ได้เปรียบ" if adv else "เสียเปรียบ" if dis else ""
    if "prone" in target_cond and mode:
        mode += " · เป้าหมายล้มอยู่"
    return round(100 * wins / (400 * len(bless) * len(bard))), cost, mode


def _shove_chance(actor, target):
    a, t = _get_condition_set(actor), _get_condition_set(target)
    low = bool(a & {"poisoned", "exhausted", "restrained", "dazed"})
    high = "raging" in a
    target_low = bool(t & {"poisoned", "exhausted", "restrained"})
    diff = _get_skill_mod(actor, "Athletics") - max(_get_skill_mod(target, s) for s in ("Athletics", "Acrobatics"))
    wins = 0
    for x in range(1, 21):
        # Opposed checks require a strict win.
        n = min(20, max(0, x + diff - 1))
        weight = 20 if low == high else 2*x-1 if high else 41-2*x
        wins += weight * (400-(20-n)**2 if target_low else n*20)
    return round(wins / 1600)


def touch_walk_costs(cs, remaining, friendly=False):
    """Downed allies remain valid targets for touch healing."""
    costs = {"player": 0} if friendly else {}
    for enemy in (cs.get("companions", []) if friendly else cs["enemies"]):
        if not friendly and enemy["hp"]["current"] <= 0:
            continue
        sim = _simulation(cs)
        if approach_for_attack(sim, sim["player_combatant"], enemy, {}, movement_ft=remaining):
            costs[str(enemy["id"])] = sim.get("movement_used_ft", 0) - cs.get("movement_used_ft", 0)
    return costs


def preview_push(cs, target, remaining):
    sim = _simulation(cs)
    if not approach_for_attack(sim, sim["player_combatant"], target, {}, movement_ft=remaining):
        return None
    result = push_entity_away(sim, "player", target["id"])
    result["cost"] = sim.get("movement_used_ft", 0) - cs.get("movement_used_ft", 0)
    return result


def _objects(cs, world):
    import dungeon_manager
    room = dungeon_manager.get_current_room(world) or {}
    defs = {o.get("id"): o for o in room.get("interactive_objects") or [] if isinstance(o, dict)}
    for prop in cs["battlemap"].get("props") or []:
        obj = defs.get(prop["id"])
        if not prop.get("interactive") or not obj or prop.get("used") or obj.get("used"):
            continue
        # Generated rooms can also contain decorative objects without a playable effect.
        damage = obj.get("damage")
        if damage and (not isinstance(damage, str) or not re.fullmatch(r"(?:[1-9]\d?d[1-9]\d{0,2}|[1-9]\d?)(?:[+-]\d{1,2})?", damage)):
            continue
        if not isinstance(obj.get("radius_ft", 0), (int, float)) or obj.get("radius_ft", 0) < 0:
            continue
        if damage or obj.get("surface") in ("water", "fire", "grease", "blood"):
            yield prop, obj


def _has_rope(actor):
    return any(isinstance(i, dict) and i.get("item_id") == "rope"
               and str(i.get("quantity", 1)).isdecimal() and int(i.get("quantity", 1)) > 0
               for i in actor.get("inventory") or [])


def _moves(cs, remaining):
    actor = cs["player_combatant"]
    bm = cs["battlemap"]
    origin = bm["positions"]["player"]
    reachable = [] if _get_condition_set(actor) & {"held", "stunned", "paralyzed", "sleeping", "grappled", "restrained"} else get_reachable_tiles(cs, "player", remaining)
    here = dict(origin, cost_ft=0)
    cover = list(cover_tiles(bm))
    shelter = next((t for t in [here, *reachable] if any(_distance(t, p) <= 5 for p in cover)), None)
    high = next((t for t in reachable if bm["terrain"][t["y"]][t["x"]] == "high_ground"), None)
    return shelter, high


def battle_guide(cs, world, remaining):
    import dungeon_manager
    room = dungeon_manager.get_current_room(world) or {}
    board = cs["battlemap"]
    actor = cs["player_combatant"]
    positions = board["positions"]
    origin = positions["player"]
    foes = [e for e in cs["enemies"] if e["hp"]["current"] > 0]
    options = []

    def add(key, label, hint, cost, target=None, **kwargs):
        options.append(dict(key=key, label=label, hint=hint, cost=cost,
                            target_id=target and target["id"], **kwargs))

    for target in foes:
        dist = _distance(origin, positions[target["id"]])
        for idx, attack in enumerate(actor.get("attacks") or []):
            result = _hit_preview(cs, target, attack, remaining)
            if result:
                chance, walk, mode = result
                hint = f"{attack.get('name', 'อาวุธ')} · {attack.get('damage', '')}"
                if mode:
                    hint += " · " + mode
                add(f"attack:{idx}", "โจมตี", hint, "action", target, chance=chance, walk=walk, distance=dist)
        push = preview_push(cs, target, remaining)
        chance = _shove_chance(actor, target)
        if push:
            if push["moved"]:
                cliff = push["pushed_into_chasm"]
                add("push", "ผลักไปทางเหว" if cliff else "ผลักถอย", "ต้องชนะการผลัก แล้วศัตรูทอย DEX กันตก" if cliff else "ดันศัตรูถอย 5 ฟุต",
                    "bonus_action", target, chance=chance, walk=push["cost"], distance=dist, cliff=cliff)
            add("prone", "ผลักให้ล้ม", "โจมตีซ้ำในระยะ 5 ฟุตได้เปรียบ", "bonus_action",
                target, chance=chance, walk=push["cost"], distance=dist)
        if _has_rope(actor) and dist <= 50:
            add("rope", "ใช้เชือกเกี่ยวขา", "ดึงให้ล้มจากระยะไกล · ไม่เสียเชือก", "action",
                target, chance=chance, distance=dist)
    for prop, obj in _objects(cs, world):
        plan = object_plan(cs, prop, obj, remaining)
        if not plan:
            continue
        name = str(prop["name"]).split(" (")[0]
        hint = f"{plan['method']} · {obj.get('damage') or obj.get('surface')} รัศมี {plan['radius_ft']} ฟุต"
        hint += " · โดน " + ", ".join(plan["names"])
        if plan["friendly"]:
            hint += " · ระวังฝ่ายเรา " + ", ".join(plan["friendly"])
        add("object:" + prop["id"], "ใช้" + name, hint, "action", x=prop["x"], y=prop["y"],
            walk=plan["walk"], friendly=plan["friendly"], radius_ft=plan["radius_ft"])
    shelter, high = _moves(cs, remaining)
    if shelter:
        add("cover", "เข้าที่กำบังและตั้งรับ", "Dodge 1 รอบ · AC +2 เมื่อมีสิ่งกำบังติดตัวคั่นแนวยิง", "action", walk=shelter["cost_ft"])
    if high and not actor.get("has_high_ground"):
        add("high", "ขึ้นที่สูง", "ยิงไกลได้โบนัส +2", "move", walk=high["cost_ft"], x=high["x"], y=high["y"])
    add("defend", "ตั้งรับ", "หลบการโจมตีในรอบนี้", "action")
    tiles = {t for row in board["terrain"] for t in row}
    cues = []
    if "chasm" in tiles:
        cues.append("มีเหว · ผลักได้เมื่อช่องด้านหลังศัตรูเป็นเหว")
    if "water" in tiles and (cs.get("room_surface") or {}).get("type") not in ("water", "electrified_water"):
        cues.append("น้ำตื้นเดินช้าลง · สายฟ้าช็อตได้ทั้งสองฝ่ายในแอ่งเดียวกัน")
    if (cs.get("room_surface") or {}).get("type") == "water":
        cues.append("พื้นเปียก · สายฟ้าอาจช็อตทุกฝ่าย")
    if any(o["key"].startswith("object:") for o in options):
        cues.append("ของในฉากใช้ได้ครั้งเดียว")
    if actor.get("has_high_ground"):
        cues.append("คุณอยู่ที่สูง · ยิงไกล +2")
    nearest = min(foes, key=lambda e: _distance(origin, positions[e["id"]]), default=None)
    title = str(board.get("biome_label_th") or "สนามรบ").split(" / ")[0]
    location = room.get("name_th") or room.get("name") or title
    text = f"คุณอยู่ที่{title} มีศัตรู {len(foes)} ตัว"
    if nearest:
        text += f" · {nearest['name']} อยู่ใกล้สุด ห่าง {_distance(origin, positions[nearest['id']])} ฟุต"
    return dict(location=location, summary=text, cues=cues, options=options,
                nearest_id=nearest and nearest["id"], encounter_id=cs.get("encounter_id", ""))


def object_plan(cs, prop, obj, remaining):
    board = cs["battlemap"]
    positions = board["positions"]
    origin = positions["player"]
    actor = cs["player_combatant"]
    radius = int(obj.get("radius_ft", 5))
    shoot = prop["id"] in ("oil_barrel", "chandelier") and any(
        is_ranged_attack(a) and _distance(origin, prop) <= (a.get("range_ft") or 50)
        for a in actor.get("attacks") or [])
    dest = dict(origin, cost_ft=0)
    if not shoot and _distance(origin, prop) > 5:
        if _get_condition_set(actor) & {"held", "stunned", "paralyzed", "sleeping", "grappled", "restrained"}:
            return None
        dest = min((t for t in get_reachable_tiles(cs, "player", remaining) if _distance(t, prop) <= 5),
                   key=lambda t: t["cost_ft"], default=None)
        if not dest:
            return None

    def inside(c):
        tile = dest if c is actor else positions.get(c["id"])
        return tile and c["hp"]["current"] > 0 and _distance(tile, prop) <= radius

    foes = [e for e in cs["enemies"] if inside(e)]
    if not foes:
        return None
    friends = [c for c in [actor, *cs.get("companions", [])] if obj.get("damage") and inside(c)]
    return dict(ids=[c["id"] for c in foes + friends], names=[c["name"] for c in foes],
                friendly=["ตัวคุณ" if c is actor else c["name"] for c in friends],
                walk=dest["cost_ft"], dest=dest, radius_ft=radius, method="ยิงจากระยะไกล" if shoot else "ใช้ระยะประชิด")


def use_tactic(cs, world, remaining, key, target):
    """Validate against live state. No roll, slot or movement is spent on rejection."""
    import dungeon_manager
    actor = cs["player_combatant"]
    if key == "rope":
        if not target or not _has_rope(actor) or _distance(cs["battlemap"]["positions"]["player"],
                cs["battlemap"]["positions"][target["id"]]) > 50:
            raise ValueError("ต้องมีเชือกและเป้าหมายในระยะ 50 ฟุต")
        result = resolve_shove(actor, target, combat_state=cs, shove_type="prone", rope=True)
        result["rope"] = True
        result["narration"] = f"ใช้เชือกเกี่ยวขา {target['name']} " + ("จนล้ม" if result["success"] else "แต่พลาด")
        return result

    text = ""
    if key in ("cover", "defend"):
        if key == "cover":
            shelter, _ = _moves(cs, remaining)
            if not shelter or (shelter["cost_ft"] and not move_combatant(cs, "player", shelter["x"], shelter["y"], remaining)["ok"]):
                raise ValueError("เดินไปไม่ถึงที่กำบัง")
        apply_condition(actor, "dodging", 1)
        text = ("คุณหลบหลังกำบัง" if key == "cover" else "คุณตั้งรับ") + " · ศัตรูโจมตีเสียเปรียบในรอบนี้"
    elif key.startswith("object:"):
        for prop, obj in _objects(cs, world):
            if key != "object:" + prop["id"]:
                continue
            plan = object_plan(cs, prop, obj, remaining)
            if not plan:
                raise ValueError("เดินไปไม่ถึงหรือไม่มีศัตรูอยู่ในรัศมี")
            dest = plan["dest"]
            if plan["walk"] and not move_combatant(cs, "player", dest["x"], dest["y"], remaining)["ok"]:
                raise ValueError("เดินไปไม่ถึงวัตถุ")
            ids = plan["ids"]
            result = dungeon_manager.interact_with_object(world, world["current_location"], prop["id"],
                                                          combat_state=cs, target_ids=ids)
            if not result["success"]:
                raise ValueError("ใช้วัตถุนี้ไม่ได้แล้ว")
            prop["used"] = True
            text = f"คุณใช้{prop['name']} โดนศัตรู {len(plan['names'])} ตัว"
            if plan["friendly"]:
                text += " · โดนฝ่ายเรา " + ", ".join(plan["friendly"])
            if result.get("damage"):
                text += f" · ทอยความเสียหายได้ {result['damage']}"
            if obj.get("surface"):
                text += " · เกิดพื้นผิวใหม่"
            break
    if not text:
        raise ValueError("ไม่พบวัตถุหรือใช้ไปแล้ว")
    return {"action_type": "tactic", "attacker_id": "player", "attacker_name": actor.get("name"),
            "success": True, "hit": True, "narration": text}
