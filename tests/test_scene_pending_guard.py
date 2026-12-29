"""Regression checks for interrupted scene turns. No provider or save writes."""
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient
from api.main import app
from api.session_store import session_store
if __package__:
    from .test_party_member_skill_rolls import _player, _world
else:
    from test_party_member_skill_rolls import _player, _world


class TestPendingGuard(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(app)
        self.player, self.world = _player(), _world()
        session_store.set_session("STAR", self.player, self.world)
        self.addCleanup(session_store.clear_session)
        self.req = dict(action_text="[Survival] ตามรอย", stat="WIS", difficulty="medium",
                        skill="Survival", roller_id="elara_vane")
        self.enterContext(patch("state_manager.save_game_pair"))
        self.roll = self.enterContext(patch("state_manager._roll_d20", return_value=2))
        self.stream = self.enterContext(patch("api.llm_service.stream_api_narrative",
                                              return_value=[{"type": "error", "error_info": {}}]))

    def begin(self):
        return self.client.post("/api/scene/check/begin", json=self.req)

    def test_refresh_and_duplicate_begin(self):
        first = self.begin().json()
        self.assertEqual(self.client.get("/api/state").json()["pending_check"], first)
        self.assertEqual(self.begin().status_code, 409)
        self.roll.assert_called_once()
        self.assertEqual(self.player["inspiration"], 1)
        self.roll.return_value = 19
        reroll = self.client.post("/api/scene/check/reroll").json()
        self.assertEqual(self.client.get("/api/state").json()["pending_check"], reroll)
        self.assertEqual(reroll["previous_roll"], 2)
        self.assertEqual(self.player["inspiration"], 0)

    def test_parallel_begin(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            codes = list(pool.map(lambda _: self.begin().status_code, range(2)))
        self.assertEqual(sorted(codes), [200, 409])
        self.roll.assert_called_once()

    def test_unconfirmed_cannot_leak_to_next_action(self):
        self.begin()
        for use_pending in (False, True):
            reply = self.client.post("/api/scene/action", json=dict(
                user_input="สั่งน้ำ", use_pending_narration=use_pending))
            self.assertEqual(reply.status_code, 409)
        self.assertEqual(self.world["pending_check"]["action"], self.req["action_text"])
        self.stream.assert_not_called()

    def test_confirmed_waits_for_original_narration(self):
        self.begin()
        self.assertEqual(self.client.post("/api/scene/check/confirm").status_code, 200)
        pending = self.world["pending_narration"]
        self.assertEqual(self.client.post("/api/scene/action", json={"user_input": "สั่งน้ำ"}).status_code, 409)
        self.assertEqual(self.begin().status_code, 409)
        self.assertIs(self.world["pending_narration"], pending)
        self.stream.assert_not_called()
        self.client.post("/api/scene/retry")
        self.assertIn("ตามรอย", self.stream.call_args.kwargs["user_input"])
        self.assertIn("เอลาร่า", self.stream.call_args.kwargs["user_input"])

    def test_missing_pending_cannot_replay(self):
        res = self.client.post("/api/scene/action", json=dict(user_input="ซ้ำ", use_pending_narration=True))
        self.assertEqual(res.status_code, 409)
        self.stream.assert_not_called()

    def test_extraction_blocks_roll(self):
        self.world["pending_state_extraction"] = {"narrative": "ลมพัด"}
        self.assertEqual(self.begin().status_code, 409)
        self.roll.assert_not_called()

    def test_success_cannot_spend_inspiration(self):
        self.roll.return_value = 19
        self.assertFalse(self.begin().json()["can_reroll"])
        self.assertEqual(self.client.post("/api/scene/check/reroll").status_code, 400)
        self.assertEqual(self.player["inspiration"], 1)

    def test_delayed_stream_does_not_use_newer_turn(self):
        from api.routers.scene import scene_retry_stream
        import asyncio

        async def read(response):
            return [event async for event in response.body_iterator]

        self.begin()
        self.client.post("/api/scene/check/confirm")
        response = scene_retry_stream()
        self.world["pending_narration"] = {"user_input": "อีกเหตุการณ์"}
        events = asyncio.run(read(response))
        self.stream.assert_not_called()
        self.assertIn("stopped", events[-1])
        self.assertEqual(self.world["pending_narration"]["user_input"], "อีกเหตุการณ์")
