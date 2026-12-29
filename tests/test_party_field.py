import unittest
import state_manager as sm
import validation
from state.companions import prepare_recruit
from combat.attack_rules import requires_spell_touch
from rules import resolve_spell


class PartyFieldTests(unittest.TestCase):
    def setUp(self):
        self.cid = "gen_npc_guard"
        self.n = validation.validate_generated_npc(dict(name="Karen", role="Guard", level=12,
            class_name="Fighter", persona_seed="brave"), player_level=1)
        self.n["id"] = self.cid
        self.w = {"generated_npcs": {self.cid: self.n}}
        self.c = self.join()

    def join(self):
        return sm.recruit_companion(prepare_recruit(self.cid, self.n), self.w)["companion"]

    def test_level(self):
        self.assertEqual(self.c["level"], 1)

    def test_wounds(self):
        self.c["hp"]["current"] = 2
        sm.dismiss_companion(self.cid, self.w)
        self.assertEqual(self.join()["hp"]["current"], 2)

    def test_approval(self):
        self.w["companions_approval"][self.cid]["approval"] = 55
        sm.dismiss_companion(self.cid, self.w)
        self.join()
        self.assertEqual(self.w["companions_approval"][self.cid]["approval"], 55)

    def test_asi(self):
        self.assertEqual(sm.sync_companions_level(self.w, 12)[0]["primary_stat_boost"], "STR +5")

    def test_touch(self):
        self.assertTrue(requires_spell_touch(resolve_spell("cure_wounds")))
        self.assertFalse(requires_spell_touch(resolve_spell("healing_word")))

    def test_gear(self):
        from state.companions import provision_story_party
        provision_story_party(self.w)
        self.assertEqual(self.c["ac"], 16)
        self.assertEqual(self.c["equipment"]["main_hand"], "longsword")
        self.assertTrue(sm.unequip_item_from_companion(self.cid, "main_hand", {"inventory": []}, self.w)[0])
        provision_story_party(self.w)
        self.assertEqual(self.c["attacks"][0]["name"], "Unarmed Strike")

    def test_field_story(self):
        from state.party_story import settle_bonds
        from state.magic import restore_combat_hp
        from state.checks import apply_quest_updates
        self.w["companions_approval"][self.cid]["approval"] = 71
        cs = dict(companions=[self.c], outcome="player_victory")
        self.c["hp"]["current"] = 0
        restore_combat_hp(self.c, 6, cs)
        hero = {"gold": 0}
        settle_bonds(self.w, cs, hero)
        self.assertEqual(self.c["approval"], 75)
        quest = self.w["quest_log"]["side"][0]
        self.assertIn("ล้ม", self.c["memories"][0])
        apply_quest_updates({"complete_quest": quest["id"]}, self.w, hero)
        self.assertEqual(quest["status"], "active")
        settle_bonds(self.w, dict(companions=[self.c], outcome="player_victory"), hero)
        self.assertTrue(quest["reward_claimed"])
        self.assertEqual(hero["currency"]["gp"], 35)

    def test_cover(self):
        from combat.actions import weapon_numbers
        a, t = dict(id="a"), dict(id="t", ac=12)
        board = dict(positions={"a": dict(x=1, y=2), "t": dict(x=5, y=2)}, props=[dict(kind="crate", x=4, y=2)])
        cs = dict(battlemap=board)
        self.assertEqual(weapon_numbers(a, t, dict(ranged=True), cs)[1], 14)
        self.assertEqual(weapon_numbers(a, t, dict(ranged=False), cs)[1], 12)
        board["positions"]["a"]["x"] = 8
        self.assertEqual(weapon_numbers(a, t, dict(ranged=True), cs)[1], 12)

    def test_auto_choice(self):
        from combat.party_behavior import auto_choice
        from combat.conditions import _get_condition_set
        near, far = dict(id="near", hp=dict(current=8)), dict(id="far", hp=dict(current=1))
        pos = {"near": dict(x=2,y=2), "far": dict(x=8,y=5), "player": dict(x=1,y=2), self.cid: dict(x=2,y=3)}
        cs = dict(battlemap=dict(positions=pos))
        self.assertIs(auto_choice(cs, self.c, [near, far], far)[0], near)
        self.c.update(persona_seed="cautious", active_conditions=["grappled"])
        self.c["hp"]["current"] = 1
        self.assertEqual(auto_choice(cs, self.c, [near, far], far)[1]["action_type"], "defend")
        self.assertIn("dodging", _get_condition_set(self.c))


class FieldApiTests(unittest.TestCase):
    def setUp(self):
        import runpy
        from pathlib import Path
        from fastapi.testclient import TestClient
        from api.main import app
        from api.session_store import session_store
        from unittest.mock import patch
        import combat_manager as cm
        fixtures = runpy.run_path(str(Path(__file__).with_name("test_companion_class_skills_combat.py")))
        self.enterContext(patch.object(sm, "save_character"))
        self.enterContext(patch.object(sm, "save_world"))
        self.client = TestClient(app)
        self.hero = fixtures["_make_player"]()
        self.hero.update(known_spells=["cure_wounds"], spell_slots={"1": {"current": 1, "max": 1}})
        self.world = fixtures["_make_world"]()
        self.world["current_location"] = "old_bridge"
        self.cs = cm.start_combat(["goblin_scout", "goblin_warrior"], self.hero, self.world)
        self.ally = self.cs["companions"][0]
        self.pos = self.cs["battlemap"]["positions"]
        session_store.set_session("SkillLead", self.hero, self.world)
        self.addCleanup(session_store.clear_session)

    def test_distant_heal(self):
        cid = self.ally["id"]
        self.pos[cid] = dict(x=8, y=6)
        self.cs["movement_used_ft"] = 30
        costs = self.client.get("/api/combat").json()["spells"][0]["touch_walk_ft"]
        self.assertEqual(costs.get("player"), 0)
        self.assertNotIn(cid, costs)
        res = self.client.post("/api/combat/action", json=dict(action_type="spell", spell_id="cure_wounds", target_id=cid))
        self.assertEqual(res.status_code, 400)
        self.assertEqual(self.hero["spell_slots"]["1"]["current"], 1)

    def test_blast(self):
        from unittest.mock import patch
        self.pos[self.ally["id"]] = dict(x=6, y=4)
        opts = self.client.get("/api/combat").json()["guide"]["options"]
        barrel = next(o for o in opts if o["key"] == "object:oil_barrel")
        self.assertIn(self.ally["name"], barrel["friendly"])
        self.assertIn("ตัวคุณ", barrel["friendly"])
        hp = self.ally["hp"]["current"]
        with patch("combat_manager.roll_dice", return_value=2):
            res = self.client.post("/api/combat/action", json=dict(action_type="tactic", tactic_id=barrel["key"]))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.cs["movement_used_ft"], barrel["walk"])
        self.assertEqual(self.ally["hp"]["current"], hp-2)
