"""Preview the player's loadout on an isolated inventory, using combat's weapon rules."""
from rules import _inventory_item_info
from state.equipment import _compute_ac, equip_item


def _attack(player, item):
    from combat.engine import _player_attacks
    inventory = [{**item, "equipped": True}] if item else []
    attack = _player_attacks({**player, "inventory": inventory})[0]
    return f"โจมตี {attack['attack_bonus']:+d} · ดาเมจ {attack['damage']}"


def comparison(player, item_id, info, catalog, *, identified=None):
    try:
        return _compare(player, item_id, info, catalog, identified)
    except (TypeError, ValueError, AttributeError, KeyError):
        # An obsolete generated definition must not prevent loading the scene.
        return "ข้อมูลอุปกรณ์ไม่ครบ จึงยังเปรียบเทียบไม่ได้"


def _compare(player, item_id, info, catalog, identified):
    if info.get("type") not in ("weapon", "wearable") or not info.get("slot"):
        return ""
    if identified is None:
        identified = info.get("identified", True)
    if not identified:
        return "ต้องระบุคุณสมบัติก่อนเปรียบเทียบ"
    inv = [dict(i) for i in player.get("inventory") or [] if isinstance(i, dict)]
    old = next((i for i in inv if i.get("equipped") and
                _inventory_item_info(i, catalog).get("slot") == info["slot"]), None)
    before = _inventory_item_info(old, catalog) if old else {}
    if old and old.get("item_id") == item_id:
        return "กำลังสวมไอเทมชนิดนี้อยู่"
    if old and old.get("cannot_unequip"):
        return "เปลี่ยนไม่ได้ · ช่องนี้ถูกล็อก"
    if old and not old.get("identified", before.get("identified", True)):
        return "ต้องระบุคุณสมบัติของชิ้นเดิมก่อน"
    previous = before.get("name") or (old or {}).get("name") or "ช่องว่าง"
    candidate = {"item_id": item_id, "definition": info, "equipped": False, "identified": True}
    # Put the preview entry first so another copy in the backpack is never selected.
    trial = {**player, "inventory": [candidate, *inv]}
    ac = _compute_ac(trial)
    if not equip_item(item_id, trial)[0]:
        return "ไม่สามารถเปลี่ยนไอเทมในช่องนี้ได้"
    rows = [f"แทน {previous}", f"AC {ac} → {trial['ac']} ({trial['ac'] - ac:+d})"]
    if before.get("type") == "weapon" or info.get("type") == "weapon":
        left = _attack(player, old) if before.get("type") == "weapon" else "ไม่มีอาวุธในช่องนี้"
        right = _attack(player, candidate) if info.get("type") == "weapon" else "ไม่มีอาวุธในช่องนี้"
        rows.append(f"{left} → {right}")
    effects, prior = info.get("effects") or {}, before.get("effects") or {}
    saves = effects.get("saving_throw_bonus", 0) - prior.get("saving_throw_bonus", 0)
    if saves:
        rows.append(f"เซฟ {saves:+d}")
    if bool(effects.get("stealth_advantage")) != bool(prior.get("stealth_advantage")):
        rows.append("ได้เปรียบการลอบเร้น" if effects.get("stealth_advantage") else "เสียความได้เปรียบการลอบเร้น")
    return "\n".join(rows)
