import unittest
import runpy
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from api.main import app
from api.session_store import session_store
import state_manager as sm
import validation

fixtures = runpy.run_path(str(Path(__file__).with_name("test_companion_class_skills_combat.py")))


class PartyJourneyTests(unittest.TestCase):
    def setUp(self):
        self.player = fixtures["_make_player"]()
        self.world = fixtures["_make_world"]()
        self.world["current_location"] = "town_riverside"
        self.a, self.b = self.world["party"]["companions"][:2]
        self.a.update(role="ผู้คุ้มกันคาราวาน", persona_seed="กล้าหาญ")
        self.b.update(persona_seed="ระมัดระวัง")
        self.cid = self.a["id"]
        self.info = sm.get_companion_approval(self.world, self.cid)
        self.info["approval"] = 65
        self.client = TestClient(app)
        session_store.set_session("SkillLead", self.player, self.world)
        self.addCleanup(session_store.clear_session)
        self.enterContext(patch.object(sm, "save_character"))
        self.enterContext(patch.object(sm, "save_world"))

    def choose(self, action):
        return self.client.post("/api/party/story", json=dict(companion_id=self.cid, action=action))

    def test_journey(self):
        self.assertEqual(self.choose("accept").status_code, 200)
        self.assertEqual(self.choose("accept").status_code, 409)
        q = self.world["quest_log"]["side"][-1]
        sm.apply_quest_updates({"complete_quest": q["id"]}, self.world, self.player)
        self.assertEqual(q["status"], "active")
        self.assertEqual(q["destination"], "old_bridge")
        self.assertTrue(self.client.post("/api/travel/move", json={"direction":"east"}).json()["ok"])
        self.assertTrue(q["objectives"][0]["done"])
        req = {"companion_id": self.cid}
        dlg = dict(companion_id=self.cid, companion_name=self.a["name"], topic="ขบวนสินค้า",
                   statement="ข้าอยากเริ่มใหม่",options={"agree":"ไปด้วยกัน"})
        with patch("api.llm_service.generate_api_camp_dialogue",return_value=dlg):
            self.assertEqual(self.client.post("/api/rest/camp-talk",json=req).status_code, 200)
            res = self.client.post("/api/rest/camp-respond",json=dict(req,response_type="agree"))
            self.assertEqual(res.status_code, 200)
        self.assertEqual(q["status"], "completed")
        self.assertEqual(self.choose("romance").status_code, 409)
        self.info["approval"] = 90
        self.assertEqual(self.choose("romance").status_code, 200)
        self.assertEqual(self.choose("friendship").status_code, 200)
        self.assertEqual(self.info["relationship"], "friendship")

    def test_locked(self):
        self.info["approval"] = 64
        self.assertEqual(self.choose("accept").status_code,409)
        self.info["approval"] = 80
        self.world["pending_state_extraction"] = {"narrative":"test"}
        self.assertEqual(self.choose("accept").status_code,409)

    def test_debate_and_lead(self):
        from state.journeys import react_to_turn
        raw = validation.validate_extraction_output({"party_moment":"mercy"},self.world,self.player)
        react_to_turn(self.world, raw, None)
        self.assertIn("memories",self.a)
        self.assertIn("memories",self.b)
        self.assertNotEqual(self.a["memories"],self.b["memories"])
        react_to_turn(self.world, {}, dict(roller_id=self.cid,skill="Persuasion",success=True))
        self.assertIn("เจรจา",self.a["memories"][-1])
        self.assertEqual(self.info["approval"],65)
        self.assertNotIn("party_moment",validation.validate_extraction_output({"party_moment":[]},self.world,self.player))

    def test_roller_leaves_space_for_another_voice(self):
        from state.journeys import react_to_turn
        react_to_turn(self.world, {"party_moment":"mercy"},
                      {"roller_id":self.cid,"skill":"Persuasion","success":True})
        response = self.world["narrative_log"][-1]["content"]
        self.assertIn(self.a["name"], response)
        self.assertIn(self.b["name"], response)
        self.assertEqual(response.count(self.a["name"]), 1)
