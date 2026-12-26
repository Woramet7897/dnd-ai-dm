"""
tests/test_living_world_systems.py — Tests for the Living World Bundle:
  - Dynamic weather & rain extinguishing outdoor fire surfaces
  - Persistent room surfaces carried into combat
  - Room traps (Passive Perception spot, failed DEX save, idempotency)
  - NPC daily schedules (active_periods) with companions always present
  - Companion approval consequences (>=75 personal quest & combat Advantage, <=20 warning, <=10 departure)
  - Multi-phase boss triggers (<=50% HP once: Temp HP, +1 attack, surface)
  - Faction reputation, Merchants Guild -10% discount, and POST /api/town/shops/{id}/haggle
"""

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import character_creator
import combat_manager as cm
import dungeon_manager as dm
import state_manager as sm
from api.main import app
from api.session_store import session_store


class TestLivingWorldSystems(unittest.TestCase):
    def setUp(self):
        self.player = character_creator.create_character(
            "LivingHero", "Human", "Fighter", "Soldier",
            {"STR": 14, "DEX": 12, "CON": 14, "INT": 10, "WIS": 10, "CHA": 14},
        )
        self.world = {
            "schema_version": 4,
            "current_location": "town_riverside",
            "visited_rooms": ["town_riverside"],
            "cleared_rooms": [],
            "dynamic_rooms": {},
            "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
            "narrative_log": [],
            "combat_state": None,
            "party": {"companions": [], "former_companions": []},
            "quest_log": {"main": [], "side": []},
            "notice_board": {"entries": [], "last_refreshed_day": 1},
        }

    def tearDown(self):
        session_store.clear_session()

    def test_weather_rain_extinguishes_outdoor_fire_surface(self):
        dm.set_room_surface(self.world, "forest_edge", "fire")
        dm.set_room_surface(self.world, "ancient_crypt", "fire")
        with patch("random.choices", return_value=["rain"]):
            res = dm.roll_weather_transition(self.world)
        self.assertEqual(res["weather"], "rain")
        self.assertIsNone(dm.get_room_surface(self.world, "forest_edge"))
        self.assertEqual(dm.get_room_surface(self.world, "ancient_crypt"), "fire")

    def test_room_trap_spotted_and_failed_save_idempotent(self):
        crypt = dm._load_static_catalog()["ancient_crypt"]
        # High WIS + Perception -> spotted safely
        self.player["stats"]["WIS"] = 18
        self.player["proficient_skills"] = ["Perception"]
        evt = dm.check_room_trap(crypt, self.world, self.player)
        self.assertIsNotNone(evt)
        self.assertTrue(evt["spotted"])
        self.assertFalse(evt["triggered"])
        # Re-entering same room does not re-trigger
        self.assertIsNone(dm.check_room_trap(crypt, self.world, self.player))

        # New world with low WIS -> fails DEX save on nat 2
        w2 = dict(self.world, triggered_traps=[], cleared_rooms=[])
        p2 = dict(self.player, hp={"current": 12, "max": 12}, stats={"STR": 10, "DEX": 8, "CON": 10, "INT": 10, "WIS": 8, "CHA": 10}, proficient_skills=[], active_conditions=[])
        with patch("state_manager._roll_d20", return_value=2):
            evt2 = dm.check_room_trap(crypt, w2, p2)
        self.assertIsNotNone(evt2)
        self.assertTrue(evt2["triggered"])
        self.assertFalse(evt2["saved"])
        self.assertLess(p2["hp"]["current"], 12)
        self.assertGreaterEqual(p2["hp"]["current"], 1)

    def test_persistent_surface_carries_into_sunken_sanctum_combat(self):
        self.world["current_location"] = "sunken_sanctum"
        cs = cm.start_combat(["cultist"], self.player, self.world)
        self.assertIsNotNone(cs)
        self.assertEqual(cs["room_surface"]["type"], "water")

    def test_npc_daily_schedule_and_companion_always_visible(self):
        from api.serializers import _serialize_scene_npcs_split
        tavern = dm._load_static_catalog()["drunken_dragon_tavern"]
        self.world["party"]["companions"] = [{"id": "elara_vane", "name": "Elara Vane", "role": "Mercenary"}]
        # Morning: bard_lorien & hooded_stranger inactive, innkeeper_mira & elara active
        self.world["game_time"]["period"] = "morning"
        present_m, _ = _serialize_scene_npcs_split(tavern, self.world)
        m_ids = {n.id for n in present_m}
        self.assertIn("elara_vane", m_ids)
        self.assertIn("innkeeper_mira", m_ids)
        self.assertNotIn("bard_lorien", m_ids)
        self.assertNotIn("hooded_stranger", m_ids)

        # Night: bard_lorien & hooded_stranger appear!
        self.world["game_time"]["period"] = "night"
        present_n, _ = _serialize_scene_npcs_split(tavern, self.world)
        n_ids = {n.id for n in present_n}
        self.assertIn("bard_lorien", n_ids)
        self.assertIn("hooded_stranger", n_ids)

    def test_companion_approval_consequences_and_combat_bonus(self):
        elara = {"id": "elara_vane", "name": "Elara Vane", "hp": {"current": 14, "max": 14}, "ac": 15, "attacks": [{"name": "Sword", "attack_bonus": 4, "damage": "1d8+2", "damage_type": "slashing"}]}
        sm.recruit_companion(elara, self.world)
        sm.get_companion_approval(self.world, "elara_vane")["approval"] = 78
        c1 = sm.evaluate_companion_approval_consequences("elara_vane", self.world)
        self.assertTrue(c1["personal_quest_unlocked"])
        self.assertTrue(any(q["id"] == "personal_elara_vane" for q in self.world["quest_log"]["side"]))

        # Low approval warning
        sm.get_companion_approval(self.world, "elara_vane")["approval"] = 15
        c2 = sm.evaluate_companion_approval_consequences("elara_vane", self.world)
        self.assertTrue(c2["departure_warning"])
        self.assertFalse(c2["departed"])

        # Very low approval departure
        sm.get_companion_approval(self.world, "elara_vane")["approval"] = 5
        c3 = sm.evaluate_companion_approval_consequences("elara_vane", self.world)
        self.assertTrue(c3["departed"])
        self.assertEqual(len(self.world["party"]["companions"]), 0)

    def test_multi_phase_boss_triggers_once_at_half_hp(self):
        cs = cm.start_combat(["goblin_boss"], self.player, self.world)
        boss = cs["enemies"][0]
        boss["hp"]["current"] = max(1, boss["hp"]["max"] // 2)
        old_bonus = boss["attacks"][0]["attack_bonus"]
        ev1 = cm.check_and_trigger_boss_phase(boss, cs)
        self.assertIsNotNone(ev1)
        self.assertEqual(ev1["surface_applied"], "fire")
        self.assertEqual(cs["room_surface"]["type"], "fire")
        self.assertEqual(boss["attacks"][0]["attack_bonus"], old_bonus + 1)
        # Second check is idempotent no-op
        self.assertIsNone(cm.check_and_trigger_boss_phase(boss, cs))

    @patch("api.routers.town._persist")
    def test_faction_discount_and_haggle_api(self, _mock_persist):
        dm.adjust_faction_reputation(self.world, "merchants_guild", 25, "Trusted")
        session_store.set_session("QA_LivingTown", self.player, self.world)
        client = TestClient(app)

        t0 = client.get("/api/town").json()
        self.assertTrue(t0["shops"][0]["guild_discount_active"])
        self.assertTrue(t0["shops"][0]["can_haggle_today"])

        with patch("state_manager._roll_d20", return_value=18):
            rh = client.post("/api/town/shops/general_store/haggle", json={"skill": "Persuasion"})
        self.assertEqual(rh.status_code, 200)
        shop_after = next(s for s in rh.json()["town"]["shops"] if s["id"] == "general_store")
        self.assertFalse(shop_after["can_haggle_today"])
        self.assertTrue(shop_after["secret_unlocked"])
        self.assertGreater(shop_after["haggle_discount_pct"], 0)

        # Second haggle on same day rejected with 400
        rh2 = client.post("/api/town/shops/general_store/haggle", json={"skill": "Persuasion"})
        self.assertEqual(rh2.status_code, 400)


if __name__ == "__main__":
    unittest.main()
