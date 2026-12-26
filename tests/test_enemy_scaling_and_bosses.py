"""
tests/test_enemy_scaling_and_bosses.py — Unit tests for Lv.1-12 monster/NPC bounds,
CR 3-10 catalog monsters, single-pass generated_monsters + is_boss/boss_surface,
Boss Phase 2 scaling, and CombatEnemyDTO serialization.
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import combat_manager
import llm_handler
import validation
from api.serializers import serialize_combat_state
from validators.entities import (
    MONSTER_BOUNDS_BY_LEVEL,
    NPC_BOUNDS_BY_LEVEL,
    validate_generated_monster,
    validate_generated_npc,
)


def _fresh_world():
    return {
        "schema_version": 4,
        "current_location": "town_riverside",
        "visited_rooms": ["town_riverside"],
        "dynamic_rooms": {},
        "cleared_rooms": [],
        "collected_loot": [],
        "npc_relationships": {},
        "party": {"companions": []},
        "quest_log": {"main": [], "side": []},
        "combat_state": None,
        "generated_monsters": {},
    }


def _fresh_player(level: int = 10):
    return {
        "schema_version": 4,
        "name": "Star",
        "class": "bard",
        "class_name": "Bard",
        "level": level,
        "hp": {"current": 65, "max": 65},
        "ac": 16,
        "stats": {"STR": 10, "DEX": 14, "CON": 14, "INT": 12, "WIS": 12, "CHA": 18},
        "proficiency_bonus": 4,
        "proficient_skills": ["persuasion"],
        "proficient_saves": ["DEX", "CHA"],
        "concentration": None,
        "death_saves": {"success": 0, "fail": 0},
        "status": "normal",
        "gold": 100,
        "currency": {"gold": 100, "silver": 0, "copper": 0},
        "inventory": [{"item_id": "dagger", "equipped": True, "quantity": 1}],
        "active_conditions": [],
        "roll_log": [],
        "xp_current": 0,
        "spell_slots": {},
    }


class TestEnemyScalingAndBosses(unittest.TestCase):
    def test_monster_and_npc_bounds_lv1_to_12(self):
        self.assertEqual(set(MONSTER_BOUNDS_BY_LEVEL.keys()), set(range(1, 13)))
        self.assertEqual(set(NPC_BOUNDS_BY_LEVEL.keys()), set(range(1, 13)))

        lv10_boss = {
            "name": "Frost Lich Sovereign",
            "hp": 240,
            "ac": 19,
            "stats": {"STR": 25, "DEX": 14, "CON": 22, "INT": 20, "WIS": 16, "CHA": 18},
            "attacks": [
                {
                    "name": "Glacial Ruin",
                    "attack_bonus": 10,
                    "damage": "4d10+6",
                    "damage_type": "cold",
                    "applies_condition": None,
                    "ranged": True,
                }
            ],
            "xp_value": 5500,
            "gold_drop": {"min": 100, "max": 350},
            "challenge_rating": 10.0,
            "is_boss": True,
            "boss_surface": "ice",
        }
        res_ok = validate_generated_monster(lv10_boss, player_level=10)
        self.assertIsNotNone(res_ok)
        self.assertTrue(res_ok.get("is_boss"))
        self.assertEqual(res_ok.get("boss_surface"), "ice")
        self.assertEqual(res_ok["gold_drop"], {"min": 100, "max": 350})
        self.assertEqual(res_ok["stats"]["STR"], 25)

        # Must be rejected at level 1
        self.assertIsNone(validate_generated_monster(lv10_boss, player_level=1))

        # Overpowered monster exceeding Lv.12 cap (320) must be dropped
        lv12_op = dict(lv10_boss, hp=400)
        self.assertIsNone(validate_generated_monster(lv12_op, player_level=12))

        # Lv.10 NPC bounds allow HP 150 and AC 19
        npc_res = validate_generated_npc({"name": "Archmage Vera", "hp": 150, "ac": 19}, player_level=10)
        self.assertIsNotNone(npc_res)
        self.assertEqual(npc_res["hp"]["max"], 150)

        # Boolean stat rejected cleanly
        bool_stat = dict(lv10_boss, stats={"STR": True, "DEX": 10, "CON": 10, "INT": 10, "WIS": 10, "CHA": 10})
        self.assertIsNone(validate_generated_monster(bool_stat, player_level=10))

        # Invalid boss_surface is stripped while keeping is_boss
        bad_surf = dict(lv10_boss, boss_surface="lava")
        res_bad_surf = validate_generated_monster(bad_surf, player_level=10)
        self.assertIsNotNone(res_bad_surf)
        self.assertTrue(res_bad_surf.get("is_boss"))
        self.assertNotIn("boss_surface", res_bad_surf)

    def test_single_pass_generated_boss_combat_and_phase2(self):
        world = _fresh_world()
        player = _fresh_player(level=6)
        payload = {
            "suggestions": ["โจมตีนักฆ่าเงา", "ตั้งท่าป้องกัน", "ใช้เวทมนตร์"],
            "state_updates": {"hp_change": None},
            "generated_monsters": {
                "shadow_blade_boss": {
                    "name": "Shadow Blade Boss",
                    "hp": 120,
                    "ac": 17,
                    "stats": {"STR": 14, "DEX": 19, "CON": 16, "INT": 14, "WIS": 12, "CHA": 12},
                    "attacks": [
                        {
                            "name": "Venom Strike",
                            "attack_bonus": 8,
                            "damage": "2d8+4",
                            "damage_type": "acid",
                            "applies_condition": "poisoned",
                            "ranged": False,
                        }
                    ],
                    "xp_value": 2000,
                    "gold_drop": {"min": 40, "max": 120},
                    "challenge_rating": 6.0,
                    "is_boss": True,
                    "boss_surface": "acid",
                }
            },
            "combat_start": {"enemies": ["shadow_blade_boss"]},
        }
        raw = f"นักฆ่าเงากระโดดลงมาจากหลังคา!\n```json\n{json.dumps(payload, ensure_ascii=False)}\n```"
        narrative, suggs, _, status, ext = llm_handler.parse_single_pass_with_status(
            raw, world_state=world, player_state=player
        )
        self.assertEqual(status, "ok")
        self.assertIn("นักฆ่าเงา", narrative)
        self.assertEqual(len(suggs), 3)
        self.assertIsInstance(ext, dict)
        enemies = (ext.get("combat_start") or {}).get("enemies") or []
        self.assertEqual(len(enemies), 1)
        self.assertTrue(enemies[0].startswith("gen_mon_"))

        cs = combat_manager.start_combat(enemies, player, world)
        self.assertIsNotNone(cs)
        dto_before = serialize_combat_state("Star", player, world)
        self.assertEqual(len(dto_before.enemies), 1)
        e_dto = dto_before.enemies[0]
        self.assertTrue(e_dto.is_boss)
        self.assertFalse(e_dto.phase2_active)
        self.assertEqual(e_dto.challenge_rating, 6.0)
        self.assertEqual(e_dto.temp_hp, 0)

        boss = cs["enemies"][0]
        boss["hp"]["current"] = 50  # <= 50% of 120
        bp = combat_manager.check_and_trigger_boss_phase(boss, cs)
        self.assertIsNotNone(bp)
        self.assertEqual(bp["surface_applied"], "acid")
        self.assertEqual(bp["temp_hp_granted"], 24)  # 120 // 5

        dto_after = serialize_combat_state("Star", player, world)
        e_after = dto_after.enemies[0]
        self.assertTrue(e_after.is_boss)
        self.assertTrue(e_after.phase2_active)
        self.assertEqual(e_after.temp_hp, 24)

    def test_mid_high_catalog_monsters_and_boss_phases(self):
        cat = combat_manager._get_monster_catalog()
        expected = [
            "owlbear",
            "veteran_knight",
            "shadow_assassin",
            "ettin",
            "troll",
            "vampire_spawn",
            "wyvern",
            "stone_golem_guardian",
            "frost_giant_warlord",
            "young_red_dragon",
        ]
        for mid in expected:
            self.assertIn(mid, cat, f"Missing catalog monster: {mid}")

        # Test young_red_dragon phase 2 -> fire
        w_dragon = _fresh_world()
        p = _fresh_player(level=10)
        cs_dragon = combat_manager.start_combat(["young_red_dragon"], p, w_dragon)
        self.assertIsNotNone(cs_dragon)
        dragon = cs_dragon["enemies"][0]
        self.assertEqual(dragon.get("monster_id"), "young_red_dragon")
        dragon["hp"]["current"] = dragon["hp"]["max"] // 2
        bp_dragon = combat_manager.check_and_trigger_boss_phase(dragon, cs_dragon)
        self.assertIsNotNone(bp_dragon)
        self.assertEqual(bp_dragon["surface_applied"], "fire")
        self.assertEqual(bp_dragon["temp_hp_granted"], 35)

        # Test frost_giant_warlord phase 2 -> ice
        w_giant = _fresh_world()
        cs_giant = combat_manager.start_combat(["frost_giant_warlord"], p, w_giant)
        self.assertIsNotNone(cs_giant)
        giant = cs_giant["enemies"][0]
        giant["hp"]["current"] = giant["hp"]["max"] // 2
        bp_giant = combat_manager.check_and_trigger_boss_phase(giant, cs_giant)
        self.assertIsNotNone(bp_giant)
        self.assertEqual(bp_giant["surface_applied"], "ice")
        self.assertEqual(bp_giant["temp_hp_granted"], 28)

    def test_single_pass_directive_mentions_generated_monsters(self):
        self.assertIn('"generated_monsters"', llm_handler.SINGLE_PASS_DIRECTIVE)
        self.assertIn('"is_boss"', llm_handler.SINGLE_PASS_DIRECTIVE)
        self.assertIn("young_red_dragon", llm_handler.SINGLE_PASS_DIRECTIVE)


if __name__ == "__main__":
    unittest.main()
