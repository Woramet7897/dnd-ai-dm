"""
tests/test_party_and_roll_breakdown.py — Playtest feedback fixes:
1. Freeform reasoned persuasion DC -2 bonus (is_freeform=True vs False).
2. Explicit dice breakdown (d20 -> Bardic Inspiration -> Guidance -> Stat/Skill),
   simultaneous Bardic + Guidance stacking, and Bardic Inspiration charge tracking.
3. Single-pass generated_npcs + recruit_companion_id registration & room ID attachment.
4. Party Drawer DTO, /api/party/dismiss, /api/npcs/{id}/recruit, and /api/npcs/{id}/dismiss.
"""

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import check_manager
import llm_handler
import state_manager
from api.main import app
from api.serializers import (
    get_available_check_bonuses,
    serialize_drawer_party,
    serialize_scene_state,
)
from api.session_store import session_store


def _make_bard():
    return {
        "schema_version": state_manager.SUPPORTED_SCHEMA_VERSION,
        "name": "TestBard",
        "race": "Human",
        "class": "Bard",
        "subclass": "college_of_swords",
        "subclass_name": "College of Swords",
        "background": "Entertainer",
        "level": 1,
        "xp_current": 0,
        "hp": {"current": 10, "max": 10},
        "ac": 13,
        "stats": {"STR": 9, "DEX": 15, "CON": 14, "INT": 11, "WIS": 13, "CHA": 16},
        "proficiency_bonus": 2,
        "proficient_skills": ["Persuasion", "Deception", "Acrobatics"],
        "proficient_saves": ["DEX", "CHA"],
        "known_spells": ["guidance", "healing_word"],
        "spell_slots": {"1": {"current": 2, "max": 2}},
        "bardic_inspiration": {"current": 3, "max": 3},
        "class_resources": {"bardic_inspiration": {"current": 3, "max": 3}},
        "inspiration": 1,
        "max_inspiration": 4,
        "active_conditions": [],
        "inventory": [],
        "currency": {"gp": 15, "sp": 0, "cp": 0},
        "gold": 15,
    }


def _make_world():
    return {
        "schema_version": state_manager.SUPPORTED_SCHEMA_VERSION,
        "character_name": "TestBard",
        "current_location": "town_riverside",
        "visited_rooms": ["town_riverside"],
        "dynamic_rooms": {},
        "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
        "quest_log": {"main": [], "side": []},
        "combat_state": None,
        "narrative_log": [],
        "action_suggestions": [],
        "suggestions_status": "ok",
        "generated_npcs": {},
        "npc_relationships": {},
        "party": {"companions": [], "former_companions": []},
        "companions_approval": {},
    }


class TestPartyAndRollBreakdown(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.player = _make_bard()
        self.world = _make_world()
        session_store.set_session("TestBard", self.player, self.world)
        self._save_char_patch = patch("state_manager.save_character")
        self._save_world_patch = patch("state_manager.save_world")
        self._save_char_patch.start()
        self._save_world_patch.start()

    def tearDown(self):
        self._save_char_patch.stop()
        self._save_world_patch.stop()
        session_store.clear_session()

    def test_freeform_reasoned_persuasion_gets_dc_minus_2(self):
        text = "ได้สิในสนามรบฉันจะให้เธอเป็นคนนำ แต่การเจรจาและพูดคุยต่างๆฉันจะเป็นคนนำ แล้วเรื่องรายได้มันควร 50/50 ไม่ใช่รึไง"
        # Suggested / default call stays DC 13
        spec_default = check_manager.detect_action_skill_check(text, player_state=self.player, is_freeform=False)
        self.assertIsNotNone(spec_default)
        self.assertEqual(spec_default["dc"], 13)
        self.assertEqual(spec_default["dc_adjustment"], 0)

        # Freeform call gets DC -2 (13 -> 11, 65% -> 75%)
        r_prep = self.client.post("/api/scene/check/prepare", json={"action_text": text, "is_freeform": True})
        self.assertEqual(r_prep.status_code, 200)
        data = r_prep.json()
        self.assertTrue(data["requires_check"])
        self.assertEqual(data["check"]["dc"], 11)
        self.assertEqual(data["check"]["chance_pct"], 75)
        self.assertEqual(data["check"]["dc_adjustment"], -2)
        self.assertTrue(data["check"]["dc_adjustment_reason"])

        # Short freeform without reasoning stays DC 13
        r_short = self.client.post("/api/scene/check/prepare", json={"action_text": "เจรจาขอต่อรอง", "is_freeform": True})
        self.assertEqual(r_short.status_code, 200)
        self.assertEqual(r_short.json()["check"]["dc"], 13)
        self.assertEqual(r_short.json()["check"]["dc_adjustment"], 0)

        # Bracketed suggestion stays DC 13 even if is_freeform=True
        r_tag = self.client.post(
            "/api/scene/check/prepare",
            json={"action_text": f"[Persuasion] {text}", "is_freeform": True},
        )
        self.assertEqual(r_tag.status_code, 200)
        self.assertEqual(r_tag.json()["check"]["dc"], 13)

    def test_simultaneous_bardic_and_guidance_breakdown_and_charge_tracking(self):
        spec = check_manager.detect_action_skill_check("[Persuasion] เจรจา", player_state=self.player)
        bonuses = get_available_check_bonuses(self.player, spec)
        bi_opt = next((b for b in bonuses if b.id == "bardic_inspiration"), None)
        self.assertIsNotNone(bi_opt)
        self.assertIn("เหลือ 3/3", bi_opt.label)
        self.assertEqual(bi_opt.remaining, 3)
        self.assertEqual(bi_opt.max_charges, 3)

        def _fake_roll_dice(formula):
            if formula == "1d6":
                return 4
            if formula == "1d4":
                return 2
            return 1

        with patch("state_manager._roll_d20", return_value=8), patch(
            "state_manager._roll_dice", side_effect=_fake_roll_dice
        ):
            r = self.client.post(
                "/api/scene/check/begin",
                json={
                    "action_text": "เจรจาแบ่งส่วนแบ่ง 50/50",
                    "stat": "CHA",
                    "difficulty": "medium",
                    "skill": "Persuasion",
                    "bonus_ids": ["bardic_inspiration", "guidance"],
                    "dc_adjustment": -2,
                    "dc_adjustment_reason": "ข้อเสนอมีเหตุผลชัดเจน (DC -2)",
                },
            )
        self.assertEqual(r.status_code, 200)
        dto = r.json()
        self.assertEqual(dto["roll"], 8)
        self.assertEqual(dto["bardic_bonus"], 4)
        self.assertEqual(dto["guidance_bonus"], 2)
        self.assertEqual(dto["stat_total_modifier"], 5)  # CHA +3 + Prof +2
        self.assertEqual(dto["total"], 8 + 4 + 2 + 5)
        self.assertEqual(dto["dc"], 11)
        self.assertTrue(dto["success"])

        # Bardic charge decremented in both dicts
        self.assertEqual(self.player["bardic_inspiration"]["current"], 2)
        self.assertEqual(self.player["class_resources"]["bardic_inspiration"]["current"], 2)

        # Zero charges rejects using Bardic Inspiration
        self.player["bardic_inspiration"]["current"] = 0
        self.player["class_resources"]["bardic_inspiration"]["current"] = 0
        r_empty = self.client.post(
            "/api/scene/check/begin",
            json={
                "action_text": "เจรจา",
                "stat": "CHA",
                "difficulty": "medium",
                "skill": "Persuasion",
                "bonus_ids": ["bardic_inspiration"],
            },
        )
        self.assertEqual(r_empty.status_code, 400)

    def test_single_pass_registers_generated_npc_id_and_recruits_companion(self):
        self.assertIn("generated_npcs", llm_handler.SINGLE_PASS_DIRECTIVE)
        self.assertIn("recruit_companion_id", llm_handler.SINGLE_PASS_DIRECTIVE)

        raw = """เอลาร่ายอมรับข้อเสนอ 50/50 และพร้อมออกเดินทางร่วมกับคุณ

```json
{
  "suggestions": ["เดินทางออกจากเมือง", "ถามเรื่องอดีตของเอลาร่า", "แวะร้านตีเหล็ก"],
  "state_updates": {
    "hp_change": null,
    "add_item_id": null,
    "remove_item_id": null,
    "gold_change": null,
    "move_to_location_id": null,
    "recruit_companion_id": "elara"
  },
  "generated_npcs": {
    "elara": {
      "name": "เอลาร่า แวนด์",
      "role": "อดีตทหารรับจ้าง",
      "persona_seed": "พูดตรงไปตรงมา รักษาคำพูด",
      "hp": 14,
      "ac": 15,
      "stats": {"STR": 15, "DEX": 13, "CON": 14, "INT": 10, "WIS": 12, "CHA": 10},
      "attacks": [{"name": "Longsword", "attack_bonus": 4, "damage": "1d8+2", "damage_type": "slashing"}],
      "approval": 60
    }
  },
  "requires_roll": null,
  "combat_start": null,
  "world_updates": null,
  "npc_relationship_change": null,
  "quest_updates": null
}
```"""
        _, _, _, status, updates = llm_handler.parse_single_pass_with_status(
            raw, world_state=self.world, player_state=self.player
        )
        self.assertEqual(status, "ok")
        self.assertIsInstance(updates, dict)
        self.assertEqual(len(self.world["generated_npcs"]), 1)
        real_id = next(iter(self.world["generated_npcs"].keys()))

        # Room NPC list stores real_id so /scene pills can link to /npc/{real_id}
        room_npcs = self.world["dynamic_rooms"]["town_riverside"]["npcs"]
        self.assertIn(real_id, room_npcs)

        # Applying state_updates recruits companion into party
        state_manager.apply_state_updates(updates["state_updates"], self.player, world_state=self.world)
        party = self.world["party"]["companions"]
        self.assertEqual(len(party), 1)
        self.assertEqual(party[0]["id"], real_id)

        # DrawerPartyDTO includes companion
        party_dto = serialize_drawer_party(self.player, self.world)
        self.assertEqual(len(party_dto.companions), 1)
        self.assertEqual(party_dto.companions[0].name, "เอลาร่า แวนด์")
        self.assertEqual(party_dto.companions[0].approval, 60)

        # SceneStateDTO exposes party_count and drawer_party
        scene_dto = serialize_scene_state("TestBard", self.player, self.world)
        self.assertEqual(scene_dto.session.context_flags.party_count, 1)
        self.assertEqual(len(scene_dto.drawer_party.companions), 1)

    def test_npc_recruit_dismiss_and_party_dismiss_endpoints(self):
        # Recruit static NPC via /api/npcs/{id}/recruit
        r_rec = self.client.post("/api/npcs/innkeeper_mira/recruit")
        self.assertEqual(r_rec.status_code, 200)
        body = r_rec.json()
        self.assertTrue(body["ok"])
        self.assertTrue(body["npc"]["is_companion"])
        self.assertEqual(body["state"]["session"]["context_flags"]["party_count"], 1)

        # Even if player travels to another room, /api/npcs/{id} still resolves companion
        self.world["current_location"] = "forest_edge"
        r_get = self.client.get("/api/npcs/innkeeper_mira")
        self.assertEqual(r_get.status_code, 200)
        self.assertTrue(r_get.json()["npc"]["is_companion"])

        # Dismiss via /api/party/dismiss
        r_dis = self.client.post("/api/party/dismiss", json={"npc_id": "innkeeper_mira"})
        self.assertEqual(r_dis.status_code, 200)
        self.assertEqual(r_dis.json()["state"]["session"]["context_flags"]["party_count"], 0)

        # Re-recruit then dismiss via /api/npcs/{id}/dismiss
        r_rec2 = self.client.post("/api/npcs/innkeeper_mira/recruit")
        self.assertEqual(r_rec2.status_code, 200)
        r_dis2 = self.client.post("/api/npcs/innkeeper_mira/dismiss")
        self.assertEqual(r_dis2.status_code, 200)
        self.assertFalse(r_dis2.json()["npc"]["is_companion"])
        self.assertEqual(r_dis2.json()["state"]["session"]["context_flags"]["party_count"], 0)

    def test_companions_in_scene_npcs_and_class_resources_display(self):
        comp = {
            "id": "elara_test",
            "name": "เอลาร่า แวนด์",
            "role": "อดีตทหารรับจ้าง",
            "hp": {"current": 14, "max": 14},
            "ac": 15,
            "stats": {"STR": 15, "DEX": 13, "CON": 14, "INT": 10, "WIS": 12, "CHA": 10},
            "attacks": [{"name": "Longsword", "attack_bonus": 4, "damage": "1d8+2", "damage_type": "slashing"}],
            "approval": 60,
        }
        state_manager.recruit_companion(comp, self.world)
        # Companion is NOT listed in room["npcs"] yet must still appear in npcs_in_room
        scene_dto = serialize_scene_state("TestBard", self.player, self.world)
        comp_pill = next((n for n in scene_dto.npcs_in_room if n.id == "elara_test"), None)
        self.assertIsNotNone(comp_pill)
        self.assertTrue(comp_pill.is_companion)

        # Drawer character includes Bardic Inspiration with recharge hint
        bi_res = next(
            (r for r in scene_dto.drawer_character.class_resources if r.id == "bardic_inspiration"),
            None,
        )
        self.assertIsNotNone(bi_res)
        self.assertEqual(bi_res.current, 3)
        self.assertEqual(bi_res.max, 3)
        self.assertEqual(bi_res.recharge_th, "ฟื้นเมื่อพักยาว")

        # Bonus options clearly label unlimited Guidance and Bardic recharge
        spec = check_manager.detect_action_skill_check("[Persuasion] เจรจา", player_state=self.player)
        bonuses = get_available_check_bonuses(self.player, spec)
        g_opt = next((b for b in bonuses if b.id == "guidance"), None)
        bi_opt = next((b for b in bonuses if b.id == "bardic_inspiration"), None)
        self.assertIsNotNone(g_opt)
        self.assertIn("ไม่จำกัด", g_opt.label)
        self.assertIsNotNone(bi_opt)
        self.assertIn("ฟื้นเมื่อพักยาว", bi_opt.description)


if __name__ == "__main__":
    unittest.main()
