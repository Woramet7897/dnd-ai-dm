import unittest
import runpy
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import state_manager as sm
from api.session_store import session_store
from api.main import app
from api.serializers import serialize_town_state

fixtures = runpy.run_path(str(Path(__file__).with_name("test_companion_class_skills_combat.py")))


class CampEconomyTests(unittest.TestCase):
    def setUp(self):
        self.w = fixtures["_make_world"]()
        self.p = fixtures["_make_player"]()
        self.w.update(current_location="town_riverside", game_time=dict(day=1,period="morning",steps_since_period_start=0))
        self.client = TestClient(app)
        session_store.set_session("SkillLead",self.p,self.w)
        self.addCleanup(session_store.clear_session)
        self.enterContext(patch.object(sm,"save_character"))
        self.enterContext(patch.object(sm,"save_world"))


    def test_stock_and_refill(self):
        self.p.update(currency=dict(gp=500, sp=0, cp=0), inventory=[])
        def buy():
            return sm.buy_item("trail_rations", "general_store", self.p, self.w)[0]
        for _ in range(10):
            self.assertTrue(buy())
        before = self.p["currency"].copy()
        self.assertFalse(buy())
        self.assertEqual(self.p["currency"], before)
        self.w["game_time"]["day"] += 1
        self.assertTrue(buy())

    def test_party_meal(self):
        self.w.update(current_location="forest_edge", party={"companions":[{},{}]})
        self.p["inventory"] = [dict(item_id=i, quantity=1) for i in ("rations","trail_rations")]
        self.assertTrue(sm.handle_period_change(self.w, self.p)[0])
        self.assertFalse(self.p["inventory"])

    def test_camp_actions(self):
        self.w.update(current_location="forest_edge", party={"companions":[]})
        self.p["inventory"] = []
        post = self.client.post
        self.assertEqual(post("/api/rest/forage").status_code, 200)
        self.assertEqual(post("/api/rest/forage").status_code, 400)
        self.assertEqual(post("/api/rest/short?watch_id=unknown").status_code, 400)
        self.assertEqual(post("/api/rest/cook?first=dagger&second=raw_meat").status_code, 400)
        with patch.object(sm,"_roll_d20",return_value=20):
            res = post("/api/rest/cook?first=wild_vegetables&second=wild_vegetables")
        self.assertEqual(res.json()["preview"]["camp"]["stews"], 1)
        with patch("api.routers.rest.random.random", return_value=0.99):
            self.assertEqual(post("/api/rest/long").json()["preview"]["camp"]["stews"], 0)

    def test_guard_and_short_meal(self):
        self.w.update(current_location="forest_edge")
        self.w["game_time"]["steps_since_period_start"] = 3
        self.p["inventory"] = [dict(item_id="rations", quantity=3)]
        preview = self.client.get("/api/rest/preview").json()
        guard = preview["camp"]["guards"][0]
        self.assertGreater(guard["reduction"], 0)
        with patch("api.routers.rest.random.random", return_value=.149):
            res = self.client.post("/api/rest/short", params={"watch_id":guard["id"]})
        self.assertFalse(res.json()["ambushed"])
        self.assertEqual(res.json()["preview"]["camp"]["rations"], 1)

    def test_price_matches_after_haggle_expires(self):
        self.p.update(currency=dict(gp=20, sp=0, cp=0), inventory=[])
        self.w.update(weather="storm", faction_reputation={"merchants_guild":-20},
                      shop_haggle_state={"general_store":dict(haggled_day=0, discount_multiplier=.5)})
        town = serialize_town_state("SkillLead", self.p, self.w)
        shop = next(s for s in town.shops if s.id == "general_store")
        quoted = next(i for i in shop.items_for_sale if i.item_id == "trail_rations")
        self.assertEqual((quoted.price.gp, quoted.price.sp, quoted.price.cp), (0, 6, 1))
        self.assertTrue(sm.buy_item("trail_rations","general_store",self.p,self.w)[0])
        money = self.p["currency"]
        self.assertEqual(money["gp"]*100 + money["sp"]*10 + money["cp"], 1939)

    def test_burned_meal_and_shortage(self):
        self.w.update(current_location="forest_edge")
        self.p["inventory"] = [dict(item_id="raw_meat", quantity=2)]
        with patch.object(sm,"_roll_d20",return_value=1):
            res = self.client.post("/api/rest/cook?first=raw_meat&second=raw_meat")
        self.assertEqual(res.json()["preview"]["camp"]["ingredients"], [])
        self.assertEqual(res.json()["preview"]["camp"]["stews"], 0)
        sm.long_rest(self.w, self.p)
        self.assertIn("exhausted", self.p["active_conditions"])

    def test_food_stacks_and_resale(self):
        self.p.update(currency=dict(gp=20, sp=0, cp=0),
                      inventory=[dict(item_id="raw_meat", freshness_days=1, quantity=1)])
        self.assertTrue(sm.buy_item("raw_meat", "general_store", self.p, self.w)[0])
        town = serialize_town_state("SkillLead", self.p, self.w)
        shop = next(s for s in town.shops if s.id == "general_store")
        self.assertEqual([i.quantity for i in shop.sellable_items if i.item_id == "raw_meat"], [2])
        sm.tick_food_spoilage(self.p, days=1)
        self.assertEqual([i["item_id"] for i in self.p["inventory"]], ["rotten_food", "raw_meat"])
        self.assertTrue(sm.sell_item("raw_meat", "general_store", self.p, self.w)[0])
        self.assertEqual(self.w["shop_stock"]["general_store"]["sold"]["raw_meat"], 0)

    def test_ambush_does_not_charge(self):
        self.w.update(current_location="forest_edge")
        self.p["inventory"] = [dict(item_id="hearty_stew", quantity=1)]
        with patch("api.routers.rest._maybe_trigger_ambush", return_value="Wolf"):
            res = self.client.post("/api/rest/long")
        self.assertTrue(res.json()["ambushed"])
        self.assertEqual(res.json()["preview"]["camp"]["stews"], 1)
        self.assertEqual(self.w["game_time"]["day"], 1)
