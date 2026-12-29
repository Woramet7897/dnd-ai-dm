"""Outdoor meals and camp activities shared by preview, travel and rest."""

from collections import Counter

from state.companions import companion_check_modifiers
from state.economy import day

RATIONS = ("rations", "trail_rations")
INGREDIENTS = {"raw_meat": "เนื้อสด", "wild_vegetables": "ผักป่า", "raw_food": "วัตถุดิบสด"}


def companions(world):
    return [c for c in (world.get("party") or {}).get("companions") or [] if isinstance(c, dict)]


def supplies(player):
    counts = Counter()
    for item in player.get("inventory") or []:
        if isinstance(item, dict):
            counts[item.get("item_id")] += max(0, int(item.get("quantity", 1) or 0))
    return counts


def watches(world):
    for member in companions(world):
        cid = member.get("id")
        if not cid or (member.get("hp") or {}).get("current", 0) <= 0 or member.get("_out_of_fight"):
            continue
        conditions = {c.get("condition") or c.get("name") if isinstance(c, dict) else c
                      for c in member.get("active_conditions") or []}
        if conditions.intersection({"unconscious", "paralyzed", "stunned", "incapacitated", "asleep"}):
            continue
        bonus = companion_check_modifiers(member, "perception", "WIS")["total_modifier"]
        yield dict(id=str(cid), name=member.get("name") or str(cid), reduction=min(12, max(3, 6 + bonus)))


def meal_size(world):
    return (len(companions(world)) + 2) // 2


def camp_plan(player, world, town):
    counts = supplies(player)
    return dict(rations=sum(counts[i] for i in RATIONS), stews=counts["hearty_stew"],
                needed=0 if town else meal_size(world), guards=list(watches(world)),
                ingredients=[dict(id=i, name=name, quantity=counts[i])
                             for i, name in INGREDIENTS.items() if counts[i]],
                can_forage=not town and world.get("last_forage_day") != day(world))


def meal_note(plan):
    """Describe one outdoor meal without modifying the inventory."""
    if not plan["needed"]:
        return ""
    if plan["stews"]:
        return f"ใช้สตูว์ 1 หม้อ · เหลือ {plan['stews'] - 1} หม้อ"
    available, needed = plan["rations"], plan["needed"]
    if available < needed:
        return f"ต้องใช้เสบียง {needed} ชุด มี {available} ชุด · ใช้เท่าที่มีและติดอ่อนล้า"
    return f"ใช้เสบียง {needed} ชุด · เหลือ {available - needed} ชุด"


def eat(player, world):
    stew = supplies(player)["hearty_stew"] > 0
    allowed = ("hearty_stew",) if stew else RATIONS
    remaining = 1 if stew else meal_size(world)
    inventory = player.get("inventory") or []
    for item in inventory[:]:
        if not isinstance(item, dict) or item.get("item_id") not in allowed:
            continue
        qty = max(0, int(item.get("quantity", 1) or 0))
        used = min(remaining, qty)
        remaining -= used
        if qty == used:
            inventory.remove(item)
        else:
            item["quantity"] = qty - used
        if not remaining:
            break
    conditions = player.setdefault("active_conditions", [])
    def exhausted(c):
        return (c.get("condition") or c.get("name") if isinstance(c, dict) else c) == "exhausted"
    if remaining:
        if not any(map(exhausted, conditions)):
            conditions.append("exhausted")
        return False, "เสบียงไม่พอ คุณอ่อนล้า"
    conditions[:] = [c for c in conditions if not exhausted(c)]
    return True, "กินสตูว์ 1 หม้อ" if stew else f"ใช้เสบียง {meal_size(world)} ชุด"


def forage(player, world):
    world["last_forage_day"] = day(world)
    player.setdefault("inventory", []).append(dict(item_id="wild_vegetables", quantity=2, freshness_days=5))
    return "เก็บผักป่าได้ 2 หน่วย ใช้ปรุงสตูว์ได้แล้ว"
