"""
test_phase5_full_pages_api.py — Unit and API tests for Phase 5 full pages:
- NPC detail (D2 signed attitude, secret threshold 15, separate companion approval) & Pickpocket (D10)
- Town shops (buy/sell/shortage, blocked outside town/in combat) & Notice Board (D12 mediation button, D13 rumor no reward)
- Travel (exits, requires_confirm on uncleared, move advances time, blocked in combat)
- Rest preview (D3 deterministic time, ambush % 0 in town vs 15/25 outside, no spell slots wording when !has_spells, long_rest recommended flag)
- Rest short/long & ambush combat trigger
- Settings LLM (never returns raw API key!) & Debug Check (D11 nat badge)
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
from api.main import app
from api.session_store import session_store


class TestPhase5FullPagesAPI(unittest.TestCase):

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

    def _seed(self, location="town_riverside", cls_name="Fighter"):
        stats = {"STR": 15, "DEX": 14, "CON": 14, "INT": 10, "WIS": 12, "CHA": 10}
        player = character_creator.create_character("Hero5", "Human", cls_name, "Soldier", stats)
        player["currency"] = {"gp": 100, "sp": 0, "cp": 0}
        player["gold"] = 100
        player["inventory"].append({"item_id": "rope", "equipped": False, "quantity": 1})
        world = {
            "schema_version": 4,
            "character_name": "Hero5",
            "current_location": location,
            "visited_rooms": [location],
            "cleared_rooms": [],
            "collected_loot": [],
            "dynamic_rooms": {},
            "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
            "quest_log": {"main": [], "side": []},
            "party": {"companions": [], "former_companions": []},
            "narrative_log": [],
            "npc_relationships": {},
            "combat_state": None,
        }
        sm.save_character("Hero5", player)
        sm.save_world("Hero5", world)
        session_store.set_session("Hero5", player, world)
        return player, world

    def test_npc_detail_d2_and_pickpocket_d10(self):
        player, world = self._seed("town_riverside")

        # Initial attitude +0, secret locked (0/15)
        r = self.client.get("/api/npcs/captain_valdis")
        self.assertEqual(r.status_code, 200)
        npc = r.json()["npc"]
        self.assertEqual(npc["attitude"], 0)
        self.assertEqual(npc["attitude_text"], "ความสัมพันธ์ +0")
        self.assertEqual(npc["secret_threshold"], 15)
        self.assertEqual(npc["secret_progress"], 0)
        self.assertFalse(npc["secret_unlocked"])
        self.assertIsNone(npc["secret_text"])
        self.assertTrue(npc["can_pickpocket"])

        # Raise attitude to 15 -> secret unlocks
        world["npc_relationships"]["captain_valdis"] = 15
        r2 = self.client.get("/api/npcs/captain_valdis")
        self.assertTrue(r2.json()["npc"]["secret_unlocked"])
        self.assertTrue(bool(r2.json()["npc"]["secret_text"]))

        # Pickpocket fail -> adds bounty, returns D10 roll card
        with patch.object(sm, "_roll_d20", return_value=2):
            rp = self.client.post("/api/npcs/captain_valdis/pickpocket", json={"item_id": "gold"})
        self.assertEqual(rp.status_code, 200)
        body = rp.json()
        self.assertFalse(body["success"])
        self.assertEqual(body["roll"], 2)
        self.assertTrue(body["is_wanted"])
        self.assertGreater(body["bounty"], 0)

        # Pickpocket success
        with patch.object(sm, "_roll_d20", return_value=20):
            rp2 = self.client.post("/api/npcs/captain_valdis/pickpocket", json={"item_id": "gold"})
        self.assertEqual(rp2.status_code, 200)
        self.assertTrue(rp2.json()["success"])
        self.assertTrue(rp2.json()["critical"])
        self.assertEqual(player["currency"]["gp"], 125)

    def test_town_shops_and_notice_board_d12_d13(self):
        player, world = self._seed("town_riverside")

        r = self.client.get("/api/town")
        self.assertEqual(r.status_code, 200)
        town = r.json()
        self.assertTrue(town["accessible"])
        self.assertGreaterEqual(len(town["shops"]), 1)
        self.assertTrue(town["has_notice_board"])

        # D12: Starts with 3 cards (bounty, delivery, rumor); mediation is NOT present yet
        types = [c["type"] for c in town["notice_board"]]
        self.assertEqual(sorted(types), ["bounty", "delivery", "rumor"])
        self.assertFalse(town["has_active_mediation"])

        # D13: Rumor card MUST have NO reward fields
        rumor = next(c for c in town["notice_board"] if c["type"] == "rumor")
        self.assertIsNone(rumor["reward_gold"])
        self.assertIsNone(rumor["reward_xp"])
        self.assertIsNone(rumor["reward_text"])

        # Buy item from general_store
        rb = self.client.post("/api/town/shops/general_store/buy", json={"item_id": "torch"})
        self.assertEqual(rb.status_code, 200)
        # Sell rope back to general_store
        rs = self.client.post("/api/town/shops/general_store/sell", json={"item_id": "rope"})
        self.assertEqual(rs.status_code, 200)

        # D12: Request mediation quest -> adds 4th mediation card (not auto-accepted)
        rm = self.client.post("/api/town/board/mediation")
        self.assertEqual(rm.status_code, 200)
        rm_town = rm.json()["town"]
        self.assertTrue(rm_town["has_active_mediation"])
        med = next(c for c in rm_town["notice_board"] if c["type"] == "mediation")
        self.assertTrue(med["can_accept"])

        # Accept mediation quest
        ra = self.client.post(f"/api/town/board/{med['id']}/accept")
        self.assertEqual(ra.status_code, 200)
        self.assertTrue(any(q["id"] == med["id"] for q in world["quest_log"]["side"]))
        # Drawer quest card should include both Gold and XP reward from notice_board
        drawer_q = next(
            q for q in ra.json()["state"]["drawer_quests"]["quests"] if q["id"] == med["id"]
        )
        self.assertIn("45 G", drawer_q["reward_text"])
        self.assertIn("75 XP", drawer_q["reward_text"])

        # Outside town -> inaccessible & buy rejected
        world["current_location"] = "forest_edge"
        ro = self.client.get("/api/town")
        self.assertFalse(ro.json()["accessible"])
        r_bad = self.client.post("/api/town/shops/general_store/buy", json={"item_id": "torch"})
        self.assertEqual(r_bad.status_code, 400)

    def test_travel_exits_move_and_combat_lock(self):
        _, world = self._seed("town_riverside")
        world["action_suggestions"] = ["Old NPC suggestion"]
        world["suggestions_status"] = "ok"

        rt = self.client.get("/api/travel")
        self.assertEqual(rt.status_code, 200)
        exits = rt.json()["exits"]
        north = next(e for e in exits if e["direction"] == "north")
        self.assertEqual(north["room_id"], "forest_edge")
        self.assertTrue(north["requires_confirm"])

        rm = self.client.post("/api/travel/move", json={"direction": "north"})
        self.assertEqual(rm.status_code, 200)
        self.assertEqual(world["current_location"], "forest_edge")
        self.assertEqual(world["game_time"]["steps_since_period_start"], 1)
        # Moving clears stale suggestions from the previous room/NPC
        self.assertEqual(world["action_suggestions"], [])
        self.assertEqual(world["suggestions_status"], "missing")

        # Active combat locks travel
        cm.start_combat(["goblin_scout"], session_store.get_session()[1], world)
        r_lock = self.client.post("/api/travel/move", json={"direction": "south"})
        self.assertEqual(r_lock.status_code, 400)

    def test_rest_preview_d3_and_ambush(self):
        player, world = self._seed("town_riverside", cls_name="Fighter")

        # Full HP Fighter in town: 0% ambush, no spell slots wording, long rest NOT recommended
        rp = self.client.get("/api/rest/preview")
        self.assertEqual(rp.status_code, 200)
        prev = rp.json()
        self.assertEqual(prev["short_rest"]["ambush_risk_pct"], 0)
        self.assertEqual(prev["long_rest"]["ambush_risk_pct"], 0)
        self.assertFalse(prev["has_spells"])
        self.assertFalse(prev["long_rest"]["recommended"])
        self.assertFalse(any("สล็อตเวท" in e for e in prev["long_rest"]["effects_th"]))

        # Short rest advances time step +1
        rs = self.client.post("/api/rest/short")
        self.assertEqual(rs.status_code, 200)
        self.assertFalse(rs.json()["ambushed"])
        self.assertEqual(world["game_time"]["steps_since_period_start"], 1)

        # Wilderness uncleared: 15% short / 25% long ambush risk
        world["current_location"] = "forest_edge"
        rw = self.client.get("/api/rest/preview")
        self.assertEqual(rw.json()["short_rest"]["ambush_risk_pct"], 15)
        self.assertEqual(rw.json()["long_rest"]["ambush_risk_pct"], 25)

        # Trigger ambush on long rest
        with patch("api.routers.rest.random.random", return_value=0.01):
            ra = self.client.post("/api/rest/long")
        self.assertEqual(ra.status_code, 200)
        self.assertTrue(ra.json()["ambushed"])
        self.assertTrue(ra.json()["state"]["session"]["context_flags"]["is_combat_active"])

    def test_settings_hides_raw_api_key_and_debug_check(self):
        secret_key = "sk-test-super-secret-do-not-leak"
        with patch.object(llm_handler, "get_gemini_api_key", return_value=secret_key), \
             patch.object(llm_handler, "get_groq_api_key", return_value=None):
            r = self.client.get("/api/settings/llm")
        self.assertEqual(r.status_code, 200)
        raw_text = r.text
        self.assertNotIn(secret_key, raw_text)
        body = r.json()
        self.assertTrue(body["gemini_has_api_key"])
        self.assertFalse(body["groq_has_api_key"])

        # Debug check returns D11 nat badge on Nat 20
        self._seed("town_riverside")
        with patch.object(sm, "_roll_d20", return_value=20):
            rd = self.client.post("/api/debug/check", json={"stat": "STR", "difficulty": "medium"})
        self.assertEqual(rd.status_code, 200)
        self.assertTrue(rd.json()["critical"])
        self.assertEqual(rd.json()["nat_badge"], "Natural 20 · ผ่านอัตโนมัติ")


if __name__ == "__main__":
    unittest.main()
