"""Position and roll rules shared by weapons and spell attacks."""
from combat.conditions import _get_condition_set

_INCAPACITATED = {"stunned", "held", "paralyzed", "sleeping", "incapacitated", "unconscious"}
_AUTO_CRIT = {"held", "paralyzed", "sleeping", "unconscious"}


def requires_spell_touch(spell):
    """A melee attack from a conjured weapon does not require the caster to move."""
    if spell.get("range") == "touch":
        return True
    if spell.get("type") != "attack_roll" or spell.get("name") == "Spiritual Weapon":
        return False
    return spell.get("melee") is True


def is_ranged_attack(attack):
    # Older saves may only supply a weapon name.
    if "ranged" in attack:
        return bool(attack["ranged"])
    name = str(attack.get("name") or "").lower()
    return "bow" in name or "ranged" in name


def _near(cs, a, b, *, fallback=False):
    board = (cs or {}).get("battlemap") or {}
    positions = board.get("positions") or {}
    pa, pb = (positions.get(str(c.get("id"))) for c in (a, b))
    if not pa or not pb:
        return fallback
    tiles = max(abs(pa["x"] - pb["x"]), abs(pa["y"] - pb["y"]))
    return tiles * (board.get("tile_feet") or 5) <= 5


def _teams(cs, actor):
    cs = cs or {}
    party = [cs.get("player_combatant")] + (cs.get("companions") or [])
    enemies = cs.get("enemies") or []
    if actor.get("side") == "enemy" or any(c.get("id") == actor.get("id") for c in enemies):
        return enemies, party
    return party, enemies


def _can_act(c):
    return bool(c and (c.get("hp") or {}).get("current", 0) > 0
                and not _get_condition_set(c) & _INCAPACITATED)


def attack_modifiers(cs, actor, target, ranged, *, reckless=False):
    """Return advantage and disadvantage after cancellation, plus 5 ft proximity."""
    ac = _get_condition_set(actor)
    tc = _get_condition_set(target)
    # Without a map, only a normal melee attack implies adjacency.
    close = _near(cs, actor, target, fallback=not ranged)
    adv = bool(reckless or ac & {"invisible", "hidden", "vow_of_enmity"}
               or tc & {"restrained", "stunned", "guiding_bolt_marked", "blinded"}
               or tc & _AUTO_CRIT or ("prone" in tc and close))
    dis = bool(ac & {"poisoned", "restrained", "exhausted", "frightened", "dazed",
                     "disadvantage_next_attack", "blinded", "prone"}
               or tc & {"dodging", "invisible", "hidden"} or ("prone" in tc and not close))
    if ranged:
        dis |= bool(target.get("has_high_ground") or (cs or {}).get("smoke_active"))
        if not ac & {"hidden", "invisible"}:
            _, foes = _teams(cs, actor)
            dis |= any(_can_act(foe) and _near(cs, actor, foe)
                       and "blinded" not in _get_condition_set(foe) for foe in foes)
    return adv and not dis, dis and not adv, close


def attack_outcome(raw, total, armor, threshold, target_conditions, close):
    natural_crit = raw >= threshold
    hit = raw != 1 and (natural_crit or total >= armor)
    crit = hit and (natural_crit or (close and bool(target_conditions & _AUTO_CRIT)))
    return hit, crit


def can_sneak_attack(cs, actor, target, attack, ranged, advantage, disadvantage, swashbuckler):
    finesse = attack.get("finesse")
    if finesse is None:
        finesse = str(attack.get("name") or "").lower() in {"dagger", "shortsword", "rapier", "scimitar", "whip"}
    if disadvantage or attack.get("spell") or not (ranged or finesse):
        return False
    if cs and (cs.get("sneak_attack_round") or {}).get(actor.get("id")) == cs.get("round", 1):
        return False
    if advantage:
        return True
    allies, foes = _teams(cs, actor)
    if any(_can_act(c) and c.get("id") != actor.get("id") and _near(cs, c, target) for c in allies):
        return True
    if not swashbuckler or not _near(cs, actor, target, fallback=not ranged):
        return False
    return not any(c and c.get("id") not in (actor.get("id"), target.get("id"))
                   and (c.get("hp") or {}).get("current", 0) > 0 and _near(cs, actor, c)
                   for c in allies + foes)


def cover_tiles(board):
    for p in board.get("props") or []:
        if p.get("kind") in ("crate", "table", "sarcophagus", "boulder") and not p.get("used"):
            yield p
    for y, row in enumerate(board.get("terrain") or []):
        for x, tile in enumerate(row):
            if tile == "pillar":
                yield {"x": x, "y": y}


def cover_ac(cs, attacker, target):
    """Trace the first grid step from the defender toward a distant shooter."""
    board = (cs or {}).get("battlemap") or {}
    positions = board.get("positions") or {}
    a, t = positions.get(attacker.get("id")), positions.get(target.get("id"))
    if not a or not t:
        return 0
    dx, dy = a["x"] - t["x"], a["y"] - t["y"]
    steps = max(abs(dx), abs(dy))
    if steps < 2:
        return 0
    x, y = t["x"] + round(dx / steps), t["y"] + round(dy / steps)
    return 2 if any(p["x"] == x and p["y"] == y for p in cover_tiles(board)) else 0
