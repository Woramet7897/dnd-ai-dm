"""
test_phase4_combat_api.py — Unit and API tests for Phase 4 Combat (/combat):
- GET /api/combat state serialization, real class abilities, D5 race speed, has_spells gating
- POST /api/combat/action (attack, weapon_action, shove, class_ability, item via Bonus Action, spell with D18 upcast)
- Drawer potion use remains blocked during active combat
- Immediate victory check awards XP and clears is_combat_active (§9.6 SideRail unlock)
- POST /api/combat/end-turn advances round, populates round_summary, resets action economy
- POST /api/combat/death-save: pass, Nat 1 (2 fails), Nat 20 revive (1 HP), 3 successes stabilized
- All 3 D1 defeat outcomes (robbed_and_left / captured / rescued_by_npc) unlock SideRail immediately
- Persisted world JSON never leaks _player_state reference
- No /api/combat/flee endpoint exists (D7)
"""

import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient

import character_creator
import combat_manager as cm
import state_manager as sm
from api.main import app
from api.session_store import session_store


class TestPhase4CombatAPI(unittest.TestCase):

    def setUp(self):
        session_store.clear_session()
        self.client = TestClient(app)
        self.tmpdir = tempfile.TemporaryDirectory()
        self.saves_dir = os.path.join(self.tmpdir.name, "saves")
        self.world_dir = os.path.join(self.tmpdir.name, "world_saves")
        self.backup_dir = os.path.join(self.tmpdir.name, "save_backups")
        os.makedirs(self.saves_dir, exist_ok=True)
        os.makedirs(self.world_dir, exist_ok=True)
        os.makedirs(self.backup_dir, exist_ok=True)
        self._p1 = patch.object(sm, "SAVES_DIR", self.saves_dir)
        self._p2 = patch.object(sm, "WORLD_SAVES_DIR", self.world_dir)
        self._p3 = patch.object(sm, "BACKUP_DIR", self.backup_dir)
        self._p1.start()
        self._p2.start()
        self._p3.start()

    def tearDown(self):
        session_store.clear_session()
        self._p1.stop()
        self._p2.stop()
        self._p3.stop()
        self.tmpdir.cleanup()

    def _seed_combat_session(self, cls_name="Fighter", race="Human", background="Soldier", level=1, enemies=None):
        stats = (
            {"STR": 8, "DEX": 14, "CON": 14, "INT": 15, "WIS": 10, "CHA": 10}
            if cls_name == "Wizard"
            else {"STR": 15, "DEX": 13, "CON": 14, "INT": 10, "WIS": 12, "CHA": 8}
        )
        player = character_creator.create_character("Hero4", race, cls_name, background, stats)
        player["level"] = level
        player["inventory"].append({"item_id": "healing_potion", "equipped": False, "quantity": 2})
        player["inventory"].append({"item_id": "rope", "equipped": False, "quantity": 1})
        player["currency"] = {"gp": 40, "sp": 5, "cp": 10}
        player["hp"]["current"] = max(1, player["hp"]["max"] - 4)

        world = {
            "schema_version": 4,
            "character_name": "Hero4",
            "current_location": "town_riverside",
            "visited_rooms": ["town_riverside"],
            "cleared_rooms": [],
            "collected_loot": [],
            "dynamic_rooms": {},
            "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
            "quest_log": {"main": [], "side": []},
            "party": {"companions": [], "former_companions": []},
            "narrative_log": [],
            "combat_state": None,
        }
        enemy_ids = ["goblin_scout", "goblin_warrior"]
        cs = cm.start_combat(enemy_ids, player, world)
        self.assertIsNotNone(cs)
        # Guarantee enemy objects retain deterministic ids, hp, ac, and xp_value
        for idx, e in enumerate(cs.get("enemies", [])):
            if idx == 0:
                e["id"] = "goblin_1"
                e["name"] = "Goblin Raider"
                e["hp"] = {"current": 6, "max": 6}
                e["ac"] = 12
                e["xp_value"] = 50
            elif idx == 1:
                e["id"] = "goblin_2"
                e["name"] = "Goblin Scout"
                e["hp"] = {"current": 5, "max": 5}
                e["ac"] = 11
                e["xp_value"] = 50
        cs["turn_order"] = ["player"] + [e["id"] for e in cs["enemies"]]
        cs["turn_index"] = 0

        sm.save_character("Hero4", player)
        saved_ref = cs["player_combatant"].pop("_player_state", None)
        try:
            sm.save_world("Hero4", world)
        finally:
            if saved_ref is not None:
                cs["player_combatant"]["_player_state"] = saved_ref
        session_store.set_session("Hero4", player, world)
        return player, world

    def test_no_flee_endpoint_d7(self):
        self._seed_combat_session()
        res = self.client.post("/api/combat/flee")
        self.assertIn(res.status_code, (404, 405))

    def test_combat_state_potion_and_victory_unlocks_siderail(self):
        player, _ = self._seed_combat_session(cls_name="Fighter", race="Dwarf", background="Soldier")

        # GET /api/combat checks
        r = self.client.get("/api/combat")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertTrue(data["active"])
        self.assertEqual(data["action_economy"]["actions_remaining"], 1)
        self.assertEqual(data["action_economy"]["bonus_remaining"], 1)
        self.assertEqual(data["action_economy"]["movement_ft"], 25)  # D5: Dwarf = 25 ft
        self.assertFalse(data["has_spells"])
        self.assertEqual(data["spells"], [])
        ability_ids = [a["id"] for a in data["class_abilities"]]
        self.assertIn("second_wind", ability_ids)
        self.assertTrue(data["session"]["context_flags"]["is_combat_active"])

        # Drawer potion use MUST remain blocked during active combat
        r_drawer = self.client.post("/api/inventory/use", json={"item_id": "healing_potion"})
        self.assertEqual(r_drawer.status_code, 400)

        # Combat menu potion use works (Bonus Action)
        with patch.object(sm, "_roll_dice", return_value=4):
            r_pot = self.client.post("/api/combat/action", json={"action_type": "item", "item_id": "healing_potion"})
        self.assertEqual(r_pot.status_code, 200)
        pot_data = r_pot.json()
        self.assertFalse(pot_data["combat_ended"])
        self.assertEqual(pot_data["combat"]["action_economy"]["bonus_remaining"], 0)
        self.assertEqual(pot_data["combat"]["action_economy"]["actions_remaining"], 1)

        # Kill goblin_1 (deterministic high roll & damage)
        with patch.object(cm, "_roll_d20", return_value=18), patch.object(cm, "roll_dice", return_value=10):
            r_atk1 = self.client.post("/api/combat/action", json={
                "action_type": "attack",
                "target_id": "goblin_1",
                "weapon_index": 0,
            })
        self.assertEqual(r_atk1.status_code, 200)
        atk1_body = r_atk1.json()
        self.assertFalse(atk1_body["combat_ended"])
        self.assertEqual(atk1_body["combat"]["action_economy"]["actions_remaining"], 0)
        self.assertIsNotNone(atk1_body["last_roll"])
        self.assertEqual(atk1_body["last_roll"]["raw_roll"], 18)
        self.assertTrue(atk1_body["last_roll"]["success"])
        self.assertGreater(atk1_body["last_roll"]["damage"], 0)

        # End turn so next round starts
        with patch.object(cm, "_roll_d20", return_value=1), patch.object(cm, "roll_dice", return_value=1):
            r_end = self.client.post("/api/combat/end-turn")
        self.assertEqual(r_end.status_code, 200)
        end_data = r_end.json()
        self.assertFalse(end_data["combat_ended"])
        self.assertEqual(end_data["combat"]["round"], 2)
        self.assertIsNotNone(end_data["combat"]["round_summary"])
        self.assertEqual(end_data["combat"]["action_economy"]["actions_remaining"], 1)
        self.assertEqual(end_data["combat"]["action_economy"]["bonus_remaining"], 1)

        # Kill goblin_2 -> immediate victory + SideRail lock cleared (§9.6)
        with patch.object(cm, "_roll_d20", return_value=18), patch.object(cm, "roll_dice", return_value=12):
            r_atk2 = self.client.post("/api/combat/action", json={
                "action_type": "attack",
                "target_id": "goblin_2",
                "weapon_index": 0,
            })
        self.assertEqual(r_atk2.status_code, 200)
        vic = r_atk2.json()
        self.assertTrue(vic["combat_ended"])
        self.assertEqual(vic["outcome"], "player_victory")
        self.assertGreater(vic["victory"]["xp_gained"], 0)
        self.assertFalse(vic["state"]["session"]["context_flags"]["is_combat_active"])

    def test_spell_upcast_d18_and_shove_and_weapon_action(self):
        player, _ = self._seed_combat_session(cls_name="Wizard", race="Human", background="Sage", level=3)
        player["spell_slots"] = {"1": {"current": 2, "max": 4}, "2": {"current": 1, "max": 2}}
        if "magic_missile" not in player["known_spells"]:
            player["known_spells"].append("magic_missile")

        r = self.client.get("/api/combat")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertTrue(data["has_spells"])
        mm = next((s for s in data["spells"] if s["spell_id"] == "magic_missile"), None)
        self.assertIsNotNone(mm)
        self.assertEqual(mm["available_slot_levels"], [1, 2])
        self.assertEqual(mm["default_slot_level"], 1)

        # Cast Magic Missile upcasted to slot level 2 (D18)
        with patch.object(sm, "_roll_dice", return_value=2):
            r_cast = self.client.post("/api/combat/action", json={
                "action_type": "spell",
                "spell_id": "magic_missile",
                "target_id": "goblin_1",
                "upcast_level": 2,
            })
        self.assertEqual(r_cast.status_code, 200)
        self.assertEqual(player["spell_slots"]["2"]["current"], 0)
        self.assertEqual(player["spell_slots"]["1"]["current"], 2)

        # Shove (Bonus Action)
        if not r_cast.json()["combat_ended"]:
            with patch.object(cm, "_roll_d20", return_value=15):
                r_shove = self.client.post("/api/combat/action", json={
                    "action_type": "shove",
                    "target_id": "goblin_2",
                    "shove_type": "prone",
                })
            self.assertEqual(r_shove.status_code, 200)
            self.assertEqual(r_shove.json()["combat"]["action_economy"]["bonus_remaining"], 0)

        # End turn then verify Weapon Action sets cooldown
        with patch.object(cm, "_roll_d20", return_value=1), patch.object(cm, "roll_dice", return_value=1):
            r_et = self.client.post("/api/combat/end-turn")
        if not r_et.json()["combat_ended"]:
            with patch.object(cm, "_roll_d20", return_value=12), patch.object(cm, "roll_dice", return_value=2):
                r_wa = self.client.post("/api/combat/action", json={
                    "action_type": "weapon_action",
                    "target_id": "goblin_2",
                    "weapon_index": 0,
                })
            self.assertEqual(r_wa.status_code, 200)
            if not r_wa.json()["combat_ended"]:
                self.assertFalse(r_wa.json()["combat"]["weapon_actions_available"])

    def test_death_save_nat20_nat1_and_stabilize(self):
        player, world = self._seed_combat_session()
        world["combat_state"]["player_combatant"]["hp"]["current"] = 0
        player["hp"]["current"] = 0

        # Normal success (+1 success dot)
        with patch.object(sm, "_roll_d20", return_value=12):
            r1 = self.client.post("/api/combat/death-save")
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.json()["death_save_roll"]["roll"], 12)
        self.assertEqual(r1.json()["combat"]["death_save"]["success_count"], 1)
        self.assertEqual(r1.json()["combat"]["death_save"]["fail_count"], 0)

        # Nat 1 (+2 fail dots)
        with patch.object(sm, "_roll_d20", return_value=1):
            r2 = self.client.post("/api/combat/death-save")
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(r2.json()["death_save_roll"]["fumble"])
        self.assertEqual(r2.json()["combat"]["death_save"]["fail_count"], 2)

        # Nat 20 -> revive at 1 HP!
        with patch.object(sm, "_roll_d20", return_value=20):
            r3 = self.client.post("/api/combat/death-save")
        self.assertEqual(r3.status_code, 200)
        self.assertTrue(r3.json()["death_save_roll"]["critical"])
        self.assertEqual(r3.json()["combat"]["player_hp_current"], 1)

        # Drop to 0 again and roll 3 successes -> stabilized!
        world["combat_state"]["player_combatant"]["hp"]["current"] = 0
        player["hp"]["current"] = 0
        world["combat_state"]["player_combatant"]["death_saves"] = {"success": 0, "fail": 0}
        with patch.object(sm, "_roll_d20", return_value=10):
            self.client.post("/api/combat/death-save")
            self.client.post("/api/combat/death-save")
            r_stab = self.client.post("/api/combat/death-save")
        self.assertEqual(r_stab.status_code, 200)
        self.assertTrue(r_stab.json()["death_save_roll"]["stabilized"])
        self.assertTrue(r_stab.json()["combat"]["death_save"]["stabilized"])

    def test_all_three_defeat_outcomes_d1_unlock_siderail(self):
        for outcome_name in ("robbed_and_left", "captured", "rescued_by_npc"):
            with self.subTest(outcome=outcome_name):
                player, world = self._seed_combat_session()
                max_hp = player["hp"]["max"]
                world["combat_state"]["player_combatant"]["hp"]["current"] = 0
                player["hp"]["current"] = 0
                world["combat_state"]["player_combatant"]["death_saves"] = {"success": 0, "fail": 2}

                with patch.object(sm, "_roll_d20", return_value=5), \
                     patch("state.progression.random.choices", return_value=[outcome_name]):
                    r = self.client.post("/api/combat/death-save")

                self.assertEqual(r.status_code, 200)
                body = r.json()
                self.assertTrue(body["combat_ended"])
                self.assertEqual(body["outcome"], "player_defeat")
                self.assertEqual(body["defeat"]["outcome"], outcome_name)
                # §9.6: SideRail lock MUST be cleared after every defeat outcome
                self.assertFalse(body["state"]["session"]["context_flags"]["is_combat_active"])

                if outcome_name == "robbed_and_left":
                    self.assertEqual(body["defeat"]["hp_after"], 1)
                    self.assertGreater(body["defeat"]["gold_lost"], 0)
                    self.assertTrue(body["defeat"]["relocated_to_name"])
                    # Unequipped items lost; equipped items kept
                    self.assertGreater(len(body["defeat"]["items_lost"]), 0)
                    self.assertTrue(all(i.get("equipped") for i in player["inventory"] if isinstance(i, dict)))
                elif outcome_name == "captured":
                    self.assertEqual(body["defeat"]["status"], "captive")
                elif outcome_name == "rescued_by_npc":
                    self.assertEqual(body["defeat"]["hp_after"], max(1, max_hp // 2))

    def test_world_save_does_not_leak_player_state_ref(self):
        self._seed_combat_session()
        with patch.object(cm, "_roll_d20", return_value=12), patch.object(cm, "roll_dice", return_value=2):
            r = self.client.post("/api/combat/action", json={
                "action_type": "attack",
                "target_id": "goblin_1",
                "weapon_index": 0,
            })
        self.assertEqual(r.status_code, 200)
        w_path = os.path.join(self.world_dir, "Hero4_world.json")
        with open(w_path, "r", encoding="utf-8") as fh:
            raw_world = json.load(fh)
        if raw_world.get("combat_state"):
            self.assertNotIn("_player_state", raw_world["combat_state"].get("player_combatant", {}))


if __name__ == "__main__":
    unittest.main()
