import runpy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi import HTTPException
import state_manager as sm
import dungeon_manager as dm
import validation
from api.routers import drawer, rest, travel
from api.schemas import CastSpellRequest, CampTalkRequest, CampRespondRequest, TravelMoveRequest
from api.session_store import session_store

fixtures = runpy.run_path(str(Path(__file__).with_name("test_companion_class_skills_combat.py")))


class ContinuityTests(unittest.TestCase):
    def setUp(self):
        self.p = fixtures["_make_player"]()
        self.w = fixtures["_make_world"]()
        self.w["current_location"] = "town_riverside"
        self.a = self.w["party"]["companions"][0]
        self.cid = self.a["id"]
        session_store.set_session("SkillLead", self.p, self.w)
        self.addCleanup(session_store.clear_session)
        self.enterContext(patch.object(sm, "save_world"))
        self.enterContext(patch.object(sm, "save_character"))

    def test_party_heal(self):
        self.p.update(known_spells=["prayer_of_healing", "cure_wounds"],
                      spell_slots={"2": {"max": 1, "current": 1}, "1": {"max": 1, "current": 1}})
        with patch.object(sm, "_roll_dice", return_value=4):
            drawer.cast_drawer_spell(CastSpellRequest(spell_id="prayer_of_healing"))
            self.assertEqual(self.a["hp"]["current"], 10)
            drawer.cast_drawer_spell(CastSpellRequest(spell_id="cure_wounds", target_id=self.cid))
            self.assertEqual(self.a["hp"]["current"], 14)

    def test_rest(self):
        sm.perform_short_rest(self.p, self.w)
        self.assertEqual(self.a["hp"]["current"], 16)

    def test_bond(self):
        sm.get_companion_approval(self.w,self.cid)["approval"] = 74
        sm.apply_npc_relationship_change(dict(npc_id=self.cid,delta=2), self.w)
        self.assertTrue(self.w["companions_approval"][self.cid]["personal_quest_unlocked"])

    def test_camp(self):
        req=CampTalkRequest(companion_id=self.cid)
        dlg=dict(companion_id=self.cid, companion_name="Elara", topic="test", statement="test", options={"comfort":"test"})
        with patch("api.llm_service.generate_api_camp_dialogue",return_value=dlg):
            rest.start_camp_dialogue(req)
            rest.respond_camp_dialogue(CampRespondRequest(companion_id=self.cid,response_type="comfort"))
            with self.assertRaises(HTTPException):
                rest.start_camp_dialogue(req)
            self.w["game_time"]["day"] += 1
            rest.start_camp_dialogue(req)

    def test_captive_and_pending(self):
        self.w["is_imprisoned"]=True
        sm.apply_state_updates({"move_to_location_id":"forest_edge"},self.p,self.w)
        self.assertEqual(self.w["current_location"],"town_riverside")
        self.w["is_imprisoned"]=False
        self.w["pending_state_extraction"]={"narrative":"test"}
        with self.assertRaises(HTTPException):
            travel.move_to_direction(TravelMoveRequest(direction="north"))

    def test_opening(self):
        from state.exploration import start_scenario
        start_scenario(self.w,"คาราวานถูกปล้นในป่าตอนกลางคืน ฝนตก")
        self.assertEqual(self.w["game_time"]["period"],"night")
        self.assertEqual(self.w["weather"],"rain")
        self.assertTrue(dm.move_player("west",self.w,self.p)[0])
        self.assertTrue(dm.move_player("east",self.w,self.p)[0])
        self.assertEqual(self.w["current_location"],"opening_camp")

    def test_notes(self):
        from state.exploration import remember_scene, scene_context
        raw = {"observations":["รอยเท้า", None, "รอยเท้า"], "npc_facts":[{"id":self.cid,"fact":"รู้รหัสลับ"}]}
        out = validation.validate_extraction_output(raw, world_state=self.w,player_state=self.p)
        remember_scene(self.w,out)
        self.assertEqual(self.w["scene_clues"]["town_riverside"],["รอยเท้า"])
        self.assertIn("รู้รหัสลับ",scene_context(self.w))
        self.w["current_location"]="forest_edge"
        self.assertNotIn("รอยเท้า",scene_context(self.w))


class PairedSaveTests(unittest.TestCase):
    def test_pair_rotation(self):
        with tempfile.TemporaryDirectory() as tmp, patch.multiple(sm,SAVES_DIR=tmp,WORLD_SAVES_DIR=tmp,BACKUP_DIR=tmp,MAX_BACKUPS=2):
            for i in range(3):
                part=dict(schema_version=sm.SUPPORTED_SCHEMA_VERSION,turn=i)
                sm.save_game_pair("Hero",part,dict(part,current_location="forest_edge"))
            data=sm.load_backup_pair("Hero",2)
            self.assertEqual((data["player"]["turn"],data["world"]["turn"]),(1,1))
            self.assertFalse((Path(tmp)/"Hero"/"pair_3.json").exists())
