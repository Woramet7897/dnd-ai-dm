"""
tests/test_dynamic_scene_board_quests.py — Tests for:
1. scene_npcs validation in single-pass JSON, alias resolution, split npcs_in_room vs other_npcs_in_area, and clearing on move_player.
2. Randomized Thai refresh_notice_board + POST /api/town/board/ai-refresh (preserving accepted quests, D13 rumor no reward, 502 on LLM failure).
3. quest_updates.complete_quest (marks done, awards GP/XP once — idempotent) + generated_events posting to notice_board.
"""

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import dungeon_manager
import llm_handler
import state_manager
from api.main import app
from api.routers.scene import _apply_extracted_updates
from api.serializers import serialize_npc_page_state, serialize_scene_state
from api.session_store import session_store


def _make_player():
    return {
        "schema_version": state_manager.SUPPORTED_SCHEMA_VERSION,
        "name": "BoardTester",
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
        "inventory": [],
        "known_spells": [],
        "active_conditions": [],
    }


def _make_world():
    return {
        "schema_version": state_manager.SUPPORTED_SCHEMA_VERSION,
        "character_name": "BoardTester",
        "current_location": "town_riverside",
        "visited_rooms": ["town_riverside"],
        "cleared_rooms": [],
        "collected_loot": [],
        "dynamic_rooms": {},
        "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
        "quest_log": {"main": [], "side": []},
        "combat_state": None,
        "narrative_log": [],
        "action_suggestions": [],
        "suggestions_status": "ok",
        "generated_npcs": {},
        "npc_relationships": {},
        "party": {"companions": [], "former_companions": []},
        "companions_approval": {},
    }


class TestDynamicSceneBoardQuests(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.player = _make_player()
        self.world = _make_world()
        session_store.set_session("BoardTester", self.player, self.world)
        self._p_sc = patch("state_manager.save_character")
        self._p_sw = patch("state_manager.save_world")
        self._p_sc.start()
        self._p_sw.start()

    def tearDown(self):
        self._p_sc.stop()
        self._p_sw.stop()
        session_store.clear_session()

    def test_scene_npcs_split_and_clear_on_move(self):
        state_manager.recruit_companion(
            {
                "id": "elara_vane",
                "name": "เอลาร่า แวนด์",
                "role": "อดีตทหารรับจ้าง",
                "hp": {"current": 14, "max": 14},
                "ac": 15,
            },
            self.world,
        )
        raw = """คุณเดินคุยกับเคียร์ในร้านอาวุธ

```json
{
  "suggestions": ["ต่อรองข้อมูลกับเคียร์", "ถามเรื่องแม่ชีเอเลนอร์", "เดินกลับโรงเตี๊ยม"],
  "state_updates": {"hp_change": null},
  "generated_npcs": {
    "kier": {
      "name": "เคียร์ (Kier)",
      "role": "พ่อค้าอาวุธ",
      "persona_seed": "สวมถุงมือหนังดำ",
      "hp": 12,
      "ac": 12,
      "stats": {"STR": 11, "DEX": 13, "CON": 11, "INT": 14, "WIS": 13, "CHA": 12},
      "attacks": [{"name": "Dagger", "attack_bonus": 3, "damage": "1d4+1", "damage_type": "piercing"}]
    }
  },
  "scene_npcs": ["elara_vane", "kier"],
  "generated_events": {
    "torn_poster": {
      "title": "ข่าวลือ: ประกาศที่ถูกฉีกหน้าโรงเตี๊ยม",
      "location_id": "town_riverside",
      "context_line": "ชายสวมถุงมือดำฉีกประกาศค่าจ้างสูงทิ้ง",
      "rumor_text": "มีคนเห็นชายผมเทาปีนกำแพงร้านแม่ชีเอเลนอร์",
      "post_to_notice_board": true,
      "reward_gold": 0
    }
  }
}
```"""
        _, _, _, status, updates = llm_handler.parse_single_pass_with_status(
            raw, world_state=self.world, player_state=self.player
        )
        self.assertEqual(status, "ok")
        self.assertIn("scene_npcs", updates)
        kier_id = next(k for k in self.world["generated_npcs"] if k != "elara_vane")
        self.assertEqual(updates["scene_npcs"], ["elara_vane", kier_id])

        _apply_extracted_updates(self.player, self.world, updates)
        scene_dto = serialize_scene_state("BoardTester", self.player, self.world)
        present_ids = [n.id for n in scene_dto.npcs_in_room]
        other_ids = [n.id for n in scene_dto.other_npcs_in_area]
        self.assertEqual(present_ids, ["elara_vane", kier_id])
        self.assertIn("innkeeper_mira", other_ids)
        self.assertIn("captain_valdis", other_ids)

        npc_page = serialize_npc_page_state(kier_id, "BoardTester", self.player, self.world)
        self.assertIsNotNone(npc_page)
        self.assertEqual([n.id for n in npc_page.npcs_in_room], ["elara_vane", kier_id])
        self.assertIn("innkeeper_mira", [n.id for n in npc_page.other_npcs_in_area])

        # Generated event posted to notice_board
        nb_entries = self.world.get("notice_board", {}).get("entries", [])
        self.assertTrue(any("ประกาศที่ถูกฉีก" in e.get("title", "") for e in nb_entries))

        # Moving to another room clears scene_npcs override
        ok, _, _ = dungeon_manager.move_player("north", self.world, character_state=self.player)
        self.assertTrue(ok)
        self.assertNotIn("scene_npcs", self.world)

    def test_randomized_thai_notice_board_and_ai_refresh_endpoint(self):
        # Multiple fresh worlds produce Thai notice board entries with variation
        seen_sets = set()
        for _ in range(10):
            w = _make_world()
            entries = dungeon_manager.refresh_notice_board(w, force=True)
            self.assertEqual(len(entries), 3)
            self.assertEqual(sorted(e["type"] for e in entries), ["bounty", "delivery", "rumor"])
            rumor = next(e for e in entries if e["type"] == "rumor")
            self.assertNotIn("reward_gold", rumor)
            seen_sets.add(tuple(e["id"] for e in entries))
        self.assertGreater(len(seen_sets), 1, "Expected randomized notice board to vary across fresh worlds")

        # Seed initial board & accept one quest so we can verify AI refresh preserves accepted quests
        entries = dungeon_manager.refresh_notice_board(self.world, force=True)
        accepted_id = entries[1]["id"]
        dungeon_manager.accept_notice_board_quest(self.world, accepted_id)

        ai_mock_quests = [
            {
                "type": "bounty",
                "title": "ตามล่าหัวหน้าโจรเสื้อคลุมแดง",
                "description": "แกะรอยโจรที่เกี่ยวข้องกับประกาศขาดหาย",
                "target_room_id": "bandit_outpost",
                "target_monster": "bandit_captain",
                "reward_gold": 70,
            },
            {
                "type": "delivery",
                "title": "ส่งสมุนไพรให้แม่ชีเอเลนอร์",
                "description": "นำสมุนไพรไปตรวจสอบร่องรอยผู้บุกรุก",
                "target_room_id": "town_riverside",
                "target_npc": "innkeeper_mira",
                "target_item": "herbs",
                "reward_gold": 25,
            },
            {
                "type": "rumor",
                "title": "ข่าวลือ: ห่อของลับที่สะพานหินเก่า",
                "description": "มีคนเห็นเงาสวมถุงมือดำซ่อนของไว้ใต้สะพาน",
                "target_room_id": "old_bridge",
                "reward_gold": 999,  # Must be stripped per D13!
            },
        ]
        with patch("api.llm_service.generate_api_board_quests", return_value=ai_mock_quests):
            r = self.client.post("/api/town/board/ai-refresh")
        self.assertEqual(r.status_code, 200)
        board = r.json()["town"]["notice_board"]
        self.assertTrue(any(c["id"] == accepted_id and c["status"] == "accepted" for c in board))
        ai_rumor = next(c for c in board if c["title"] == "ข่าวลือ: ห่อของลับที่สะพานหินเก่า")
        self.assertIsNone(ai_rumor["reward_gold"])
        self.assertIsNone(ai_rumor["reward_text"])
        self.assertTrue(self.world["dynamic_rooms"]["old_bridge"].get("hidden_cache"))

        # LLM failure returns 502 (never silently faked)
        with patch("api.llm_service.generate_api_board_quests", side_effect=RuntimeError("quota exceeded")):
            r_err = self.client.post("/api/town/board/ai-refresh")
        self.assertEqual(r_err.status_code, 502)

    def test_complete_story_quest_idempotent_rewards(self):
        raw_add = {
            "quest_updates": {
                "new_quest": {
                    "title": "สืบหาคนฉีกประกาศ",
                    "quest_type": "side",
                    "description": "ตามหาชายผมเทาที่สวมถุงมือหนังดำ",
                    "reward_gold": 30,
                    "objectives": ["ถามเคียร์ที่ตลาด", "ไปร้านสมุนไพรแม่ชีเอเลนอร์"],
                }
            }
        }
        import validation
        ext_add = validation.validate_extraction_output(raw_add, world_state=self.world, player_state=self.player)
        _apply_extracted_updates(self.player, self.world, ext_add)
        self.assertEqual(len(self.world["quest_log"]["side"]), 1)
        q = self.world["quest_log"]["side"][0]
        self.assertEqual(q["status"], "active")
        self.assertEqual(len(q["objectives"]), 2)

        raw_done = {
            "quest_updates": {
                "complete_quest": {
                    "quest_id": "สืบหาคนฉีกประกาศ",
                    "status": "completed",
                    "reward_gold": 30,
                    "reward_xp": 50,
                }
            }
        }
        ext_done = validation.validate_extraction_output(raw_done, world_state=self.world, player_state=self.player)
        _apply_extracted_updates(self.player, self.world, ext_done)
        self.assertEqual(q["status"], "completed")
        self.assertTrue(all(o["done"] for o in q["objectives"]))
        self.assertEqual(self.player["currency"]["gp"], 40)
        self.assertEqual(self.player["xp_current"], 50)

        # Calling complete_quest again must NOT double-award gold or XP
        _apply_extracted_updates(self.player, self.world, ext_done)
        self.assertEqual(self.player["currency"]["gp"], 40)
        self.assertEqual(self.player["xp_current"], 50)


if __name__ == "__main__":
    unittest.main()
