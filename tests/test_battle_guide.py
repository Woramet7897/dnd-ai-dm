"""Combat guide integration tests. All saves and LLM calls are isolated."""
from copy import deepcopy
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from api.main import app
from api.session_store import session_store
import combat_manager as cm

fixtures = runpy.run_path(str(Path(__file__).with_name("test_companion_class_skills_combat.py")))


class TestBattleGuide(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.enterContext(patch("state_manager.save_character"))
        self.enterContext(patch("state_manager.save_world"))
        self.player = fixtures["_make_player"]()
        self.world = fixtures["_make_world"]()
        self.world["current_location"] = "old_bridge"
        self.cs = cm.start_combat(["goblin_scout", "goblin_warrior"], self.player, self.world)
        session_store.set_session("SkillLead", self.player, self.world)
        self.addCleanup(session_store.clear_session)
        self.state = self.client.get("/api/combat").json()
        self.target, self.other = self.cs["enemies"]
        self.board = self.cs["battlemap"]
        self.positions = self.board["positions"]
        self.request = dict(encounter_id=self.state["guide"]["encounter_id"], round=self.state["round"],
                            target_id=self.target["id"], question="defend")

    def action(self, kind="tactic", **data):
        return self.client.post("/api/combat/action", json=dict(action_type=kind, target_id=self.target["id"], **data))

    def test_preview_does_not_move_or_spend(self):
        before = deepcopy(self.cs)
        with patch.object(cm, "_roll_d20", side_effect=AssertionError("preview rolled")):
            guide = cm.battle_guide(self.cs, self.world, 30)
        self.assertEqual(self.cs, before)
        attack = next(o for o in guide["options"] if o["key"] == "attack:0" and o["target_id"] == self.target["id"])
        self.assertGreater(attack["walk"], 0)
        self.assertTrue(0 < attack["chance"] < 100)
        with patch.object(cm, "_roll_d20", return_value=1):
            result = self.action("attack", weapon_index=0)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.cs["movement_used_ft"], attack["walk"])
        self.assertFalse(result.json()["last_roll"]["success"])

    def test_barrel_only_hits_nearby_and_stays_used(self):
        self.positions[self.other["id"]] = dict(x=0, y=5)
        near = self.target["hp"]["current"]
        far = self.other["hp"]["current"]
        with patch.object(cm, "roll_dice", return_value=3):
            response = self.action(tactic_id="object:oil_barrel")
        self.assertEqual(response.status_code, 200, response.text[:150])
        self.assertEqual(self.target["hp"]["current"], near - 3)
        self.assertEqual(self.other["hp"]["current"], far)
        state = response.json()["combat"]
        self.assertEqual(state["action_economy"]["actions_remaining"], 0)
        self.assertNotIn("object:oil_barrel", [o["key"] for o in state["guide"]["options"]])
        self.cs["actions_used"] = 0
        cm.init_battlemap(self.cs, self.world)
        self.assertEqual(self.action(tactic_id="object:oil_barrel").status_code, 400)
        self.assertEqual(self.cs["actions_used"], 0)

    def line(self, landing):
        self.positions["player"] = dict(x=3, y=3)
        self.positions[self.target["id"]] = dict(x=4, y=3)
        self.board["terrain"][3][5] = landing
        self.cs["room_hazards"] = ["near_chasm"]

    def test_no_invisible_cliff_and_blocked_push_is_free(self):
        self.line("pillar")
        with patch.object(cm, "_roll_d20", side_effect=[20, 1]):
            self.assertEqual(self.action("shove", shove_type="push").status_code, 400)
            self.line("floor")
            self.assertEqual(self.action("shove", shove_type="push").status_code, 200)
        self.assertEqual(self.positions[self.target["id"]], dict(x=5, y=3))
        self.assertGreater(self.target["hp"]["current"], 0)

    def test_actual_cliff_requires_failed_save(self):
        self.line("chasm")
        self.cs["room_hazards"] = []
        with patch.object(cm, "_roll_d20", side_effect=[20, 1, 20, 20, 1, 1]):
            self.assertEqual(self.action("shove", shove_type="push").status_code, 200)
            self.assertEqual(self.positions[self.target["id"]]["x"], 4)
            self.cs["bonus_actions_used"] = 0
            self.assertEqual(self.action("shove", shove_type="push").status_code, 200)
        self.assertEqual(self.target["hp"]["current"], 0)

    def test_rope_needs_item_and_does_not_teleport(self):
        self.assertEqual(self.action(tactic_id="rope").status_code, 400)
        self.player["inventory"].append(dict(item_id="rope", quantity=1))
        start = self.positions["player"].copy()
        with patch.object(cm, "_roll_d20", side_effect=[20, 1]):
            response = self.action(tactic_id="rope")
        self.assertEqual(response.status_code, 200, response.text[:150])
        self.assertTrue(response.json()["last_roll"]["success"])
        self.assertEqual(start, self.positions["player"])
        self.assertIn("prone", cm._get_condition_set(self.target))

    def test_idea_does_not_execute_or_save(self):
        before = deepcopy(self.world)
        with patch("llm.generator._call_json_failover", return_value={"text": "plan", "choice": "defend"}):
            res = self.client.post("/api/combat/guide", json=self.request)
        self.assertEqual(res.json(), dict(text="plan", choice="defend"))
        self.assertEqual(before, self.world)
        self.assertEqual(self.action(tactic_id="defend").status_code, 200)
        self.assertIn("dodging", cm._get_condition_set(self.cs["player_combatant"]))

    def test_lightning_only_conducts_in_connected_pool(self):
        self.player["known_spells"].append("shocking_grasp")
        self.positions["player"] = dict(x=3, y=0)
        self.positions[self.target["id"]] = dict(x=4, y=0)
        self.positions[self.other["id"]] = dict(x=4, y=7)
        self.cs["room_surface"] = {"type": None, "duration": 0}
        hp = self.player["hp"]["current"]
        dry = self.cs["companions"][0]
        dry_hp = dry["hp"]["current"]
        far = self.other["hp"]["current"]
        with patch("state_manager._roll_d20", return_value=17), patch("state_manager._roll_dice", return_value=1), \
                patch.object(cm, "_roll_d20", return_value=1), patch.object(cm, "roll_dice", return_value=2):
            res = self.action("spell", spell_id="shocking_grasp")
        self.assertEqual(res.status_code, 200, res.text[:120])
        self.assertEqual(self.player["hp"]["current"], hp - 2)
        self.assertEqual(self.other["hp"]["current"], far)
        self.assertEqual(dry["hp"]["current"], dry_hp)
        self.assertIn("สายฟ้า", res.json()["message_th"])

    def test_cover_moves_to_previewed_distance_and_costs_action(self):
        cover = next(o for o in self.state["guide"]["options"] if o["key"] == "cover")
        res = self.action(tactic_id="cover")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.cs["movement_used_ft"], cover["walk"])
        self.assertEqual(self.cs["actions_used"], 1)
        self.assertIn("dodging", cm._get_condition_set(self.cs["player_combatant"]))

    def test_object_victory_has_recap(self):
        for e in self.cs["enemies"]:
            e["hp"]["current"] = 1
        with patch.object(cm, "roll_dice", return_value=2):
            res = self.action(tactic_id="object:oil_barrel")
        self.assertEqual(res.status_code, 200, res.text[:180])
        self.assertEqual(res.json()["outcome"], "player_victory")
        self.assertTrue(res.json()["victory"])
        self.assertIn("ถังน้ำมัน", str(self.world.get("pending_narration")))

    def test_invalid_and_unavailable_dm_and_stale_requests(self):
        with patch("llm.generator._call_json_failover", side_effect=[
            {"text": "no", "choice": "rope"}, RuntimeError("offline")]) as call:
            self.assertEqual(self.client.post("/api/combat/guide", json=self.request).status_code, 502)
            res = self.client.post("/api/combat/guide", json=self.request)
            self.assertEqual(res.status_code, 502)
            self.assertIn("offline", res.json()["detail"])
            self.request["round"] += 1
            self.assertEqual(self.client.post("/api/combat/guide", json=self.request).status_code, 409)
            self.assertEqual(call.call_count, 2)


if __name__ == "__main__":
    unittest.main()
