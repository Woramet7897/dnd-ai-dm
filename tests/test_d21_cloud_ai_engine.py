"""
test_d21_cloud_ai_engine.py — Unit and API tests for D21 Cloud-First AI Engine upgrade:
- OpenAI-Compatible provider config save/load, URL normalization, OpenRouter headers
- API key redaction in _redact() and zero raw key leakage from /api/settings/llm
- /api/engine/status NEVER probes Ollama when openai_compat is configured
- 429 cooldown & 401 session disable on call_openai_compat_api
- stream_openai_compat_api incremental Thai UTF-8 decoding
- NarrativeStreamFilter strips <think>...</think> reasoning blocks cleanly
- Tier 1 prompt includes Thai purity rule when thai_language_strict=True
  and Mature 18+ framing ONLY when content_mode="mature"
- Cloud-First Auto-Failover switches seamlessly from openai_compat -> groq before emitting chunks
- Single-Pass in /api/scene/action skips Stage 2 extract_api_state_updates (50% quota reduction)
"""

import json
import os
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from fastapi.testclient import TestClient

import character_creator
import llm_handler
import state_manager as sm
from api.main import app
from api.session_store import session_store


def _parse_sse(raw_text: str):
    events = []
    for block in raw_text.split("\n\n"):
        for line in block.splitlines():
            if line.startswith("data:"):
                payload = line[5:].strip()
                if payload:
                    events.append(json.loads(payload))
    return events


class TestD21CloudAIEngine(unittest.TestCase):

    def setUp(self):
        session_store.clear_session()
        llm_handler.reset_openai_compat_state()
        llm_handler.reset_groq_state()
        llm_handler.reset_gemini_state()

        self.tmpdir = tempfile.TemporaryDirectory()
        self.oai_cfg_path = os.path.join(self.tmpdir.name, "openai_compat_config.json")
        self.groq_cfg_path = os.path.join(self.tmpdir.name, "groq_config.json")
        self.gem_cfg_path = os.path.join(self.tmpdir.name, "gemini_config.json")
        self.prefs_path = os.path.join(self.tmpdir.name, "llm_preferences.json")
        self.saves_dir = os.path.join(self.tmpdir.name, "saves")
        self.world_dir = os.path.join(self.tmpdir.name, "world_saves")
        self.backup_dir = os.path.join(self.tmpdir.name, "save_backups")
        for d in (self.saves_dir, self.world_dir, self.backup_dir):
            os.makedirs(d, exist_ok=True)

        self._patches = [
            patch.object(llm_handler, "OPENAI_COMPAT_CONFIG_PATH", self.oai_cfg_path),
            patch.object(llm_handler, "GROQ_CONFIG_PATH", self.groq_cfg_path),
            patch.object(llm_handler, "GEMINI_CONFIG_PATH", self.gem_cfg_path),
            patch.object(llm_handler, "LLM_PREFERENCES_PATH", self.prefs_path),
            patch.object(sm, "SAVES_DIR", self.saves_dir),
            patch.object(sm, "WORLD_SAVES_DIR", self.world_dir),
            patch.object(sm, "BACKUP_DIR", self.backup_dir),
        ]
        for p in self._patches:
            p.start()
        self.client = TestClient(app)

    def tearDown(self):
        session_store.clear_session()
        llm_handler.reset_openai_compat_state()
        llm_handler.reset_groq_state()
        llm_handler.reset_gemini_state()
        for p in self._patches:
            p.stop()
        self.tmpdir.cleanup()

    def test_openai_compat_config_redaction_and_settings_api_never_leaks_key(self):
        secret = "sk-or-v1-SUPER_SECRET_D21_TEST_KEY"
        llm_handler.save_openai_compat_config(
            api_key=secret,
            model="deepseek/deepseek-chat-v3-0324:free",
            base_url="https://openrouter.ai/api/v1",
            preset="openrouter",
            engine="openai_compat",
        )
        self.assertEqual(llm_handler.get_openai_compat_api_key(), secret)
        self.assertNotIn(secret, llm_handler._redact(f"Error Bearer {secret} leaked"))
        self.assertEqual(
            llm_handler._normalize_openai_compat_url("https://openrouter.ai/api/v1/"),
            "https://openrouter.ai/api/v1/chat/completions",
        )

        # Must never probe Ollama when openai_compat is selected
        with patch("api.routers.engine.probe_ollama_tags", side_effect=AssertionError("Must not probe Ollama!")):
            rs = self.client.get("/api/engine/status")
        self.assertEqual(rs.status_code, 200)
        self.assertEqual(rs.json()["configured_engine"], "openai_compat")
        self.assertTrue(rs.json()["api_key_configured"])
        self.assertIsNone(rs.json()["ollama_reachable"])
        self.assertNotIn(secret, rs.text)

        # /api/settings/llm exposes boolean only, never raw key
        rg = self.client.get("/api/settings/llm")
        self.assertEqual(rg.status_code, 200)
        self.assertTrue(rg.json()["openai_compat_has_api_key"])
        self.assertNotIn(secret, rg.text)
        self.assertEqual(len(rg.json()["openai_compat_presets"]), 4)

    def test_call_openai_compat_headers_429_and_401(self):
        secret = "sk-or-v1-test-key"
        mock_ok = MagicMock()
        mock_ok.status_code = 200
        mock_ok.json.return_value = {
            "choices": [{"message": {"content": "สวัสดี"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        }
        with patch("requests.post", return_value=mock_ok) as m_post:
            text, metrics = llm_handler.call_openai_compat_api(
                messages=[{"role": "user", "content": "hi"}],
                model="deepseek/deepseek-chat-v3-0324:free",
                base_url="https://openrouter.ai/api/v1",
                api_key=secret,
            )
        self.assertEqual(text, "สวัสดี")
        self.assertEqual(metrics["engine"], "openai_compat")
        headers = m_post.call_args.kwargs["headers"]
        self.assertEqual(headers["HTTP-Referer"], "http://localhost:8000")
        self.assertEqual(headers["X-Title"], "DnD 5e AI DM")

        # 429 activates cooldown
        mock_429 = MagicMock()
        mock_429.status_code = 429
        mock_429.headers = {"retry-after": "45"}
        mock_429.text = "rate limit"
        with patch("requests.post", return_value=mock_429):
            out, info = llm_handler.call_openai_compat_api(
                messages=[{"role": "user", "content": "hi"}],
                api_key=secret,
            )
        self.assertIsNone(out)
        self.assertEqual(info["error_type"], "quota")
        self.assertGreater(llm_handler.get_openai_compat_status()["cooldown_seconds_remaining"], 0)

        # Reset then 401 disables session
        llm_handler.reset_openai_compat_state()
        mock_401 = MagicMock()
        mock_401.status_code = 401
        mock_401.headers = {}
        mock_401.text = f"invalid key {secret}"
        with patch("requests.post", return_value=mock_401):
            out, info = llm_handler.call_openai_compat_api(
                messages=[{"role": "user", "content": "hi"}],
                api_key=secret,
            )
        self.assertIsNone(out)
        self.assertEqual(info["error_type"], "auth")
        self.assertTrue(llm_handler._openai_compat_session_disabled)
        self.assertNotIn(secret, info["error"])

    def test_stream_openai_compat_thai_utf8_integrity(self):
        thai_line = 'data: {"choices":[{"delta":{"content":"สวัสดีนักผจญภัย"}}]}\n\n'.encode("utf-8")
        chunks = [thai_line[:i] for i in range(0, len(thai_line), 5)]
        split_chunks = [thai_line[i:i + 5] for i in range(0, len(thai_line), 5)]
        mock_resp = MagicMock()
        mock_resp.__enter__.return_value = mock_resp
        mock_resp.__exit__.return_value = False
        mock_resp.status_code = 200
        mock_resp.raw.stream.return_value = iter(split_chunks)

        with patch("requests.post", return_value=mock_resp):
            out = "".join(
                llm_handler.stream_openai_compat_api(
                    messages=[{"role": "user", "content": "hi"}],
                    api_key="sk-or-test",
                )
            )
        self.assertEqual(out, "สวัสดีนักผจญภัย")

    def test_narrative_stream_filter_strips_think_blocks(self):
        flt = llm_handler.NarrativeStreamFilter()
        deltas = [
            "<thi",
            "nk>planning Thai response...</th",
            "ink>\nเสียงลมพัดผ่านป่าทึบอย่างเงียบงัน ",
            "และดวงดาวส่องสว่างเหนือยอดไม้",
            "```json\n{\"suggestions\": [\"เดินต่อ\"]}\n```",
        ]
        emitted = "".join(flt.feed(d) for d in deltas) + flt.flush()
        self.assertNotIn("<think>", emitted)
        self.assertNotIn("planning Thai response", emitted)
        self.assertNotIn("suggestions", emitted)
        self.assertIn("เสียงลมพัดผ่านป่าทึบ", emitted)

    def test_prompts_thai_purity_and_mature_mode_gating(self):
        player = {"name": "Aerin", "race": "Elf", "class": "Bard", "level": 1, "background": "Entertainer"}
        world = {"current_location": "town_riverside", "game_time": {"day": 1, "period": "night"}}

        llm_handler.save_llm_preferences(thai_language_strict=True, content_mode="standard")
        tiers_std = llm_handler.build_system_prompt_tiers(player, world)
        self.assertIn("THAI LANGUAGE PURITY", tiers_std[1])
        self.assertNotIn("ADULT / MATURE CAMPAIGN", tiers_std[1])

        llm_handler.save_llm_preferences(thai_language_strict=False, content_mode="mature")
        tiers_mat = llm_handler.build_system_prompt_tiers(player, world)
        self.assertNotIn("THAI LANGUAGE PURITY", tiers_mat[1])
        self.assertIn("ADULT / MATURE CAMPAIGN (18+)", tiers_mat[1])

    def test_cloud_failover_openai_compat_to_groq_before_chunks(self):
        llm_handler.save_openai_compat_config(api_key="sk-or-a", model="m-a", engine="openai_compat")
        llm_handler.save_groq_config(api_key="gsk-b", model="qwen/qwen3.8-27b", engine="groq")
        llm_handler.save_llm_preferences(
            auto_failover=True,
            failover_order=["openai_compat", "groq", "gemini", "ollama"],
        )

        def fail_oai(*args, **kwargs):
            raise llm_handler.LLMProviderError("HTTP 429 rate limited", error_type="quota", engine="openai_compat")
            yield  # pragma: no cover

        def ok_groq(*args, **kwargs):
            yield "เสียงพิณดังขึ้นในโรงเตี๊ยม"

        player = {"name": "Hero", "hp": {"current": 10, "max": 10}, "stats": {}}
        world = {"current_location": "town_riverside", "game_time": {"day": 1, "period": "morning"}}

        with patch.object(llm_handler, "stream_openai_compat_api", side_effect=fail_oai), \
             patch.object(llm_handler, "stream_groq_api", side_effect=ok_groq):
            events = list(
                llm_handler.stream_narrative_response(
                    user_input="ฟังเพลง",
                    player_state=player,
                    world_state=world,
                    include_suggestions=False,
                )
            )
        types = [e["type"] for e in events]
        self.assertIn("failover", types)
        self.assertIn("done", types)
        failover_ev = next(e for e in events if e["type"] == "failover")
        self.assertEqual(failover_ev["from_engine"], "openai_compat")
        self.assertEqual(failover_ev["to_engine"], "groq")
        done_ev = next(e for e in events if e["type"] == "done")
        self.assertEqual(done_ev["metrics"]["engine"], "groq")
        self.assertIn("เสียงพิณ", done_ev["narrative"])

    def test_single_pass_skips_stage2_extraction_call(self):
        stats = {"STR": 12, "DEX": 14, "CON": 12, "INT": 10, "WIS": 12, "CHA": 14}
        player = character_creator.create_character("D21Hero", "Human", "Bard", "Entertainer", stats)
        player["currency"] = {"gp": 10, "sp": 0, "cp": 0}
        player["gold"] = 10
        world = {
            "schema_version": 4,
            "current_location": "town_riverside",
            "visited_rooms": ["town_riverside"],
            "cleared_rooms": [],
            "game_time": {"day": 1, "period": "morning", "steps_since_period_start": 0},
            "narrative_log": [],
            "action_suggestions": [],
            "suggestions_status": "missing",
        }
        sm.save_character("D21Hero", player)
        sm.save_world("D21Hero", world)
        session_store.set_session("D21Hero", player, world)
        llm_handler.save_llm_preferences(single_pass_enabled=True)

        def fake_sp_stream(**kwargs):
            self.assertTrue(kwargs.get("single_pass"))
            yield {"type": "chunk", "text": "คุณได้เหรียญทอง 7 เหรียญ"}
            yield {
                "type": "done",
                "ok": True,
                "narrative": "คุณได้เหรียญทอง 7 เหรียญ",
                "raw_suggestions": ["เก็บเหรียญ"],
                "suggestions_status": "ok",
                "single_pass_updates": {"state_updates": {"gold_change": 7}},
            }

        with patch("api.llm_service.stream_api_narrative", side_effect=fake_sp_stream), \
             patch("api.llm_service.extract_api_state_updates", side_effect=AssertionError("Stage 2 extraction MUST be skipped in Single-Pass!")):
            res = self.client.post("/api/scene/action", json={"user_input": "ค้นโต๊ะ"})
        self.assertEqual(res.status_code, 200)
        evs = _parse_sse(res.text)
        done_ev = next(e for e in evs if e["type"] == "done")
        self.assertEqual(done_ev["state"]["drawer_inventory"]["currency"]["gp"], 17)

    def test_llm_console_game_prompt_preview_strips_think_and_redacts(self):
        secret = "sk-or-v1-CONSOLE_SECRET_KEY"
        llm_handler.save_llm_preferences(content_mode="standard", thai_language_strict=True)
        llm_handler.save_openai_compat_config(
            api_key=secret,
            model="deepseek/deepseek-v3.2",
            base_url="https://openrouter.ai/api/v1",
            engine="openai_compat",
        )
        captured = {}

        def fake_call(messages, **kwargs):
            captured["messages"] = messages
            captured["bypass_state"] = kwargs.get("bypass_state")
            return "<think>hmm</think>สวัสดีจากโรงเตี๊ยม!", {
                "prompt_eval_count": 420,
                "eval_count": 35,
            }

        with patch("llm_handler.call_openai_compat_api", side_effect=fake_call):
            r = self.client.post(
                "/api/settings/llm/console",
                json={
                    "prompt": "แนะนำตัวหน่อย",
                    "use_game_prompt": True,
                    "engine": "openai_compat",
                    "model": "deepseek/deepseek-v3.2",
                    "content_mode": "mature",
                    "thai_language_strict": True,
                },
            )
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertTrue(body["ok"])
        self.assertEqual(body["reply"], "สวัสดีจากโรงเตี๊ยม!")
        self.assertEqual(body["prompt_tokens"], 420)
        self.assertEqual(body["completion_tokens"], 35)
        self.assertTrue(captured["bypass_state"])
        sys_msg = captured["messages"][0]["content"]
        self.assertIn("ADULT / MATURE CAMPAIGN (18+)", sys_msg)
        self.assertIn("THAI LANGUAGE PURITY", sys_msg)
        # Preview override must NOT overwrite saved prefs on disk
        self.assertEqual(llm_handler.load_llm_preferences()["content_mode"], "standard")

        # Key must be redacted on error
        with patch("llm_handler.call_openai_compat_api", return_value=(None, {"error": f"bad key {secret}"})):
            r_err = self.client.post(
                "/api/settings/llm/console",
                json={"prompt": "test", "engine": "openai_compat"},
            )
        self.assertFalse(r_err.json()["ok"])
        self.assertNotIn(secret, r_err.text)

    def test_llm_console_custom_system_prompt(self):
        captured = {}

        def fake_groq(messages, **kwargs):
            captured["messages"] = messages
            return "รับทราบครับ", {"prompt_eval_count": 50, "eval_count": 10}

        llm_handler.save_groq_config(api_key="gsk-console-test", model="qwen/qwen3.8-27b", engine="groq")
        with patch("llm_handler.call_groq_api", side_effect=fake_groq):
            r = self.client.post(
                "/api/settings/llm/console",
                json={
                    "prompt": "สวัสดี",
                    "use_game_prompt": False,
                    "custom_system_prompt": "คุณเป็นอัศวินพูดจาโบราณ",
                    "engine": "groq",
                },
            )
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])
        self.assertEqual(captured["messages"][0]["content"], "คุณเป็นอัศวินพูดจาโบราณ")

    def test_groq_qwen3_caps_max_tokens_under_otpm_1000(self):
        mock_ok = MagicMock()
        mock_ok.status_code = 200
        mock_ok.json.return_value = {
            "choices": [{"message": {"content": "OK"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2},
        }
        with patch("requests.post", return_value=mock_ok) as m_post:
            llm_handler.call_groq_api(
                messages=[{"role": "user", "content": "hi"}],
                model="qwen/qwen3.8-27b",
                api_key="gsk-cap-test",
            )
            self.assertLessEqual(m_post.call_args.kwargs["json"]["max_tokens"], 850)

            llm_handler.call_groq_api(
                messages=[{"role": "user", "content": "hi"}],
                model="openai/gpt-oss-120b",
                api_key="gsk-cap-test",
            )
            self.assertEqual(m_post.call_args.kwargs["json"]["max_tokens"], 4096)

    def test_groq_short_otpm_wait_retries_automatically_once(self):
        sent_max_tokens = []

        def fake_post(url, json=None, headers=None, timeout=None):
            sent_max_tokens.append(json["max_tokens"])
            resp = MagicMock()
            if len(sent_max_tokens) == 1:
                resp.status_code = 429
                resp.headers = {}
                resp.text = (
                    '{"error":{"message":"Rate limit reached for model `qwen/qwen3.8-27b` '
                    'on output tokens per minute (OTPM): Limit 1000, Used 646, Requested 481. '
                    'Please try again in 7.62s."}}'
                )
            else:
                resp.status_code = 200
                resp.json.return_value = {
                    "choices": [{"message": {"content": "สำเร็จหลังรอสั้นๆ"}}],
                    "usage": {"prompt_tokens": 100, "completion_tokens": 20},
                }
            return resp

        with patch("requests.post", side_effect=fake_post), \
             patch("time.sleep") as m_sleep:
            out, metrics = llm_handler.call_groq_api(
                messages=[{"role": "user", "content": "test"}],
                model="qwen/qwen3.8-27b",
                api_key="gsk-retry-test",
            )
        self.assertEqual(out, "สำเร็จหลังรอสั้นๆ")
        self.assertEqual(len(sent_max_tokens), 2)
        self.assertLessEqual(sent_max_tokens[1], 650)
        m_sleep.assert_called_once()
        self.assertEqual(llm_handler.get_groq_status()["cooldown_seconds_remaining"], 0)


if __name__ == "__main__":
    unittest.main()
