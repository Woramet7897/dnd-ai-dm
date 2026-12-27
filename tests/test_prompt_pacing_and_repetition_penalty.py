"""
tests/test_prompt_pacing_and_repetition_penalty.py — Unit tests ensuring:
1. System prompt Tier 1 contains the anti-repetition / advance-the-plot directive and stays inside budget.
2. stream_groq_api and stream_openai_compat_api send frequency_penalty & presence_penalty in request JSON.
"""

import os
import sys
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import llm_handler


class TestPromptPacingAndRepetitionPenalty(unittest.TestCase):
    def test_tier1_contains_anti_repetition_rule_within_budget(self):
        player = {"name": "Star", "race": "Human", "class_name": "Bard", "level": 1, "background": "Entertainer"}
        world = {"current_location": "town_riverside", "game_time": {"day": 1, "period": "morning"}}
        tiers = llm_handler.build_system_prompt_tiers(player, world)
        self.assertIn("ADVANCE THE PLOT EVERY TURN", tiers[1])
        self.assertIn("NO LOOPING OR VERBATIM REPETITION", tiers[1])
        adjusted, dropped = llm_handler.enforce_context_budget(tiers, num_ctx=4096)
        self.assertIn("ADVANCE THE PLOT EVERY TURN", adjusted[1])
        self.assertEqual(dropped, [])

    def test_stream_groq_and_openai_compat_send_repetition_penalties(self):
        fake_resp = MagicMock()
        fake_resp.status_code = 200
        fake_resp.raw.stream.return_value = [b'data: [DONE]\n\n']
        fake_resp.__enter__.return_value = fake_resp
        fake_resp.__exit__.return_value = False

        captured = {}

        def _capture_post(url, json=None, **kwargs):
            captured[url] = json
            return fake_resp

        with patch("requests.post", side_effect=_capture_post), patch.object(
            llm_handler, "_groq_cooldown_until", 0.0
        ), patch.object(llm_handler, "_groq_session_disabled", False), patch.object(
            llm_handler, "load_groq_config", return_value={"model": "qwen/qwen3.8-27b"}
        ), patch.object(
            llm_handler, "get_groq_api_key", return_value="gsk_test_key"
        ):
            list(llm_handler.stream_groq_api([{"role": "user", "content": "hi"}], api_key="gsk_test_key"))

        groq_payload = captured["https://api.groq.com/openai/v1/chat/completions"]
        self.assertGreater(groq_payload.get("frequency_penalty", 0), 0)
        self.assertGreater(groq_payload.get("presence_penalty", 0), 0)

        with patch("requests.post", side_effect=_capture_post), patch.object(
            llm_handler, "_openai_compat_cooldown_until", 0.0
        ), patch.object(llm_handler, "_openai_compat_session_disabled", False), patch.object(
            llm_handler,
            "load_openai_compat_config",
            return_value={"base_url": "https://example.test/v1", "model": "test-model"},
        ), patch.object(
            llm_handler, "get_openai_compat_api_key", return_value="sk_test_key"
        ):
            list(
                llm_handler.stream_openai_compat_api(
                    [{"role": "user", "content": "hi"}],
                    api_key="sk_test_key",
                    base_url="https://example.test/v1",
                    model="test-model",
                )
            )

        oai_payload = captured["https://example.test/v1/chat/completions"]
        self.assertGreater(oai_payload.get("frequency_penalty", 0), 0)
        self.assertGreater(oai_payload.get("presence_penalty", 0), 0)


if __name__ == "__main__":
    unittest.main()
