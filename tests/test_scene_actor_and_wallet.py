import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from api.main import app
from api.serializers import serialize_town_state
from api.session_store import session_store
if __package__:
    from .test_party_member_skill_rolls import _player, _world
else:
    from test_party_member_skill_rolls import _player, _world


class TestSceneActorAndWallet(unittest.TestCase):
    def test_shop_matches_transaction_balance(self):
        player = _player()
        player.update(gold=20, currency=dict(gp=100, sp=3, cp=2))
        town = serialize_town_state("STAR", player, _world())
        self.assertEqual((town.currency.gp, town.currency.sp, town.currency.cp), (20, 3, 2))
        self.assertEqual(town.session.player.currency, town.currency)
        rapier = next(i for s in town.shops for i in s.items_for_sale if i.item_id == "rapier")
        self.assertFalse(rapier.can_afford)

    def check_turn(self, roller, die, retry=False, reroll=False):
        player, world = _player(), _world()
        session_store.set_session("STAR", player, world)
        self.addCleanup(session_store.clear_session)
        client = TestClient(app)
        action = "[Survival] ฉันค้นหาร่องรอย"
        with (
            patch("state_manager.save_game_pair"),
            patch("state_manager._roll_d20", return_value=die) as roll,
            patch("api.llm_service.stream_api_narrative") as stream,
            patch("api.llm_service.extract_api_state_updates", return_value={}) as extract,
        ):
            result = client.post("/api/scene/check/begin", json=dict(
                action_text=action, stat="WIS", difficulty="medium",
                skill="Survival", roller_id=roller))
            self.assertEqual(result.status_code, 200)
            if reroll:
                roll.return_value = die = 19
                self.assertEqual(client.post("/api/scene/check/reroll").status_code, 200)
            self.assertEqual(client.post("/api/scene/check/confirm").status_code, 200)
            payload = dict(user_input=action, use_pending_narration=True)
            if retry:
                stream.return_value = [{"type": "error", "error_info": {}}]
                client.post("/api/scene/action", json=payload)
            stream.return_value = [{"type": "done", "narrative": "ลมพัดผ่านป่า"}]
            if retry:
                client.post("/api/scene/retry")
            else:
                client.post("/api/scene/action", json=payload)
            sent = stream.call_args.kwargs["user_input"]
            self.assertEqual(extract.call_args.kwargs["user_input"], sent)
            self.assertEqual(world["narrative_log"][0]["content"], sent)
            if roller == "player":
                self.assertEqual(sent, action)
            else:
                self.assertIn("เอลาร่า", sent)
                self.assertIn("ลงมือ", sent)
                self.assertIn("ผลทอยสำเร็จ" if die == 19 else "ผลทอยไม่สำเร็จ", sent)
                self.assertIn("เอลาร่า", stream.call_args.kwargs["roll_result"])
                self.assertIn("SUCCESS" if die == 19 else "FAILURE", stream.call_args.kwargs["roll_result"])
                if retry:
                    self.assertEqual(stream.call_args_list[0].kwargs["user_input"], sent)

    def test_party_success(self):
        self.check_turn("elara_vane", 19)

    def test_party_failure_retry(self):
        self.check_turn("elara_vane", 2, retry=True)

    def test_party_reroll(self):
        self.check_turn("elara_vane", 2, reroll=True)

    def test_player_unchanged(self):
        self.check_turn("player", 19)
