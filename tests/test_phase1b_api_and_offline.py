"""
test_phase1b_api_and_offline.py — FastAPI endpoint tests & frontend offline compliance tests for Phase 1B.
"""

import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient

import character_creator
import combat_manager as cm
import llm_handler
import state_manager as sm
from api import llm_service
from api.main import app
from api.session_store import session_store
from scripts.scan_offline_ui import (
    scan_api_narrative_safety,
    scan_frontend_offline_compliance,
)


class TestPhase1BApiAndOffline(unittest.TestCase):

    def setUp(self):
        session_store.clear_session()
        self.client = TestClient(app)
        self.base_stats = {"STR": 15, "DEX": 13, "CON": 14, "INT": 10, "WIS": 12, "CHA": 8}

    def tearDown(self):
        session_store.clear_session()

    def test_saves_list_0_1_multiple_pending_badge_load_and_delete(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            saves_dir = os.path.join(tmpdir, "saves")
            world_dir = os.path.join(tmpdir, "world_saves")
            backup_dir = os.path.join(tmpdir, "backups")
            os.makedirs(saves_dir, exist_ok=True)
            os.makedirs(world_dir, exist_ok=True)
            os.makedirs(backup_dir, exist_ok=True)

            with patch.object(sm, "SAVES_DIR", saves_dir), \
                 patch.object(sm, "WORLD_SAVES_DIR", world_dir), \
                 patch.object(sm, "BACKUP_DIR", backup_dir), \
                 patch("llm_handler.generate_narrative_response", side_effect=AssertionError("No LLM calls allowed!")):

                # 1. Zero saves
                r0 = self.client.get("/api/saves")
                self.assertEqual(r0.status_code, 200)
                self.assertEqual(r0.json()["total"], 0)
                self.assertEqual(r0.json()["saves"], [])

                # 2. Save 1 character (Fighter in town with pending_narration)
                fighter = character_creator.create_character(
                    "Valeros", "Human", "Fighter", "Folk Hero", self.base_stats
                )
                world_f = {
                    "schema_version": 4,
                    "character_name": "Valeros",
                    "current_location": "town_riverside",
                    "visited_rooms": ["town_riverside"],
                    "cleared_rooms": [],
                    "dynamic_rooms": {},
                    "game_time": {"day": 2, "period": "afternoon", "steps_since_period_start": 1},
                    "pending_narration": {"user_input": "เปิดหีบไม้", "roll_result": "[System: Check 15]"},
                }
                sm.save_character("Valeros", fighter)
                sm.save_world("Valeros", world_f)

                r1 = self.client.get("/api/saves")
                self.assertEqual(r1.status_code, 200)
                data1 = r1.json()
                self.assertEqual(data1["total"], 1)
                sv = data1["saves"][0]
                self.assertEqual(sv["name"], "Valeros")
                self.assertTrue(sv["has_pending_narration"])
                self.assertEqual(sv["pending_narration_status"], "การกระทำล่าสุดยังไม่ได้เล่า")
                self.assertNotIn("GP", sv["currency"]["text"])
                self.assertIn("G", sv["currency"]["text"])

                # 3. Load Valeros -> check shell flags (has_spells=False, can_access_town_services=True)
                load_r = self.client.post("/api/saves/Valeros/load")
                self.assertEqual(load_r.status_code, 200)
                sess = load_r.json()
                self.assertTrue(sess["active"])
                self.assertFalse(sess["context_flags"]["has_spells"])
                self.assertTrue(sess["context_flags"]["can_access_town_services"])
                self.assertFalse(sess["context_flags"]["is_combat_active"])
                self.assertTrue(sess["context_flags"]["has_pending_narration"])

                # 4. Save 2nd character (Wizard in wilderness during active combat)
                wizard = character_creator.create_character(
                    "Ezren", "Elf", "Wizard", "Sage",
                    {"STR": 8, "DEX": 14, "CON": 14, "INT": 15, "WIS": 12, "CHA": 10},
                )
                world_w = {
                    "schema_version": 4,
                    "character_name": "Ezren",
                    "current_location": "forest_edge",
                    "visited_rooms": ["town_riverside", "forest_edge"],
                    "cleared_rooms": [],
                    "dynamic_rooms": {},
                    "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
                    "combat_state": None,
                }
                cm.start_combat(["goblin_scout"], wizard, world_w)
                sm.save_character("Ezren", wizard)
                sm.save_world("Ezren", world_w)

                load_w = self.client.post("/api/saves/Ezren/load")
                self.assertEqual(load_w.status_code, 200)
                sess_w = load_w.json()
                self.assertTrue(sess_w["context_flags"]["has_spells"])
                self.assertFalse(sess_w["context_flags"]["can_access_town_services"])
                self.assertTrue(sess_w["context_flags"]["is_combat_active"])
                self.assertEqual(sess_w["context_flags"]["combat_lock_reason"], "ใช้งานไม่ได้ขณะต่อสู้")

                # 5. Delete save & reject path traversal
                bad_del = self.client.delete("/api/saves/..%5Csecret")
                self.assertIn(bad_del.status_code, (400, 404))

                del_r = self.client.delete("/api/saves/Valeros")
                self.assertEqual(del_r.status_code, 200)
                self.assertTrue(del_r.json()["deleted"])

                r_after = self.client.get("/api/saves")
                self.assertEqual(r_after.json()["total"], 1)

    def test_lightweight_engine_status_without_llm_calls(self):
        # 1. Configured = ollama (unreachable vs reachable)
        with patch("api.routers.engine.get_configured_engine", return_value="ollama"), \
             patch("llm_handler.get_active_engine", return_value="ollama"), \
             patch("api.routers.engine.probe_ollama_tags", return_value=(False, [])), \
             patch("llm_handler.generate_narrative_response", side_effect=AssertionError("Must not call LLM!")):
            r_off = self.client.get("/api/engine/status")
            self.assertEqual(r_off.status_code, 200)
            body_off = r_off.json()
            self.assertEqual(body_off["configured_engine"], "ollama")
            self.assertEqual(body_off["active_engine"], "ollama")
            self.assertFalse(body_off["ollama_reachable"])
            self.assertFalse(body_off["ready"])
            self.assertIn("Ollama", body_off["status_label"])

        with patch("api.routers.engine.get_configured_engine", return_value="ollama"), \
             patch("llm_handler.get_active_engine", return_value="ollama"), \
             patch("api.routers.engine.probe_ollama_tags", return_value=(True, ["gemma:latest"])):
            r_on = self.client.get("/api/engine/status")
            self.assertEqual(r_on.status_code, 200)
            body_on = r_on.json()
            self.assertEqual(body_on["configured_engine"], "ollama")
            self.assertTrue(body_on["ollama_reachable"])
            self.assertTrue(body_on["ready"])
            self.assertIn("gemma", body_on["status_label"])

        # 2. Configured = gemini (with key vs without key) -> MUST NOT probe Ollama or show red Ollama
        with patch("api.routers.engine.get_configured_engine", return_value="gemini"), \
             patch("llm_handler.load_gemini_config", return_value={"engine": "gemini", "model": "gemini-2.5-flash"}), \
             patch("llm_handler.get_gemini_api_key", return_value="AIzaFakeKey123"), \
             patch.object(llm_handler, "_gemini_session_disabled", False), \
             patch.object(llm_handler, "_gemini_cooldown_until", 0.0), \
             patch("api.routers.engine.probe_ollama_tags", side_effect=AssertionError("Must not probe Ollama when Gemini is selected!")):
            r_gem_ok = self.client.get("/api/engine/status")
            self.assertEqual(r_gem_ok.status_code, 200)
            bg_ok = r_gem_ok.json()
            self.assertEqual(bg_ok["configured_engine"], "gemini")
            self.assertTrue(bg_ok["api_key_configured"])
            self.assertIsNone(bg_ok["ollama_reachable"])
            self.assertTrue(bg_ok["ready"])
            self.assertIn("Gemini", bg_ok["status_label"])
            self.assertIn("ตั้งค่าแล้ว", bg_ok["status_label"])
            self.assertNotIn("Ollama", bg_ok["status_label"])

        with patch("api.routers.engine.get_configured_engine", return_value="gemini"), \
             patch("llm_handler.load_gemini_config", return_value={"engine": "gemini", "model": "gemini-2.5-flash"}), \
             patch("llm_handler.get_gemini_api_key", return_value=""), \
             patch("api.routers.engine.probe_ollama_tags", side_effect=AssertionError("Must not probe Ollama when Gemini is selected!")):
            r_gem_missing = self.client.get("/api/engine/status")
            self.assertEqual(r_gem_missing.status_code, 200)
            bg_no = r_gem_missing.json()
            self.assertEqual(bg_no["configured_engine"], "gemini")
            self.assertFalse(bg_no["api_key_configured"])
            self.assertIsNone(bg_no["ollama_reachable"])
            self.assertFalse(bg_no["ready"])
            self.assertEqual(bg_no["status_label"], "Gemini · ยังไม่ได้ตั้ง API key")
            self.assertNotIn("Ollama", bg_no["status_label"])

        # 3. Configured = groq (with key vs without key) -> MUST NOT probe Ollama or show red Ollama
        with patch("api.routers.engine.get_configured_engine", return_value="groq"), \
             patch("llm_handler.load_groq_config", return_value={"engine": "groq", "model": "llama-3.3-70b-versatile"}), \
             patch("llm_handler.get_groq_api_key", return_value="gsk_FakeKey123"), \
             patch.object(llm_handler, "_groq_session_disabled", False), \
             patch.object(llm_handler, "_groq_cooldown_until", 0.0), \
             patch("api.routers.engine.probe_ollama_tags", side_effect=AssertionError("Must not probe Ollama when Groq is selected!")):
            r_grq_ok = self.client.get("/api/engine/status")
            self.assertEqual(r_grq_ok.status_code, 200)
            bgr_ok = r_grq_ok.json()
            self.assertEqual(bgr_ok["configured_engine"], "groq")
            self.assertTrue(bgr_ok["api_key_configured"])
            self.assertIsNone(bgr_ok["ollama_reachable"])
            self.assertTrue(bgr_ok["ready"])
            self.assertIn("Groq", bgr_ok["status_label"])
            self.assertIn("ตั้งค่าแล้ว", bgr_ok["status_label"])
            self.assertNotIn("Ollama", bgr_ok["status_label"])

        with patch("api.routers.engine.get_configured_engine", return_value="groq"), \
             patch("llm_handler.load_groq_config", return_value={"engine": "groq", "model": "llama-3.3-70b-versatile"}), \
             patch("llm_handler.get_groq_api_key", return_value=""), \
             patch("api.routers.engine.probe_ollama_tags", side_effect=AssertionError("Must not probe Ollama when Groq is selected!")):
            r_grq_no = self.client.get("/api/engine/status")
            self.assertEqual(r_grq_no.status_code, 200)
            bgr_no = r_grq_no.json()
            self.assertEqual(bgr_no["configured_engine"], "groq")
            self.assertFalse(bgr_no["api_key_configured"])
            self.assertIsNone(bgr_no["ollama_reachable"])
            self.assertFalse(bgr_no["ready"])
            self.assertEqual(bgr_no["status_label"], "Groq · ยังไม่ได้ตั้ง API key")
            self.assertNotIn("Ollama", bgr_no["status_label"])

    def test_dev_shell_preview_env_flag_gating(self):
        with patch.dict(os.environ, {"DND_DEV_SHELL_PREVIEW": ""}, clear=False), \
             patch("api.routers.engine.get_configured_engine", return_value="gemini"), \
             patch("llm_handler.get_gemini_api_key", return_value=""):
            r_default = self.client.get("/api/engine/status")
            self.assertFalse(r_default.json()["dev_shell_preview_enabled"])

        with patch.dict(os.environ, {"DND_DEV_SHELL_PREVIEW": "1"}, clear=False), \
             patch("api.routers.engine.get_configured_engine", return_value="gemini"), \
             patch("llm_handler.get_gemini_api_key", return_value=""):
            r_enabled = self.client.get("/api/engine/status")
            self.assertTrue(r_enabled.json()["dev_shell_preview_enabled"])

    def test_api_narrative_gateway_enforces_no_fallback_prose(self):
        ok_api, issues_api = scan_api_narrative_safety()
        self.assertTrue(ok_api, f"API narrative safety violations: {issues_api}")

        captured_kwargs = {}

        def _fake_gen(**kwargs):
            captured_kwargs.update(kwargs)
            return {
                "ok": False,
                "error_type": "connection_error",
                "error_message": "LLM unreachable",
                "narrative": "",
                "suggestions": [],
                "suggestions_status": "missing",
                "state_updates": {},
                "engine_used": "ollama",
            }

        with patch("llm_handler.generate_narrative_response", side_effect=_fake_gen):
            res = llm_service.generate_api_narrative(
                user_input="สำรวจห้อง",
                player_state={"name": "Valeros"},
                world_state={"current_location": "town_riverside"},
            )
        self.assertIs(captured_kwargs.get("allow_fallback_narrative"), False)
        self.assertFalse(res["ok"])
        self.assertEqual(res["narrative"], "")

    def test_frontend_offline_and_thai_typography_compliance(self):
        ok, issues = scan_frontend_offline_compliance()
        self.assertTrue(ok, f"Offline/Typography violations: {issues}")

    def test_dev_seed_saves_and_mock_engine_modes(self):
        from scripts.dev_seed_saves import seed_all_presets

        with tempfile.TemporaryDirectory() as tmpdir:
            presets = seed_all_presets(tmpdir)
            self.assertEqual(set(presets.keys()), {"multi", "empty", "single"})

            # Check multi preset (3 saves, newest has pending_narration)
            with patch.object(sm, "SAVES_DIR", os.path.join(presets["multi"], "saves")), \
                 patch.object(sm, "WORLD_SAVES_DIR", os.path.join(presets["multi"], "world_saves")):
                rm = self.client.get("/api/saves")
                self.assertEqual(rm.status_code, 200)
                self.assertEqual(rm.json()["total"], 3)
                self.assertTrue(rm.json()["saves"][0]["has_pending_narration"])

            # Check empty preset (0 saves)
            with patch.object(sm, "SAVES_DIR", os.path.join(presets["empty"], "saves")), \
                 patch.object(sm, "WORLD_SAVES_DIR", os.path.join(presets["empty"], "world_saves")):
                re_empty = self.client.get("/api/saves")
                self.assertEqual(re_empty.json()["total"], 0)

            # Check single preset (1 save)
            with patch.object(sm, "SAVES_DIR", os.path.join(presets["single"], "saves")), \
                 patch.object(sm, "WORLD_SAVES_DIR", os.path.join(presets["single"], "world_saves")):
                rs = self.client.get("/api/saves")
                self.assertEqual(rs.json()["total"], 1)
                self.assertFalse(rs.json()["saves"][0]["has_pending_narration"])

        # Check all 3 DND_DEV_MOCK_ENGINE_STATUS modes
        for mode, expected_ready, expected_substr in (
            ("ollama_ready", True, "Ollama พร้อม"),
            ("ollama_down", False, "ติดต่อ Ollama ไม่ได้"),
            ("gemini_nokey", False, "ยังไม่ได้ตั้ง API key"),
        ):
            with patch.dict(os.environ, {"DND_DEV_MOCK_ENGINE_STATUS": mode}, clear=False):
                r_mode = self.client.get("/api/engine/status")
                self.assertEqual(r_mode.status_code, 200)
                self.assertEqual(r_mode.json()["ready"], expected_ready)
                self.assertIn(expected_substr, r_mode.json()["status_label"])


if __name__ == "__main__":
    unittest.main()
