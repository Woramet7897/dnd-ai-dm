"""
tests/test_scene_npcs_reconciliation.py — Regression tests for scene_npcs accuracy:
1. validate_generated_npc accepts explicit null hp/ac/role/persona_seed with safe defaults
   while still rejecting out-of-bounds hp.
2. validate_extraction_output deduplicates generated_npcs and auto-adds them to scene_npcs
   even when scene_npcs is null/omitted.
3. validate_extraction_output auto-registers unregistered named NPCs listed in scene_npcs
   while ignoring invalid placeholders ('none', 'null', 'player').
4. reconcile_scene_npcs_with_narrative reproduces the STAR Sister Eleanor bug:
   - Strips echoed absent town NPCs (Mira, Valdis mentioned inside quotes, Kier).
   - Auto-detects & registers 'แม่ชีเอเลนอร์' acting outside quoted speech.
   - Handles both explicit echoed scene_npcs list and scene_npcs=None with stale prev_scene_npcs.
5. build_system_prompt_tiers splits active scene NPCs vs other area NPCs clearly.
"""

import unittest

import llm_handler
import state_manager
import validation
from api.serializers import serialize_scene_state


def _make_player():
    return {
        "schema_version": state_manager.SUPPORTED_SCHEMA_VERSION,
        "name": "STAR",
        "race": "Human",
        "class": "Bard",
        "level": 1,
        "xp_current": 0,
        "hp": {"current": 10, "max": 10},
        "ac": 13,
        "stats": {"STR": 9, "DEX": 15, "CON": 14, "INT": 11, "WIS": 13, "CHA": 16},
        "proficiency_bonus": 2,
        "currency": {"gp": 15, "sp": 5, "cp": 30},
        "gold": 15,
        "inventory": [],
        "known_spells": [],
        "active_conditions": [],
    }


def _make_world():
    return {
        "schema_version": state_manager.SUPPORTED_SCHEMA_VERSION,
        "character_name": "STAR",
        "current_location": "town_riverside",
        "visited_rooms": ["town_riverside"],
        "cleared_rooms": [],
        "collected_loot": [],
        "dynamic_rooms": {
            "town_riverside": {
                "id": "town_riverside",
                "name": "Riverside Village",
                "type": "town",
                "description": "A lively riverside settlement.",
                "is_safe": True,
                "exits": {"north": "forest_edge"},
                "npcs": ["innkeeper_mira", "captain_valdis", "kier_weaponsmith"],
            }
        },
        "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
        "quest_log": {"main": [], "side": []},
        "combat_state": None,
        "narrative_log": [],
        "action_suggestions": [],
        "suggestions_status": "ok",
        "generated_npcs": {
            "elara_vane": {
                "id": "elara_vane",
                "name": "เอลาร่า แวนด์ (Elara Vane)",
                "role": "อดีตทหารรับจ้าง",
                "persona_seed": "สุขุม พูดตรง",
                "hp": {"current": 14, "max": 14},
                "ac": 15,
                "stats": {"STR": 15, "DEX": 13, "CON": 14, "INT": 10, "WIS": 12, "CHA": 10},
                "attacks": [{"name": "Longsword", "attack_bonus": 4, "damage": "1d8+2", "damage_type": "slashing"}],
                "approval": 60,
            },
            "kier_weaponsmith": {
                "id": "kier_weaponsmith",
                "name": "เคียร์ (Kier)",
                "role": "พ่อค้าอาวุธ · เมืองเหนือ",
                "persona_seed": "สวมถุงมือหนังสีดำ",
                "hp": {"current": 12, "max": 12},
                "ac": 12,
                "stats": {"STR": 11, "DEX": 13, "CON": 11, "INT": 14, "WIS": 13, "CHA": 12},
                "attacks": [{"name": "Dagger", "attack_bonus": 3, "damage": "1d4+1", "damage_type": "piercing"}],
                "approval": 50,
            },
        },
        "npc_relationships": {},
        "party": {
            "companions": [
                {
                    "id": "elara_vane",
                    "name": "เอลาร่า แวนด์ (Elara Vane)",
                    "role": "อดีตทหารรับจ้าง",
                    "hp": {"current": 14, "max": 14},
                    "ac": 15,
                    "approval": 60,
                }
            ],
            "former_companions": [],
        },
        "companions_approval": {},
    }


STAR_ELEANOR_NARRATIVE = (
    'แม่ชีเอเลนอร์หยิบขวดแก้วใบเล็กขึ้นมาจ้องมองอย่างจริงจัง '
    '"สมุนไพรตัวนี้ช่วยให้จิตใจสงบลง" เธอพูดขึ้นช้าๆ '
    'เอลาร่ายืนกอดอกอยู่ข้างหลังคุณพร้อมพยักหน้าเห็นด้วย '
    '"แต่ถ้าคุณต้องการข้อมูลที่สำคัญกว่าวาลดิสอีก คุณต้องลองมัน"'
)


class TestSceneNpcsReconciliation(unittest.TestCase):
    def test_validate_generated_npc_accepts_null_optional_fields(self):
        cleaned = validation.validate_generated_npc(
            {"name": "แม่ชีเอเลนอร์", "role": None, "persona_seed": None, "hp": None, "ac": None},
            player_level=1,
        )
        self.assertIsNotNone(cleaned)
        self.assertEqual(cleaned["name"], "แม่ชีเอเลนอร์")
        self.assertEqual(cleaned["role"], "Companion")
        self.assertEqual(cleaned["hp"]["max"], 15)
        self.assertEqual(cleaned["ac"], 12)

        # Explicit out-of-bounds values must still be rejected
        self.assertIsNone(validation.validate_generated_npc({"name": "Boss", "hp": 999, "ac": 12}, player_level=1))
        self.assertIsNone(validation.validate_generated_npc({"name": "Tank", "hp": 12, "ac": 99}, player_level=1))
        self.assertIsNone(validation.validate_generated_npc({"name": "BoolHP", "hp": True, "ac": 12}, player_level=1))

    def test_generated_npc_dedup_and_auto_enter_scene_npcs(self):
        player = _make_player()
        world = _make_world()
        raw = {
            "generated_npcs": {
                "eleanor": {
                    "name": "แม่ชีเอเลนอร์",
                    "role": "เจ้าของร้านสมุนไพร",
                    "persona_seed": "หญิงชราผู้เคร่งศาสนา",
                    "hp": None,
                    "ac": None,
                },
                "kier_dup": {
                    "name": "เคียร์ (Kier)",
                    "role": "พ่อค้าอาวุธ",
                    "persona_seed": "สวมถุงมือหนังสีดำ",
                    "secret": "รู้เบาะแสคนร้าย",
                },
            },
            "scene_npcs": None,
        }
        cleaned = validation.validate_extraction_output(raw, world_state=world, player_state=player)
        self.assertIn("scene_npcs", cleaned)
        # kier_dup must reuse existing kier_weaponsmith instead of duplicating
        kier_keys = [k for k, v in world["generated_npcs"].items() if "เคียร์" in v.get("name", "")]
        self.assertEqual(kier_keys, ["kier_weaponsmith"])
        self.assertEqual(world["generated_npcs"]["kier_weaponsmith"].get("secret"), "รู้เบาะแสคนร้าย")
        # Newly created eleanor must be auto-added to scene_npcs even when raw scene_npcs was null
        eleanor_id = next(k for k, v in world["generated_npcs"].items() if "เอเลนอร์" in v.get("name", ""))
        self.assertIn(eleanor_id, cleaned["scene_npcs"])
        self.assertIn("kier_weaponsmith", cleaned["scene_npcs"])

    def test_scene_npcs_auto_registers_named_npc_and_skips_placeholders(self):
        player = _make_player()
        world = _make_world()
        raw = {
            "scene_npcs": ["none", "null", "player", "STAR", "elara", "sister_eleanor", "แม่ชีเอเลนอร์"],
        }
        cleaned = validation.validate_extraction_output(raw, world_state=world, player_state=player)
        self.assertIn("elara_vane", cleaned["scene_npcs"])
        # No placeholder strings should have been registered
        for gv in world["generated_npcs"].values():
            low = gv.get("name", "").lower()
            self.assertNotIn(low, {"none", "null", "player", "star"})
        # Both 'sister_eleanor' and 'แม่ชีเอเลนอร์' resolve/register cleanly
        registered_names = [v.get("name", "") for v in world["generated_npcs"].values()]
        self.assertTrue(any("Sister Eleanor" in n for n in registered_names))
        self.assertTrue(any("แม่ชีเอเลนอร์" in n for n in registered_names))

    def test_reconcile_strips_echoed_absent_npcs_and_detects_eleanor(self):
        player = _make_player()
        world = _make_world()
        # Case A: LLM echoes full room NPC roster including Valdis (only mentioned inside dialogue quotes!)
        result = validation.reconcile_scene_npcs_with_narrative(
            world,
            STAR_ELEANOR_NARRATIVE,
            user_input="[Persuasion] อ้อนวอนขอข้อมูลเพิ่ม",
            extracted_scene_npcs=["innkeeper_mira", "captain_valdis", "kier_weaponsmith"],
            newly_generated_ids=[],
            prev_scene_npcs=None,
            player_state=player,
        )
        eleanor_id = next(k for k, v in world["generated_npcs"].items() if "เอเลนอร์" in v.get("name", ""))
        self.assertEqual(result, [eleanor_id])
        self.assertNotIn("innkeeper_mira", result)
        self.assertNotIn("captain_valdis", result)
        self.assertNotIn("kier_weaponsmith", result)

        scene_dto = serialize_scene_state("STAR", player, world)
        present_ids = [n.id for n in scene_dto.npcs_in_room]
        other_ids = [n.id for n in scene_dto.other_npcs_in_area]
        self.assertEqual(present_ids, ["elara_vane", eleanor_id])
        self.assertIn("innkeeper_mira", other_ids)
        self.assertIn("captain_valdis", other_ids)
        self.assertIn("kier_weaponsmith", other_ids)

    def test_reconcile_scene_npcs_none_moves_stale_npc_out_on_scene_shift(self):
        player = _make_player()
        world = _make_world()
        world["scene_npcs"] = ["elara_vane", "kier_weaponsmith"]
        result = validation.reconcile_scene_npcs_with_narrative(
            world,
            STAR_ELEANOR_NARRATIVE,
            user_input="[Persuasion] อ้อนวอนขอข้อมูลเพิ่ม",
            extracted_scene_npcs=None,
            newly_generated_ids=[],
            prev_scene_npcs=["elara_vane", "kier_weaponsmith"],
            player_state=player,
        )
        eleanor_id = next(k for k, v in world["generated_npcs"].items() if "เอเลนอร์" in v.get("name", ""))
        self.assertIn("elara_vane", result)
        self.assertIn(eleanor_id, result)
        self.assertNotIn("kier_weaponsmith", result)

    def test_system_prompt_tier2_separates_scene_and_area_npcs(self):
        player = _make_player()
        world = _make_world()
        world["generated_npcs"]["sister_eleanor"] = {
            "id": "sister_eleanor",
            "name": "แม่ชีเอเลนอร์ (Sister Eleanor)",
            "role": "เจ้าของร้านสมุนไพร",
            "persona_seed": "หญิงชราผู้เคร่งศาสนา",
        }
        world["dynamic_rooms"]["town_riverside"]["npcs"].append("sister_eleanor")
        world["scene_npcs"] = ["elara_vane", "sister_eleanor"]

        tiers = llm_handler.build_system_prompt_tiers(player, world)
        t2 = tiers[2]
        self.assertIn("NPCs Currently Standing With the Player", t2)
        self.assertIn("Other NPCs Elsewhere in This Area", t2)
        self.assertNotIn("Local NPCs in Current Scene:", t2)
        current_part, other_part = t2.split("Other NPCs Elsewhere in This Area", 1)
        self.assertIn("sister_eleanor", current_part)
        self.assertNotIn("innkeeper_mira", current_part)
        self.assertNotIn("captain_valdis", current_part)
        self.assertIn("innkeeper_mira", other_part)
        self.assertIn("captain_valdis", other_part)
        self.assertIn("kier_weaponsmith", other_part)


if __name__ == "__main__":
    unittest.main()
