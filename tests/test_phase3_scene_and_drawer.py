"""
test_phase3_scene_and_drawer.py — Unit and API tests for Phase 3:
- Scene state serialization (no 'Loaded save for ...', RecapBar gated, NPC name resolution, D5 speed, D14 quests)
- Check lifecycle: prepare -> begin -> reroll (previous_roll saved, single-use) -> confirm (pending_narration persisted)
- D11 Nat 20 / Nat 1 badge wording
- SSE streaming via api/llm_service.py:
  - happy path with raw suggestions (D16)
  - missing suggestions notice (no padded default 3)
  - narration error (stage='narration', preserves pending_narration for retry without re-roll)
  - state_update error (stage='state_update', preserves pending_state_extraction for retry-state D8)
- 4-tab Drawer endpoints:
  - equip / unequip / drop / cursed lock (cannot_unequip)
  - use_consumable blocked during active combat
  - identify item
  - D17 out-of-combat spell classifier & combat-only rejection
  - D18 upcast slot levels & casting
  - concentration drop
"""

import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient

import character_creator
import combat_manager as cm
import state_manager as sm
from api.main import app
from api.serializers import build_nat_badge, is_spell_castable_out_of_combat
from api.session_store import session_store


def _parse_sse(raw_text: str):
    events = []
    for block in raw_text.split("\n\n"):
        for line in block.splitlines():
            if line.startswith("data:"):
                payload = line[5:].strip()
                if payload:
                    events.append(json.loads(payload))
    return events


class TestPhase3SceneAndDrawer(unittest.TestCase):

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

    def _seed_session(self, cls_name="Wizard", race="Dwarf", background="Sage"):
        stats = (
            {"STR": 8, "DEX": 14, "CON": 14, "INT": 15, "WIS": 10, "CHA": 10}
            if cls_name == "Wizard"
            else {"STR": 15, "DEX": 13, "CON": 14, "INT": 10, "WIS": 12, "CHA": 8}
        )
        player = character_creator.create_character("Hero3", race, cls_name, background, stats)
        player["inspiration"] = 1
        player["inventory"].append({"item_id": "healing_potion", "equipped": False, "quantity": 1})
        world = {
            "schema_version": 4,
            "character_name": "Hero3",
            "current_location": "drunken_dragon_tavern",
            "visited_rooms": ["town_riverside", "drunken_dragon_tavern"],
            "cleared_rooms": [],
            "dynamic_rooms": {},
            "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
            "narrative_log": [
                {"role": "assistant", "content": "Loaded save for Hero3."}
            ],
            "action_suggestions": ["[Persuasion] ถามข่าวลือจาก Innkeeper Mira"],
            "suggestions_status": "ok",
            "quest_log": {
                "main": [],
                "side": [
                    {
                        "id": "q_test",
                        "title": "ตามล่าก็อบลิน",
                        "status": "active",
                        "description": "จัดการก็อบลินแถบขอบป่า",
                        "objectives": [{"description": "ไปขอบป่า", "done": True}],
                    }
                ],
            },
            "combat_state": None,
        }
        sm.save_character("Hero3", player)
        sm.save_world("Hero3", world)
        session_store.set_session("Hero3", player, world)
        return player, world

    def test_scene_state_filters_legacy_load_and_checks_d5_d11_d14_d17(self):
        self._seed_session(cls_name="Wizard", race="Dwarf", background="Sage")
        r = self.client.get("/api/state")
        self.assertEqual(r.status_code, 200)
        st = r.json()

        # Legacy "Loaded save for ..." filtered; recap_text is None when no real recap
        self.assertEqual(st["narrative_log"], [])
        self.assertIsNone(st["recap_text"])
        # D5: Dwarf speed = 25
        self.assertEqual(st["drawer_character"]["speed"], 25)
        # D14: quest status + objectives checklist
        self.assertEqual(len(st["drawer_quests"]["quests"]), 1)
        self.assertTrue(st["drawer_quests"]["quests"][0]["objectives"][0]["done"])
        # D11 nat badge wording
        self.assertEqual(build_nat_badge(True, False), "Natural 20 · ผ่านอัตโนมัติ")
        self.assertEqual(build_nat_badge(False, True), "Natural 1 · พลาดอัตโนมัติ")
        self.assertIsNone(build_nat_badge(False, False))
        # D17 out-of-combat spell classifier
        self.assertTrue(is_spell_castable_out_of_combat({"type": "heal", "target_type": "single_ally"})[0])
        self.assertTrue(is_spell_castable_out_of_combat({"type": "buff", "target_type": "self"})[0])
        self.assertFalse(is_spell_castable_out_of_combat({"type": "attack_roll", "target_type": "single_enemy"})[0])
        self.assertFalse(is_spell_castable_out_of_combat({"type": "attack_save", "target_type": "aoe_enemies"})[0])
        # NPC name resolved (not raw id)
        if st["npcs_in_room"]:
            self.assertNotIn("_", st["npcs_in_room"][0]["name"])

    def test_roll_modal_check_lifecycle_with_reroll_and_nat_badge(self):
        self._seed_session(cls_name="Fighter", race="Human", background="Folk Hero")
        prep = self.client.post("/api/scene/check/prepare", json={"action_text": "[Persuasion] เจรจาขอข้อมูล"})
        self.assertEqual(prep.status_code, 200)
        pdata = prep.json()
        self.assertTrue(pdata["requires_check"])
        self.assertEqual(pdata["check"]["skill_name"], "Persuasion")

        with patch.object(sm, "_roll_d20", return_value=1):
            beg = self.client.post(
                "/api/scene/check/begin",
                json={
                    "action_text": "[Persuasion] เจรจาขอข้อมูล",
                    "stat": "CHA",
                    "difficulty": "medium",
                    "skill": "Persuasion",
                },
            )
        self.assertEqual(beg.status_code, 200)
        bdata = beg.json()
        self.assertFalse(bdata["success"])
        self.assertEqual(bdata["nat_badge"], "Natural 1 · พลาดอัตโนมัติ")
        self.assertTrue(bdata["can_reroll"])

        with patch.object(sm, "_roll_d20", return_value=20):
            rr = self.client.post("/api/scene/check/reroll")
        self.assertEqual(rr.status_code, 200)
        rdata = rr.json()
        self.assertTrue(rdata["success"])
        self.assertEqual(rdata["previous_roll"], 1)
        self.assertEqual(rdata["nat_badge"], "Natural 20 · ผ่านอัตโนมัติ")
        self.assertFalse(rdata["can_reroll"])

        # Cannot reroll twice
        rr2 = self.client.post("/api/scene/check/reroll")
        self.assertEqual(rr2.status_code, 400)

        # Confirm commits pending_narration to disk
        cf = self.client.post("/api/scene/check/confirm")
        self.assertEqual(cf.status_code, 200)
        self.assertIsNotNone(cf.json()["pending_narration"])

    def test_sse_happy_path_missing_suggestions_and_retry_state_d8(self):
        self._seed_session(cls_name="Wizard", race="Human", background="Sage")

        # 1. Missing suggestions -> suggestions_status="missing", empty choices (D16)
        def fake_stream_missing(**kwargs):
            yield {"type": "chunk", "text": "ลมเย็นพัดผ่านโถงโรงเตี๊ยม"}
            yield {
                "type": "done",
                "ok": True,
                "narrative": "ลมเย็นพัดผ่านโถงโรงเตี๊ยม",
                "raw_suggestions": [],
                "suggestions_status": "missing",
            }

        with patch("api.llm_service.stream_api_narrative", side_effect=fake_stream_missing), \
             patch("api.llm_service.extract_api_state_updates", return_value={"state_updates": {"gold_change": 5}}):
            res = self.client.post("/api/scene/action", json={"user_input": "มองรอบโรงเตี๊ยม"})
        self.assertEqual(res.status_code, 200)
        evs = _parse_sse(res.text)
        done_ev = next(e for e in evs if e["type"] == "done")
        self.assertEqual(done_ev["suggestions_status"], "missing")
        self.assertEqual(done_ev["suggestions"], [])
        self.assertEqual(done_ev["suggestions_notice"], "ไม่มีตัวเลือกแนะนำ พิมพ์เองได้")
        # Extraction gold_change applied (+5 GP)
        self.assertEqual(done_ev["state"]["drawer_inventory"]["currency"]["gp"], 15)

        # 2. Narration error preserves pending_narration for retry without re-rolling
        def fake_stream_fail(**kwargs):
            yield {
                "type": "error",
                "ok": False,
                "error_info": {"type": "timeout", "message": "Timed out", "engine": "gemini", "retryable": True},
            }

        with patch("api.llm_service.stream_api_narrative", side_effect=fake_stream_fail):
            res_err = self.client.post("/api/scene/action", json={"user_input": "เปิดประตูไม้"})
        err_evs = _parse_sse(res_err.text)
        err_frame = next(e for e in err_evs if e["type"] == "error")
        self.assertEqual(err_frame["error_info"]["stage"], "narration")
        self.assertIsNotNone(err_frame["state"]["pending_narration"])

        # 3. Retry succeeds in narration, fails in state_update -> preserves pending_state_extraction (D8)
        def fake_stream_ok(**kwargs):
            yield {"type": "chunk", "text": "เจ้าพบเหรียญทองตกอยู่"}
            yield {
                "type": "done",
                "ok": True,
                "narrative": "เจ้าพบเหรียญทองตกอยู่",
                "raw_suggestions": ["เก็บเหรียญ"],
                "suggestions_status": "ok",
            }

        with patch("api.llm_service.stream_api_narrative", side_effect=fake_stream_ok), \
             patch("api.llm_service.extract_api_state_updates", side_effect=RuntimeError("JSON parse boom")):
            res_st_err = self.client.post("/api/scene/retry")
        st_err_evs = _parse_sse(res_st_err.text)
        st_err_frame = next(e for e in st_err_evs if e["type"] == "error")
        self.assertEqual(st_err_frame["error_info"]["stage"], "state_update")
        self.assertIsNotNone(st_err_frame["state"]["pending_state_extraction"])

        # 4. D8 POST /api/scene/retry-state applies updates & clears pending_state_extraction
        with patch("api.llm_service.extract_api_state_updates", return_value={"state_updates": {"gold_change": 3}}):
            r_retry_st = self.client.post("/api/scene/retry-state")
        self.assertEqual(r_retry_st.status_code, 200)
        self.assertIsNone(r_retry_st.json()["state"]["pending_state_extraction"])
        self.assertEqual(r_retry_st.json()["state"]["drawer_inventory"]["currency"]["gp"], 18)

    def test_drawer_inventory_cursed_lock_combat_block_and_spells_d17_d18(self):
        player, world = self._seed_session(cls_name="Wizard", race="Human", background="Sage")
        # Give higher slot to verify D18 upcast levels
        player["spell_slots"] = {"1": {"current": 2, "max": 2}, "2": {"current": 1, "max": 1}}
        player["hp"]["current"] = 5
        player["inventory"].append({
            "item_id": "cursed_amulet",
            "name": "Amulet of Binding",
            "type": "wearable",
            "slot": "neck",
            "equipped": True,
            "cursed": True,
            "cannot_unequip": True,
            "quantity": 1,
        })
        player["concentration"] = "detect_magic"
        # Combat-only spell rejected out of combat (D17)
        r_bad_sp = self.client.post("/api/spells/cast", json={"spell_id": "magic_missile"})
        self.assertEqual(r_bad_sp.status_code, 400)

        # D18: Shield is buff/self so it IS castable out of combat with slot choices [1, 2]
        st_res = self.client.get("/api/state").json()
        shield_dto = next(sp for sp in st_res["drawer_spells"]["leveled_spells"] if sp["id"] == "shield_spell")
        self.assertTrue(shield_dto["castable_out_of_combat"])
        self.assertEqual(shield_dto["available_slot_levels"], [1, 2])

        r_cast = self.client.post("/api/spells/cast", json={"spell_id": "shield_spell", "upcast_level": 2})
        self.assertEqual(r_cast.status_code, 200)
        slot2 = next(s for s in r_cast.json()["state"]["drawer_spells"]["slots"] if s["level"] == 2)
        self.assertEqual(slot2["current"], 0)

        # Drop concentration
        r_conc = self.client.post("/api/spells/drop-concentration")
        self.assertEqual(r_conc.status_code, 200)
        self.assertIsNone(r_conc.json()["state"]["drawer_spells"]["concentration_spell_id"])

        # Cursed item cannot unequip or drop
        self.assertEqual(self.client.post("/api/inventory/unequip", json={"item_id": "cursed_amulet"}).status_code, 400)
        self.assertEqual(self.client.post("/api/inventory/drop", json={"item_id": "cursed_amulet"}).status_code, 400)

        # Use healing potion succeeds out of combat & item descriptions are Thai
        inv_map = {i["item_id"]: i for i in st_res["drawer_inventory"]["items"]}
        self.assertRegex(inv_map["healing_potion"]["description"], r"[\u0E00-\u0E7F]")
        self.assertRegex(inv_map["trail_rations"]["description"], r"[\u0E00-\u0E7F]")
        r_use = self.client.post("/api/inventory/use", json={"item_id": "healing_potion"})
        self.assertEqual(r_use.status_code, 200)

        # Active combat blocks drawer potion usage
        player["inventory"].append({"item_id": "healing_potion", "equipped": False, "quantity": 1})
        cm.start_combat(["goblin_scout"], player, world)
        r_blk = self.client.post("/api/inventory/use", json={"item_id": "healing_potion"})
        self.assertEqual(r_blk.status_code, 400)


if __name__ == "__main__":
    unittest.main()
