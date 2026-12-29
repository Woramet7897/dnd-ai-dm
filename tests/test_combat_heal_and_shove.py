"""Combat targeting and opposed-roll regressions. No real saves or LLM calls."""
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


class CombatHealAndShoveTests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.enterContext(patch.object(sm, "save_character"))
        self.enterContext(patch.object(sm, "save_world"))
        self.dice = self.enterContext(patch.object(sm, "_roll_dice", return_value=4))
        self.player = fixtures["_make_player"]()
        self.player.update(known_spells=["healing_word", "cure_wounds", "mass_healing_word", "shield", "shield_of_faith"],
                           spell_slots={"1": {"current": 2, "max": 2}, "3": {"current": 1, "max": 1}})
        self.world = fixtures["_make_world"]()
        self.cs = cm.start_combat(["goblin_scout", "goblin_warrior"], self.player, self.world)
        self.actor = self.cs["player_combatant"]
        self.ally = self.cs["companions"][0]
        self.enemy = self.cs["enemies"][0]
        self.cs["battlemap"]["positions"][self.enemy["id"]] = dict(x=2, y=3)
        session_store.set_session("SkillLead", self.player, self.world)
        self.addCleanup(session_store.clear_session)

    def action(self, kind, **kwargs):
        return self.client.post("/api/combat/action", json=dict(action_type=kind, **kwargs))

    def test_healing_word_targets_ally_with_full_health_caster(self):
        r = self.action("spell", spell_id="healing_word", target_id=self.ally["id"])
        self.assertEqual(r.status_code, 200)
        out = r.json()
        self.assertEqual(out["combat"]["allies"][0]["hp_current"], 10)
        self.assertEqual(out["combat"]["player_hp_current"], 16)
        self.assertEqual(self.world["party"]["companions"][0]["hp"]["current"], 10)
        self.assertIn(self.ally["name"], out["message_th"])
        self.assertEqual(self.cs["bonus_actions_used"], 1)
        self.assertEqual(self.cs["actions_used"], 0)
        self.assertEqual(self.player["spell_slots"]["1"]["current"], 1)

    def test_reports_actual_healing_and_preserves_other_targets(self):
        self.ally["hp"]["current"] = 19
        self.player["hp"]["current"] = 8
        out = self.action("spell", spell_id="cure_wounds", target_id=self.ally["id"]).json()
        self.assertEqual(self.ally["hp"]["current"], 20)
        self.assertEqual(self.player["hp"]["current"], 8)
        self.assertIn("1 HP", out["message_th"])
        self.assertEqual(self.cs["actions_used"], 1)

    def test_no_target_keeps_self_cast_for_legacy_clients(self):
        self.player["hp"]["current"] = 15
        out = self.action("spell", spell_id="healing_word").json()
        self.assertEqual(self.player["hp"]["current"], 16)
        self.assertIn("1 HP", out["message_th"])
        self.assertEqual(self.ally["hp"]["current"], 6)

    def test_invalid_recipient_does_not_roll_or_spend(self):
        for target in ("unknown", self.enemy["id"], ""):
            with self.subTest(target=target):
                r = self.action("spell", spell_id="healing_word", target_id=target)
                self.assertEqual(r.status_code, 400)
                self.assertEqual(self.cs["bonus_actions_used"], 0)
                self.assertEqual(self.player["spell_slots"]["1"]["current"], 2)
                self.dice.assert_not_called()

    def test_heal_downed_ally_resets_death_saves(self):
        self.ally.update(status="downed", death_saves={"success": 1, "fail": 2}, _out_of_fight=True)
        self.ally["hp"]["current"] = 0
        out = self.action("spell", spell_id="healing_word", target_id=self.ally["id"]).json()
        self.assertFalse(out["combat"]["allies"][0]["downed"])
        self.assertEqual(self.ally["hp"]["current"], 4)
        self.assertEqual(self.ally["death_saves"], {"success": 0, "fail": 0})
        self.assertNotIn("_out_of_fight", self.ally)

    def test_target_modes_and_group_total(self):
        modes = {s["spell_id"]: s["target_mode"] for s in self.client.get("/api/combat").json()["spells"]}
        self.assertEqual(modes["shield"], "self")
        self.assertEqual(modes["healing_word"], "self_or_ally")
        self.assertEqual(modes["shield_of_faith"], "self_or_ally")
        self.assertEqual(modes["mass_healing_word"], "all_allies")
        self.player["hp"]["current"] = 15
        out = self.action("spell", spell_id="mass_healing_word").json()
        self.assertEqual(self.player["hp"]["current"], 16)
        self.assertEqual(self.ally["hp"]["current"], 10)
        self.assertIn("5 HP", out["message_th"])

    def test_shove_natural_20_can_lose(self):
        with patch.object(cm, "_roll_d20", side_effect=[20, 20]):
            out = self.action("shove", shove_type="prone", target_id=self.enemy["id"]).json()
        roll = out["last_roll"]
        self.assertEqual((roll["total"], roll["target_number"]), (20, 22))
        self.assertFalse(roll["success"])
        self.assertFalse(roll["critical"])
        self.assertTrue(roll["opposed"])
        self.assertNotIn("prone", cm._get_condition_set(self.enemy))

    def test_rope_natural_1_can_win(self):
        self.actor["stats"]["STR"] = 20
        self.player["inventory"].append({"item_id": "rope", "quantity": 1})
        with patch.object(cm, "_roll_d20", side_effect=[1, 1]):
            out = self.action("tactic", tactic_id="rope", target_id=self.enemy["id"]).json()
        self.assertTrue(out["last_roll"]["success"])
        self.assertFalse(out["last_roll"]["fumble"])
        self.assertTrue(out["last_roll"]["opposed"])

    def test_tie_is_not_a_win(self):
        with patch.object(cm, "_roll_d20", side_effect=[20, 18]):
            roll = self.action("shove", shove_type="prone", target_id=self.enemy["id"]).json()["last_roll"]
        self.assertEqual(roll["total"], roll["target_number"])
        self.assertFalse(roll["success"])
        self.assertFalse(roll["critical"])

    def test_weapon_can_still_crit(self):
        with patch.object(cm, "_roll_d20", return_value=20), patch.object(cm, "roll_dice", return_value=1):
            roll = self.action("attack", weapon_index=0, target_id=self.enemy["id"]).json()["last_roll"]
        self.assertTrue(roll["critical"])
        self.assertFalse(roll.get("opposed", False))


if __name__ == "__main__":
    unittest.main()
