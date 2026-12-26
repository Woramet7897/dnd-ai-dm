"""
tests/test_companion_class_skills_combat.py — Unit tests for BG3-style companion
class combat skills (Fighter Second Wind, Rogue Sneak Strike, Wizard Arcane Bolt)
and CombatAllyDTO serialization.
"""

import os
import sys
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import combat_manager
import state_manager
from api.main import app
from api.session_store import session_store


def _make_player():
    return {
        "schema_version": state_manager.SUPPORTED_SCHEMA_VERSION,
        "name": "SkillLead",
        "race": "Human",
        "class": "Bard",
        "level": 2,
        "xp_current": 300,
        "hp": {"current": 16, "max": 16},
        "ac": 13,
        "stats": {"STR": 10, "DEX": 14, "CON": 12, "INT": 10, "WIS": 12, "CHA": 16},
        "proficiency_bonus": 2,
        "currency": {"gp": 20, "sp": 0, "cp": 0},
        "gold": 20,
        "inventory": [{"item_id": "rapier", "quantity": 1, "equipped": True, "identified": True}],
        "known_spells": [],
        "active_conditions": [],
    }


def _make_world():
    elara = {
        "id": "elara_vane",
        "name": "Elara Vane",
        "role": "Mercenary",
        "class_name": "Fighter",
        "level": 2,
        "hp": {"current": 6, "max": 20},
        "ac": 15,
        "stats": {"STR": 15, "DEX": 13, "CON": 14, "INT": 10, "WIS": 12, "CHA": 10},
        "attacks": [{"name": "Longsword", "attack_bonus": 4, "damage": "1d8+2", "damage_type": "slashing"}],
    }
    rogue = {
        "id": "vex_rogue",
        "name": "Vex",
        "role": "Scout",
        "class_name": "Rogue",
        "level": 2,
        "hp": {"current": 14, "max": 14},
        "ac": 14,
        "stats": {"STR": 10, "DEX": 16, "CON": 12, "INT": 12, "WIS": 10, "CHA": 12},
        "attacks": [{"name": "Shortsword", "attack_bonus": 5, "damage": "1d6+3", "damage_type": "piercing"}],
    }
    wizard = {
        "id": "mira_wiz",
        "name": "Lyra",
        "role": "Wizard",
        "class_name": "Wizard",
        "level": 2,
        "hp": {"current": 12, "max": 12},
        "ac": 12,
        "stats": {"STR": 8, "DEX": 14, "CON": 12, "INT": 16, "WIS": 12, "CHA": 10},
        "attacks": [{"name": "Quarterstaff", "attack_bonus": 1, "damage": "1d6", "damage_type": "bludgeoning"}],
    }
    return {
        "schema_version": state_manager.SUPPORTED_SCHEMA_VERSION,
        "current_location": "town_riverside",
        "visited_rooms": ["town_riverside"],
        "cleared_rooms": [],
        "dynamic_rooms": {},
        "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
        "party": {"companions": [elara, rogue, wizard], "former_companions": []},
        "companions_approval": {},
        "generated_npcs": {},
        "combat_state": None,
        "narrative_log": [],
        "quest_log": {"main": [], "side": []},
    }


class TestCompanionClassSkillsCombat(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.player = _make_player()
        self.world = _make_world()
        session_store.set_session("SkillLead", self.player, self.world)
        self._p_sc = patch("state_manager.save_character")
        self._p_sw = patch("state_manager.save_world")
        self._p_sc.start()
        self._p_sw.start()

    def tearDown(self):
        self._p_sc.stop()
        self._p_sw.stop()
        session_store.clear_session()

    def test_fighter_second_wind_serialization_and_execution(self):
        cs = combat_manager.start_combat(["ogre"], self.player, self.world)
        state = self.client.get("/api/combat").json()
        elara_dto = next(a for a in state["allies"] if a["id"] == "elara_vane")
        self.assertIn("Second Wind", elara_dto["class_skill_name"])
        self.assertEqual(elara_dto["class_skill_remaining"], 1)
        self.assertEqual(elara_dto["class_skill_max"], 1)
        self.assertFalse(elara_dto["class_skill_needs_enemy"])

        with patch("state_manager._roll_dice", return_value=7):
            r = self.client.post(
                "/api/combat/companion-action",
                json={"companion_id": "elara_vane", "action_type": "class_skill"},
            )
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        # 6 + 7 (die) + 2 (level) = 15
        elara_after = next(a for a in data["combat"]["allies"] if a["id"] == "elara_vane")
        self.assertEqual(elara_after["hp_current"], 15)
        self.assertEqual(elara_after["class_skill_remaining"], 0)
        self.assertEqual(elara_after["actions_remaining"], 0)
        self.assertEqual(cs["companion_skills_used"]["elara_vane"], 1)

        # Duplicate use in same round rejected
        r_dup = self.client.post(
            "/api/combat/companion-action",
            json={"companion_id": "elara_vane", "action_type": "class_skill"},
        )
        self.assertEqual(r_dup.status_code, 400)

        # After next round resets actions, depleted charge still blocks reuse
        cs["companion_actions_used"] = {}
        r_empty = self.client.post(
            "/api/combat/companion-action",
            json={"companion_id": "elara_vane", "action_type": "class_skill"},
        )
        self.assertEqual(r_empty.status_code, 400)

    def test_rogue_and_wizard_offensive_class_skills(self):
        cs = combat_manager.start_combat(["ogre"], self.player, self.world)
        enemy_id = cs["enemies"][0]["id"]
        start_hp = cs["enemies"][0]["hp"]["current"]

        # Rogue Sneak Strike guaranteed hit
        with patch("combat_manager._roll_d20", return_value=18), patch(
            "combat_manager.roll_dice", return_value=5
        ), patch("state_manager._roll_dice", return_value=4):
            r_rogue = self.client.post(
                "/api/combat/companion-action",
                json={"companion_id": "vex_rogue", "action_type": "class_skill", "target_id": enemy_id},
            )
        self.assertEqual(r_rogue.status_code, 200, r_rogue.text)
        rogue_data = r_rogue.json()
        self.assertIsNotNone(rogue_data["last_roll"])
        hp_after_rogue = cs["enemies"][0]["hp"]["current"]
        self.assertLess(hp_after_rogue, start_hp)
        vex_after = next(a for a in rogue_data["combat"]["allies"] if a["id"] == "vex_rogue")
        self.assertEqual(vex_after["class_skill_remaining"], 1)

        # Wizard Arcane Bolt guaranteed hit
        with patch("combat_manager._roll_d20", return_value=18), patch(
            "combat_manager.roll_dice", return_value=6
        ):
            r_wiz = self.client.post(
                "/api/combat/companion-action",
                json={"companion_id": "mira_wiz", "action_type": "class_skill", "target_id": enemy_id},
            )
        self.assertEqual(r_wiz.status_code, 200, r_wiz.text)
        wiz_data = r_wiz.json()
        self.assertIsNotNone(wiz_data["last_roll"])
        self.assertLess(cs["enemies"][0]["hp"]["current"], hp_after_rogue)
        wiz_after = next(a for a in wiz_data["combat"]["allies"] if a["id"] == "mira_wiz")
        self.assertEqual(wiz_after["class_skill_remaining"], 1)


if __name__ == "__main__":
    unittest.main()
