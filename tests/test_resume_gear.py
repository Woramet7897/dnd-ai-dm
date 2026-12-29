import unittest
import runpy
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
import state_manager as sm
from api.session_store import session_store
from api.main import app


fixtures = runpy.run_path(str(Path(__file__).with_name("test_companion_class_skills_combat.py")))


class ResumeGearTests(unittest.TestCase):
    def setUp(self):
        self.w = fixtures["_make_world"]()
        self.p = fixtures["_make_player"]()
        self.w.update(current_location="town_riverside", game_time=dict(day=1,period="morning",steps_since_period_start=0))
        self.client = TestClient(app)
        session_store.set_session("SkillLead",self.p,self.w)
        self.addCleanup(session_store.clear_session)
        self.enterContext(patch.object(sm,"save_character"))
        self.enterContext(patch.object(sm,"save_world"))




    def test_compare_shop_and_bag(self):
        from api.serializers import serialize_town_state,serialize_scene_state
        from copy import deepcopy
        self.p["inventory"] = [dict(item_id="shield",equipped=True),dict(item_id="dagger",equipped=False)]
        self.p["ac"]=sm._compute_ac(self.p)
        old=deepcopy(self.p["inventory"])
        town=serialize_town_state("SkillLead", self.p,self.w)
        dagger=next(i for s in town.shops for i in s.items_for_sale if i.item_id=="dagger")
        self.assertIn("-2",dagger.comparison)
        self.assertIn("1d4",dagger.comparison)
        bag=serialize_scene_state("SkillLead",self.p,self.w).drawer_inventory
        self.assertEqual(dagger.comparison,bag.items[1].comparison)
        self.assertEqual(self.p["inventory"],old)

    def test_long_memory(self):
        from state.chronicle import apply_compacted_grand_summary,build_chronicle_prompt_block
        self.w["narrative_log"]=[dict(role="user" if i%2==0 else "assistant",content=str(i)) for i in range(240)]
        for i in range(15):
            sm.append_chronicle_chapter(self.w,"chapter"+str(i)+"."*520,["deal 50/50" if i==0 else "fact"+str(i)],8*i+1,8*i+8,16*(i+1))
            if sm.should_compact_chapters(self.w):
                apply_compacted_grand_summary(self.w,"grand"+"."*1900,4)
        block=build_chronicle_prompt_block(self.w,900)
        self.assertLessEqual(len(block),900)
        for key in ("chapter14","deal 50/50","grand","fact14"):
            self.assertIn(key,block)
        before=len(self.w["campaign_chronicle"]["chapters"])
        apply_compacted_grand_summary(self.w," ",4)
        self.assertEqual(len(self.w["campaign_chronicle"]["chapters"]),before)

    def test_objectives(self):
        from api.serializers import serialize_scene_state
        from llm.prompts import build_system_prompt_tiers
        self.w.update(session_recap="old",narrative_log=[dict(role="assistant",content="latest")],
                      quest_log=dict(main=[dict(title="Rescue",status="active",objectives=[
                      dict(description="found",done=True),dict(description="escape",done=False)])],
                      side=[dict(title="obsolete",status="expired"),dict(title="today",status="active",due_day=1)]))
        scene=serialize_scene_state("SkillLead",self.p,self.w)
        self.assertIn("today",scene.goals[0])
        self.assertIn("escape",scene.goals[1])
        self.assertEqual(len(scene.goals),2)
        self.assertIn("escape",build_system_prompt_tiers(self.p,self.w)[1])
        self.assertIn("latest",scene.recent_events)

    def test_manual_failure_does_not_consume_history(self):
        from copy import deepcopy
        self.w["narrative_log"]=[dict(role="assistant",content="event") for _ in range(18)]
        for i in range(8):
            sm.append_chronicle_chapter(self.w, "chapter", ["key"], i+1, i+1, 2*i+2)
        before=deepcopy(self.w)
        with patch("api.llm_service.summarize_api_campaign_chapter",return_value=dict(summary="new")), \
             patch("api.llm_service.compact_api_campaign_chapters",side_effect=RuntimeError("test failure")):
            self.assertEqual(self.client.post("/api/chronicle/summarize").status_code,502)
        self.assertEqual(self.w,before)

    def test_dynamic_gear(self):
        from api.serializers import serialize_town_state,serialize_scene_state
        item = dict(name="Moon Mantle",type="wearable",slot="cloak",effects=dict(ac_bonus=2),value_gold=1)
        self.w.update(generated_items={"moon":item},
            shop_haggle_state={"general_store":dict(secret_unlocked=True,secret_item_id="moon",secret_item=item)})
        self.p["inventory"]=[]
        town=serialize_town_state("SkillLead",self.p,self.w)
        preview=next(i for s in town.shops for i in s.items_for_sale if i.item_id=="moon")
        self.assertIn("+2",preview.comparison)
        self.assertTrue(sm.buy_item("moon","general_store",self.p,self.w)[0])
        self.assertEqual(serialize_scene_state("SkillLead",self.p,self.w).drawer_inventory.items[0].comparison,preview.comparison)
        ac=sm._compute_ac(self.p)
        self.assertTrue(sm.equip_item("moon",self.p,self.w)[0])
        self.assertEqual(self.p["ac"],ac+2)

    def test_locked_and_unknown(self):
        from api.serializers import serialize_scene_state
        self.p["inventory"]=[dict(item_id="shield",equipped=True,cannot_unequip=True),
                             dict(item_id="dagger"),dict(item_id="cursed_berserker_axe",identified=False)]
        items=serialize_scene_state("SkillLead",self.p,self.w).drawer_inventory.items
        self.assertIn("ล็อก",items[1].comparison)
        self.assertFalse(items[2].comparison)
