"""
test_phase2_character_creation.py — Unit and API tests for Phase 2 (5-step character creation).
Covers creation catalog, live preview (D5, D6, D20, class display format), creation persistence,
overlap/point-buy/cantrip rejection, duplicate prevention, and zero LLM calls.
"""

import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient

import state_manager as sm
from api.main import app
from api.session_store import session_store


class TestPhase2CharacterCreation(unittest.TestCase):

    def setUp(self):
        session_store.clear_session()
        self.client = TestClient(app)
        self.fighter_stats = {"STR": 15, "DEX": 13, "CON": 14, "INT": 10, "WIS": 12, "CHA": 8}
        self.wizard_stats = {"STR": 8, "DEX": 14, "CON": 14, "INT": 15, "WIS": 10, "CHA": 10}

    def tearDown(self):
        session_store.clear_session()

    def test_creation_catalog_counts_display_format_d5_d6_d20(self):
        r = self.client.get("/api/catalogs/creation")
        self.assertEqual(r.status_code, 200)
        data = r.json()

        # 7 races with Dwarf/Halfling speed = 25 (D5), English trait name + Thai description
        races = {item["id"]: item for item in data["races"]}
        self.assertEqual(len(races), 7)
        self.assertEqual(races["dwarf"]["speed"], 25)
        self.assertEqual(races["halfling"]["speed"], 25)
        self.assertEqual(races["human"]["speed"], 30)
        self.assertEqual(races["human"]["trait"], "Versatile")
        self.assertRegex(races["human"]["trait_description"], r"[\u0E00-\u0E7F]")
        self.assertRegex(races["dragonborn"]["trait_description"], r"[\u0E00-\u0E7F]")

        # 7 backgrounds including Entertainer, Thai description + G/S/C purse (never GP)
        bgs = {item["id"]: item for item in data["backgrounds"]}
        self.assertEqual(len(bgs), 7)
        self.assertIn("entertainer", bgs)
        self.assertEqual(bgs["folk_hero"]["starting_currency"], {"gp": 10, "sp": 5, "cp": 30, "text": "10 G 5 S 30 C"})
        self.assertIn("G", bgs["folk_hero"]["starting_gold_text"])
        self.assertNotIn("GP", bgs["folk_hero"]["starting_gold_text"])
        self.assertRegex(bgs["folk_hero"]["equipment_note"], r"[\u0E00-\u0E7F]")

        # 12 classes with "{ไทย} ({English})" display format
        classes = {item["id"]: item for item in data["classes"]}
        self.assertEqual(len(classes), 12)
        self.assertEqual(classes["fighter"]["display_label"], "นักรบ (Fighter)")
        self.assertEqual(classes["wizard"]["display_label"], "จอมเวท (Wizard)")
        # Spell descriptions are Thai while English spell names remain
        wiz_sp = classes["wizard"]["level1_spells_readonly"][0]
        self.assertRegex(wiz_sp["description"], r"[\u0E00-\u0E7F]")

        # D20: Fighter Defence exact catalog spelling
        f_styles = {fs["id"]: fs for fs in classes["fighter"]["fighting_styles"]}
        self.assertEqual(f_styles["defence"]["name"], "Defence")

        # D6: cantrip_choose_count <= len(cantrip_options) for every class
        for cid, cdata in classes.items():
            self.assertLessEqual(
                cdata["cantrip_choose_count"],
                len(cdata["cantrip_options"]),
                f"Class {cid} cantrip cap exceeds available pool!",
            )
        self.assertEqual(classes["druid"]["cantrip_choose_count"], 2)
        self.assertEqual(classes["sorcerer"]["cantrip_choose_count"], 4)
        self.assertEqual(classes["wizard"]["cantrip_choose_count"], 3)
        self.assertEqual(classes["paladin"]["cantrip_choose_count"], 0)
        self.assertEqual(classes["fighter"]["cantrip_choose_count"], 0)

    def test_preview_step1_no_class_and_step2_fighter_defence_ac19(self):
        # Step 1: no class yet -> has_class False, hp_max/ac None, Dwarf speed 25
        r1 = self.client.post(
            "/api/characters/preview",
            json={"name": "Thorin", "race_id": "dwarf", "background_id": "soldier"},
        )
        self.assertEqual(r1.status_code, 200)
        p1 = r1.json()
        self.assertFalse(p1["has_class"])
        self.assertIsNone(p1["hp_max"])
        self.assertIsNone(p1["ac"])
        self.assertEqual(p1["speed"], 25)
        self.assertEqual(p1["starting_currency"]["text"], "20 G 5 S 30 C")

        # Step 2/3/4: Fighter + Human + Folk Hero + Defence -> AC 19
        r2 = self.client.post(
            "/api/characters/preview",
            json={
                "name": "Valeros",
                "race_id": "human",
                "class_id": "fighter",
                "background_id": "folk_hero",
                "subclass_id": "battle_master",
                "fighting_style_id": "defence",
                "base_stats": self.fighter_stats,
                "chosen_skills": ["Acrobatics", "Athletics"],
            },
        )
        self.assertEqual(r2.status_code, 200)
        p2 = r2.json()
        self.assertTrue(p2["has_class"])
        self.assertEqual(p2["class_display"], "นักรบ (Fighter)")
        self.assertEqual(p2["ac"], 19)
        self.assertIn("Chain Mail", p2["ac_breakdown"])
        self.assertIn("Defence", p2["ac_breakdown"])
        self.assertEqual(p2["point_buy_spent"], 27)
        self.assertEqual(p2["point_buy_remaining"], 0)
        self.assertTrue(p2["point_buy_valid"])
        self.assertTrue(p2["skills_valid"])

        locked_skills = {
            o["skill"] for o in p2["skill_options"]["options"] if o["locked_by_background"]
        }
        self.assertEqual(locked_skills, {"Animal Handling", "Survival"})

        # Thai hover metadata for skills and ability scores + '+0' zero modifier format
        sk_map = {o["skill"]: o for o in p2["skill_options"]["options"]}
        self.assertEqual(sk_map["Athletics"]["ability"], "STR")
        self.assertRegex(sk_map["Athletics"]["label_th"], r"[\u0E00-\u0E7F]")
        self.assertRegex(sk_map["Athletics"]["description_th"], r"[\u0E00-\u0E7F]")

        stat_map = {st["stat"]: st for st in p2["stats"]}
        self.assertRegex(stat_map["STR"]["label_th"], r"[\u0E00-\u0E7F]")
        self.assertRegex(stat_map["STR"]["description_th"], r"[\u0E00-\u0E7F]")
        # Fighter Human INT = 10 + 1 = 11 -> modifier 0 -> '+0'
        self.assertEqual(stat_map["INT"]["modifier"], 0)
        self.assertEqual(stat_map["INT"]["modifier_text"], "+0")

        # Overlapping background skill rejected in preview
        r_bad_sk = self.client.post(
            "/api/characters/preview",
            json={
                "race_id": "human",
                "class_id": "fighter",
                "background_id": "folk_hero",
                "base_stats": self.fighter_stats,
                "chosen_skills": ["Acrobatics", "Animal Handling"],
            },
        )
        self.assertEqual(r_bad_sk.status_code, 200)
        self.assertFalse(r_bad_sk.json()["skills_valid"])

    def test_preview_spells_wizard_druid_sorcerer_and_cleric_bonus(self):
        # Wizard: 3 selectable cantrips + 4 read-only Lv.1 spells
        rw = self.client.post(
            "/api/characters/preview",
            json={"race_id": "elf", "class_id": "wizard", "background_id": "sage"},
        )
        self.assertEqual(rw.status_code, 200)
        sw = rw.json()["spell_options"]
        self.assertTrue(sw["has_spells"])
        self.assertEqual(sw["cantrip_choose_count"], 3)
        self.assertEqual(len(sw["level1_spells_readonly"]), 4)
        self.assertEqual(sw["level1_slots_max"], 2)

        # Cleric Light Domain bonus spells check (if catalog declares bonus_spells)
        rc = self.client.post(
            "/api/characters/preview",
            json={
                "race_id": "human",
                "class_id": "cleric",
                "background_id": "acolyte",
                "subclass_id": "light_domain",
            },
        )
        self.assertEqual(rc.status_code, 200)
        sc = rc.json()["spell_options"]
        self.assertTrue(sc["has_spells"])
        self.assertEqual(sc["cantrip_choose_count"], 3)
        self.assertGreaterEqual(len(sc["level1_spells_readonly"]), 5)

    def test_create_character_persistence_zero_llm_and_validation_errors(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            saves_dir = os.path.join(tmpdir, "saves")
            world_dir = os.path.join(tmpdir, "world_saves")
            backup_dir = os.path.join(tmpdir, "save_backups")
            os.makedirs(saves_dir, exist_ok=True)
            os.makedirs(world_dir, exist_ok=True)
            os.makedirs(backup_dir, exist_ok=True)

            with patch.object(sm, "SAVES_DIR", saves_dir), \
                 patch.object(sm, "WORLD_SAVES_DIR", world_dir), \
                 patch.object(sm, "BACKUP_DIR", backup_dir), \
                 patch("llm_handler.generate_narrative_response", side_effect=AssertionError("Must not call LLM!")):

                # 1. Valid Fighter creation
                rf = self.client.post(
                    "/api/characters",
                    json={
                        "name": "Valeros",
                        "race_id": "human",
                        "class_id": "fighter",
                        "background_id": "folk_hero",
                        "subclass_id": "battle_master",
                        "fighting_style_id": "defence",
                        "base_stats": self.fighter_stats,
                        "chosen_skills": ["Acrobatics", "Athletics"],
                        "chosen_cantrips": [],
                    },
                )
                self.assertEqual(rf.status_code, 200)
                sf = rf.json()
                self.assertTrue(sf["active"])
                self.assertEqual(sf["character_name"], "Valeros")
                self.assertFalse(sf["context_flags"]["has_spells"])
                self.assertEqual(sf["player"]["ac"], 19)
                self.assertTrue(os.path.isfile(os.path.join(saves_dir, "Valeros.json")))
                self.assertTrue(os.path.isfile(os.path.join(world_dir, "Valeros_world.json")))

                # 2. Duplicate character name -> 409
                r_dup = self.client.post(
                    "/api/characters",
                    json={
                        "name": "Valeros",
                        "race_id": "human",
                        "class_id": "fighter",
                        "background_id": "folk_hero",
                        "base_stats": self.fighter_stats,
                        "chosen_skills": ["Acrobatics", "Athletics"],
                    },
                )
                self.assertEqual(r_dup.status_code, 409)

                # 3. Overlapping background skill -> 400
                r_ov = self.client.post(
                    "/api/characters",
                    json={
                        "name": "OverlapHero",
                        "race_id": "human",
                        "class_id": "fighter",
                        "background_id": "folk_hero",
                        "base_stats": self.fighter_stats,
                        "chosen_skills": ["Acrobatics", "Animal Handling"],
                    },
                )
                self.assertEqual(r_ov.status_code, 400)

                # 4. Over-budget point-buy -> 400
                r_pb = self.client.post(
                    "/api/characters",
                    json={
                        "name": "OverStatHero",
                        "race_id": "human",
                        "class_id": "fighter",
                        "background_id": "folk_hero",
                        "base_stats": {"STR": 15, "DEX": 15, "CON": 15, "INT": 15, "WIS": 8, "CHA": 8},
                        "chosen_skills": ["Acrobatics", "Athletics"],
                    },
                )
                self.assertEqual(r_pb.status_code, 400)

                # 5. Valid Wizard creation with 3 cantrips -> has_spells True
                rw = self.client.post(
                    "/api/characters",
                    json={
                        "name": "Ezren",
                        "race_id": "elf",
                        "class_id": "wizard",
                        "background_id": "sage",
                        "subclass_id": "evocation",
                        "base_stats": self.wizard_stats,
                        "chosen_skills": ["Investigation", "Religion"],
                        "chosen_cantrips": ["fire_bolt", "shocking_grasp", "ray_of_frost"],
                    },
                )
                self.assertEqual(rw.status_code, 200)
                self.assertTrue(rw.json()["context_flags"]["has_spells"])

                # 6. Wrong cantrip count -> 400
                r_cant = self.client.post(
                    "/api/characters",
                    json={
                        "name": "BadCantripWiz",
                        "race_id": "elf",
                        "class_id": "wizard",
                        "background_id": "sage",
                        "base_stats": self.wizard_stats,
                        "chosen_skills": ["Investigation", "Religion"],
                        "chosen_cantrips": ["fire_bolt"],
                    },
                )
                self.assertEqual(r_cant.status_code, 400)


if __name__ == "__main__":
    unittest.main()
