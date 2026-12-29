import unittest
import runpy
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import state_manager as sm
from api.session_store import session_store
from api.main import app


fixtures = runpy.run_path(str(Path(__file__).with_name("test_companion_class_skills_combat.py")))


class TravelTradeTests(unittest.TestCase):
    def setUp(self):
        self.w = fixtures["_make_world"]()
        self.p = fixtures["_make_player"]()
        self.w.update(current_location="town_riverside", game_time=dict(day=1,period="morning",steps_since_period_start=0))
        self.client = TestClient(app)
        session_store.set_session("SkillLead",self.p,self.w)
        self.addCleanup(session_store.clear_session)
        self.enterContext(patch.object(sm,"save_character"))
        self.enterContext(patch.object(sm,"save_world"))



    def test_pending_actions(self):
        for flag in ("pending_check", "pending_state_extraction", "pending_narration"):
            self.w[flag] = {"user_input": "test"}
            for path in ("rest/long", "rest/short", "rest/forage", "town/shops/general_store/buy",
                         "town/shops/general_store/sell", "travel/move"):
                response = self.client.post("/api/" + path, json={"item_id":"trail_rations", "direction":"north"})
                self.assertEqual(response.status_code, 409, (flag, path))
            self.assertFalse(self.client.get("/api/town").json()["accessible"])
            self.assertFalse(self.client.get("/api/rest/preview").json()["short_rest"]["available"])
            self.assertFalse(self.client.get("/api/travel").json()["can_travel"])
            self.w.pop(flag)
        self.assertEqual(self.w["game_time"]["day"],1)

    def test_copper(self):
        self.w["weather"] = "storm"
        self.p.update(inventory=[], gold=10, currency=dict(gp=10,sp=0,cp=0))
        for action, expected in (("buy",989),("sell",994)):
            res = self.client.post("/api/town/shops/general_store/"+action, json={"item_id":"wild_vegetables"})
            self.assertEqual(res.status_code,200)
            self.assertEqual(sm.get_total_copper(self.p),expected)
        self.assertEqual(sm.get_item_price_breakdown({"price_sp": 10},1.1)["total_cp"],110)

    def test_meal_warning(self):
        self.p["inventory"] = [dict(item_id="rations", quantity=1)]
        def exit_info():
            return next(e for e in self.client.get("/api/travel").json()["exits"] if e["room_id"]=="forest_edge")
        self.assertFalse(exit_info()["meal_note"])
        self.w["game_time"]["steps_since_period_start"] = 3
        self.w["cleared_rooms"] = ["forest_edge"]
        info = exit_info()
        self.assertTrue(info["requires_confirm"])
        self.assertIn("อ่อนล้า",info["meal_note"])
        self.p["inventory"].append(dict(item_id="hearty_stew",quantity=1))
        self.assertIn("สตูว์",exit_info()["meal_note"])
        self.p["inventory"].pop()
        r = self.client.post("/api/travel/move", json={"direction":info["direction"]})
        self.assertEqual(r.status_code,200)
        self.assertIn("exhausted",self.p["active_conditions"])
        self.assertFalse(self.p["inventory"])

    def test_unsellable_item_stays_in_inventory(self):
        item = dict(item_id="old_scrap", name="Scrap", quantity=1, value_gold=0)
        self.p["inventory"] = [item]
        res = self.client.post("/api/town/shops/general_store/sell", json={"item_id":"old_scrap"})
        self.assertEqual(res.status_code, 400)
        self.assertEqual(self.p["inventory"], [item])
        self.assertNotIn("shop_stock",self.w)

    def test_town_arrival_free(self):
        self.w.update(current_location="forest_edge", cleared_rooms=["forest_edge"])
        self.w["game_time"]["steps_since_period_start"] = 3
        self.p["inventory"] = [dict(item_id="rations", quantity=2)]
        exits = self.client.get("/api/travel").json()["exits"]
        home = next(e for e in exits if e["room_id"]=="town_riverside")
        self.assertFalse(home["meal_note"])
        self.assertFalse(home["requires_confirm"])
        response = self.client.post("/api/travel/move",json={"direction":home["direction"]})
        self.assertEqual(response.status_code,200)
        self.assertEqual(self.p["inventory"][0]["quantity"],2)
