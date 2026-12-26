"""
test_phase6_prison_levelup_api.py — Unit and API tests for Phase 6:
- Prison / Captivity (D9):
  - crime_cell: is_captive=True, can_pay_bounty=False, POST /api/prison/pay-bounty returns 400
  - serve_prison_time: frees player, forfeits stolen items, returns normal items
  - lockpick: d20=20 succeeds and recovers all items + moves to forest_edge; d20=1 fails and adds +1 day
  - combat_captive: DEX DC 15 fail with Inspiration > 0 sets pending_escape_reroll; reroll spends Inspiration & frees player
  - wanted_guards: pay_bounty succeeds when affordable; failed guard_persuade imprisons player
- Level Up (D4):
  - GET /api/levelup returns 6 BG3_FEATS and 6 stats
  - POST /api/levelup/apply applies ASI (+1/+1), rejects ASI exceeding 20, applies tough feat (+HP max)
- Frontend cleanup:
  - /shell-preview and ShellLoadedPlaceholder removed from frontend/src/App.tsx
"""

import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient

import character_creator
import paths
import state_manager as sm
from api.main import app
from api.session_store import session_store


class TestPhase6PrisonLevelUpAPI(unittest.TestCase):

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

    def _seed(self, name="Hero6", location="town_riverside", gp=100, stats=None):
        st = stats or {"STR": 15, "DEX": 14, "CON": 14, "INT": 10, "WIS": 12, "CHA": 10}
        player = character_creator.create_character(name, "Human", "Fighter", "Soldier", st)
        player["currency"] = {"gp": gp, "sp": 0, "cp": 0}
        player["gold"] = gp
        world = {
            "current_location": location,
            "visited_rooms": [location],
            "cleared_rooms": [],
            "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
            "narrative_log": [],
            "action_suggestions": [],
            "suggestions_status": "missing",
        }
        sm.save_character(name, player)
        sm.save_world(name, world)
        session_store.set_session(name, player, world)
        return player, world

    def test_crime_cell_blocks_pay_bounty_and_serves_sentence(self):
        player, world = self._seed()
        player["is_wanted"] = True
        player["bounty"] = 30
        player["inventory"].append({"item_id": "rope", "name": "Rope", "quantity": 1, "stolen": False})
        player["inventory"].append({"item_id": "ruby", "name": "Stolen Ruby", "quantity": 1, "stolen": True})
        sm.imprison_player(player, world_state=world, prison_days=2)
        sm.save_character("Hero6", player)
        sm.save_world("Hero6", world)
        session_store.set_session("Hero6", player, world)

        r = self.client.get("/api/prison")
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["mode"], "crime_cell")
        self.assertTrue(data["session"]["context_flags"]["is_captive"])
        self.assertFalse(data["can_pay_bounty"])
        self.assertTrue(data["has_stolen_items"])
        self.assertEqual(data["prison_days_left"], 2)

        # D9: Paying bounty inside the cell MUST be blocked
        rb = self.client.post("/api/prison/pay-bounty")
        self.assertEqual(rb.status_code, 400)

        # Serve sentence: returns non-stolen, forfeits stolen, frees player
        rs = self.client.post("/api/prison/serve")
        self.assertEqual(rs.status_code, 200)
        body = rs.json()
        self.assertTrue(body["freed"])
        self.assertEqual(body["prison"]["mode"], "none")
        self.assertFalse(body["state"]["session"]["context_flags"]["is_captive"])

        _, p_after, w_after = session_store.get_session()
        inv_ids = [it.get("item_id") for it in p_after.get("inventory", [])]
        self.assertIn("rope", inv_ids)
        self.assertNotIn("ruby", inv_ids)
        self.assertEqual(w_after["current_location"], "town_riverside")

    def test_lockpick_escape_fail_and_success(self):
        player, world = self._seed()
        player["bounty"] = 20
        player["inventory"].append({"item_id": "ruby", "name": "Stolen Ruby", "quantity": 1, "stolen": True})
        sm.imprison_player(player, world_state=world, prison_days=2)
        sm.save_character("Hero6", player)
        sm.save_world("Hero6", world)
        session_store.set_session("Hero6", player, world)

        # Fail lockpick (d20 = 1) -> adds +1 day
        with patch.object(sm, "_roll_d20", return_value=1):
            rf = self.client.post("/api/prison/lockpick")
        self.assertEqual(rf.status_code, 200)
        fb = rf.json()
        self.assertFalse(fb["freed"])
        self.assertIsNotNone(fb["roll"])
        self.assertEqual(fb["roll"]["dc"], 14)
        self.assertEqual(fb["prison"]["prison_days_left"], 3)

        # Succeed both rolls (d20 = 20) -> freed & ALL items (including stolen) recovered + forest_edge
        with patch.object(sm, "_roll_d20", return_value=20):
            rs = self.client.post("/api/prison/lockpick")
        self.assertEqual(rs.status_code, 200)
        sb = rs.json()
        self.assertTrue(sb["freed"])
        self.assertEqual(sb["prison"]["mode"], "none")

        _, p_after, w_after = session_store.get_session()
        inv_ids = [it.get("item_id") for it in p_after.get("inventory", [])]
        self.assertIn("ruby", inv_ids)
        self.assertEqual(w_after["current_location"], "forest_edge")

    def test_combat_captive_escape_and_inspiration_reroll(self):
        player, world = self._seed(location="forest_edge")
        player["status"] = "captive"
        player["captivity_reason"] = "combat"
        player["inspiration"] = 2
        sm.save_character("Hero6", player)
        sm.save_world("Hero6", world)
        session_store.set_session("Hero6", player, world)

        r0 = self.client.get("/api/prison")
        self.assertEqual(r0.status_code, 200)
        self.assertEqual(r0.json()["mode"], "combat_captive")

        # Fail initial escape check (d20=1) -> pending_escape_reroll created
        with patch.object(sm, "_roll_d20", return_value=1):
            rf = self.client.post("/api/prison/escape")
        self.assertEqual(rf.status_code, 200)
        fb = rf.json()
        self.assertFalse(fb["freed"])
        self.assertIsNotNone(fb["prison"]["pending_escape_reroll"])

        # Reroll using Heroic Inspiration (d20=20) -> freed & inspiration spent
        with patch.object(sm, "_roll_d20", return_value=20):
            rr = self.client.post("/api/prison/escape/reroll")
        self.assertEqual(rr.status_code, 200)
        rb = rr.json()
        self.assertTrue(rb["freed"])
        self.assertEqual(rb["prison"]["mode"], "none")
        self.assertEqual(rb["prison"]["inspiration_current"], 1)

    def test_wanted_guards_pay_bounty_and_failed_persuade_imprisons(self):
        player, world = self._seed(gp=80)
        player["is_wanted"] = True
        player["bounty"] = 25
        sm.save_character("Hero6", player)
        sm.save_world("Hero6", world)
        session_store.set_session("Hero6", player, world)

        r0 = self.client.get("/api/prison")
        self.assertEqual(r0.json()["mode"], "wanted_guards")
        self.assertTrue(r0.json()["can_pay_bounty"])
        self.assertTrue(r0.json()["can_afford_bounty"])

        # Pay bounty succeeds
        rp = self.client.post("/api/prison/pay-bounty")
        self.assertEqual(rp.status_code, 200)
        self.assertTrue(rp.json()["freed"])
        self.assertEqual(rp.json()["prison"]["mode"], "none")

        # Re-want and fail guard persuasion -> imprisoned
        _, p_cur, w_cur = session_store.get_session()
        p_cur["is_wanted"] = True
        p_cur["bounty"] = 20
        sm.save_character("Hero6", p_cur)
        sm.save_world("Hero6", w_cur)
        session_store.set_session("Hero6", p_cur, w_cur)

        with patch.object(sm, "_roll_d20", return_value=1):
            r_fail = self.client.post("/api/prison/guard-persuade")
        self.assertEqual(r_fail.status_code, 200)
        self.assertTrue(r_fail.json()["imprisoned"])
        self.assertEqual(r_fail.json()["prison"]["mode"], "crime_cell")
        self.assertFalse(r_fail.json()["prison"]["can_pay_bounty"])

    def test_levelup_asi_cap_20_and_tough_feat(self):
        player, world = self._seed()
        player["stats"] = {"STR": 19, "DEX": 14, "CON": 14, "INT": 10, "WIS": 12, "CHA": 10}
        player["level"] = 4
        player["pending_level_up_choices"] = 2
        hp_max_before = player["hp"]["max"]
        sm.save_character("Hero6", player)
        sm.save_world("Hero6", world)
        session_store.set_session("Hero6", player, world)

        rg = self.client.get("/api/levelup")
        self.assertEqual(rg.status_code, 200)
        g = rg.json()
        self.assertEqual(len(g["stats"]), 6)
        self.assertEqual(len(g["feats"]), 12)
        self.assertEqual(g["pending_choices"], 2)

        # Reject ASI +2 on STR=19 (would exceed 20)
        r_bad = self.client.post("/api/levelup/apply", json={"choice_type": "asi", "stat_1": "STR"})
        self.assertEqual(r_bad.status_code, 400)

        # Valid ASI +1 STR / +1 DEX
        r_asi = self.client.post(
            "/api/levelup/apply",
            json={"choice_type": "asi", "stat_1": "STR", "stat_2": "DEX"},
        )
        self.assertEqual(r_asi.status_code, 200)
        self.assertEqual(r_asi.json()["levelup"]["pending_choices"], 1)
        str_row = next(s for s in r_asi.json()["levelup"]["stats"] if s["stat"] == "STR")
        dex_row = next(s for s in r_asi.json()["levelup"]["stats"] if s["stat"] == "DEX")
        self.assertEqual(str_row["current"], 20)
        self.assertEqual(dex_row["current"], 15)

        # Apply Tough feat (+2 * level = +8 HP max at Lv.4)
        r_feat = self.client.post(
            "/api/levelup/apply",
            json={"choice_type": "feat", "feat_id": "tough"},
        )
        self.assertEqual(r_feat.status_code, 200)
        self.assertEqual(r_feat.json()["levelup"]["pending_choices"], 0)
        self.assertEqual(r_feat.json()["levelup"]["hp_max"], hp_max_before + 8)
        self.assertIn("tough", r_feat.json()["levelup"]["owned_feats"])

    def test_frontend_shell_preview_removed(self):
        app_tsx_path = os.path.join(paths.BASE_DIR, "frontend", "src", "App.tsx")
        with open(app_tsx_path, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertNotIn("/shell-preview", content)
        self.assertNotIn("ShellLoadedPlaceholder", content)
        self.assertIn("/prison", content)


if __name__ == "__main__":
    unittest.main()
