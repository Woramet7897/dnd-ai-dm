"""
test_phase1a_backend_fixes.py — Unit tests for Phase 1A backend bugfixes and streaming/turn-flow guarantees.

Covers:
1. Bug #1: Fighting style display formatting (no raw dict string) & Ranger default fighting style.
2. Bug #2: Background preservation, legacy save backfill (no 'None'), and all 7 catalog backgrounds (incl. Entertainer).
3. Bug #3: has_spells() accurately distinguishes non-casters (0 spells, 0 max slots) from casters.
4. Bug #4 & Rule #5: load_game_session() makes 0 LLM calls, never injects 'Loaded save for ...' as DM prose,
   uses room description when log is empty, and surfaces pending_narration resume status.
5. Bug #6: Background skills are locked/excluded from default class skills and rejected in strict validation.
6. Rule #2: Check lifecycle enforces Roll -> Reroll window (only before confirm) -> Confirm & atomic save pending_narration.
7. Rule #3: generate_narrative_response() separates real errors (ok=False, error_info) from fallback prose.
8. Rule #4: Incremental UTF-8 decoder handles split 3-byte Thai UTF-8 chunks without corruption,
   NarrativeStreamFilter prevents trailing JSON leakage, and missing/malformed JSON sets
   suggestions_notice = 'ไม่มีตัวเลือกแนะนำ พิมพ์เองได้'.
9. Rule #6: drop_item() works (blocking cursed bound items) and use_consumable(..., from_drawer=True)
   is rejected while combat is active.
"""

import os
import sys
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import character_creator
import combat_manager as cm
import llm_handler
import state_manager as sm


class TestPhase1ABackendFixes(unittest.TestCase):

    def setUp(self):
        self.base_stats = {"STR": 15, "DEX": 13, "CON": 14, "INT": 10, "WIS": 12, "CHA": 8}

    # ── 1. Bug #1: Fighting Style formatting & Ranger support ────────────────
    def test_bug1_fighting_style_display_no_raw_dict_and_ranger_default(self):
        styles = character_creator.get_class_fighting_styles("Fighter")
        self.assertGreaterEqual(len(styles), 3)
        defence = next(s for s in styles if s["id"] == "defence")
        self.assertEqual(defence["name"], "Defence")
        self.assertIn("+1 Armor Class", defence["description"])
        self.assertNotIn("{", defence["label"])
        self.assertNotIn("'name':", defence["label"])

        ranger = character_creator.create_character(
            "Minsc", "Human", "Ranger", "Folk Hero", self.base_stats
        )
        self.assertEqual(ranger["fighting_style"], "archery")
        fs_info = character_creator.get_fighting_style_info("Ranger", ranger["fighting_style"])
        self.assertEqual(fs_info["name"], "Archery")
        self.assertNotIn("{", fs_info["label"])

    # ── 2. Bug #2: Background preservation, all 7 backgrounds, legacy backfill ─
    def test_bug2_backgrounds_complete_and_legacy_save_no_none(self):
        bgs = character_creator.get_available_backgrounds()
        bg_names = [b["name"] for b in bgs]
        self.assertEqual(len(bg_names), 7)
        self.assertIn("Entertainer", bg_names)
        self.assertIn("Folk Hero", bg_names)

        # Hyphenated or lowercase input still resolves cleanly to 'Folk Hero'
        hero = character_creator.create_character(
            "Valeros", "Human", "Fighter", "folk-hero", self.base_stats
        )
        self.assertEqual(hero["background"], "Folk Hero")

        # Legacy save missing 'background' key but carrying Folk Hero skills or hook
        legacy_with_skills = {
            "name": "LegacyFolk",
            "class": "Fighter",
            "proficient_skills": ["Acrobatics", "Athletics", "Animal Handling", "Survival"],
        }
        self.assertEqual(
            character_creator.resolve_character_background(legacy_with_skills),
            "Folk Hero",
        )

        # Bare legacy save with no background info at all never returns string "None"
        bare_legacy = {"name": "FreshHero", "class": "Fighter", "background": None}
        resolved = character_creator.resolve_character_background(bare_legacy)
        self.assertEqual(resolved, "")
        self.assertNotEqual(str(resolved), "None")

    # ── 3. Bug #3: has_spells() helper ────────────────────────────────────────
    def test_bug3_has_spells_distinguishes_non_casters_and_casters(self):
        fighter = character_creator.create_character(
            "Valeros", "Human", "Fighter", "Folk Hero", self.base_stats
        )
        wizard = character_creator.create_character(
            "Ezren", "Human", "Wizard", "Sage",
            {"STR": 8, "DEX": 14, "CON": 14, "INT": 15, "WIS": 12, "CHA": 10},
        )
        self.assertFalse(sm.has_spells(fighter))
        self.assertTrue(sm.has_spells(wizard))

        # Empty slots with max=0 still count as False
        fighter["spell_slots"] = {"1": {"current": 0, "max": 0}}
        self.assertFalse(sm.has_spells(fighter))

    # ── 4. Bug #4 & Rule #5: Clean save loading without LLM or fake DM voice ─
    def test_bug4_and_rule5_load_session_uses_room_desc_and_detects_pending_narration(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            saves_dir = os.path.join(tmpdir, "saves")
            world_dir = os.path.join(tmpdir, "world_saves")
            backup_dir = os.path.join(tmpdir, "backups")
            os.makedirs(saves_dir, exist_ok=True)
            os.makedirs(world_dir, exist_ok=True)
            os.makedirs(backup_dir, exist_ok=True)

            player = {
                "schema_version": 4,
                "name": "TestSaveHero",
                "race": "Human",
                "class": "Fighter",
                "background": None,
                "background_hook": "You come from a humble social rank, but you are destined for so much more.",
                "level": 1,
                "xp_current": 0,
                "hp": {"current": 12, "max": 12},
                "ac": 18,
                "stats": dict(self.base_stats),
                "gold": 10,
                "inventory": [],
            }
            world = {
                "schema_version": 4,
                "character_name": "TestSaveHero",
                "current_location": "town_riverside",
                "visited_rooms": ["town_riverside"],
                "cleared_rooms": [],
                "dynamic_rooms": {},
                "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
                "pending_narration": {
                    "user_input": "ปีนกำแพงหิน",
                    "roll_result": "[System: Athletics Check 16 vs DC 13 — SUCCESS]",
                },
            }

            with patch.object(sm, "SAVES_DIR", saves_dir), \
                 patch.object(sm, "WORLD_SAVES_DIR", world_dir), \
                 patch.object(sm, "BACKUP_DIR", backup_dir), \
                 patch("llm_handler.generate_narrative_response", side_effect=AssertionError("LLM must NOT be called on load!")):
                sm.save_character("TestSaveHero", player)
                sm.save_world("TestSaveHero", world)

                session_data = sm.load_game_session("TestSaveHero")

            self.assertEqual(session_data["player"]["background"], "Folk Hero")
            self.assertTrue(session_data["has_pending_narration"])
            self.assertEqual(session_data["pending_narration_status"], "การกระทำล่าสุดยังไม่ได้เล่า")
            # Initial scene text comes from room description, NOT "Loaded save for ..."
            log = session_data["narrative_log"]
            self.assertGreaterEqual(len(log), 1)
            for entry in log:
                self.assertNotIn("Loaded save for", entry.get("content", ""))
            self.assertIn("Riverside", session_data["room"]["name"])
            self.assertTrue(len(session_data["room_description"]) > 10)

    # ── 5. Bug #6: Background skills locked / no overlap waste ───────────────
    def test_bug6_background_skills_locked_and_not_duplicated(self):
        # Default Fighter + Folk Hero (Animal Handling, Survival) must yield 4 distinct skills!
        fighter = character_creator.create_character(
            "Valeros", "Human", "Fighter", "Folk Hero", self.base_stats
        )
        self.assertEqual(len(fighter["proficient_skills"]), 4)
        self.assertIn("Animal Handling", fighter["proficient_skills"])
        self.assertIn("Survival", fighter["proficient_skills"])

        # Skill options mark Folk Hero skills as locked
        opts = character_creator.get_skill_selection_options("Fighter", "Folk Hero")
        locked = {o["skill"] for o in opts["options"] if o["locked_by_background"]}
        self.assertEqual(locked, {"Animal Handling", "Survival"})

        # Strict validation rejects choosing Animal Handling again
        ok, err = character_creator.validate_skill_selection(
            "Fighter", "Folk Hero", ["Acrobatics", "Animal Handling"]
        )
        self.assertFalse(ok)
        self.assertIn("Animal Handling", err)

        with self.assertRaises(ValueError):
            character_creator.create_character(
                "Valeros", "Human", "Fighter", "Folk Hero", self.base_stats,
                chosen_skills=["Acrobatics", "Animal Handling"],
                strict_skills=True,
            )

    # ── 6. Rule #2: Roll -> Reroll window -> Confirm -> Save pending_narration ─
    def test_rule2_reroll_window_closes_on_confirm_and_saves_before_llm(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            saves_dir = os.path.join(tmpdir, "saves")
            world_dir = os.path.join(tmpdir, "world_saves")
            backup_dir = os.path.join(tmpdir, "backups")
            os.makedirs(saves_dir, exist_ok=True)
            os.makedirs(world_dir, exist_ok=True)
            os.makedirs(backup_dir, exist_ok=True)

            player = character_creator.create_character(
                "HeroReroll", "Human", "Fighter", "Folk Hero", self.base_stats
            )
            sm.award_inspiration(player, "Test")
            sm.award_inspiration(player, "Test 2")
            world = {
                "schema_version": 4,
                "character_name": "HeroReroll",
                "current_location": "town_riverside",
                "visited_rooms": ["town_riverside"],
            }

            with patch.object(sm, "SAVES_DIR", saves_dir), \
                 patch.object(sm, "WORLD_SAVES_DIR", world_dir), \
                 patch.object(sm, "BACKUP_DIR", backup_dir):
                # Step 1: Roll (d20 = 3 -> fail)
                with patch.object(sm, "_roll_d20", return_value=3):
                    step1 = sm.begin_pending_check(
                        player, world, action_text="งัดประตูลับ", stat="STR", difficulty="medium", skill="Athletics"
                    )
                self.assertFalse(step1["result"]["success"])
                self.assertTrue(step1["can_reroll"])
                self.assertIsNone(world.get("pending_narration"))

                # Step 2: Reroll while window is open (d20 = 18 -> success!)
                with patch.object(sm, "_roll_d20", return_value=18):
                    step2 = sm.reroll_pending_check(player, world)
                self.assertTrue(step2["rerolled"])
                self.assertTrue(step2["result"]["success"])
                self.assertFalse(step2["can_reroll"])

                # Cannot reroll a second time on the same check
                again = sm.reroll_pending_check(player, world)
                self.assertFalse(again["rerolled"])

                # Step 3: Confirm -> commits pending_narration & saves to disk BEFORE LLM
                confirmed = sm.confirm_pending_action("HeroReroll", player, world)
                self.assertIsNone(world.get("pending_check"))
                self.assertIsNotNone(confirmed["pending_narration"])

                # Verify disk save already contains pending_narration before any LLM call
                saved_world = sm.load_world("HeroReroll")
                self.assertIsNotNone(saved_world.get("pending_narration"))
                self.assertEqual(saved_world["pending_narration"]["check_data"]["roll"], 18)

                # Attempting reroll AFTER confirm is rejected
                after_confirm = sm.reroll_pending_check(player, world)
                self.assertFalse(after_confirm["rerolled"])

    # ── 7. Rule #3: generate_narrative_response separates error from fallback ─
    def test_rule3_generate_narrative_response_separates_real_error(self):
        player = {"name": "Valeros", "hp": {"current": 12, "max": 12}, "stats": self.base_stats}
        world = {"current_location": "town_riverside"}

        broken_client = MagicMock()
        broken_client.chat.side_effect = TimeoutError("Connection timed out")

        res_ui = llm_handler.generate_narrative_response(
            user_input="สำรวจห้อง",
            player_state=player,
            world_state=world,
            client=broken_client,
            allow_fallback_narrative=False,
        )
        self.assertFalse(res_ui["ok"])
        self.assertTrue(res_ui["is_fallback"])
        self.assertEqual(res_ui["narrative"], "")
        self.assertIsInstance(res_ui["error_info"], dict)
        self.assertEqual(res_ui["error_info"]["type"], "timeout")
        self.assertTrue(res_ui["error_info"]["retryable"])

    # ── 8. Rule #4: Incremental UTF-8 Thai streaming & suggestions status ────
    def test_rule4_incremental_utf8_thai_and_missing_suggestions_notice(self):
        thai_prose = "สายลมยามเย็นพัดผ่านหมู่บ้านริมน้ำ กลิ่นขนมปังอบใหม่หอมกรุ่น"
        trailing_json = '\n```json\n{"suggestions": ["เดินเข้าโรงเตี๊ยม", "ทักทายยาม"]}\n```'
        full_payload = (thai_prose + trailing_json).encode("utf-8")

        # Slice UTF-8 bytes 1 byte at a time (deliberately splitting every 3-byte Thai char!)
        one_byte_chunks = [full_payload[i:i + 1] for i in range(len(full_payload))]
        decoded_pieces = list(llm_handler.decode_utf8_byte_stream(one_byte_chunks))
        reconstructed = "".join(decoded_pieces)
        self.assertEqual(reconstructed, thai_prose + trailing_json)
        self.assertNotIn("\ufffd", reconstructed)

        # Feed decoded pieces through NarrativeStreamFilter -> zero JSON leaked!
        stream_filter = llm_handler.NarrativeStreamFilter()
        emitted = []
        for piece in decoded_pieces:
            out = stream_filter.feed(piece)
            if out:
                emitted.append(out)
        tail = stream_filter.flush()
        if tail:
            emitted.append(tail)

        streamed_prose = "".join(emitted).strip()
        self.assertEqual(streamed_prose, thai_prose)
        self.assertNotIn("```", streamed_prose)
        self.assertNotIn("suggestions", streamed_prose)

        # Missing or malformed JSON sets explicit suggestions_status & Thai notice
        player = {"name": "Valeros", "hp": {"current": 12, "max": 12}, "stats": self.base_stats}
        world = {"current_location": "town_riverside"}
        no_json_client = MagicMock()
        no_json_client.chat.return_value = {"message": {"content": thai_prose}}

        res_missing = llm_handler.generate_narrative_response(
            user_input="มองรอบตัว",
            player_state=player,
            world_state=world,
            client=no_json_client,
        )
        self.assertTrue(res_missing["ok"])
        self.assertEqual(res_missing["suggestions_status"], "missing")
        self.assertEqual(res_missing["raw_suggestions"], [])
        self.assertEqual(res_missing["suggestions_notice"], "ไม่มีตัวเลือกแนะนำ พิมพ์เองได้")

        # Streaming generator stop_event halts cleanly mid-stream without raising
        stop_ev = threading.Event()

        def slow_chunks():
            yield {"message": {"content": "ย่อหน้าแรก "}}
            stop_ev.set()
            yield {"message": {"content": "ย่อหน้าที่ไม่ควรออกมา"}}

        stream_client = MagicMock()
        stream_client.chat.return_value = slow_chunks()
        events = list(
            llm_handler.stream_narrative_response(
                user_input="เดินต่อ",
                player_state=player,
                world_state=world,
                client=stream_client,
                stop_event=stop_ev,
            )
        )
        types = [ev["type"] for ev in events]
        self.assertIn("stopped", types)
        chunk_text = "".join(ev["text"] for ev in events if ev["type"] == "chunk")
        self.assertNotIn("ย่อหน้าที่ไม่ควรออกมา", chunk_text)

    # ── 9. Rule #6: drop_item & block drawer use_consumable during combat ────
    def test_rule6_drop_item_and_drawer_use_blocked_in_combat(self):
        fighter = character_creator.create_character(
            "Valeros", "Human", "Fighter", "Folk Hero", self.base_stats
        )
        fighter["inventory"].append({"item_id": "healing_potion", "equipped": False, "quantity": 2})

        # Active combat blocks drawer consumable usage
        combat_world = {"current_location": "ruined_mill", "combat_state": None}
        cm.start_combat(["goblin_scout"], fighter, combat_world)

        ok_drawer, msg_drawer, _ = sm.use_consumable(
            "healing_potion", fighter, world_state=combat_world, from_drawer=True
        )
        self.assertFalse(ok_drawer)
        self.assertTrue(len(msg_drawer) > 0)

        # Out of combat, drawer usage succeeds
        cm.end_combat(combat_world)
        fighter["hp"]["current"] = 5
        ok_out, _, heal_info = sm.use_consumable(
            "healing_potion", fighter, world_state=combat_world, from_drawer=True
        )
        self.assertTrue(ok_out)
        self.assertGreater(heal_info.get("healed", 0), 0)

        # drop_item removes normal item and recomputes AC if shield dropped
        ac_with_shield = fighter["ac"]
        ok_drop, _ = sm.drop_item("shield", fighter)
        self.assertTrue(ok_drop)
        self.assertEqual(fighter["ac"], ac_with_shield - 2)

        # Cursed bound item cannot be dropped
        fighter["inventory"].append({
            "item_id": "cursed_ring",
            "name": "Ring of Burden",
            "type": "wearable",
            "equipped": True,
            "cursed": True,
            "cannot_unequip": True,
            "quantity": 1,
        })
        ok_cursed, _ = sm.drop_item("cursed_ring", fighter)
        self.assertFalse(ok_cursed)

    # ── 10. Ollama stream_narrative_response support & TTFT metric ───────────
    def test_ollama_stream_support_and_ttft_metric(self):
        player = {"name": "Valeros", "hp": {"current": 12, "max": 12}, "stats": self.base_stats}
        world = {"current_location": "town_riverside"}

        def fake_ollama_stream(*args, **kwargs):
            self.assertTrue(kwargs.get("stream"))
            yield {"message": {"content": "แสงแดดยามเช้าส่องกระทบหลังคาไม้ของหมู่บ้านริเวอร์ไซด์ "}}
            yield {"message": {"content": "เสียงตีเหล็กดังกังวานมาจากโรงตีเหล็กใกล้จัตุรัส\n"}}
            yield {"message": {"content": '```json\n{"suggestions": ["แวะโรงตีเหล็ก", "เดินเข้าโรงเตี๊ยม"]}\n```'}}

        with patch("ollama.chat", side_effect=fake_ollama_stream):
            evs = list(
                llm_handler.stream_narrative_response(
                    user_input="มองรอบหมู่บ้าน",
                    player_state=player,
                    world_state=world,
                    model="gemma",
                    ollama_model="gemma",
                    engine_override="ollama",
                )
            )
        chunks = "".join(e["text"] for e in evs if e["type"] == "chunk")
        done_ev = next(e for e in evs if e["type"] == "done")
        self.assertIn("แสงแดดยามเช้า", chunks)
        self.assertNotIn("```", chunks)
        self.assertEqual(done_ev["metrics"]["engine"], "ollama")
        self.assertIsNotNone(done_ev["metrics"]["ttft_seconds"])
        self.assertEqual(done_ev["raw_suggestions"], ["แวะโรงตีเหล็ก", "เดินเข้าโรงตีเหล็ก" if False else "เดินเข้าโรงตี๊ยม" if False else "เดินเข้าโรงเตี๊ยม"])


if __name__ == "__main__":
    unittest.main()
