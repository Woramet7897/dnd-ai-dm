"""
tests/test_death_save_combat_and_post_epilogue.py — Unit tests for:
1. Death Save rounds actively run enemies against living companions and record round_summary.
2. Companion Help / Healing Potion revive_player restores downed player.
3. Victory writes rich combat recap, clears stale choices, and queues auto_narrate post-combat epilogue.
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
from api.serializers import serialize_scene_state
from api.session_store import session_store


def _make_player(with_potion: bool = False):
    inv = [{"item_id": "rapier", "quantity": 1, "equipped": True, "identified": True}]
    if with_potion:
        inv.append({"item_id": "healing_potion", "quantity": 1, "equipped": False, "identified": True})
    return {
        "schema_version": state_manager.SUPPORTED_SCHEMA_VERSION,
        "name": "HeroDS",
        "race": "Human",
        "class": "Bard",
        "level": 2,
        "xp_current": 0,
        "hp": {"current": 0, "max": 16},
        "ac": 13,
        "stats": {"STR": 10, "DEX": 14, "CON": 12, "INT": 10, "WIS": 12, "CHA": 16},
        "proficiency_bonus": 2,
        "currency": {"gp": 10, "sp": 0, "cp": 0},
        "gold": 10,
        "inventory": inv,
        "known_spells": [],
        "active_conditions": [],
        "death_saves": {"success": 0, "fail": 0},
    }


def _make_world():
    elara = {
        "id": "elara_vane",
        "name": "Elara Vane",
        "role": "Mercenary",
        "class_name": "Fighter",
        "level": 2,
        "hp": {"current": 20, "max": 20},
        "ac": 15,
        "stats": {"STR": 15, "DEX": 13, "CON": 14, "INT": 10, "WIS": 12, "CHA": 10},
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
        "companions_approval": {},
        "generated_npcs": {},
        "combat_state": None,
        "narrative_log": [],
        "action_suggestions": ["old stale choice 1", "old stale choice 2"],
        "suggestions_status": "ok",
        "quest_log": {"main": [], "side": []},
    }


class TestDeathSaveCombatAndPostEpilogue(unittest.TestCase):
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

    def test_death_save_round_runs_enemies_against_living_companions_and_records_summary(self):
        player = _make_player(with_potion=False)
        world = _make_world()
        session_store.set_session("HeroDS", player, world)
        cs = combat_manager.start_combat(["ogre"], player, world)
        cs["player_combatant"]["hp"]["current"] = 0
        player["hp"]["current"] = 0

        with patch("state_manager._roll_d20", return_value=12), patch(
            "combat_manager._roll_d20", return_value=18
        ), patch("combat_manager.roll_dice", return_value=4):
            r = self.client.post("/api/combat/death-save")

        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertFalse(data["combat_ended"])
        # Round summary recorded with both companion and enemy activity
        rs = data["combat"]["round_summary"]
        self.assertIsNotNone(rs)
        self.assertIn("Elara Vane", rs["paragraph"])
        self.assertIn("Ogre", rs["paragraph"])
        # Elara took damage from Ogre while player did NOT get instant-killed
        elara_hp = cs["companions"][0]["hp"]["current"]
        self.assertLess(elara_hp, 20)
        self.assertEqual(cs["player_combatant"]["death_saves"]["fail"], 0)
        self.assertEqual(cs["player_combatant"]["death_saves"]["success"], 1)
        self.assertEqual(cs.get("companion_actions_used"), {})

    def test_companion_revive_player_with_potion_and_help(self):
        # A) With healing_potion
        player_pot = _make_player(with_potion=True)
        world_pot = _make_world()
        session_store.set_session("HeroDS", player_pot, world_pot)
        cs_pot = combat_manager.start_combat(["ogre"], player_pot, world_pot)
        cs_pot["player_combatant"]["hp"]["current"] = 0
        cs_pot["player_combatant"]["death_saves"] = {"success": 1, "fail": 2}
        cs_pot["player_stabilized"] = True

        with patch("state_manager._roll_dice", return_value=7):
            r_pot = self.client.post(
                "/api/combat/companion-action",
                json={"companion_id": "elara_vane", "action_type": "revive_player"},
            )
        self.assertEqual(r_pot.status_code, 200, r_pot.text)
        self.assertGreater(cs_pot["player_combatant"]["hp"]["current"], 1)
        self.assertEqual(cs_pot["player_combatant"]["death_saves"], {"success": 0, "fail": 0})
        self.assertFalse(cs_pot.get("player_stabilized"))
        self.assertFalse(any(i.get("item_id") == "healing_potion" for i in player_pot["inventory"]))
        self.assertEqual(cs_pot["companion_actions_used"]["elara_vane"], 1)

        # B) Already conscious -> rejected with 400
        cs_pot["companion_actions_used"] = {}
        r_con = self.client.post(
            "/api/combat/companion-action",
            json={"companion_id": "elara_vane", "action_type": "revive_player"},
        )
        self.assertEqual(r_con.status_code, 400)

        # C) Without potion -> BG3 Help revives to 1 HP
        player_hlp = _make_player(with_potion=False)
        world_hlp = _make_world()
        session_store.set_session("HeroDS", player_hlp, world_hlp)
        cs_hlp = combat_manager.start_combat(["ogre"], player_hlp, world_hlp)
        cs_hlp["player_combatant"]["hp"]["current"] = 0
        cs_hlp["player_combatant"]["death_saves"] = {"success": 0, "fail": 2}
        r_hlp = self.client.post(
            "/api/combat/companion-action",
            json={"companion_id": "elara_vane", "action_type": "revive_player"},
        )
        self.assertEqual(r_hlp.status_code, 200, r_hlp.text)
        self.assertEqual(cs_hlp["player_combatant"]["hp"]["current"], 1)
        self.assertEqual(cs_hlp["player_combatant"]["death_saves"], {"success": 0, "fail": 0})
        self.assertIn("พยุง", r_hlp.json()["message_th"])

    def test_victory_writes_rich_recap_clears_stale_choices_and_sets_auto_narrate_epilogue(self):
        player = _make_player(with_potion=False)
        player["hp"]["current"] = 12
        world = _make_world()
        session_store.set_session("HeroDS", player, world)
        cs = combat_manager.start_combat(["goblin_scout"], player, world)
        enemy = cs["enemies"][0]
        enemy["hp"]["current"] = 1
        cs["round"] = 3
        cs["_player_was_downed"] = True

        with patch("combat_manager._roll_d20", return_value=19), patch(
            "combat_manager.roll_dice", return_value=8
        ):
            r_win = self.client.post(
                "/api/combat/action",
                json={"action_type": "attack", "target_id": enemy["id"], "weapon_index": 0},
            )
        self.assertEqual(r_win.status_code, 200, r_win.text)
        self.assertTrue(r_win.json()["combat_ended"])
        recap = world["narrative_log"][-1]["content"]
        self.assertIn("3 รอบ", recap)
        self.assertIn("Goblin Scout", recap)
        self.assertIn("Elara Vane", recap)
        self.assertIn("XP", recap)
        self.assertIn("หมดสติ", recap)
        self.assertEqual(world["action_suggestions"], [])
        self.assertTrue(world["pending_narration"]["auto_narrate"])

        dto = serialize_scene_state("HeroDS", player, world)
        self.assertIsNotNone(dto.pending_narration)
        self.assertTrue(dto.pending_narration.auto_narrate)
        self.assertEqual(dto.pending_narration.label_th, "เล่าฉากหลังจบการต่อสู้")

        # Streaming POST /api/scene/retry accepts user_input="" and appends assistant epilogue without empty user log
        log_len_before = len(world["narrative_log"])

        def _fake_stream(**kwargs):
            yield {"type": "chunk", "text": "เอลาร่าลดดาบลงแล้วหันมายิ้ม"}
            yield {
                "type": "done",
                "narrative": "เอลาร่าลดดาบลงแล้วหันมายิ้ม",
                "raw_suggestions": ["คุยกับเอลาร่า", "สำรวจศพก็อบลิน", "พักสั้น"],
                "suggestions_status": "ok",
                "single_pass_updates": {},
            }

        with patch("api.llm_service.stream_api_narrative", side_effect=_fake_stream):
            r_ep = self.client.post("/api/scene/retry")
        self.assertEqual(r_ep.status_code, 200)
        self.assertIn("เอลาร่าลดดาบลงแล้วหันมายิ้ม", r_ep.text)
        new_entries = world["narrative_log"][log_len_before:]
        self.assertEqual(len(new_entries), 1)
        self.assertEqual(new_entries[0]["role"], "assistant")
        self.assertIsNone(world.get("pending_narration"))


if __name__ == "__main__":
    unittest.main()
