"""Persistent companion reactions; never call a model from game-state mutations."""


def outlook(comp):
    seed = str(comp.get("persona_seed") or "").lower()
    if any(w in seed for w in ("ระวัง", "ระมัดระวัง", "รอบคอบ", "ขี้กลัว", "cautious", "careful", "timid")):
        return "cautious"
    if any(w in seed for w in ("กล้าหาญ", "ปกป้อง", "เด็ดเดี่ยว", "brave", "bold", "protective")):
        return "brave"
    return "steady"


def remember(comp, text):
    history = comp.get("memories") or []
    comp["memories"] = [m for m in history if m != text][-3:] + [text]


def personal_goal(comp):
    return {
        "brave": "ชนะร่วมกันโดยคุณไม่ล้ม และสหายยังยืนอยู่",
        "cautious": "ชนะร่วมกันโดยสหายเหลือ HP อย่างน้อยครึ่งหนึ่ง",
        "steady": "ชนะร่วมกันโดยไม่มีสหายคนใดหมดสติเมื่อจบศึก",
    }[outlook(comp)]


def settle_bonds(world, cs, player):
    from state.companions import (get_companion_approval, get_party_bond_bonuses,
                                  evaluate_companion_approval_consequences)
    from state.checks import apply_quest_updates

    party = cs.get("companions") or []
    won = cs.get("outcome") == "player_victory"
    for comp in party:
        if not comp.get("auto_build"):
            continue
        cid = comp["id"]
        info = get_companion_approval(world, cid)
        hp = comp["hp"]
        saved = cid in cs.get("rescued_allies", [])
        hurt = cid in cs.get("friendly_hits", [])
        if saved:
            remember(comp, "ตอนข้าล้ม พวกเจ้าช่วยให้ข้าลุกขึ้นได้อีกครั้ง")
        if hurt:
            remember(comp, "คราวหน้าเตือนข้าก่อนใช้ของในสนาม ข้าโดนลูกหลงด้วย")
        if won and not saved and not hurt and hp["current"] > 0:
            remember(comp, "เราผ่านศึกด้วยกันที่ " + str(world.get("current_location") or "สนามรบ"))
        delta = 3 * saved - 2 * hurt + int(won and hp["current"] > 0)
        comp["approval"] = info["approval"] = max(0, min(100, info["approval"] + delta))
        if info["approval"] >= 65:
            info["secret_unlocked"] = True

        # A quest unlocked by this fight starts with the next encounter.
        for quest in (world.get("quest_log") or {}).get("side") or []:
            if not isinstance(quest, dict) or quest.get("field_partner") != cid or quest.get("status") != "active":
                continue
            success = {
                "brave": not cs.get("_player_was_downed"),
                "cautious": hp["current"] * 2 >= hp["max"],
                "steady": all(c["hp"]["current"] > 0 for c in party),
            }[outlook(comp)]
            if won and success and hp["current"] > 0 and player is not None:
                quest["field_verified"] = True
                apply_quest_updates({"complete_quest": quest["id"]}, world, player)
                remember(comp, "เราทำตามสัญญาได้แล้ว ข้าไว้ใจเจ้า")
        evaluate_companion_approval_consequences(cid, world)
    if any(c.get("auto_build") for c in party):
        get_party_bond_bonuses(world, player)
