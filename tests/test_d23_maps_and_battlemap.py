"""
tests/test_d23_maps_and_battlemap.py — Tests for D23 World Node Map & 2D Procedural Battlemap.
"""

import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import combat_manager
import dungeon_manager
from api.main import app
from api.session_store import session_store


def _make_player():
    return {
        "name": "MapTester",
        "race": "Human",
        "class": "Fighter",
        "level": 1,
        "proficiency_bonus": 2,
        "stats": {"STR": 16, "DEX": 12, "CON": 14, "INT": 10, "WIS": 10, "CHA": 10},
        "hp": {"current": 12, "max": 12, "temp": 0},
        "ac": 16,
        "gold": 15,
        "currency": {"gp": 15, "sp": 0, "cp": 0},
        "inventory": [],
        "known_spells": [],
        "spell_slots": {},
        "proficient_skills": ["Athletics"],
        "death_saves": {"success": 0, "fail": 0},
        "status": "normal",
    }


def _make_world(location="town_riverside"):
    return {
        "schema_version": 2,
        "current_location": location,
        "visited_rooms": [location],
        "cleared_rooms": [],
        "dynamic_rooms": {},
        "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
        "narrative_log": [],
        "combat_state": None,
        "party": {"companions": []},
        "notice_board": {"entries": [], "last_refreshed_day": 1},
    }


class TestWorldNodeMap(unittest.TestCase):
    def tearDown(self):
        session_store.clear_session()

    def test_fog_of_war_quest_target_and_no_overlap(self):
        world = _make_world("town_riverside")
        # Accept a distant quest targeting sunken_sanctum (not adjacent to town_riverside)
        world["notice_board"]["entries"] = [
            {
                "id": "q_sanctum",
                "title": "Purge the Sunken Sanctum",
                "type": "bounty",
                "status": "accepted",
                "target_room_id": "sunken_sanctum",
            }
        ]
        # Add an AI-created dynamic room connected to forest_edge via north
        world["dynamic_rooms"]["hidden_shrine"] = {
            "id": "hidden_shrine",
            "name": "Hidden Moss Shrine",
            "type": "dungeon",
            "description": "A secret shrine discovered by the party.",
            "exits": {"south": "town_riverside"},
            "is_safe": False,
        }
        world["visited_rooms"].append("hidden_shrine")

        graph = dungeon_manager.build_world_map_graph(world)
        nodes = {n["room_id"]: n for n in graph["nodes"]}

        # Current room is visited + is_current
        self.assertIn("town_riverside", nodes)
        self.assertTrue(nodes["town_riverside"]["is_current"])
        self.assertEqual(nodes["town_riverside"]["visibility"], "visited")

        # Direct exits from town_riverside are adjacent and clickable
        for adj_id in ("forest_edge", "old_bridge", "drunken_dragon_tavern", "town_jail"):
            self.assertIn(adj_id, nodes)
            self.assertEqual(nodes[adj_id]["visibility"], "adjacent")
            self.assertIsNotNone(nodes[adj_id]["direction_from_current"])

        # Distant quest target appears as rumored with quest flag
        self.assertIn("sunken_sanctum", nodes)
        self.assertEqual(nodes["sunken_sanctum"]["visibility"], "rumored")
        self.assertTrue(nodes["sunken_sanctum"]["has_quest"])
        self.assertIsNone(nodes["sunken_sanctum"]["direction_from_current"])

        # Unvisited distant room with no quest stays hidden by fog
        self.assertNotIn("goblin_chieftain_tent", nodes)

        # Dynamic room appears flagged is_dynamic=True
        self.assertIn("hidden_shrine", nodes)
        self.assertTrue(nodes["hidden_shrine"]["is_dynamic"])

        # Zero overlapping coordinates
        grid_coords = [(n["gx"], n["gy"]) for n in graph["nodes"]]
        self.assertEqual(len(grid_coords), len(set(grid_coords)))
        px_coords = [(n["x"], n["y"]) for n in graph["nodes"]]
        self.assertEqual(len(px_coords), len(set(px_coords)))

        # Direct edges marked properly
        direct_edges = [e for e in graph["edges"] if e["is_direct_from_current"]]
        self.assertEqual(len(direct_edges), 4)

    def test_get_travel_includes_world_map_dto(self):
        player = _make_player()
        world = _make_world("town_riverside")
        session_store.set_session("QA_MapHero", player, world)
        client = TestClient(app)
        resp = client.get("/api/travel")
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn("world_map", data)
        self.assertIsInstance(data["world_map"]["nodes"], list)
        self.assertGreaterEqual(len(data["world_map"]["nodes"]), 5)


class TestProceduralBattlemap(unittest.TestCase):
    def tearDown(self):
        session_store.clear_session()

    def test_detect_biomes_for_catalog_rooms(self):
        cases = {
            "town_riverside": "town",
            "drunken_dragon_tavern": "tavern",
            "forest_edge": "forest",
            "old_bridge": "bridge",
            "ancient_crypt": "crypt",
            "sunken_sanctum": "sanctum",
            "goblin_camp": "camp",
            "town_jail": "dungeon",
        }
        for rid, expected in cases.items():
            room = dungeon_manager._load_static_catalog()[rid]
            self.assertEqual(combat_manager.detect_biome(room), expected, f"Room {rid} biome mismatch")

    def test_init_battlemap_sunken_sanctum_and_chasm_push(self):
        player = _make_player()
        world = _make_world("sunken_sanctum")
        cs = combat_manager.start_combat(["cultist", "ghoul"], player, world)
        self.assertIsNotNone(cs)
        bm = cs["battlemap"]
        self.assertEqual(bm["width"], 10)
        self.assertEqual(bm["height"], 8)
        self.assertEqual(bm["biome"], "sanctum")
        # Terrain must include chasm & high_ground
        flat = {t for row in bm["terrain"] for t in row}
        self.assertIn("chasm", flat)
        self.assertIn("high_ground", flat)

        # Place player & cultist_1 right next to chasm tile (4, 0) and push north
        bm["positions"]["player"] = {"x": 4, "y": 2}
        bm["positions"]["cultist_1"] = {"x": 4, "y": 1}
        push_res = combat_manager.push_entity_away(cs, "player", "cultist_1", tiles=1)
        self.assertTrue(push_res["moved"])
        self.assertTrue(push_res["pushed_into_chasm"])

    def test_ai_step_toward_target_moves_closer(self):
        player = _make_player()
        world = _make_world("town_riverside")
        cs = combat_manager.start_combat(["goblin_scout"], player, world)
        bm = cs["battlemap"]
        bm["positions"]["player"] = {"x": 1, "y": 3}
        bm["positions"]["goblin_scout_1"] = {"x": 7, "y": 3}
        res = combat_manager.step_ai_toward_target(cs, "goblin_scout_1", "player", max_steps=2)
        self.assertIsNotNone(res)
        self.assertLess(bm["positions"]["goblin_scout_1"]["x"], 7)

    @patch("api.routers.combat._persist_combat_session")
    def test_api_combat_move_high_ground_and_end_turn_reset(self, _mock_persist):
        player = _make_player()
        world = _make_world("sunken_sanctum")
        cs = combat_manager.start_combat(["cultist"], player, world)
        self.assertIsNotNone(cs)
        session_store.set_session("QA_BM", player, world)
        client = TestClient(app)

        # 1. GET /api/combat returns battlemap DTO
        g_resp = client.get("/api/combat")
        self.assertEqual(g_resp.status_code, 200)
        c_data = g_resp.json()
        self.assertIsNotNone(c_data["battlemap"])
        self.assertEqual(c_data["battlemap"]["biome"], "sanctum")
        self.assertEqual(c_data["battlemap"]["player_movement_remaining_ft"], 30)

        # 2. Invalid move into chasm tile (4, 0) fails with 400
        bad_chasm = client.post("/api/combat/move", json={"x": 4, "y": 0})
        self.assertEqual(bad_chasm.status_code, 400)

        # 3. Valid move onto high_ground tile (4, 3) from (1, 3) costs 15 ft & sets high ground
        good_move = client.post("/api/combat/move", json={"x": 4, "y": 3})
        self.assertEqual(good_move.status_code, 200)
        m_data = good_move.json()
        self.assertEqual(m_data["combat"]["battlemap"]["player_movement_remaining_ft"], 15)
        self.assertEqual(m_data["combat"]["action_economy"]["movement_ft"], 15)
        self.assertTrue(cs["player_combatant"]["has_high_ground"])

        # 4. End turn resets movement back to 30 ft
        with patch("combat_manager._roll_d20", return_value=2):
            end_resp = client.post("/api/combat/end-turn")
        self.assertEqual(end_resp.status_code, 200)
        e_data = end_resp.json()
        if not e_data["combat_ended"]:
            self.assertEqual(e_data["combat"]["battlemap"]["player_movement_remaining_ft"], 30)
            self.assertEqual(e_data["combat"]["action_economy"]["movement_ft"], 30)


if __name__ == "__main__":
    unittest.main()
