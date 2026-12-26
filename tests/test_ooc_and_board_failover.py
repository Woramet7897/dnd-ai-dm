"""
tests/test_ooc_and_board_failover.py — Regression tests for:
1. get_cloud_failover_chain() works both with explicit primary_engine and 0 arguments.
2. ask_dm_out_of_character() runs through real get_cloud_failover_chain and calls
   call_openai_compat_api / call_groq_api / call_gemini_api with autospec=True
   (catches any keyword mismatch like max_tokens=...), includes quest_log['side']
   in the system prompt, and surfaces redacted provider errors on failure.
3. generate_dynamic_board_quests() runs through real get_cloud_failover_chain and calls
   call_openai_compat_api / call_groq_api with autospec=True (response_json=True, no
   invalid json_mode or max_tokens kwargs).
"""

import json
import unittest
from unittest.mock import patch

import llm_handler


def _make_player():
    return {
        "name": "STAR",
        "race": "Human",
        "class": "Bard",
        "subclass": "college_of_swords",
        "level": 1,
        "hp": {"current": 10, "max": 10},
        "ac": 13,
        "proficient_skills": ["Persuasion", "Insight"],
        "known_spells": ["guidance", "healing_word"],
    }


def _make_world():
    return {
        "current_location": "town_riverside",
        "dynamic_rooms": {},
        "narrative_log": [
            {"role": "assistant", "content": "แม่ชีเอเลนอร์ยื่นขวดแก้วใบเล็กให้คุณ"}
        ],
        "scene_npcs": ["elara_vane", "sister_eleanor"],
        "party": {"companions": [{"id": "elara_vane", "name": "เอลาร่า แวนด์"}]},
        "notice_board": {"entries": [{"title": "ส่งเสบียง", "status": "accepted"}]},
        "quest_log": {
            "main": [],
            "side": [{"title": "เงาของคาราวาน", "status": "active"}],
        },
        "quests": [],
    }


class TestOocAndBoardFailover(unittest.TestCase):
    def test_get_cloud_failover_chain_accepts_optional_primary(self):
        with (
            patch.object(llm_handler, "get_active_engine", return_value="groq"),
            patch.object(
                llm_handler,
                "load_llm_preferences",
                return_value={"auto_failover": False, "failover_order": ["groq", "gemini"]},
            ),
        ):
            self.assertEqual(llm_handler.get_cloud_failover_chain(), ["groq"])
            self.assertEqual(llm_handler.get_cloud_failover_chain("gemini"), ["gemini"])

    def test_ask_dm_ooc_autospec_openai_compat_and_quest_log(self):
        captured_messages = {}

        def _fake_oai(messages, model=None, base_url=None, temperature=0.7, response_json=False, api_key=None, bypass_state=False):
            captured_messages["messages"] = messages
            captured_messages["model"] = model
            return "ลองสอบถามแม่ชีเอเลนอร์เรื่องขวดสมุนไพรครับ", {"engine": "openai_compat"}

        with (
            patch.object(llm_handler, "get_active_engine", return_value="openai_compat"),
            patch.object(llm_handler, "load_llm_preferences", return_value={"auto_failover": False, "failover_order": ["openai_compat"]}),
            patch.object(llm_handler, "get_openai_compat_api_key", return_value="sk-test"),
            patch.object(llm_handler, "load_openai_compat_config", return_value={"model": "openrouter/test-model"}),
            patch.object(llm_handler, "call_openai_compat_api", autospec=True, side_effect=_fake_oai),
        ):
            res = llm_handler.ask_dm_out_of_character(
                "ขอ Hint ฉากนี้",
                _make_player(),
                _make_world(),
                model="openrouter/override",
            )

        self.assertEqual(res["engine"], "openai_compat")
        self.assertEqual(res["model"], "openrouter/override")
        self.assertIn("แม่ชีเอเลนอร์", res["answer"])
        sys_prompt = captured_messages["messages"][0]["content"]
        self.assertIn("เงาของคาราวาน", sys_prompt)
        self.assertIn("ส่งเสบียง", sys_prompt)

    def test_ask_dm_ooc_failover_groq_gemini_and_error_surface(self):
        with (
            patch.object(llm_handler, "get_active_engine", return_value="groq"),
            patch.object(
                llm_handler,
                "load_llm_preferences",
                return_value={"auto_failover": True, "failover_order": ["groq", "gemini"]},
            ),
            patch.object(llm_handler, "get_groq_api_key", return_value="gsk-test"),
            patch.object(llm_handler, "load_groq_config", return_value={"model": "groq-model-1"}),
            patch.object(llm_handler, "get_gemini_api_key", return_value="AIza-test"),
            patch.object(llm_handler, "load_gemini_config", return_value={"model": "gemini-2.5-flash"}),
            patch("llm.providers._is_cloud_provider_ready", return_value=True),
            patch.object(llm_handler, "call_groq_api", autospec=True, return_value=(None, {"error": "HTTP 429 groq limit"})) as mock_groq,
            patch.object(llm_handler, "call_gemini_api", autospec=True, return_value=("คำใบ้จาก Gemini", {"engine": "gemini"})) as mock_gemini,
        ):
            res = llm_handler.ask_dm_out_of_character("ขอ Hint", _make_player(), _make_world(), model="groq-model-1")

        self.assertEqual(res["engine"], "gemini")
        self.assertEqual(res["answer"], "คำใบ้จาก Gemini")
        self.assertTrue(mock_groq.called)
        self.assertTrue(mock_gemini.called)

        # When all engines fail, error message surfaces provider error instead of generic missing-engine text
        with (
            patch.object(llm_handler, "get_active_engine", return_value="groq"),
            patch.object(llm_handler, "load_llm_preferences", return_value={"auto_failover": False, "failover_order": ["groq"]}),
            patch.object(llm_handler, "get_groq_api_key", return_value="gsk-test"),
            patch.object(llm_handler, "load_groq_config", return_value={"model": "groq-model-1"}),
            patch.object(llm_handler, "call_groq_api", autospec=True, return_value=(None, {"error": "HTTP 429 quota exceeded"})),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                llm_handler.ask_dm_out_of_character("ขอ Hint", _make_player(), _make_world())
            self.assertIn("429", str(ctx.exception))

    def test_generate_dynamic_board_quests_autospec_groq_and_openai_compat(self):
        payload = json.dumps({
            "quests": [
                {
                    "type": "bounty",
                    "title": "ตามล่าหัวหน้าโจร",
                    "description": "จัดการโจรเสื้อคลุมแดง",
                    "target_room_id": "bandit_outpost",
                    "target_monster": "bandit_captain",
                    "reward_gold": 50,
                }
            ]
        }, ensure_ascii=False)

        with (
            patch.object(llm_handler, "get_active_engine", return_value="groq"),
            patch.object(llm_handler, "load_llm_preferences", return_value={"auto_failover": False, "failover_order": ["groq"]}),
            patch.object(llm_handler, "get_groq_api_key", return_value="gsk-test"),
            patch.object(llm_handler, "load_groq_config", return_value={"model": "groq-model-1"}),
            patch.object(llm_handler, "call_groq_api", autospec=True, return_value=(payload, {"engine": "groq"})) as mock_groq,
        ):
            quests = llm_handler.generate_notice_board_with_llm(_make_player(), _make_world())
        self.assertEqual(len(quests), 1)
        self.assertEqual(quests[0]["title"], "ตามล่าหัวหน้าโจร")
        self.assertTrue(mock_groq.call_args.kwargs.get("response_json"))

        with (
            patch.object(llm_handler, "get_active_engine", return_value="openai_compat"),
            patch.object(llm_handler, "load_llm_preferences", return_value={"auto_failover": False, "failover_order": ["openai_compat"]}),
            patch.object(llm_handler, "get_openai_compat_api_key", return_value="sk-test"),
            patch.object(llm_handler, "load_openai_compat_config", return_value={"model": "openrouter/test"}),
            patch.object(llm_handler, "call_openai_compat_api", autospec=True, return_value=(payload, {"engine": "openai_compat"})) as mock_oai,
        ):
            quests_oai = llm_handler.generate_notice_board_with_llm(_make_player(), _make_world())
        self.assertEqual(len(quests_oai), 1)
        self.assertTrue(mock_oai.call_args.kwargs.get("response_json"))


if __name__ == "__main__":
    unittest.main()
