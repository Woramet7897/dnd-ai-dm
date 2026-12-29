import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from api.main import app
from api.routers.scene import _maybe_auto_summarize_chronicle
from api.serializers import serialize_drawer_codex
from api.session_store import session_store
import state_manager as sm
if __package__:
    from .test_party_member_skill_rolls import _player, _world
else:
    from test_party_member_skill_rolls import _player, _world


class ChronicleTurnRanges(unittest.TestCase):
    def setUp(self):
        self.player, self.world = _player(), _world()
        session_store.set_session("Hero", self.player, self.world)
        self.addCleanup(session_store.clear_session)
        self.enterContext(patch.object(sm, "save_world"))
        self.enterContext(patch("api.llm_service.summarize_api_campaign_chapter",
                                return_value={"summary": "สรุปบท", "key_facts": []}))
        for n in range(1, 9):
            for role in ["user", "assistant"] + (["assistant"] if n in (1, 3) else []):
                self.world["narrative_log"].append({"role": role, "content": f"turn {n}"})

    def test_auto_then_manual(self):
        _maybe_auto_summarize_chronicle(self.player, self.world, "test")
        dto = serialize_drawer_codex(self.world)
        self.assertEqual(dto.chapters[0].turn_end, 5)
        self.assertEqual(dto.unsummarized_turns, 3)
        res = TestClient(app).post("/api/chronicle/summarize")
        self.assertEqual(res.status_code, 200)
        last = self.world["campaign_chronicle"]["chapters"][-1]
        self.assertEqual((last["turn_start"], last["turn_end"]), (6, 8))

    def test_companion_lines_do_not_trigger_an_early_chapter(self):
        del self.world["narrative_log"][-2:]
        self.assertEqual(serialize_drawer_codex(self.world).unsummarized_turns, 7)
        self.assertFalse(sm.should_auto_summarize(self.world))

    def test_do_not_split_player_action_and_reply(self):
        log = self.world["narrative_log"]
        log.append({"role": "assistant", "content": "สหายพูดแทรก"})
        entries, _, end = sm.get_unsummarized_entries(self.world)
        self.assertEqual(log[end]["role"], "user")
        self.assertEqual(entries[-1]["role"], "assistant")
