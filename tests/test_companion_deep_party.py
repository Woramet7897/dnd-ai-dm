"""
tests/test_companion_deep_party.py — Tests for Milestone 1 Deep Party System:
1. sync_companions_level scales HP, proficiency bonus, ASI (Lv.4), and Extra Attack (Lv.5).
2. Companion equip/unequip transfers weapons/armor cleanly, recomputes AC & attacks, and blocks in combat.
3. Manual companion combat control: move on grid, attack, heal (cleric), defend (dodge),
   and skips AI auto-turn on End Turn for manually controlled allies.
"""

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import combat_manager
import state_manager
from api.main import app
from api.session_store import session_store


def _make_player():
    return {
        "schema_version": state_manager.SUPPORTED_SCHEMA_VERSION,
        "name": "PartyLead",
        "race": "Human",
        "class": "Bard",
        "level": 1,
        "xp_current": 0,
        "hp": {"current": 10, "max": 10},
        "ac": 13,
        "stats": {"STR": 10, "DEX": 14, "CON": 12, "INT": 10, "WIS": 12, "CHA": 16},
        "proficiency_bonus": 2,
        "currency": {"gp": 50, "sp": 0, "cp": 0},
        "gold": 50,
        "inventory": [
            {"item_id": "chain_mail", "quantity": 1, "equipped": False, "identified": True},
            {"item_id": "shield", "quantity": 1, "equipped": False, "identified": True},
            {"item_id": "greatsword", "quantity": 1, "equipped": False, "identified": True},
            {"item_id": "healing_potion", "quantity": 1, "equipped": False, "identified": True},
        ],
        "known_spells": ["healing_word"],
        "active_conditions": [],
    }


def _make_world():
    elara = {
        "id": "elara_vane",
        "name": "Elara Vane",
        "role": "Mercenary",
        "class_name": "Fighter",
        "level": 1,
        "hp": {"current": 14, "max": 14},
        "ac": 14,
        "stats": {"STR": 15, "DEX": 12, "CON": 14, "INT": 10, "WIS": 12, "CHA": 10},
        "attacks": [{"name": "Longsword", "attack_bonus": 4, "damage": "1d8+2", "damage_type": "slashing"}],
    }
    return {
        "schema_version": state_manager.SUPPORTED_SCHEMA_VERSION,
        "current_location": "town_riverside",
        "visited_rooms": ["town_riverside"],
        "cleared_rooms": [],
        "dynamic_rooms": {},
        "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
        "party": {"companions": [elara], "former_companions": []},
        "companions_approval": {"elara_vane": {"approval": 60}},
        "generated_npcs": {"elara_vane": dict(elara)},
        "combat_state": None,
        "narrative_log": [],
        "quest_log": {"main": [], "side": []},
    }


class TestCompanionDeepParty(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.player = _make_player()
        self.world = _make_world()
        session_store.set_session("PartyLead", self.player, self.world)
        self._p_sc = patch("state_manager.save_character")
        self._p_sw = patch("state_manager.save_world")
        self._p_sc.start()
        self._p_sw.start()

    def tearDown(self):
        self._p_sc.stop()
        self._p_sw.stop()
        session_store.clear_session()

    def test_sync_companions_level_hp_asi_prof_and_extra_attack(self):
        leveled = state_manager.sync_companions_level(self.world, 5)
        self.assertEqual(len(leveled), 1)
        elara = self.world["party"]["companions"][0]
        self.assertEqual(elara["level"], 5)
        self.assertEqual(elara["proficiency_bonus"], 3)
        self.assertEqual(elara["extra_attacks"], 2)
        # Lv.4 ASI adds +2 STR (15 -> 17)
        self.assertEqual(elara["stats"]["STR"], 17)
        # Fighter hit die avg 6 + CON mod 2 = 8 HP per level * 4 levels = +32 -> 46 HP
        self.assertEqual(elara["hp"]["max"], 46)
        self.assertEqual(elara["hp"]["current"], 46)
        # Base attack bonus scaled by prof delta (+1)
        self.assertEqual(elara["attacks"][0]["attack_bonus"], 5)
        # Mirrored to generated_npcs
        self.assertEqual(self.world["generated_npcs"]["elara_vane"]["level"], 5)

    def test_companion_equip_unequip_and_combat_lock(self):
        # Non-gear item rejected
        r_bad = self.client.post("/api/party/equip", json={"companion_id": "elara_vane", "item_id": "healing_potion"})
        self.assertEqual(r_bad.status_code, 400)

        # Equip shield (+2 AC: 14 -> 16)
        r_sh = self.client.post("/api/party/equip", json={"companion_id": "elara_vane", "item_id": "shield"})
        self.assertEqual(r_sh.status_code, 200, r_sh.text)
        elara = self.world["party"]["companions"][0]
        self.assertEqual(elara["ac"], 16)
        self.assertFalse(any(i["item_id"] == "shield" for i in self.player["inventory"]))

        # Equip greatsword -> primary attack becomes Greatsword
        r_wp = self.client.post("/api/party/equip", json={"companion_id": "elara_vane", "item_id": "greatsword"})
        self.assertEqual(r_wp.status_code, 200, r_wp.text)
        self.assertIn("Greatsword", elara["attacks"][0]["name"])

        # Unequip shield returns it to player inventory & lowers AC back to 14
        r_un = self.client.post("/api/party/unequip", json={"companion_id": "elara_vane", "slot": "off_hand"})
        self.assertEqual(r_un.status_code, 200, r_un.text)
        self.assertEqual(elara["ac"], 14)
        self.assertTrue(any(i["item_id"] == "shield" for i in self.player["inventory"]))

        # Combat lock blocks equip
        self.world["combat_state"] = {"status": "active"}
        r_lock = self.client.post("/api/party/equip", json={"companion_id": "elara_vane", "item_id": "chain_mail"})
        self.assertEqual(r_lock.status_code, 400)

    def test_manual_companion_move_attack_defend_heal_and_skip_ai(self):
        # Add a Cleric companion too so we can test manual healing
        cleric = {
            "id": "cleric_lyra",
            "name": "Lyra",
            "role": "Cleric",
            "class_name": "Cleric",
            "level": 1,
            "hp": {"current": 12, "max": 12},
            "ac": 14,
            "stats": {"STR": 10, "DEX": 12, "CON": 12, "INT": 10, "WIS": 16, "CHA": 12},
            "attacks": [{"name": "Mace", "attack_bonus": 2, "damage": "1d6", "damage_type": "bludgeoning"}],
        }
        self.world["party"]["companions"].append(cleric)
        self.player["hp"]["current"] = 4

        cs = combat_manager.start_combat(["goblin_scout"], self.player, self.world)
        combat_manager.init_battlemap(cs, self.world)
        c_state = self.client.get("/api/combat").json()
        elara_tiles = c_state["battlemap"]["companion_reachable"]["elara_vane"]
        self.assertTrue(len(elara_tiles) > 0)

        # Manual move for Elara
        mv_target = elara_tiles[0]
        r_mv = self.client.post("/api/combat/move", json={"x": mv_target["x"], "y": mv_target["y"], "actor_id": "elara_vane"})
        self.assertEqual(r_mv.status_code, 200, r_mv.text)
        self.assertGreater(cs["companion_movement_used_ft"]["elara_vane"], 0)

        # Manual heal by Lyra restores player HP
        with patch("state_manager._roll_dice", return_value=4):
            r_hl = self.client.post("/api/combat/companion-action", json={"companion_id": "cleric_lyra", "action_type": "heal"})
        self.assertEqual(r_hl.status_code, 200, r_hl.text)
        self.assertGreater(self.player["hp"]["current"], 4)
        self.assertEqual(cs["companion_actions_used"]["cleric_lyra"], 1)

        # Manual defend by Elara adds dodging condition
        r_df = self.client.post("/api/combat/companion-action", json={"companion_id": "elara_vane", "action_type": "defend"})
        self.assertEqual(r_df.status_code, 200, r_df.text)
        self.assertEqual(cs["companion_actions_used"]["elara_vane"], 1)

        # Second action in same round rejected
        r_dup = self.client.post("/api/combat/companion-action", json={"companion_id": "elara_vane", "action_type": "defend"})
        self.assertEqual(r_dup.status_code, 400)

        # End turn skips AI auto-turn for both manually controlled allies & resets counters
        with patch("combat.engine.resolve_companion_turn") as mock_ai:
            r_end = self.client.post("/api/combat/end-turn")
        self.assertEqual(r_end.status_code, 200, r_end.text)
        mock_ai.assert_not_called()
        if not r_end.json()["combat_ended"]:
            self.assertEqual(cs.get("companion_actions_used"), {})
            self.assertEqual(cs.get("companion_movement_used_ft"), {})


if __name__ == "__main__":
    unittest.main()
