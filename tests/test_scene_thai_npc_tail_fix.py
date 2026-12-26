"""
tests/test_scene_thai_npc_tail_fix.py — Regression test ensuring Thai trailing
conjunctions (และ, กับ, หรือ, แต่, จึง, แล้ว) do not create bogus auto-detected NPCs.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import validation


class TestSceneThaiNpcTailFix(unittest.TestCase):
    def test_thai_conjunction_tail_matches_existing_npc_without_new_stub(self):
        world = {
            "schema_version": 4,
            "current_location": "town_riverside",
            "visited_rooms": ["town_riverside"],
            "dynamic_rooms": {},
            "party": {"companions": []},
            "generated_npcs": {
                "sister_eleanor": {
                    "id": "sister_eleanor",
                    "name": "แม่ชีเอเลนอร์ (Sister Eleanor)",
                    "role": "เจ้าของร้านสมุนไพร",
                    "persona_seed": "ใจดีและเคร่งศาสนา",
                }
            },
            "scene_npcs": [],
        }
        narrative = "แม่ชีเอเลนอร์และเอลาร่าหันมามองคุณด้วยความหวัง"
        reconciled = validation.reconcile_scene_npcs_with_narrative(
            world_state=world,
            narrative_text=narrative,
            extracted_scene_npcs=[],
            newly_generated_ids=[],
            prev_scene_npcs=[],
            player_state={"name": "STAR"},
        )
        self.assertIn("sister_eleanor", reconciled)
        gen_names = [v.get("name", "") for v in world["generated_npcs"].values()]
        self.assertFalse(
            any("แม่ชีเอเลนอร์และ" in n for n in gen_names),
            f"Unexpected bogus NPC registered: {gen_names}",
        )


if __name__ == "__main__":
    unittest.main()
