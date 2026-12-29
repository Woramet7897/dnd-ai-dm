"""Exercise the save API and 200 deterministic scene turns on isolated disk."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import dungeon_manager as dm
import state_manager as sm
from api.main import app
from api.session_store import session_store
if __package__:
    from .test_party_member_skill_rolls import _player, _world
else:
    from test_party_member_skill_rolls import _player, _world


class RecoveryCampaign(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(sm, SAVES_DIR=str(root / "players"),
            WORLD_SAVES_DIR=str(root / "worlds"), BACKUP_DIR=str(root / "backups")))
        self.c = TestClient(app)
        self.p, self.w = _player(), _world()
        session_store.set_session("STAR", self.p, self.w)
        self.addCleanup(session_store.clear_session)

    def points(self):
        res = self.c.get("/api/saves/backups")
        self.assertEqual(res.status_code, 200)
        return res.json()

    def restore(self, row):
        return self.c.post("/api/saves/STAR/restore", json={
            "index": row["index"], "version": row["version"]})

    def save(self, day):
        self.w["game_time"]["day"] = day
        self.p["gold"] = self.p["currency"]["gp"] = day
        sm.save_game_pair("STAR", self.p, self.w)

    def test_restore_copy_and_reload(self):
        self.save(1)
        self.save(2)
        before = [Path(f).read_bytes() for f in (sm._save_path("STAR"), sm._world_save_path("STAR"))]
        point = next(r for r in self.points() if r["index"] == 2)
        for i in (1, 2):
            res = self.restore(point)
            self.assertEqual(res.status_code, 200, res.text)
            name = res.json()["character_name"]
            self.assertEqual(name, f"STAR (กู้คืน {i})")
            self.assertEqual(sm.load_character(name)["name"], "STAR")
            self.assertEqual(sm.load_world(name)["game_time"]["day"], 1)
            self.assertEqual(sm.load_character(name)["gold"], 1)
            self.assertIn(name, [s["name"] for s in self.c.get("/api/saves").json()["saves"]])
            self.assertEqual(self.c.post(f"/api/saves/{name}/load").status_code, 200)
        self.assertEqual(before, [Path(f).read_bytes() for f in
                                  (sm._save_path("STAR"), sm._world_save_path("STAR"))])

    def test_broken_primary_and_bad_pair(self):
        self.save(1)
        self.save(2)
        Path(sm._save_path("STAR")).write_text("{", encoding="utf8")
        (Path(sm._backup_dir("STAR")) / "pair_1.json").write_text("[]", encoding="utf8")
        rows = self.points()
        self.assertEqual([r["index"] for r in rows], [2])
        self.assertEqual(self.restore(rows[0]).status_code, 200)
        self.assertEqual(Path(sm._save_path("STAR")).read_text(), "{")

    def test_rotated_slot_rejected(self):
        self.save(1)
        point = self.points()[0]
        self.save(2)
        self.assertEqual(self.restore(point).status_code, 409)
        self.assertEqual(self.restore(dict(point, index=0)).status_code, 400)
        self.assertIs(session_store.get_session()[2], self.w)
        self.assertEqual(len(self.points()), 2)

    def test_campaign_200_turns(self):
        stream = self.enterContext(patch("api.llm_service.stream_api_narrative"))
        extract = self.enterContext(patch("api.llm_service.extract_api_state_updates"))
        summary = self.enterContext(patch("api.llm_service.summarize_api_campaign_chapter",
            side_effect=lambda entries, **kw: dict(summary=entries[-1]["content"], key_facts=["สัญญาที่สะพาน"])))
        compact = self.enterContext(patch("api.llm_service.compact_api_campaign_chapters",
                                          return_value="บันทึกภารกิจที่สะพาน"))
        self.enterContext(patch("state_manager._roll_d20", return_value=16))
        self.enterContext(patch("api.routers.scene._get_active_model", return_value="offline-test"))
        self.enterContext(patch("llm_handler.resolve_turn_engine", return_value="offline-test"))
        actions, replies = [], []
        gold = 1
        for n in range(1, 201):
            _, player, world = session_store.get_session()
            dm.advance_time(world, steps=1, character_state=player)
            action = f"ตรวจสะพานรอบ {n}"
            check = n % 10 == 0
            if check:
                req = dict(action_text=action, stat="WIS", difficulty="medium", skill="Survival",
                           roller_id="elara_vane" if n % 20 == 0 else "player")
                self.assertEqual(self.c.post("/api/scene/check/begin", json=req).status_code, 200)
                self.assertEqual(self.c.post("/api/scene/check/confirm").status_code, 200)
            delta = -1 if n % 3 == 0 else 1
            gold += delta
            updates = {"state_updates": {"gold_change": delta}}
            if n == 1:
                updates.update(quest_updates={"new_quest": dict(title="Bridge", reward_gold=7,
                    objectives=["ตรวจสะพาน"])}, npc_memory={"npc_id":"captain_valdis","kind":"promise"})
            if n in (130, 131):
                updates["quest_updates"] = {"complete_quest": {"quest_id": "q_bridge"}}
                if n == 130:
                    gold += 7
                    updates["npc_memory"] = {"npc_id":"captain_valdis","kind":"kept"}
            event = dict(type="done", narrative=f"ร่องรอยลำดับ {n}")
            if n % 25:
                event["single_pass_updates"] = updates
            else:
                extract.return_value = updates
            stream.return_value = [event]
            if n in (40, 140):
                stream.return_value = [dict(type="error", error_info={})]
            if n == 75:
                extract.side_effect = RuntimeError("simulated interruption")
            response = self.c.post("/api/scene/action", json=dict(user_input=action, use_pending_narration=check))
            if n in (40, 140):
                self.assertTrue(world["pending_narration"])
                stream.return_value = [event]
                response = self.c.post("/api/scene/retry")
            if n == 75:
                self.assertTrue(world["pending_state_extraction"])
                extract.side_effect = None
                self.assertEqual(self.c.post("/api/scene/retry-state").status_code, 200)
            else:
                events = [json.loads(line[5:]) for line in response.text.splitlines() if line.startswith("data:")]
                self.assertEqual(events[-1]["type"], "done", (n, events[-1].get("error_info")))
            if n % 20 == 0:
                self.assertIn("เอลาร่า", stream.call_args.kwargs["user_input"])
                session_store.clear_session()
                self.assertEqual(self.c.post("/api/saves/STAR/load").status_code, 200)
            _, player, world = session_store.get_session()
            self.assertEqual(player["currency"]["gp"], gold, n)
            self.assertEqual(world["game_time"]["day"], 1 + n // 16, n)
            actions.append(stream.call_args.kwargs["user_input"])
            replies.append(event["narrative"])
            # Companions may add their own dialogue after a scene.
            log = world["narrative_log"]
            self.assertEqual([e["content"] for e in log if e["role"] == "user"], actions)
            self.assertEqual([e["content"] for e in log if e["role"] == "assistant"
                              and e["content"].startswith("ร่องรอยลำดับ ")], replies)
            self.assertFalse(any(world.get(k) for k in ("pending_narration","pending_check","pending_state_extraction")))
            self.assertEqual(world["party"]["companions"][0]["id"], "elara_vane")
            self.assertEqual(world["quest_log"]["side"][0]["status"], "active" if n < 130 else "completed")
            self.assertIn("promise" if n < 130 else "kept", world["npc_memories"]["captain_valdis"])
        self.assertGreater(summary.call_count, 8)
        self.assertGreater(compact.call_count, 0)
        self.assertGreater(world["campaign_chronicle"]["last_summarized_log_index"], 370)
        points = self.points()
        self.assertEqual(len(points), sm.MAX_BACKUPS)
        oldest = next(row for row in points if row["index"] == 3)
        self.assertEqual(oldest["last_event"], "ร่องรอยลำดับ 198")
        self.assertEqual(self.restore(oldest).status_code, 200)
        slot, recovered, past = session_store.get_session()
        self.assertNotEqual(slot, "STAR")
        self.assertEqual(recovered["gold"], gold - 2)
        self.assertEqual(sum(e["role"] == "user" for e in past["narrative_log"]), 198)
        self.assertEqual(sm.load_character("STAR")["gold"], gold)
        self.assertFalse(past.get("pending_state_extraction") or past.get("pending_narration"))
        print("200 turns, 10 reloads, gold", gold, "day", world["game_time"]["day"],
              "summaries", summary.call_count, "compactions", compact.call_count)
