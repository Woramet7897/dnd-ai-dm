"""In-memory regressions for combat, progression and the API turn pipeline."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import llm_handler as llm
import combat_manager as cm
import dungeon_manager as dm
import state_manager as sm
from api import llm_service
from api.routers.combat import _extract_last_roll
from llm.generator import stream_narrative_response


class AuditRegression(unittest.TestCase):
    def test_companion_failure_is_not_player_defeat(self):
        ally = {"id": "a", "hp": {"current": 0, "max": 10}, "death_saves": {"success": 0, "fail": 2}}
        player = {"id": "player", "hp": {"current": 10, "max": 10}}
        cs = {"round": 1, "round_log": [], "turn_order": [], "player_combatant": player,
              "companions": [ally], "enemies": [{"id": "e", "hp": {"current": 5, "max": 5}}]}
        with patch.object(sm, "_roll_d20", return_value=2):
            self.assertIsNone(cm.resolve_round(cs)["combat_outcome"])
        self.assertEqual(ally["hp"]["current"], 0)

    def test_victory_while_downed(self):
        p = {"hp": {"current": 0, "max": 10}, "death_saves": {"success": 1, "fail": 2}}
        cs = {"player_combatant": p, "enemies": [{"hp": {"current": 0}, "xp_value": 1}],
              "companions": [{"hp": {"current": 2}}]}
        self.assertEqual(cm.check_combat_end(cs), "player_victory")
        self.assertEqual(p["hp"]["current"], 1)
        self.assertEqual(p["death_saves"]["fail"], 0)

    def test_reloaded_party(self):
        a = {"id": "a", "hp": {"current": 10, "max": 10}}
        w = json.loads(json.dumps({"party": {"companions": [a]}, "combat_state": {"companions": [a]}}))
        w["combat_state"]["companions"][0]["hp"]["current"] = 3
        cm.end_combat(w)
        self.assertEqual(w["party"]["companions"][0]["hp"]["current"], 3)

    def test_multiattack(self):
        rolls = [{"raw_roll": i, "total_to_hit": i+3, "hit": i == 20} for i in (1, 20)]
        self.assertEqual(_extract_last_roll(rolls + [{"action_type": "boss_phase"}]).raw_roll, 20)

    def test_rogue(self):
        c = {"class": "Rogue", "level": 5, "stats": {"STR": 10, "DEX": 18}, "equipment": {"main_hand": "rapier"}}
        sm.recompute_companion_equipment_stats(c)
        self.assertEqual(c["attacks"][0]["attack_bonus"], 7)
        self.assertEqual(sm.resolve_check("DEX", "medium", sm.build_companion_check_state(c),
                                          skill="Sleight of Hand")["proficiency"], 3)

    def test_companion_proficiency_budget(self):
        catalog = Path(__file__).resolve().parents[1] / "data/catalogs/classes_catalog.json"
        for key, spec in json.loads(catalog.read_text(encoding="utf-8")).items():
            skills = sm.build_companion_check_state({"class": key})["proficient_skills"]
            self.assertEqual(len(set(skills)), spec["proficient_skills_choose"], key)
            self.assertTrue(set(skills).issubset(sm.CLASS_SKILL_PROFICIENCIES[key]))
        for explicit in ([], ["Animal Handling"]):
            bard = {"class": "bard", "level": 9, "proficient_skills": explicit}
            self.assertEqual(sm.companion_check_modifiers(bard, "animal_handling", "WIS")["proficiency"],
                             4 if explicit else 0)
            self.assertEqual(sm.companion_check_modifiers(bard, "persuasion", "CHA")["proficiency"], 0)

    def _arena(self):
        player = {"id": "player", "hp": {"current": 10}, "race": "Dwarf"}
        foe = {"id": "e", "hp": {"current": 10}, "attacks": [{"name": "Sword", "damage": "1d6"}]}
        cs = {"player_combatant": player, "enemies": [foe], "companions": []}
        board = cm.init_battlemap(cs)
        board["terrain"] = [["floor"] * 10 for _ in range(8)]
        board["positions"] = {"player": {"x": 0, "y": 3}, "e": {"x": 9, "y": 3}}
        return cs, player, foe, board

    def test_ai_moves_before_rolling(self):
        cs, player, foe, board = self._arena()
        with patch.object(cm, "resolve_attack", return_value={}) as attack:
            self.assertEqual(cm.resolve_enemy_turn(foe, [player], cs)["reason"], "out_of_range")
            attack.assert_not_called()
            self.assertEqual(board["positions"]["e"]["x"], 3)
            cm.resolve_enemy_turn(foe, [player], cs)
            attack.assert_called_once()
            self.assertEqual(board["positions"]["e"]["x"], 1)

    def test_ai_ranged_fallback(self):
        cs, player, foe, board = self._arena()
        bow = {"name": "Bow", "ranged": True}
        foe["attacks"].append(bow)
        with patch.object(cm, "resolve_attack", return_value={}) as attack:
            cm.resolve_enemy_turn(foe, [player], cs)
            self.assertEqual(attack.call_args.args[2], bow)
            self.assertEqual(board["positions"]["e"]["x"], 9)

    def test_attack_terrain_and_movement(self):
        cs, player, foe, board = self._arena()
        board["positions"]["e"]["x"] = 6
        for row in board["terrain"]:
            row[2] = "water"
        with patch.object(cm, "_roll_d20") as roll:
            result = cm.resolve_weapon_action(player, foe, foe["attacks"][0], combat_state=cs)
            self.assertEqual(result["reason"], "out_of_range")
            self.assertTrue(player.get("weapon_actions_available", True))
            self.assertEqual(cs["movement_used_ft"], 0)
            roll.assert_not_called()
        player["feats"] = ["mobile"]
        self.assertTrue(cm.approach_for_attack(cs, player, foe, {}))
        self.assertEqual(cs["movement_used_ft"], 30)
        self.assertTrue(cm.approach_for_attack(cs, player, foe, {}))
        self.assertEqual(cs["movement_used_ft"], 30)

    def test_ally_cannot_exceed_speed_or_move_when_grappled(self):
        cs, player, foe, board = self._arena()
        ally = {"id": "a", "hp": {"current": 6}, "active_conditions": ["grappled"]}
        cs["companions"].append(ally)
        board["positions"]["a"] = {"x": 5, "y": 3}
        self.assertFalse(cm.approach_for_attack(cs, ally, foe, {}))
        ally["active_conditions"] = []
        cs["companion_movement_used_ft"] = {"a": 20}
        self.assertFalse(cm.approach_for_attack(cs, ally, foe, {}))
        self.assertTrue(cm.approach_for_attack(cs, ally, foe, {"reach_ft": 10}))
        self.assertEqual(cs["companion_movement_used_ft"]["a"], 30)

    def test_ranger(self):
        p = {"class": "Ranger", "level": 1, "xp_current": 1000000, "stats": {}, "known_spells": []}
        while sm.check_level_up(p):
            sm.apply_level_up(p)
            for sp in sm.get_eligible_levelup_spells(p)["spells"]:
                if p.get("pending_spell_picks"):
                    sm.pick_levelup_spell(p, sp["id"])
        self.assertEqual(p["pending_spell_picks"], 0)

    def test_quest(self):
        p = {"level": 1, "xp_current": 299}
        w = {"quest_log": {"side": [{"id": "q", "status": "active", "reward_xp": 10}]}}
        for st in ("completed", "active", "completed"):
            sm.apply_quest_updates({"complete_quest": {"quest_id": "q", "status": st}}, w, p)
        self.assertEqual((p["level"], p["xp_current"]), (2, 309))

    def test_board(self):
        q = {"id": "b", "title": "Test", "type": "bounty", "status": "available", "reward_gold": 10, "target_monster": "orc"}
        w = {"notice_board": {"entries": [q]}}
        for st in ("available", "completed"):
            q["status"] = st
            self.assertFalse(dm.complete_notice_board_quest(w, "b", {})["success"])

    def test_all_subclasses_spell_capacity(self):
        from paths import CATALOG_DIR
        catalog = json.loads((Path(CATALOG_DIR) / "classes_catalog.json").read_text(encoding="utf8"))
        for cls, info in catalog.items():
            for subclass in info["subclasses"]:
                with self.subTest(cls=cls, subclass=subclass):
                    p = {"class": cls, "subclass": subclass, "level": 1, "stats": {}, "xp_current": 1000000}
                    for _ in range(11):
                        sm.apply_level_up(p)
                        pools = sm.get_eligible_levelup_spells(p)
                        self.assertLessEqual(p.get("pending_spell_picks", 0), len(pools["spells"]))
                        self.assertLessEqual(p.get("pending_cantrip_picks", 0), len(pools["cantrips"]))
                    self.assertEqual(p["level"], 12)
                    if cls == "warlock":
                        self.assertEqual(sum(s["max"] for s in p["spell_slots"].values()), 3)

    def test_long_rest_party(self):
        ally = {"id": "a", "hp": {"current": 0, "max": 8}, "_emergency_heal_used": True}
        sm.long_rest({"party": {"companions": [ally]}}, {})
        self.assertEqual(ally["hp"]["current"], 8)
        self.assertNotIn("_emergency_heal_used", ally)

    def test_catalog_recruit(self):
        world = {}
        sm.apply_state_updates({"recruit_companion_id": "captain_valdis"}, {"level": 3}, world)
        self.assertEqual(world["party"]["companions"][0]["id"], "captain_valdis")

    def test_chronicle_backlog(self):
        world = {"narrative_log": [{"role": "user", "content": str(i)} for i in range(240)]}
        seen = []
        for _ in range(10):
            batch, start, end = sm.get_unsummarized_entries(world, keep_recent=0)
            self.assertLessEqual(len(batch), 24)
            seen.extend(int(entry["content"]) for entry in batch)
            sm.append_chronicle_chapter(world, "chapter", [], start + 1, end, end)
        self.assertEqual(seen, list(range(240)))

    def test_cloud_extraction(self):
        with (patch.object(llm, "resolve_turn_engine", return_value="groq"),
              patch.object(llm, "get_cloud_failover_chain", return_value=["groq", "gemini"]),
              patch.object(llm, "get_groq_api_key", return_value="mock"),
              patch.object(llm, "get_gemini_api_key", return_value="mock"),
              patch.object(llm, "call_groq_api", return_value=(None, {"error": "quota"})),
              patch.object(llm, "call_gemini_api", return_value=('{"state_updates":{"gold_change":2}}', {}))):
            self.assertEqual(llm_service.extract_api_state_updates("go", "go")["state_updates"]["gold_change"], 2)

    def test_groq_unsupported_penalties(self):
        bad, good = MagicMock(), MagicMock()
        for r in (bad, good):
            r.__enter__.return_value = r
        bad.status_code, bad.text = 400, "frequency_penalty unsupported"
        good.status_code = 200
        good.raw.stream.return_value = [b'data: {"choices":[{"delta":{"content":"ok"}}]}\n\ndata: [DONE]\n\n']
        with (patch("requests.post", side_effect=[bad, good]) as send,
              patch.object(llm, "_groq_cooldown_until", 0),
              patch.object(llm, "_groq_session_disabled", False)):
            self.assertEqual(list(llm.stream_groq_api([], api_key="mock", require_terminal=True)), ["ok"])
            self.assertNotIn("frequency_penalty", send.call_args.kwargs["json"])
            self.assertNotIn("presence_penalty", send.call_args.kwargs["json"])

    def test_truncated_stream(self):
        from llm.providers import _chat_deltas
        response = MagicMock()
        response.raw.stream.return_value = [b'data: {"choices":[{"delta":{"content":"partial"}}]}\n\n']
        with self.assertRaises(llm.LLMProviderError):
            list(_chat_deltas(response, "groq", None, True))

    def test_failed_apply_keeps_retry_and_no_rewards(self):
        from api.routers import scene
        from copy import deepcopy
        p = {"hp": {"current": 9, "max": 10}}
        world = {"pending_state_extraction": {"narrative": "test", "user_input": "go"}}
        before = deepcopy(world)
        updates = {"state_updates": {"hp_change": -4}, "combat_start": {"enemies": ["invalid"]}}
        with patch.object(cm, "start_combat", return_value=None), self.assertRaises(ValueError):
            scene._finish_extraction("test", p, world, deepcopy(world), updates, "test")
        self.assertEqual(world, before)
        self.assertEqual(p["hp"]["current"], 9)

    def test_hit_breaks_concentration(self):
        target = {"id": "player", "hp": {"current": 10, "max": 10, "temp": 2},
                  "concentration": "bless", "ac": 10}
        with (patch.object(cm, "_roll_d20", return_value=15),
              patch.object(cm, "roll_dice", return_value=4),
              patch.object(sm, "_roll_d20", return_value=1)):
            cm.resolve_attack({"id": "orc"}, target, {"damage": "1d6", "attack_bonus": 2})
        self.assertEqual(target["hp"]["current"], 8)
        self.assertIsNone(target["concentration"])

    def test_manual_death_save_no_hidden_roll(self):
        p = {"id": "player", "hp": {"current": 0, "max": 10}}
        cs = {"round": 1, "round_log": [], "turn_order": [], "player_combatant": p,
              "companions": [], "enemies": [{"id": "e", "hp": {"current": 5, "max": 5}}]}
        with patch.object(sm, "resolve_death_save") as roll:
            cm.resolve_round(cs, manual_death_save=True)
            roll.assert_not_called()

    def test_empty_stream(self):
        client = Mock()
        client.chat.return_value = iter([])
        events = list(stream_narrative_response("go", {}, {}, client=client))
        self.assertEqual(events[-1]["type"], "error")

    def test_extraction_failure(self):
        client = Mock()
        client.chat.side_effect = RuntimeError("provider unavailable")
        with self.assertRaises(RuntimeError):
            llm_service.extract_api_state_updates("test", "go", client=client)


if __name__ == "__main__":
    unittest.main()
