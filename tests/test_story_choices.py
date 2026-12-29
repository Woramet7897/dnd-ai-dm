import unittest
import runpy
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import state_manager as sm
from api.session_store import session_store
from api.main import app


fixtures = runpy.run_path(str(Path(__file__).with_name("test_companion_class_skills_combat.py")))


class StoryChoicesTests(unittest.TestCase):
    def setUp(self):
        self.w = fixtures["_make_world"]()
        self.p = fixtures["_make_player"]()
        self.w.update(current_location="town_riverside", game_time=dict(day=1,period="morning",steps_since_period_start=0))
        self.client = TestClient(app)
        session_store.set_session("SkillLead",self.p,self.w)
        self.addCleanup(session_store.clear_session)
        self.enterContext(patch.object(sm,"save_character"))
        self.enterContext(patch.object(sm,"save_world"))




    def test_road(self):
        self.w["party"]["companions"][0]["persona_seed"]="brave"
        def north():
            return next(e for e in self.client.get("/api/travel").json()["exits"] if e["direction"]=="north")
        event = north()["encounter"]
        self.assertTrue(event["advice"])
        self.assertEqual(event, north()["encounter"])
        payload = dict(direction="north", event_id=event["id"], choice="assist")
        def move():
            return self.client.post("/api/travel/move",json=payload)
        self.assertTrue(move().json()["ok"])
        self.assertTrue(self.w["world_news"])
        self.w["current_location"]="town_riverside"
        self.assertIsNone(north()["encounter"])
        self.assertEqual(move().status_code,409)
        self.assertEqual(self.w["current_location"],"town_riverside")

    def test_donation(self):
        import dungeon_manager as dm
        dm.refresh_notice_board(self.w,force=True)
        q=next(e for e in dm.get_notice_board(self.w) if e["type"]=="delivery")
        dm.accept_notice_board_quest(self.w,q["id"])
        self.p["inventory"]=[dict(item_id=q["target_item"],quantity=2)]
        before=sm.get_total_copper(self.p)
        url="/api/town/board/"+q["id"]+"/complete?ending=donate"
        self.assertEqual(self.client.post(url).status_code,200)
        self.assertEqual(sm.get_total_copper(self.p),before)
        self.assertEqual(q["ending"],"donate")
        self.assertEqual(self.client.post(url).status_code,400)
        self.assertEqual(self.p["inventory"][0]["quantity"],1)
        self.assertEqual(self.w["relief_until"],3)
        from state.economy import market_terms
        market = dict(sell_multiplier=1)
        self.w["weather"] = "clear"
        self.w["faction_reputation"] = {}
        self.assertEqual(market_terms(self.w,"general_store",market)[1],.9)
        self.w["game_time"]["day"]=3
        self.assertEqual(market_terms(self.w,"general_store",market)[1],1)

    def test_npc_memory(self):
        from validators.extraction import validate_extraction_output
        from api.routers.scene import _apply_extracted_updates
        def event(npc,kind):
            return validate_extraction_output({"npc_memory":{"npc_id":npc,"kind":kind}},self.w,self.p)
        self.assertNotIn("npc_memory",event("missing","help"))
        self.assertNotIn("npc_memory",event("captain_valdis","arbitrary"))
        for kind in ("help","lie","promise","broken"):
            updates=event("captain_valdis",kind)
            self.assertIn("npc_memory",updates)
            _apply_extracted_updates(self.p,self.w,updates)
        memories=self.client.get("/api/npcs/captain_valdis").json()["npc"]["memories"]
        self.assertTrue(any("ผิดสัญญา" in m for m in memories))
        self.assertTrue(any("โกหก" in m for m in memories))

    def test_prompt_and_witness(self):
        from llm.prompts import build_system_prompt_tiers
        from validators.extraction import validate_extraction_output
        from state.social import remember
        self.w["scene_npcs"] = ["captain_valdis"]
        raw = dict(npc_memory=dict(npc_id="old_herbalist",kind="lie"))
        self.assertNotIn("npc_memory", validate_extraction_output(raw,self.w,self.p))
        remember(self.w,"captain_valdis","broken")
        tiers = build_system_prompt_tiers(self.p, self.w)
        self.assertIn("เจ้าผิดสัญญา",tiers[2])

    def test_advice(self):
        from api.serializers import serialize_scene_state
        self.w.update(action_suggestions=["[Persuasion] ขอข่าว"],suggestions_status="ok")
        c = self.w["party"]["companions"][0]
        c["persona_seed"]="cautious"
        self.assertIn("เสี่ยงปะทะ",serialize_scene_state("SkillLead", self.p,self.w).choices[0].advice)
        c["hp"]["current"]=0
        self.assertNotIn(c["name"],serialize_scene_state("SkillLead", self.p,self.w).choices[0].advice)

    def test_pass_and_trade(self):
        from dungeon.road import encounter
        self.assertIsNone(encounter(self.w,dict(id="crypt",type="dungeon")))
        self.p["inventory"]=[]
        for day, choice in enumerate(["pass","trade"],1):
            self.w.update(current_location="town_riverside",cleared_rooms=["forest_edge"])
            self.w["game_time"]["day"]=day
            event=next(e for e in self.client.get("/api/travel").json()["exits"] if e["direction"]=="north")["encounter"]
            r=self.client.post("/api/travel/move",json=dict(direction="north",event_id=event["id"],choice=choice))
            self.assertEqual(r.status_code,200)
            self.assertEqual(self.w["road_day"],day)
            self.assertEqual(len(self.p["inventory"]),day-1)
        self.assertEqual(self.p["inventory"][0]["item_id"],"trail_rations")
