"""Touch attacks must reach their target before spending combat resources."""
from copy import deepcopy
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from api.main import app
from api.session_store import session_store
import combat_manager as cm
import state_manager as sm

fixtures = runpy.run_path(str(Path(__file__).with_name("test_companion_class_skills_combat.py")))


class TouchSpellRangeTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.enterContext(patch.object(sm, "save_character"))
        self.enterContext(patch.object(sm, "save_world"))
        self.d20 = self.enterContext(patch.object(sm, "_roll_d20", return_value=16))
        self.enterContext(patch.object(sm, "_roll_dice", return_value=2))
        self.player = fixtures["_make_player"]()
        self.player.update(known_spells=["shocking_grasp", "inflict_wounds", "spiritual_weapon", "fire_bolt"],
                           spell_slots={"1": {"current": 1, "max": 1}, "2": {"current": 1, "max": 1}})
        self.world = fixtures["_make_world"]()
        self.world["current_location"] = "old_bridge"
        self.cs = cm.start_combat(["goblin_scout", "goblin_warrior"], self.player, self.world)
        self.actor = self.cs["player_combatant"]
        self.enemy, self.other = self.cs["enemies"]
        self.pos = self.cs["battlemap"]["positions"]
        session_store.set_session("SkillLead", self.player, self.world)
        self.addCleanup(session_store.clear_session)

    def cast(self, sid):
        return self.client.post("/api/combat/action", json={
            "action_type": "spell", "spell_id": sid, "target_id": self.enemy["id"]})

    def test_unreachable_cast_spends_nothing(self):
        self.cs["movement_used_ft"] = 30
        self.client.get("/api/combat")
        before = deepcopy((self.cs, self.player["spell_slots"]))
        for sid in ("shocking_grasp", "inflict_wounds"):
            with self.subTest(sid=sid):
                self.assertEqual(self.cast(sid).status_code, 400)
                self.assertEqual((self.cs, self.player["spell_slots"]), before)
                self.d20.assert_not_called()

    def test_approach_preview_and_cast_match(self):
        before = deepcopy(self.pos)
        spells = self.client.get("/api/combat").json()["spells"]
        preview = next(s for s in spells if s["spell_id"] == "inflict_wounds")
        self.assertEqual(self.pos, before)
        self.assertEqual(preview["touch_walk_ft"][self.enemy["id"]], 25)
        self.assertEqual(self.cast("inflict_wounds").status_code, 200)
        self.assertEqual(self.cs["movement_used_ft"], 25)
        self.assertEqual(self.pos["player"], {"x": 6, "y": 3})
        self.assertEqual(self.cs["actions_used"], 1)
        self.assertEqual(self.player["spell_slots"]["1"]["current"], 0)

    def test_slot_check_before_movement(self):
        self.player["spell_slots"]["1"]["current"] = 0
        start = self.pos["player"].copy()
        self.assertEqual(self.cast("inflict_wounds").status_code, 400)
        self.assertEqual(self.pos["player"], start)
        self.assertEqual(self.cs["movement_used_ft"], 0)
        self.d20.assert_not_called()

    def test_restrained_caster_can_touch_only_adjacent_enemy(self):
        self.actor["active_conditions"] = ["restrained"]
        self.pos[self.enemy["id"]] = {"x": 2, "y": 4}
        spells = self.client.get("/api/combat").json()["spells"]
        grasp = next(s for s in spells if s["spell_id"] == "shocking_grasp")
        self.assertEqual(grasp["touch_walk_ft"], {self.enemy["id"]: 0})
        self.assertEqual(self.cast("shocking_grasp").status_code, 200)
        self.assertEqual(self.cs["movement_used_ft"], 0)

    def test_dm_options_follow_selected_target(self):
        self.pos[self.other["id"]] = {"x": 2, "y": 4}
        self.cs["movement_used_ft"] = 30
        for enemy in (self.enemy, self.other):
            with patch("api.llm_service.describe_api_battle", return_value={"text": "plan", "choice": None}) as dm:
                r = self.client.post("/api/combat/guide", json={
                    "round": 1, "encounter_id": self.cs["encounter_id"], "target_id": enemy["id"], "question": "touch"})
                self.assertEqual(r.status_code, 200)
                options = dm.call_args.args[0]["options"]
                self.assertEqual("spell:shocking_grasp" in options, enemy is self.other)
                self.assertIn("spell:fire_bolt", options)

    def test_remote_spells_do_not_move_caster(self):
        self.cs["movement_used_ft"] = 30
        start = self.pos["player"].copy()
        for sid in ("fire_bolt", "spiritual_weapon"):
            self.assertEqual(self.cast(sid).status_code, 200)
            self.assertEqual(self.pos["player"], start)

    def test_direct_attack_cannot_bypass_range(self):
        self.cs["movement_used_ft"] = 30
        spell = sm.get_spell_catalog(self.world)["shocking_grasp"]
        result = sm.resolve_spell_attack(self.actor, self.enemy, spell, self.cs)
        self.assertFalse(result["hit"])
        self.d20.assert_not_called()


if __name__ == "__main__":
    unittest.main()
