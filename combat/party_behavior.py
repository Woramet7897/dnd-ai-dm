"""Personality only influences automatic turns after emergency healing."""
from combat.grid import get_reachable_tiles, move_combatant
from combat.conditions import apply_condition, _get_condition_set
from state.party_story import outlook


def auto_choice(cs, comp, enemies, target):
    positions = ((cs or {}).get("battlemap") or {}).get("positions", {})
    cid = comp["id"]
    if not comp.get("auto_build") or not positions.get(cid) or not positions.get("player"):
        return target, None
    visible = [e for e in enemies if e["id"] in positions]
    if not visible:
        return target, None

    def distance(tile, enemy):
        other = positions[enemy["id"]]
        return max(abs(other["x"] - tile["x"]), abs(other["y"] - tile["y"]))

    mood = outlook(comp)
    if mood == "brave":
        danger = [e for e in visible if distance(positions["player"], e) <= 1]
        if danger:
            target = min(danger, key=lambda e: e["hp"]["current"])
    elif mood == "cautious" and comp["hp"]["current"] * 3 <= comp["hp"]["max"]:
        def safety(tile):
            return min(distance(tile, e) for e in visible)
        if safety(positions[cid]) <= 1:
            budget = max(0, 30 - (cs.get("companion_movement_used_ft") or {}).get(cid, 0))
            moved = False
            if not _get_condition_set(comp) & {"grappled", "restrained"}:
                options = get_reachable_tiles(cs, cid, budget)
                dest = max(options, key=lambda t: (safety(t), -t["cost_ft"]), default=None)
                if dest and safety(dest) > safety(positions[cid]):
                    moved = move_combatant(cs, cid, dest["x"], dest["y"], budget)["ok"]
            apply_condition(comp, "dodging", 1)
            return target, dict(action_type="defend", attacker_id=cid, attacker_name=comp["name"],
                                narration=comp["name"] + (" ถอยออกมาตั้งรับ" if moved else " ตั้งรับเพราะบาดเจ็บ"))
    return target, None
