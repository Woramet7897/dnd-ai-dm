import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
import state_manager as sm
from api.main import app
from api.session_store import session_store
if __package__:
    from .test_party_member_skill_rolls import _player, _world
else:
    from test_party_member_skill_rolls import _player, _world


class RollPersistence(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.multiple(sm, SAVES_DIR=str(root / "p"),
            WORLD_SAVES_DIR=str(root / "w"), BACKUP_DIR=str(root / "b")))
        self.client = TestClient(app)
        self.addCleanup(session_store.clear_session)
        player, world = _player(), _world()
        player["bardic_inspiration"] = {"current": 2, "max": 3}
        session_store.set_session("Hero", player, world)
        sm.save_game_pair("Hero", player, world)

    def reload(self):
        session_store.clear_session()
        self.assertEqual(self.client.post("/api/saves/Hero/load").status_code, 200)
        return self.client.get("/api/state").json()["pending_check"]

    def test_resume_paid_roll_reroll_and_confirm(self):
        with patch.object(sm, "_roll_d20", return_value=2), patch.object(sm, "_roll_dice", return_value=2):
            roll = self.client.post("/api/scene/check/begin", json=dict(
                action_text="[Survival] ตามรอย", stat="WIS", difficulty="medium",
                skill="Survival", roller_id="elara_vane", bonus_ids=["bardic_inspiration"]))
        self.assertEqual(roll.status_code, 200)
        self.assertEqual(self.reload(), roll.json())
        self.assertEqual(sm.load_character("Hero")["bardic_inspiration"]["current"], 1)
        with patch.object(sm, "_roll_d20", return_value=19):
            again = self.client.post("/api/scene/check/reroll")
        self.assertEqual(again.status_code, 200)
        self.assertEqual(self.reload(), again.json())
        self.assertEqual(again.json()["previous_roll"], 2)
        self.assertEqual(again.json()["roller_id"], "elara_vane")
        self.assertEqual(sm.load_character("Hero")["inspiration"], 0)
        self.assertEqual(self.client.post("/api/scene/check/reroll").status_code, 400)
        self.assertEqual(self.client.post("/api/scene/check/confirm").status_code, 200)
        self.assertIsNone(self.reload())
        self.assertEqual(sm.load_world("Hero")["pending_narration"]["check_data"]["roll"], 19)
        self.assertEqual(sm.load_backup_pair("Hero", 2)["player"]["inspiration"], 1)
