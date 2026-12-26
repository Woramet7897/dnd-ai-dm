"""
tests/test_rest_campfire_cutscene.py — Tests for Milestone 3 Campfire Cutscene on /rest:
1. long_rest sets camp_dialogue_pending=True for active companions.
2. generate_campfire_cutscene runs through real get_cloud_failover_chain with autospec provider
   and includes persona/chronicle context.
3. POST /api/rest/camp-talk stores active_camp_dialogue and surfaces 502 on LLM failure.
4. POST /api/rest/camp-respond ('comfort' +10) raises approval across 75, unlocks secret
   and personal quest in quest_log['side'], and clears active_camp_dialogue.
"""

import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import llm_handler
import state_manager
from api.main import app
from api.session_store import session_store


def _make_player():
    return {
        "schema_version": state_manager.SUPPORTED_SCHEMA_VERSION,
        "name": "STAR",
        "race": "Human",
        "class": "Bard",
        "level": 1,
        "hp": {"current": 8, "max": 10},
        "ac": 13,
        "stats": {"STR": 9, "DEX": 15, "CON": 14, "INT": 11, "WIS": 13, "CHA": 16},
        "proficiency_bonus": 2,
        "currency": {"gp": 15, "sp": 0, "cp": 0},
        "gold": 15,
        "inventory": [],
        "known_spells": [],
        "active_conditions": [],
    }


def _make_world(approval=68):
    return {
        "schema_version": state_manager.SUPPORTED_SCHEMA_VERSION,
        "current_location": "town_riverside",
        "visited_rooms": ["town_riverside"],
        "cleared_rooms": [],
        "dynamic_rooms": {},
        "game_time": {"day": 1, "period": "evening", "steps_since_period_start": 0},
        "narrative_log": [{"role": "assistant", "content": "คุณกับเอลาร่านั่งพักข้างกองไฟ"}],
        "party": {
            "companions": [
                {
                    "id": "elara_vane",
                    "name": "เอลาร่า แวนด์",
                    "role": "อดีตทหารรับจ้าง",
                    "persona_seed": "สุขุม จริงใจ เคยถูกทรยศ",
                    "secret": "เคยถูก Lord Wenston ทอดทิ้ง",
                    "approval": approval,
                }
            ],
            "former_companions": [],
        },
        "companions_approval": {
            "elara_vane": {"approval": approval, "camp_dialogue_pending": False}
        },
        "quest_log": {"main": [], "side": []},
        "combat_state": None,
    }


class TestRestCampfireCutscene(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.player = _make_player()
        self.world = _make_world(approval=68)
        session_store.set_session("STAR", self.player, self.world)
        self._p_sc = patch("state_manager.save_character")
        self._p_sw = patch("state_manager.save_world")
        self._p_sc.start()
        self._p_sw.start()

    def tearDown(self):
        self._p_sc.stop()
        self._p_sw.stop()
        session_store.clear_session()

    def test_long_rest_marks_camp_dialogue_pending(self):
        self.assertFalse(self.world["companions_approval"]["elara_vane"]["camp_dialogue_pending"])
        state_manager.long_rest(self.world, self.player)
        self.assertTrue(self.world["companions_approval"]["elara_vane"]["camp_dialogue_pending"])

    def test_camp_talk_autospec_and_502_on_error(self):
        state_manager.append_chronicle_chapter(
            self.world,
            summary="ทำข้อตกลง 50/50 กับเอลาร่า",
            key_facts=["ดีล 50/50"],
            turn_start=1,
            turn_end=8,
            end_index=2,
        )
        captured = {}
        payload = json.dumps({
            "topic": "บาดแผลในอดีต",
            "statement": "เอลาร่ามองเปลวไฟเงียบๆ \"คืนนี้ฉันนึกถึงหุบเขานั้นอีกแล้ว\"",
            "options": {
                "comfort": "เธอไม่ต้องแบกมันคนเดียวแล้วนะ",
                "agree": "เราต้องระวังตัวให้มากกว่านี้",
                "neutral": "พักผ่อนเถอะ",
                "disagree": "อย่ายึดติดกับอดีตเลย",
            },
        }, ensure_ascii=False)

        def _fake_groq(messages, model=None, temperature=0.7, response_json=False, api_key=None, bypass_state=False):
            captured["prompt"] = messages[0]["content"]
            return payload, {"engine": "groq"}

        with (
            patch.object(llm_handler, "get_active_engine", return_value="groq"),
            patch.object(llm_handler, "load_llm_preferences", return_value={"auto_failover": False, "failover_order": ["groq"]}),
            patch.object(llm_handler, "get_groq_api_key", return_value="gsk-test"),
            patch.object(llm_handler, "load_groq_config", return_value={"model": "groq-test"}),
            patch.object(llm_handler, "call_groq_api", autospec=True, side_effect=_fake_groq),
        ):
            r = self.client.post("/api/rest/camp-talk", json={"companion_id": "elara_vane"})

        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("ดีล 50/50", captured["prompt"])
        self.assertIn("สุขุม จริงใจ", captured["prompt"])
        data = r.json()
        self.assertEqual(data["dialogue"]["topic"], "บาดแผลในอดีต")
        self.assertIn("elara_vane", self.world["active_camp_dialogue"])

        # LLM failure returns 502 cleanly
        with patch("api.llm_service.generate_api_camp_dialogue", side_effect=RuntimeError("HTTP 429 limit")):
            r_err = self.client.post("/api/rest/camp-talk", json={"companion_id": "elara_vane"})
        self.assertEqual(r_err.status_code, 502)

    def test_camp_respond_comfort_unlocks_personal_quest_at_75(self):
        self.world["active_camp_dialogue"] = {
            "elara_vane": {
                "companion_id": "elara_vane",
                "companion_name": "เอลาร่า แวนด์",
                "topic": "บาดแผลในอดีต",
                "statement": "ฉันอยากเล่าเรื่องเมื่อสามปีก่อน",
                "options": {"comfort": "ฉันฟังอยู่"},
            }
        }
        r = self.client.post(
            "/api/rest/camp-respond",
            json={"companion_id": "elara_vane", "response_type": "comfort"},
        )
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["approval_change"], 10)
        self.assertEqual(data["new_approval"], 78)
        self.assertTrue(data["secret_unlocked"])
        self.assertTrue(data["personal_quest_unlocked"])
        self.assertIn("เอลาร่า แวนด์", data["personal_quest_title"])
        self.assertNotIn("elara_vane", self.world.get("active_camp_dialogue", {}))
        self.assertTrue(any(q.get("id") == "personal_elara_vane" for q in self.world["quest_log"]["side"]))


if __name__ == "__main__":
    unittest.main()
