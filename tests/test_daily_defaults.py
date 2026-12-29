"""Check the production routing without reading account secrets or calling any API."""
import codecs
import os
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


class DailyDefaultsTest(unittest.TestCase):
    @patch.dict(os.environ, {}, clear=True)
    def test_model_routes(self):
        from locale_env import apply_defaults
        from text_client import text_model
        from llm_vision_client import browser_model, browser_provider_label
        from kiro_client import _candidates

        apply_defaults()
        self.assertEqual(text_model(), "kimi-k3")
        self.assertEqual(browser_model(), text_model())
        self.assertEqual(browser_provider_label(), "Kiro")
        self.assertEqual(_candidates(text_model()), ("kimi-k3", "grok-4.7"))
        self.assertFalse(os.environ["AIVIDEO_EXPLAINER_MODEL"])
        self.assertEqual(os.environ["TTS_PROVIDER"], "doubao")
        self.assertEqual(os.environ["IMAGE_PROVIDER"], "none")
        self.assertEqual(os.environ["AIVIDEO_VISUAL_MODE"], "explainer")
        self.assertEqual(os.environ["AIVIDEO_KINETIC"], "1")
        for setting in ("AIVIDEO_AI_COVER", "AIVIDEO_EXPLAINER_ART",
                        "AIVIDEO_EXPLAINER_FALLBACK", "AIVIDEO_HOST_INTRO"):
            self.assertEqual(os.getenv(setting, "0"), "0")
        self.assertFalse(any(k.startswith(("CURSOR_", "DASHSCOPE_", "WAN_")) for k in os.environ))

    def test_disable_external_is_reversible_and_idempotent(self):
        disable = runpy.run_path(str(ROOT / "scripts/configure-kiro.py"))["disable_external"]
        keys = [b"CURSOR_API_KEY=a", b"  DASHScope_API_KEY=b", b"CURSOR_SANDBOX_REPO_URL=c"]
        rest = b"KIRO_API_KEY=d\r\n# comment\r\nEXA_API_KEY=e"
        raw = codecs.BOM_UTF8 + b"\r\n".join(keys + [rest])
        expected = codecs.BOM_UTF8 + b"\r\n".join([b"# " + k for k in keys] + [rest])
        self.assertEqual(disable(raw), expected)
        self.assertEqual(disable(expected), expected)
