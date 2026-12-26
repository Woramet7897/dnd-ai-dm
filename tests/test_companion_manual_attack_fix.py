"""
tests/test_companion_manual_attack_fix.py — Regression tests for
POST /api/combat/companion-action with action_type="attack".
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
        "name": "AtkLead",
        "race": "Human",
        "class": "Bard",
        "level": 1,
        "xp_current": 0,
        "hp": {"current": 10, "max": 10},
        "ac": 13,
        "stats": {"STR": 10, "DEX": 14, "CON": 12, "INT": 10, "WIS": 12, "CHA": 16},
        "proficiency_bonus": 2,
        "currency": {"gp": 10, "sp": 0, "cp": 0},
        "gold": 10,
        "inventory": [{"item_id": "rapier", "quantity": 1, "equipped": True, "identified": True}],
        "known_spells": [],
        "active_conditions": [],
    }


def _make_world(attacks=None):
    elara = {
        "id": "elara_vane",
        "name": "Elara Vane",
        "role": "Mercenary",
        "class_name": "Fighter",
        "level": 1,
        "hp": {"current": 14, "max": 14},
        "ac": 15,
        "stats": {"STR": 15, "DEX": 13, "CON": 14, "INT": 10, "WIS": 12, "CHA": 10},
        "attacks": (
            attacks
            if attacks is not None
            else [{"name": "Longsword", "attack_bonus": 4, "damage": "1d8+2", "damage_type": "slashing"}]
        ),
    }
    return {
        "schema_version": state_manager.SUPPORTED_SCHEMA_VERSION,
        "current_location": "town_riverside",
        "visited_rooms": ["town_riverside"],
        "cleared_rooms": [],
        "dynamic_rooms": {},
        "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
        "party": {"companions": [elara], "former_companions": []},
        "companions_approval": {},
        "generated_npcs": {},
        "combat_state": None,
        "narrative_log": [],
        "quest_log": {"main": [], "side": []},
    }


class TestCompanionManualAttackFix(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self._p_sc = patch("state_manager.save_character")
        self._p_sw = patch("state_manager.save_world")
        self._p_sc.start()
        self._p_sw.start()

    def tearDown(self):
        self._p_sc.stop()
        self._p_sw.stop()
        session_store.clear_session()

    def test_companion_manual_attack_succeeds_and_deals_damage(self):
        player = _make_player()
        world = _make_world()
        session_store.set_session("AtkLead", player, world)
        cs = combat_manager.start_combat(["ogre"], player, world)
        enemy = cs["enemies"][0]
        start_hp = enemy["hp"]["current"]

        with patch("combat_manager._roll_d20", return_value=17), patch(
            "combat_manager.roll_dice", return_value=6
        ):
            r = self.client.post(
                "/api/combat/companion-action",
                json={"companion_id": "elara_vane", "action_type": "attack", "target_id": enemy["id"]},
            )
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertTrue(data["ok"])
        self.assertLess(enemy["hp"]["current"], start_hp)
        self.assertIsNotNone(data["last_roll"])
        self.assertTrue(bool(data["message_th"]))
        elara_dto = next(a for a in data["combat"]["allies"] if a["id"] == "elara_vane")
        self.assertEqual(elara_dto["actions_remaining"], 0)
        self.assertEqual(cs["companion_actions_used"]["elara_vane"], 1)

    def test_companion_manual_attack_fallback_when_no_attacks_list(self):
        player = _make_player()
        world = _make_world(attacks=[])
        session_store.set_session("AtkLead", player, world)
        cs = combat_manager.start_combat(["ogre"], player, world)
        enemy = cs["enemies"][0]

        with patch("combat_manager._roll_d20", return_value=17), patch(
            "combat_manager.roll_dice", return_value=4
        ):
            r = self.client.post(
                "/api/combat/companion-action",
                json={"companion_id": "elara_vane", "action_type": "attack", "target_id": enemy["id"]},
            )
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertTrue(data["ok"])
        self.assertIn("Strike", data["message_th"])


if __name__ == "__main__":
    unittest.main()
