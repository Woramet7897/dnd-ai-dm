"""
tests/test_campaign_chronicle_codex.py — Tests for Milestone 2 Long Campaign Memory (100+ turns):
1. Rolling chronicle append, auto-summarize threshold, and O(1) compaction bound.
2. build_chronicle_prompt_block stays strictly <= max_chars even with 120+ turns.
3. Tier 3 system prompt & OOC Ask DM both include chronicle summary & key facts.
4. POST /api/chronicle/summarize summarizes unsummarized turns, compacts oldest chapters,
   and returns 502 on LLM failure (no silent fallback prose).
5. serialize_drawer_codex exposes chapters, clues, and known NPCs with secret gating.
"""

import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import llm_handler
import state_manager
from api.main import app
from api.serializers import serialize_drawer_codex
from api.session_store import session_store


def _make_player():
    return {
        "schema_version": state_manager.SUPPORTED_SCHEMA_VERSION,
        "name": "STAR",
        "race": "Human",
        "class": "Bard",
        "level": 1,
        "hp": {"current": 10, "max": 10},
        "ac": 13,
        "stats": {"STR": 9, "DEX": 15, "CON": 14, "INT": 11, "WIS": 13, "CHA": 16},
        "proficiency_bonus": 2,
        "currency": {"gp": 10, "sp": 0, "cp": 0},
        "gold": 10,
        "inventory": [],
        "known_spells": [],
        "active_conditions": [],
    }


def _make_world(num_turns=10):
    log = []
    for i in range(1, num_turns + 1):
        log.append({"role": "user", "content": f"การกระทำรอบ {i}"})
        log.append({"role": "assistant", "content": f"เหตุการณ์รอบ {i} เกี่ยวกับเอลาร่าและเบาะแสเสื้อคลุมแดง"})
    return {
        "schema_version": state_manager.SUPPORTED_SCHEMA_VERSION,
        "current_location": "town_riverside",
        "visited_rooms": ["town_riverside"],
        "cleared_rooms": [],
        "dynamic_rooms": {},
        "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
        "narrative_log": log,
        "party": {"companions": [{"id": "elara_vane", "name": "เอลาร่า แวนด์", "approval": 60}]},
        "companions_approval": {"elara_vane": {"approval": 60}},
        "generated_npcs": {
            "elara_vane": {
                "id": "elara_vane",
                "name": "เอลาร่า แวนด์",
                "role": "ทหารรับจ้าง",
                "secret": "ความลับของเอลาร่า",
            },
            "sister_eleanor": {
                "id": "sister_eleanor",
                "name": "แม่ชีเอเลนอร์",
                "role": "เจ้าของร้านสมุนไพร",
                "secret": "เห็นเงาเสื้อคลุมแดงตีสี่",
            },
        },
        "npc_relationships": {"sister_eleanor": 20},
        "dynamic_world_events": {
            "ev_1": {"title": "ประกาศถูกฉีก", "rumor_text": "ชายถุงมือดำฉีกประกาศกลางดึก"},
        },
        "quest_log": {"main": [], "side": []},
        "combat_state": None,
    }


class TestCampaignChronicleCodex(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.player = _make_player()
        self.world = _make_world(num_turns=10)
        session_store.set_session("STAR", self.player, self.world)
        self._p_sw = patch("state_manager.save_world")
        self._p_sw.start()

    def tearDown(self):
        self._p_sw.stop()
        session_store.clear_session()

    def test_chronicle_compaction_and_prompt_bound_over_120_turns(self):
        for i in range(15):
            state_manager.append_chronicle_chapter(
                self.world,
                summary=f"สรุปบทที่ {i+1}: เดินทางสืบคดีโจรเสื้อคลุมแดงและทำข้อตกลง 50/50 กับเอลาร่า",
                key_facts=[f"ข้อเท็จจริงสำคัญที่ {i+1}"],
                turn_start=i * 8 + 1,
                turn_end=(i + 1) * 8,
                end_index=min(len(self.world["narrative_log"]), (i + 1) * 2),
            )
            if state_manager.should_compact_chapters(self.world):
                state_manager.apply_compacted_grand_summary(
                    self.world,
                    f"สรุปหลักสะสมจนถึงบทที่ {i+1}: STAR และเอลาร่าสืบเงาเสื้อคลุมแดง",
                    state_manager.COMPACT_BATCH_SIZE,
                )

        chron = self.world["campaign_chronicle"]
        self.assertLessEqual(len(chron["chapters"]), state_manager.MAX_UNCOMPACTED_CHAPTERS)
        self.assertIn("สรุปหลักสะสม", chron["grand_summary"])

        block = state_manager.build_chronicle_prompt_block(self.world, max_chars=1800)
        self.assertLessEqual(len(block), 1800)
        self.assertIn("[สรุประยะยาว]", block)
        self.assertIn("ข้อเท็จจริงสำคัญที่ 15", block)

    def test_tier3_and_ooc_inject_chronicle_memory(self):
        state_manager.append_chronicle_chapter(
            self.world,
            summary="ตกลงแบ่งรายได้กับเอลาร่า 50/50 และพบเบาะแสจากแม่ชีเอเลนอร์",
            key_facts=["ดีล 50/50 กับเอลาร่า", "คนร้ายปีนกำแพงร้านสมุนไพรตอนตีสี่"],
            turn_start=1,
            turn_end=8,
            end_index=16,
        )
        tiers = llm_handler.build_system_prompt_tiers(self.player, self.world)
        self.assertIn("ดีล 50/50 กับเอลาร่า", tiers[3])

        captured = {}
        def _fake_groq(messages, model=None, temperature=0.7, response_json=False, api_key=None, bypass_state=False):
            captured["sys"] = messages[0]["content"]
            return "คำใบ้พร้อมความจำ", {"engine": "groq"}

        with (
            patch.object(llm_handler, "get_active_engine", return_value="groq"),
            patch.object(llm_handler, "load_llm_preferences", return_value={"auto_failover": False, "failover_order": ["groq"]}),
            patch.object(llm_handler, "get_groq_api_key", return_value="gsk-test"),
            patch.object(llm_handler, "load_groq_config", return_value={"model": "groq-test"}),
            patch.object(llm_handler, "call_groq_api", autospec=True, side_effect=_fake_groq),
        ):
            llm_handler.ask_dm_out_of_character("จำได้ไหมดีลกับเอลาร่าเท่าไร", self.player, self.world)
        self.assertIn("ดีล 50/50 กับเอลาร่า", captured["sys"])

    def test_summarize_endpoint_and_502_on_error(self):
        fake_json = json.dumps({
            "summary": "STAR คุยกับแม่ชีเอเลนอร์เรื่องชายเสื้อคลุมแดงที่ปีนกำแพงตอนตีสี่",
            "key_facts": ["ชายเสื้อคลุมแดงปีนกำแพงตอนตีสี่", "ดีล 50/50 กับเอลาร่า"],
        }, ensure_ascii=False)
        with (
            patch.object(llm_handler, "get_active_engine", return_value="groq"),
            patch.object(llm_handler, "load_llm_preferences", return_value={"auto_failover": False, "failover_order": ["groq"]}),
            patch.object(llm_handler, "get_groq_api_key", return_value="gsk-test"),
            patch.object(llm_handler, "load_groq_config", return_value={"model": "groq-test"}),
            patch.object(llm_handler, "call_groq_api", autospec=True, return_value=(fake_json, {"engine": "groq"})),
        ):
            r = self.client.post("/api/chronicle/summarize")
        self.assertEqual(r.status_code, 200, r.text)
        codex = r.json()["state"]["drawer_codex"]
        self.assertEqual(len(codex["chapters"]), 1)
        self.assertEqual(codex["unsummarized_turns"], 0)
        self.assertIn("แม่ชีเอเลนอร์", self.world["session_recap"])

        # Add 1 more turn and verify LLM error surfaces 502 cleanly
        self.world["narrative_log"].append({"role": "user", "content": "เดินต่อ"})
        with patch("api.llm_service.summarize_api_campaign_chapter", side_effect=RuntimeError("HTTP 429 limit")):
            r_err = self.client.post("/api/chronicle/summarize")
        self.assertEqual(r_err.status_code, 502)

    def test_serialize_drawer_codex_gates_secrets_properly(self):
        dto = serialize_drawer_codex(self.world)
        by_id = {n.id: n for n in dto.known_npcs}
        # Elara approval 60 < 65 -> secret locked
        self.assertFalse(by_id["elara_vane"].secret_unlocked)
        self.assertIsNone(by_id["elara_vane"].secret)
        # Eleanor attitude 20 >= 15 -> secret unlocked
        self.assertTrue(by_id["sister_eleanor"].secret_unlocked)
        self.assertEqual(by_id["sister_eleanor"].secret, "เห็นเงาเสื้อคลุมแดงตีสี่")
        self.assertEqual(len(dto.world_clues), 1)


if __name__ == "__main__":
    unittest.main()
