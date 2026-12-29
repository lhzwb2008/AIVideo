"""Run the Kiro adapter against in-memory ACP transcripts. No real CLI or credentials."""
from __future__ import annotations

import base64
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import kiro_client as kiro


_KEY = "dummy-key-for-tests"
_MODEL = "fixture-model"
_PRIVATE = "private prompt content"
_REQUEST = dict(system="system instruction", user=_PRIVATE, model=_MODEL, timeout=17, max_tokens=845)


def result(seq, **data):
    return {"jsonrpc": "2.0", "id": seq, "result": data}


def session(mode="aivideo", model=_MODEL):
    return result(2, sessionId="current", modes={"currentModeId": mode}, models={"currentModelId": model})


def chunk(text, *, sid="current", kind="agent_message_chunk", content_type="text", method="session/update"):
    update = {"sessionUpdate": kind, "content": {"type": content_type, "text": text}}
    return {"jsonrpc": "2.0", "method": method, "params": {"sessionId": sid, "update": update}}


def stream(*events):
    lines = [e if isinstance(e, bytes) else json.dumps(e, ensure_ascii=False).encode() for e in events]
    return io.BytesIO(b"\n".join(lines) + b"\n")


class KiroClientTest(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.env = {"HOME": home.name, "USERPROFILE": home.name, "PATH": home.name,
                    "KIRO_API_KEY": _KEY, "KIRO_MAX_ATTEMPTS": "1",
                    "CURSOR_API_KEY": "unrelated", "AWS_SECRET_ACCESS_KEY": "unrelated"}
        self.proc = MagicMock()
        self.proc.__enter__.return_value = self.proc
        self.proc.stdin = io.BytesIO()
        self.proc.stdout = stream(result(1), session(), chunk("成功"), result(3, stopReason="end_turn"))
        self.tracker = Mock()
        self.timer = Mock()
        self.timer.return_value.is_alive.return_value = True
        self.spawn = Mock(side_effect=self._launch)
        for replacement in (
            patch.object(kiro, "_unavailable", set()),
            patch.object(kiro.os, "environ", self.env),
            patch.object(kiro, "find_cli", return_value=Path(home.name) / "mock-cli"),
            patch.object(kiro.subprocess, "Popen", self.spawn),
            patch.object(kiro.threading, "Timer", self.timer),
            patch.object(kiro.time, "sleep"),
            patch.dict(sys.modules, cost_tracker=self.tracker),
        ):
            replacement.start()
            self.addCleanup(replacement.stop)

    def _launch(self, args, **kwargs):
        self.work = Path(kwargs["cwd"])
        agent = self.work / ".kiro/agents/aivideo.json"
        self.agent = json.loads(agent.read_text(encoding="utf-8"))
        return self.proc

    def _sent(self):
        return [json.loads(line) for line in self.proc.stdin.getvalue().splitlines()]

    def test_run_uses_temporary_profile_without_parent_credentials_or_tools(self):
        self.assertEqual(kiro.complete(**_REQUEST), "成功")
        env = self.spawn.call_args.kwargs["env"]
        self.assertEqual(env["KIRO_API_KEY"], _KEY)
        self.assertNotIn("unrelated", env.values())
        self.assertEqual(env["HOME"], env["USERPROFILE"])
        self.assertNotEqual(env["HOME"], self.env["HOME"])
        self.assertEqual(Path(env["HOME"]).parent, self.work.parent)
        self.assertFalse(self.work.parent.exists())
        self.assertNotIn(_KEY, repr(self.spawn.call_args.args))
        self.assertNotIn(_KEY, repr(self.agent))
        self.assertIn(_REQUEST["system"], self.agent["prompt"])
        for name in ("tools", "allowedTools", "resources"):
            self.assertEqual(self.agent[name], [])
        self.assertFalse(self.agent["includeMcpJson"])
        init, new, prompt = self._sent()
        self.assertEqual(init["params"]["clientCapabilities"], {})
        self.assertEqual(new["params"], {"cwd": str(self.work), "mcpServers": []})
        self.assertEqual(prompt["params"]["prompt"], [{"type": "text", "text": _PRIVATE}])

    def test_denies_incoming_requests_and_only_accepts_current_assistant_text(self):
        self.proc.stdout = stream(
            b"CLI startup notice", result(1), chunk("early"), session(),
            {"method": "session/request_permission", "id": 80, "params": {}},
            {"method": "fs/read_text_file", "id": 81, "params": {"path": "private"}},
            chunk("other", sid="old"), chunk("thought", kind="agent_thought_chunk"),
            chunk("text", kind="user_message_chunk"), chunk("bad", method="other/notification"),
            chunk("image", content_type="image"), result(99, stopReason="cancelled"),
            chunk("只"), chunk("有正文"), result(3, stopReason="end_turn", usage={"inputTokens": 12}),
        )
        self.assertEqual(kiro.complete(**_REQUEST), "只有正文")
        replies = [msg for msg in self._sent() if "error" in msg]
        self.assertEqual([msg["id"] for msg in replies], [80, 81])
        self.assertTrue(all(m["error"]["code"] == -32601 for m in replies))
        self.tracker.record_text.assert_called_once_with({"inputTokens": 12}, model=_MODEL)

    def test_metadata_does_not_consume_the_answer_budget(self):
        self.proc.stdout = stream(result(1), session(), *([chunk("x", kind="agent_thought_chunk")] * 12500),
                                  chunk("短回复"), result(3, stopReason="end_turn"))
        self.assertEqual(kiro.complete(**_REQUEST), "短回复")

    def test_aggregate_text_is_still_bounded(self):
        self.proc.stdout = stream(result(1), session(), chunk("x"*1_200_000), chunk("字"*300_000),
                                  result(3, stopReason="end_turn"))
        with self.assertRaisesRegex(kiro.KiroError, "too large"):
            kiro.complete(**_REQUEST)

    def test_sets_requested_mode_and_model_before_sending_screenshot(self):
        self.proc.stdout = stream(
            result(1), session("default", "different"), result(3), result(4),
            chunk('```json\n{"ok":true}\n```'), result(5, stopReason="end_turn"),
        )
        screenshot = Mock(suffix=".JPG")
        screenshot.read_bytes.return_value = b"opaque JPEG fixture"
        text = kiro.complete(**_REQUEST, screenshot=screenshot, response_format_json=True)
        self.assertEqual(json.loads(text), {"ok": True})
        _, _, mode, model, prompt = self._sent()
        self.assertEqual(mode["method"], "session/set_mode")
        self.assertEqual(mode["params"]["modeId"], "aivideo")
        self.assertEqual(model["method"], "session/set_model")
        self.assertEqual(model["params"]["modelId"], _MODEL)
        image = prompt["params"]["prompt"][1]
        self.assertEqual(image["type"], "image")
        self.assertEqual(image["mimeType"], "image/jpeg")
        self.assertEqual(base64.b64decode(image["data"]), screenshot.read_bytes.return_value)

    def test_timeout_stops_process_and_cleans_up_workdir(self):
        self.proc.stdout = io.BytesIO()
        self.timer.return_value.is_alive.return_value = False
        with self.assertRaisesRegex(kiro.TransientError, "timeout"):
            kiro.complete(**_REQUEST)
        self.timer.assert_called_once_with(17, self.proc.kill)
        self.timer.return_value.cancel.assert_called_once()
        self.proc.kill.assert_called()
        self.proc.wait.assert_called_once()
        self.assertFalse(self.work.parent.exists())
        self.tracker.record_text.assert_not_called()

    def test_error_messages_do_not_disclose_credentials_or_prompt(self):
        sensitive = f"{_KEY} {_PRIVATE}"
        for response in (
            stream({"id": 1, "error": {"message": "401 " + sensitive}}),
            stream({"id": 1, "error": {"code": _KEY, "message": sensitive}}),
            stream(b"{" + sensitive.encode()), stream(b"x" * 2_000_001),
            stream(result(1), session(), chunk(sensitive), result(3, stopReason="cancelled")),
            stream(result(1), session(), chunk(sensitive), result(3, stopReason="end_turn")),
        ):
            self.proc.stdout = response
            with self.assertRaises(kiro.KiroError) as caught:
                kiro.complete(**_REQUEST, response_format_json=True)
            self.assertNotIn(_KEY, str(caught.exception))
            self.assertNotIn(_PRIVATE, str(caught.exception))
        self.tracker.record_text.assert_not_called()

    def test_no_key_never_starts_cli(self):
        del self.env["KIRO_API_KEY"]
        with self.assertRaisesRegex(kiro.KiroError, "KIRO_API_KEY"):
            kiro.complete(**_REQUEST)
        self.spawn.assert_not_called()

    def test_catalog_preference_and_real_model_accounting(self):
        self.env["KIRO_MODEL_FALLBACKS"] = "claude-opus-5.5,grok-4.7"
        for available, expected in [
            (["grok-4.7", "claude-opus-5.5"], "claude-opus-5.5"),
            (["grok-4.7", "claude-opus-5.5", "claude-opus-5.6"], "claude-opus-5.6"),
        ]:
            state = session(model="grok-4.7")
            state["result"]["models"]["availableModels"] = [{"modelId": m} for m in available]
            self.proc.stdin = io.BytesIO()
            self.proc.stdout = stream(result(1), state, result(3), chunk("ok"), result(4, stopReason="end_turn"))
            self.assertEqual(kiro.complete(**{**_REQUEST, "model": "claude-opus-5.6"}), "ok")
            self.assertEqual(self._sent()[2]["params"]["modelId"], expected)
            self.assertEqual(kiro.last_model(), expected)
            self.tracker.record_text.assert_called_with(None, model=expected)

    def test_rejected_model_retried_in_clean_session_and_skipped_for_next_call(self):
        self.env["KIRO_MODEL_FALLBACKS"] = "grok-4.7,grok-4.7"
        self.proc.stdout = stream(
            result(1), session(), chunk("partial"), {"id": 3, "error": {"message": "model unavailable"}},
            result(1), session(model="grok-4.7"), chunk("ok"), result(3, stopReason="end_turn"),
            result(1), session(model="grok-4.7"), chunk("ok"), result(3, stopReason="end_turn"),
        )
        for _ in range(2):
            self.assertEqual(kiro.complete(**_REQUEST), "ok")
            self.assertEqual(kiro.last_model(), "grok-4.7")
        self.assertEqual(self.spawn.call_count, 3)
        self.assertEqual(self.tracker.record_text.call_count, 2)

    def test_no_matching_model_never_sends_prompt(self):
        state = session(model="auto")
        state["result"]["models"]["availableModels"] = [{"modelId": "auto"}]
        self.proc.stdout = stream(result(1), state)
        with self.assertRaises(kiro.ModelUnavailable):
            kiro.complete(**_REQUEST)
        self.assertEqual(len(self._sent()), 2)
        self.assertEqual(kiro.last_model(), "")

    def test_retries_then_switches_for_this_call_only(self):
        self.env.update(KIRO_MODEL_FALLBACKS="grok-4.7", KIRO_MAX_ATTEMPTS="2")
        self.proc.stdout = stream(
            result(1), session(), {"id": 3, "error": {"message": "429 model unavailable"}},
            result(1), session(), chunk("bad json"), result(3, stopReason="end_turn"),
            result(1), session(model="grok-4.7"), chunk('{"ok":1}'), result(3, stopReason="end_turn"),
            result(1), session(), chunk('{"ok":2}'), result(3, stopReason="end_turn"),
        )
        self.assertEqual(kiro.complete(**_REQUEST, response_format_json=True), '{"ok":1}')
        self.assertEqual(kiro.last_model(), "grok-4.7")
        self.tracker.record_text.assert_called_once_with(None, model="grok-4.7")
        kiro.time.sleep.assert_called_once_with(2)
        self.assertFalse(kiro._unavailable)
        self.assertEqual(kiro.complete(**_REQUEST, response_format_json=True), '{"ok":2}')
        self.assertEqual(kiro.last_model(), _MODEL)
        self.assertEqual(self.spawn.call_count, 4)

    def test_timeout_switches_to_fallback_with_its_own_retry_budget(self):
        self.env.update(KIRO_MODEL_FALLBACKS="grok-4.7", KIRO_MAX_ATTEMPTS="2")
        self.timer.return_value.is_alive.side_effect = [True, False, True]
        self.proc.stdout = stream(
            result(1), session(), {"id": 3, "error": {"message": "connection reset"}},
            result(1), session(), {"id": 3, "error": {"message": "timeout"}},
            result(1), session(model="grok-4.7"), {"id": 3, "error": {"message": "503"}},
            result(1), session(model="grok-4.7"), chunk("ok"), result(3, stopReason="end_turn"),
        )
        self.assertEqual(kiro.complete(**_REQUEST), "ok")
        self.assertEqual(kiro.last_model(), "grok-4.7")
        self.assertEqual(self.spawn.call_count, 4)
        self.assertEqual(kiro.time.sleep.call_count, 2)
        self.assertFalse(kiro._unavailable)

    def test_catalog_selected_fallback_has_no_second_round_of_retries(self):
        self.env.update(KIRO_MODEL_FALLBACKS="grok-4.7,grok-4.7", KIRO_MAX_ATTEMPTS="2")
        state = session(model="grok-4.7")
        state["result"]["models"]["availableModels"] = [{"modelId": "grok-4.7"}]
        for response in (
            [chunk("bad json"), result(3, stopReason="end_turn")],
            [{"id": 3, "error": {"message": "429"}}],
            [b"{malformed ACP"],
            [],
        ):
            with self.subTest(response=response):
                self.spawn.reset_mock()
                self.timer.return_value.is_alive.return_value = bool(response)
                self.proc.stdout = stream(*([result(1), state, *response] * (2 if response else 1)))
                with self.assertRaises(kiro.TransientError):
                    kiro.complete(**_REQUEST, response_format_json=True)
                self.assertEqual(self.spawn.call_count, 2)
                self.assertFalse(kiro._unavailable)
                self.assertEqual(kiro.last_model(), "")

    def test_auth_and_quota_errors_do_not_switch_models(self):
        self.env.update(KIRO_MODEL_FALLBACKS="grok-4.7", KIRO_MAX_ATTEMPTS="2")
        for error in ["401 invalid token", "insufficient quota", "403 access denied",
                      "402 payment required", "429 quota exceeded", "expired token"]:
            self.spawn.reset_mock()
            self.proc.stdout = stream(result(1), session(), {"id": 3, "error": {"message": error}})
            with self.assertRaises(kiro.KiroError):
                kiro.complete(**_REQUEST)
            self.spawn.assert_called_once()
            self.assertEqual(kiro.last_model(), "")


if __name__ == "__main__":
    unittest.main()
