"""
tests/test_custom_opening_scenario.py — Unit & API tests for custom opening_scenario
during character creation (strictly zero LLM on POST /api/characters), Tier 1 prompt injection,
and automatic opening narration streaming with companion recruitment.
"""

import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import llm_handler
import state_manager as sm
import validation
from api.main import app
from api.session_store import session_store


class TestCustomOpeningScenario(unittest.TestCase):
    def setUp(self):
        session_store.clear_session()
        self.client = TestClient(app)
        self.tmpdir = tempfile.TemporaryDirectory()
        self.saves_dir = os.path.join(self.tmpdir.name, "saves")
        self.world_dir = os.path.join(self.tmpdir.name, "world_saves")
        self.backup_dir = os.path.join(self.tmpdir.name, "save_backups")
        os.makedirs(self.saves_dir, exist_ok=True)
        os.makedirs(self.world_dir, exist_ok=True)
        os.makedirs(self.backup_dir, exist_ok=True)
        self._p1 = patch.object(sm, "SAVES_DIR", self.saves_dir)
        self._p2 = patch.object(sm, "WORLD_SAVES_DIR", self.world_dir)
        self._p3 = patch.object(sm, "BACKUP_DIR", self.backup_dir)
        self._p1.start()
        self._p2.start()
        self._p3.start()

    def tearDown(self):
        session_store.clear_session()
        self._p1.stop()
        self._p2.stop()
        self._p3.stop()
        self.tmpdir.cleanup()

    def _base_payload(self, name: str, opening_scenario=None):
        p = {
            "name": name,
            "race_id": "human",
            "class_id": "fighter",
            "background_id": "folk_hero",
            "subclass_id": "battle_master",
            "fighting_style_id": "defence",
            "base_stats": {"STR": 15, "DEX": 13, "CON": 14, "INT": 10, "WIS": 12, "CHA": 8},
            "chosen_skills": ["Acrobatics", "Athletics"],
            "chosen_cantrips": [],
        }
        if opening_scenario is not None:
            p["opening_scenario"] = opening_scenario
        return p

    def test_create_with_opening_scenario_zero_llm_and_auto_narrate(self):
        scenario = "ฉันเดินทางมากับกองคาราวานแล้วโดนโจมตี เหลือแค่หญิงสาวคนหนึ่งจนได้ร่วมปาร์ตี้กัน"
        with patch("llm_handler.generate_narrative_response", side_effect=AssertionError("Must not call LLM!")):
            r = self.client.post("/api/characters", json=self._base_payload("CaravanHero", scenario))
        self.assertEqual(r.status_code, 200, r.text)

        w_path = os.path.join(self.world_dir, "CaravanHero_world.json")
        with open(w_path, "r", encoding="utf-8") as fh:
            world = json.load(fh)
        self.assertEqual(world["opening_scenario"], scenario)
        self.assertTrue(world["pending_narration"]["auto_narrate"])
        self.assertEqual(world["pending_narration"]["label_th"], "เปิดฉากเริ่มต้นตามเหตุการณ์ที่กำหนด")

        st = self.client.get("/api/state").json()
        self.assertTrue(st["pending_narration"]["auto_narrate"])
        self.assertEqual(st["pending_narration"]["label_th"], "เปิดฉากเริ่มต้นตามเหตุการณ์ที่กำหนด")

        # Tier 1 prompt includes the custom opening premise
        player = sm.load_character("CaravanHero")
        tiers = llm_handler.build_system_prompt_tiers(player, world)
        self.assertIn("Opening Adventure Premise:", tiers[1])
        self.assertIn("กองคาราวาน", tiers[1])

        # Streaming POST /api/scene/retry executes opening narration and recruits surviving companion
        _, live_player, live_world = session_store.get_session()
        raw_npc = {
            "generated_npcs": {
                "lyra_survivor": {
                    "name": "ไลร่า (Lyra)",
                    "role": "ผู้รอดชีวิตจากกองคาราวาน",
                    "class": "Fighter",
                    "level": 1,
                    "persona_seed": "มุ่งมั่นและซื่อสัตย์",
                }
            },
            "scene_npcs": ["lyra_survivor"],
            "state_updates": {"recruit_companion_id": "lyra_survivor"},
        }
        ext_updates = validation.validate_extraction_output(raw_npc, world_state=live_world, player_state=live_player)

        def _fake_stream(**kwargs):
            yield {"type": "chunk", "text": "ซากเกวียนคาราวานยังคงคุกรุ่น..."}
            yield {
                "type": "done",
                "narrative": "ซากเกวียนคาราวานยังคงคุกรุ่น...",
                "raw_suggestions": ["ตรวจดูซากเกวียน", "คุยกับไลร่า", "ออกเดินทางตามรอยโจร"],
                "suggestions_status": "ok",
                "single_pass_updates": ext_updates,
            }

        with patch("api.llm_service.stream_api_narrative", side_effect=_fake_stream):
            r_op = self.client.post("/api/scene/retry")
        self.assertEqual(r_op.status_code, 200)
        self.assertIn("ซากเกวียนคาราวาน", r_op.text)
        comps = live_world["party"]["companions"]
        self.assertEqual(len(comps), 1)
        self.assertIn("ไลร่า", comps[0]["name"])
        self.assertIsNone(live_world.get("pending_narration"))

    def test_create_without_opening_scenario_backward_compatible(self):
        r = self.client.post("/api/characters", json=self._base_payload("PlainHero"))
        self.assertEqual(r.status_code, 200, r.text)
        w_path = os.path.join(self.world_dir, "PlainHero_world.json")
        with open(w_path, "r", encoding="utf-8") as fh:
            world = json.load(fh)
        self.assertNotIn("opening_scenario", world)
        self.assertNotIn("pending_narration", world)


if __name__ == "__main__":
    unittest.main()
