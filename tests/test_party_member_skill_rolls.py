"""tests/test_party_member_skill_rolls.py — party companions can roll skill checks for the player."""

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import state_manager
from api.main import app
from api.session_store import session_store


def _player():
    return {
        "schema_version": state_manager.SUPPORTED_SCHEMA_VERSION,
        "name": "STAR", "race": "Human", "class": "Bard", "level": 1,
        "xp_current": 0, "hp": {"current": 10, "max": 10}, "ac": 13,
        "stats": {"STR": 9, "DEX": 15, "CON": 14, "INT": 11, "WIS": 8, "CHA": 16},
        "proficiency_bonus": 2, "proficient_skills": ["Persuasion"],
        "currency": {"gp": 1, "sp": 0, "cp": 0}, "gold": 1, "inventory": [],
        "known_spells": ["guidance"], "active_conditions": [],
        "inspiration": 1, "max_inspiration": 4,
    }


def _world():
    comp = {
        "id": "elara_vane", "name": "เอลาร่า แวนด์ (Elara Vane)", "role": "อดีตทหารรับจ้าง",
        "class_name": "Fighter", "level": 1,
        "hp": {"current": 14, "max": 14}, "ac": 15,
        "stats": {"STR": 15, "DEX": 13, "CON": 14, "INT": 10, "WIS": 14, "CHA": 10},
    }
    return {
        "schema_version": state_manager.SUPPORTED_SCHEMA_VERSION,
        "current_location": "town_riverside", "visited_rooms": ["town_riverside"],
        "dynamic_rooms": {}, "generated_npcs": {},
        "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
        "party": {"companions": [comp], "former_companions": []},
        "companions_approval": {}, "narrative_log": [], "combat_state": None,
    }


class TestPartyMemberSkillRolls(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.player, self.world = _player(), _world()
        session_store.set_session("STAR", self.player, self.world)

    def tearDown(self):
        session_store.clear_session()

    def test_companion_modifier_uses_class_skill_list(self):
        rec = self.world["party"]["companions"][0]
        surv = state_manager.companion_check_modifiers(rec, "survival", "WIS")
        self.assertEqual(surv, {"modifier": 2, "proficiency": 2, "total_modifier": 4})
        arcana = state_manager.companion_check_modifiers(rec, "arcana", "INT")
        self.assertEqual(arcana["proficiency"], 0)

    def test_prepare_lists_player_and_companion_with_own_odds(self):
        r = self.client.post("/api/scene/check/prepare", json={"action_text": "[Survival] สืบเสาะหาหลักฐาน"})
        self.assertEqual(r.status_code, 200)
        opts = {o["id"]: o for o in r.json()["roller_options"]}
        self.assertEqual(set(opts), {"player", "elara_vane"})
        self.assertEqual(opts["player"]["total_modifier"], -1)
        self.assertEqual(opts["elara_vane"]["total_modifier"], 4)
        self.assertGreater(opts["elara_vane"]["chance_pct"], opts["player"]["chance_pct"])

    def test_begin_check_with_companion_rolls_with_her_stats_and_tags_roller(self):
        with (
            patch("state_manager._roll_d20", return_value=10),
            patch("state_manager._roll_dice", return_value=3),
        ):
            r = self.client.post(
                "/api/scene/check/begin",
                json={
                    "action_text": "[Survival] สืบเสาะหาหลักฐาน", "stat": "WIS", "difficulty": "medium",
                    "skill": "Survival", "roller_id": "elara_vane", "bonus_ids": ["guidance"],
                },
            )
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertEqual(d["roller_id"], "elara_vane")
        self.assertEqual((d["modifier"], d["proficiency"]), (2, 2))
        self.assertEqual(d["guidance_bonus"], 3)  # ally Guidance (+1d4) applies to companion rolls
        self.assertEqual(d["total"], 17)
        self.assertTrue(d["success"])
        tag = state_manager.format_roll_result_tag(self.world["pending_check"]["result"])
        self.assertIn("เอลาร่า", tag)

    def test_companion_bardic_inspiration_buff_deducts_player_charge_and_blocks_self_advantage(self):
        self.player["bardic_inspiration"] = {"current": 3, "max": 3}
        self.player["class_resources"] = {"bardic_inspiration": self.player["bardic_inspiration"]}
        with (
            patch("state_manager._roll_d20", side_effect=[5, 19]) as mock_d20,
            patch("state_manager._roll_dice", return_value=4),
        ):
            r = self.client.post(
                "/api/scene/check/begin",
                json={
                    "action_text": "[Survival] สืบเสาะหาหลักฐาน", "stat": "WIS", "difficulty": "medium",
                    "skill": "Survival", "roller_id": "elara_vane", "advantage": True,
                    "bonus_ids": ["bardic_inspiration"],
                },
            )
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertEqual(d["roller_id"], "elara_vane")
        self.assertEqual(d["roll"], 5)  # self-only advantage blocked -> single d20 roll
        self.assertEqual(mock_d20.call_count, 1)
        self.assertEqual(d["bardic_bonus"], 4)
        self.assertEqual(d["total"], 13)  # 5 + 2 (WIS) + 2 (prof) + 4 (Bardic)
        self.assertEqual(self.player["bardic_inspiration"]["current"], 2)

    def test_unknown_or_non_party_roller_rejected(self):
        r = self.client.post(
            "/api/scene/check/begin",
            json={"action_text": "x", "stat": "WIS", "difficulty": "medium", "skill": "Survival", "roller_id": "nobody"},
        )
        self.assertEqual(r.status_code, 400)

    def test_player_roll_unchanged_and_no_roller_options_without_party(self):
        self.world["party"]["companions"] = []
        r = self.client.post("/api/scene/check/prepare", json={"action_text": "[Survival] สืบเสาะ"})
        self.assertEqual(r.json()["roller_options"], [])
        with patch("state_manager._roll_d20", return_value=10):
            b = self.client.post(
                "/api/scene/check/begin",
                json={"action_text": "[Survival] x", "stat": "WIS", "difficulty": "medium", "skill": "Survival"},
            )
        self.assertEqual(b.json()["modifier"], -1)
        self.assertIsNone(b.json()["roller_id"])


if __name__ == "__main__":
    unittest.main()
