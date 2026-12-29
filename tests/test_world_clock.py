import unittest
import runpy
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import state_manager as sm
import dungeon_manager as dm
from api.session_store import session_store
from api.main import app
from api.serializers import serialize_scene_state

fixtures = runpy.run_path(str(Path(__file__).with_name("test_companion_class_skills_combat.py")))


class WorldClockTests(unittest.TestCase):
    def setUp(self):
        self.w = fixtures["_make_world"]()
        self.p = fixtures["_make_player"]()
        self.w.update(current_location="town_riverside", game_time=dict(day=1,period="morning",steps_since_period_start=0))
        self.client = TestClient(app)
        session_store.set_session("SkillLead",self.p,self.w)
        self.addCleanup(session_store.clear_session)
        self.enterContext(patch.object(sm,"save_character"))
        self.enterContext(patch.object(sm,"save_world"))

    def test_deadline(self):
        bounty, delivery, _ = dm.refresh_notice_board(self.w, force=True)
        for q in (bounty,delivery):
            dm.accept_notice_board_quest(self.w,q["id"])
        dm.advance_time(self.w,days=2)
        self.assertIn(delivery["title"],str(self.client.get("/api/rest/preview").json()))
        sm.long_rest(self.w,self.p)
        self.assertEqual(delivery["status"],"expired")
        self.assertIn(bounty,dm.get_notice_board(self.w))
        self.assertFalse(dm.complete_notice_board_quest(self.w,delivery["id"],self.p)["success"])
        sm.apply_quest_updates({"complete_quest":delivery["id"]},self.w,self.p)
        self.assertEqual(next(q for q in self.w["quest_log"]["side"] if q["id"]==delivery["id"])["status"],"expired")
        self.assertEqual(self.w["faction_reputation"]["merchants_guild"],-3)
        dm.advance_time(self.w,days=3)
        self.assertEqual(self.w["faction_reputation"]["merchants_guild"],-3)
        self.assertEqual(bounty["status"],"expired")

    def test_old_accepted_survives_refresh(self):
        old={"id":"legacy","status":"accepted","type":"delivery","title":"old"}
        self.w["notice_board"]={"entries":[old],"last_refreshed_day":1}
        dm.advance_time(self.w, days=6)
        self.assertIn(old,dm.get_notice_board(self.w))

    def test_schedule(self):
        self.w.update(current_location="drunken_dragon_tavern",scene_npcs=["hooded_stranger"])
        scene=serialize_scene_state("SkillLead",self.p,self.w)
        self.assertNotIn("hooded_stranger",[n.id for n in scene.npcs_in_room])
        self.assertEqual(self.client.get("/api/npcs/hooded_stranger").status_code,409)
        self.w["game_time"]["period"]="night"
        self.assertEqual(self.client.get("/api/npcs/hooded_stranger").status_code,200)

    def test_patrol(self):
        post=lambda rid:self.client.post("/api/town/patrol/"+rid)
        self.assertEqual(post("forest_edge").status_code,409)
        self.w["faction_reputation"]={"riverside_guard":10}
        self.assertEqual(post("forest_edge").status_code,200)
        self.assertEqual(post("old_bridge").status_code,409)
        self.w["current_location"]="forest_edge"
        self.w["game_time"]["period"]="afternoon"
        self.assertTrue(self.client.get("/api/rest/preview").json()["is_safe"])
        self.assertEqual(self.client.get("/api/npcs/captain_valdis").status_code,200)
        self.assertNotIn("forest_edge",self.w.get("cleared_rooms",[]))
        dm.advance_time(self.w,days=2)
        self.assertFalse(self.client.get("/api/rest/preview").json()["is_safe"])
