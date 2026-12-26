"""
tests/test_dm_whisper_and_undo.py — Tests for OOC Ask DM (Hint) and Undo Turn snapshot stack.
"""

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from api.main import app
from api.session_store import MAX_UNDO_DEPTH, session_store


def _make_player():
    return {
        "schema_version": 4,
        "name": "WhisperHero",
        "race": "Human",
        "class": "Bard",
        "subclass": "college_of_swords",
        "level": 1,
        "proficiency_bonus": 2,
        "stats": {"STR": 10, "DEX": 14, "CON": 12, "INT": 10, "WIS": 12, "CHA": 16},
        "hp": {"current": 10, "max": 10, "temp": 0},
        "ac": 13,
        "gold": 20,
        "currency": {"gp": 20, "sp": 0, "cp": 0},
        "inventory": [],
        "known_spells": ["healing_word", "guidance"],
        "spell_slots": {"1": {"current": 2, "max": 2}},
        "bardic_inspiration": {"current": 3, "max": 3},
        "class_resources": {"bardic_inspiration": {"current": 3, "max": 3}},
        "proficient_skills": ["Persuasion", "Insight"],
        "death_saves": {"success": 0, "fail": 0},
        "status": "normal",
    }


def _make_world():
    return {
        "schema_version": 4,
        "current_location": "town_riverside",
        "visited_rooms": ["town_riverside"],
        "cleared_rooms": [],
        "dynamic_rooms": {},
        "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
        "narrative_log": [
            {"role": "assistant", "content": "คุณยืนอยู่หน้ากระดานประกาศข่าวในหมู่บ้านริเวอร์ไซด์"}
        ],
        "action_suggestions": ["สอบถามมิรา", "ตรวจดูกระดาน"],
        "suggestions_status": "ok",
        "combat_state": None,
        "party": {"companions": []},
        "notice_board": {"entries": [], "last_refreshed_day": 1},
    }


class TestAskDmWhisperOoc(unittest.TestCase):
    def tearDown(self):
        session_store.clear_session()

    def test_ask_dm_empty_question_returns_400(self):
        session_store.set_session("QA_Whisper", _make_player(), _make_world())
        client = TestClient(app)
        resp = client.post("/api/scene/ask-dm", json={"question": "   "})
        self.assertEqual(resp.status_code, 400)

    @patch("api.llm_service.ask_api_dm_ooc")
    def test_ask_dm_is_strictly_read_only(self, mock_ask):
        def _fake_ooc(question, player_state, world_state, ooc_history=None, model=None):
            # Even if the callee mutates passed dicts, live session must be untouched!
            player_state["hp"]["current"] = 1
            player_state["gold"] = 999
            world_state["narrative_log"].append({"role": "assistant", "content": "mutated"})
            return {"answer": "ลองคุยกับมิราเพื่อขอเบาะแสเพิ่มเติมครับ", "engine": "groq", "model": "test-model"}

        mock_ask.side_effect = _fake_ooc
        player = _make_player()
        world = _make_world()
        session_store.set_session("QA_Whisper", player, world)
        client = TestClient(app)

        resp = client.post(
            "/api/scene/ask-dm",
            json={
                "question": "ขอ Hint ฉากนี้",
                "history": [{"role": "user", "content": "ฉากนี้มีอะไรบ้าง"}],
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data["ok"])
        self.assertIn("มิรา", data["answer"])
        self.assertEqual(data["engine"], "groq")

        # Live session state is 100% untouched
        _, live_p, live_w = session_store.get_session()
        self.assertEqual(live_p["hp"]["current"], 10)
        self.assertEqual(live_p["gold"], 20)
        self.assertEqual(len(live_w["narrative_log"]), 1)
        self.assertEqual(session_store.undo_depth("QA_Whisper"), 0)

    @patch("api.llm_service.ask_api_dm_ooc", side_effect=RuntimeError("HTTP 429 rate limit"))
    def test_ask_dm_surfaces_502_on_llm_error(self, _mock_ask):
        session_store.set_session("QA_Whisper", _make_player(), _make_world())
        client = TestClient(app)
        resp = client.post("/api/scene/ask-dm", json={"question": "ขอ Hint"})
        self.assertEqual(resp.status_code, 502)
        self.assertIn("429", resp.json()["detail"])


class TestSceneUndoStack(unittest.TestCase):
    def tearDown(self):
        session_store.clear_session()

    def test_undo_when_empty_returns_400(self):
        session_store.set_session("QA_Undo", _make_player(), _make_world())
        client = TestClient(app)
        resp = client.post("/api/scene/undo")
        self.assertEqual(resp.status_code, 400)

    @patch("api.routers.scene.state_manager.save_world")
    @patch("api.routers.scene.state_manager.save_character")
    def test_undo_restores_direct_action_and_persists(self, mock_save_char, mock_save_world):
        player = _make_player()
        world = _make_world()
        session_store.set_session("QA_Undo", player, world)
        client = TestClient(app)

        # Simulate push before action + state change
        session_store.push_undo_snapshot("เดินเข้าไปในตรอกมืด")
        player["hp"]["current"] = 4
        player["gold"] = 5
        world["narrative_log"].append({"role": "user", "content": "เดินเข้าไปในตรอกมืด"})
        world["narrative_log"].append({"role": "assistant", "content": "คุณถูกซุ่มโจมตี!"})

        # GET /api/state exposes undo metadata
        st = client.get("/api/state").json()
        self.assertTrue(st["undo_available"])
        self.assertEqual(st["undo_depth"], 1)
        self.assertEqual(st["undo_last_action"], "เดินเข้าไปในตรอกมืด")

        # Undo restores everything and saves to disk
        u_resp = client.post("/api/scene/undo")
        self.assertEqual(u_resp.status_code, 200)
        u_data = u_resp.json()
        self.assertTrue(u_data["ok"])
        self.assertEqual(u_data["restored_action"], "เดินเข้าไปในตรอกมืด")
        self.assertFalse(u_data["state"]["undo_available"])
        self.assertEqual(u_data["state"]["undo_depth"], 0)
        self.assertEqual(len(u_data["state"]["narrative_log"]), 1)

        _, live_p, live_w = session_store.get_session()
        self.assertEqual(live_p["hp"]["current"], 10)
        self.assertEqual(live_p["gold"], 20)
        self.assertEqual(len(live_w["narrative_log"]), 1)
        mock_save_char.assert_called_once()
        mock_save_world.assert_called_once()

    @patch("api.routers.scene.state_manager.save_world")
    @patch("api.routers.scene.state_manager.save_character")
    def test_check_begin_creates_single_snapshot_and_restores_bardic_charge(self, _sc, _sw):
        player = _make_player()
        world = _make_world()
        session_store.set_session("QA_UndoCheck", player, world)
        client = TestClient(app)

        b_resp = client.post(
            "/api/scene/check/begin",
            json={
                "action_text": "[Persuasion] โน้มน้าวหัวหน้ายาม",
                "stat": "CHA",
                "difficulty": "medium",
                "skill": "Persuasion",
                "bonus_ids": ["bardic_inspiration"],
            },
        )
        self.assertEqual(b_resp.status_code, 200)
        self.assertEqual(session_store.undo_depth("QA_UndoCheck"), 1)
        _, after_begin_p, after_begin_w = session_store.get_session()
        self.assertEqual(after_begin_p["bardic_inspiration"]["current"], 2)
        self.assertIsNotNone(after_begin_w.get("pending_check"))

        # Undo restores Bardic Inspiration 3/3 and clears pending_check
        u_resp = client.post("/api/scene/undo")
        self.assertEqual(u_resp.status_code, 200)
        _, restored_p, restored_w = session_store.get_session()
        self.assertEqual(restored_p["bardic_inspiration"]["current"], 3)
        self.assertEqual(restored_p["class_resources"]["bardic_inspiration"]["current"], 3)
        self.assertIsNone(restored_w.get("pending_check"))

    def test_undo_stack_caps_at_max_depth_and_clears_on_set_session(self):
        session_store.set_session("QA_Cap", _make_player(), _make_world())
        for i in range(MAX_UNDO_DEPTH + 3):
            session_store.push_undo_snapshot(f"turn {i}")
        self.assertEqual(session_store.undo_depth("QA_Cap"), MAX_UNDO_DEPTH)
        self.assertEqual(session_store.peek_undo_label("QA_Cap"), f"turn {MAX_UNDO_DEPTH + 2}")

        session_store.set_session("QA_Other", _make_player(), _make_world())
        self.assertEqual(session_store.undo_depth("QA_Other"), 0)
        self.assertEqual(session_store.undo_depth("QA_Cap"), 0)


if __name__ == "__main__":
    unittest.main()
