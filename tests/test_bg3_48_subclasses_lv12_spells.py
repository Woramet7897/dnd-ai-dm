"""
tests/test_bg3_48_subclasses_lv12_spells.py — Tests for 48 BG3/5e Subclasses, Level 1-12,
12 Feats, Hexblade/Bladesinging/Swashbuckler/Oathbreaker/Crown mechanics, and
Manual Level-Up Spell Picking & Swapping API.
"""

import json
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import character_creator
import combat_manager as cm
import paths
import state_manager as sm
from api.main import app
from api.session_store import session_store


class TestBg3Expansion(unittest.TestCase):
    def setUp(self):
        self.base_stats = {"STR": 14, "DEX": 14, "CON": 14, "INT": 14, "WIS": 12, "CHA": 16}
        self.world = {
            "schema_version": 4,
            "current_location": "town_riverside",
            "visited_rooms": ["town_riverside"],
            "cleared_rooms": [],
            "dynamic_rooms": {},
            "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
            "narrative_log": [],
            "combat_state": None,
            "party": {"companions": []},
            "notice_board": {"entries": [], "last_refreshed_day": 1},
        }

    def tearDown(self):
        session_store.clear_session()

    def test_48_subclasses_and_76_spells_catalog(self):
        with open(os.path.join(paths.CATALOG_DIR, "classes_catalog.json"), "r", encoding="utf-8") as f:
            classes = json.load(f)
        self.assertEqual(len(classes), 12)
        total_subs = sum(len(v["subclasses"]) for v in classes.values())
        self.assertEqual(total_subs, 48)
        for cid, cdata in classes.items():
            self.assertEqual(len(cdata["subclasses"]), 4, f"{cid} should have 4 subclasses")
            for lv in range(1, 13):
                self.assertIn(str(lv), cdata["features_by_level"], f"{cid} missing level {lv}")

        self.assertIn("the_hexblade", classes["warlock"]["subclasses"])
        self.assertIn("oathbreaker", classes["paladin"]["subclasses"])
        self.assertIn("oath_of_the_crown", classes["paladin"]["subclasses"])
        self.assertIn("bladesinging", classes["wizard"]["subclasses"])
        self.assertIn("swashbuckler", classes["rogue"]["subclasses"])

        with open(os.path.join(paths.CATALOG_DIR, "spell_catalog.json"), "r", encoding="utf-8") as f:
            spells = json.load(f)
        self.assertGreaterEqual(len(spells), 76)
        for sid in ("ice_storm", "wall_of_fire", "cone_of_cold", "chain_lightning", "disintegrate", "heal"):
            self.assertIn(sid, spells)

    def test_level_1_to_12_progression_slots_prof_and_asi(self):
        wizard = character_creator.create_character(
            "Gale12", "Human", "Wizard", "Sage", self.base_stats, subclass="bladesinging"
        )
        wizard["xp_current"] = 120000
        levels_gained = 0
        while sm.check_level_up(wizard):
            res = sm.apply_level_up(wizard)
            self.assertTrue(res["leveled_up"])
            levels_gained += 1

        self.assertEqual(levels_gained, 11)
        self.assertEqual(wizard["level"], 12)
        self.assertFalse(sm.check_level_up(wizard))
        self.assertEqual(wizard["proficiency_bonus"], 4)
        self.assertEqual(wizard["spell_slots"]["6"]["max"], 1)
        self.assertEqual(wizard["pending_level_up_choices"], 3)  # Lv.4, Lv.8, Lv.12
        self.assertEqual(wizard["pending_cantrip_picks"], 2)     # Lv.4, Lv.10
        self.assertEqual(wizard["pending_spell_picks"], 22)      # 2 per level x 11 levels
        self.assertEqual(wizard["pending_spell_swaps"], 1)

        # Fighter gets 4 ASI/Feats (Lv.4, 6, 8, 12)
        fighter = character_creator.create_character(
            "Laezel12", "Human", "Fighter", "Soldier", self.base_stats, subclass="arcane_archer"
        )
        fighter["xp_current"] = 120000
        while sm.check_level_up(fighter):
            sm.apply_level_up(fighter)
        self.assertEqual(fighter["level"], 12)
        self.assertEqual(fighter["pending_level_up_choices"], 4)
        self.assertEqual(fighter["class_resources"]["superiority_dice"]["max"], 5)

    def test_warlock_hexblade_cha_weapon_and_3_eb_beams_at_lv11(self):
        stats = {"STR": 8, "DEX": 12, "CON": 14, "INT": 10, "WIS": 10, "CHA": 18}
        hex_w = character_creator.create_character(
            "Hexy", "Human", "Warlock", "Charlatan", stats, subclass="the_hexblade"
        )
        self.assertIn("shield_spell", hex_w["known_spells"])
        hex_w["inventory"].append({"item_id": "longsword", "quantity": 1, "equipped": True})
        # Level to 11 before starting combat -> Eldritch Blast fires 3 beams!
        hex_w["xp_current"] = 90000
        while sm.check_level_up(hex_w):
            sm.apply_level_up(hex_w)
        cs = cm.start_combat(["goblin_scout"], hex_w, self.world)
        # Melee attack uses CHA (+4) + prof (+4 at Lv.11) = +8!
        sword_atk = next(a for a in cs["player_combatant"]["attacks"] if "Longsword" in a["name"])
        self.assertEqual(sword_atk["attack_bonus"], 8)
        cs["enemies"][0]["hp"] = {"current": 100, "max": 100}
        with patch("state_manager._roll_d20", return_value=18):
            eb = sm.cast_spell(cs["player_combatant"], cs["enemies"][0], "eldritch_blast", hex_w, self.world)
        self.assertEqual(eb["projectiles_fired"], 3)

    def test_bladesinging_ac_oath_crown_ac_and_swashbuckler_init(self):
        wiz = character_creator.create_character(
            "Singer", "Human", "Wizard", "Sage", {"STR": 8, "DEX": 14, "CON": 12, "INT": 16, "WIS": 10, "CHA": 10},
            subclass="bladesinging",
        )
        # 10 + DEX(+2) + INT(+3) = 15
        self.assertEqual(wiz["ac"], 15)

        crown = character_creator.create_character(
            "Guard", "Human", "Paladin", "Soldier", self.base_stats, subclass="oath_of_the_crown"
        )
        # chain_mail(16) + shield(2) + crown(1) = 19
        self.assertEqual(crown["ac"], 19)
        self.assertIn("command", crown["known_spells"])

        oathb = character_creator.create_character(
            "Fallen", "Human", "Paladin", "Outlander", self.base_stats, subclass="oathbreaker"
        )
        self.assertIn("hellish_rebuke", oathb["known_spells"])

        swash = character_creator.create_character(
            "Jack", "Human", "Rogue", "Charlatan", {"STR": 10, "DEX": 14, "CON": 12, "INT": 10, "WIS": 10, "CHA": 16},
            subclass="swashbuckler",
        )
        with patch("combat_manager._roll_d20", return_value=10):
            cm.roll_initiative([swash])
        # 10 + DEX(+2) + CHA(+3) = 15
        self.assertEqual(swash["initiative"], 15)

    def test_12_feats_and_new_feat_effects(self):
        self.assertEqual(len(sm.BG3_FEATS), 12)
        p = character_creator.create_character("HeroF", "Human", "Fighter", "Soldier", {"STR": 15, "DEX": 12, "CON": 14, "INT": 10, "WIS": 10, "CHA": 10})
        p["pending_level_up_choices"] = 3
        ok1, _ = sm.apply_feat_or_asi(p, "feat", feat_id="tavern_brawler")
        ok2, _ = sm.apply_feat_or_asi(p, "feat", feat_id="heavy_armor_master")
        ok3, _ = sm.apply_feat_or_asi(p, "feat", feat_id="mobile")
        self.assertTrue(ok1 and ok2 and ok3)
        self.assertEqual(p["stats"]["STR"], 18)  # 15 + 1 (Human) + 1 (TB) + 1 (HAM)

        from api.serializers import _resolve_race_speed
        self.assertEqual(_resolve_race_speed(p), 40)

    @patch("api.routers.levelup._persist")
    def test_api_levelup_learn_and_swap_spells(self, _mock_persist):
        wiz = character_creator.create_character(
            "SpellPicker", "Human", "Wizard", "Sage", self.base_stats, subclass="evocation"
        )
        wiz["xp_current"] = 14000  # Lv.6 -> unlocks Lv.3 spells!
        while sm.check_level_up(wiz):
            sm.apply_level_up(wiz)
        session_store.set_session("QA_SpellPick", wiz, self.world)
        client = TestClient(app)

        st = client.get("/api/levelup").json()
        self.assertEqual(st["level"], 6)
        self.assertEqual(len(st["feats"]), 12)
        self.assertEqual(st["max_spell_level"], 3)
        self.assertGreater(st["pending_spell_picks"], 0)
        self.assertEqual(st["pending_cantrip_picks"], 1)
        self.assertEqual(st["pending_spell_swaps"], 1)
        self.assertTrue(any(s["id"] == "fireball" for s in st["available_spells"]))

        # Learn fireball manually
        r_learn = client.post("/api/levelup/learn-spell", json={"spell_id": "fireball", "is_cantrip": False})
        self.assertEqual(r_learn.status_code, 200)
        self.assertIn("fireball", wiz["known_spells"])

        # Learn a cantrip manually
        avail_c = st["available_cantrips"][0]["id"]
        r_c = client.post("/api/levelup/learn-spell", json={"spell_id": avail_c, "is_cantrip": True})
        self.assertEqual(r_c.status_code, 200)
        self.assertIn(avail_c, wiz["known_spells"])
        self.assertEqual(wiz["pending_cantrip_picks"], 0)

        # Swap one leveled spell for another
        forget_id = r_learn.json()["levelup"]["swappable_known_spells"][0]["id"]
        learn_id = next(s["id"] for s in r_learn.json()["levelup"]["available_spells"] if s["id"] != "fireball")
        r_swap = client.post(
            "/api/levelup/swap-spell",
            json={"forget_spell_id": forget_id, "learn_spell_id": learn_id},
        )
        self.assertEqual(r_swap.status_code, 200)
        self.assertNotIn(forget_id, wiz["known_spells"])
        self.assertIn(learn_id, wiz["known_spells"])
        self.assertEqual(wiz["pending_spell_swaps"], 0)


if __name__ == "__main__":
    unittest.main()
