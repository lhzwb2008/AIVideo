"""Check automatic failover without contacting either paid service."""
import base64
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import cost_tracker
import cursor_image
import image_client
import wan_image


class ImageSelectionTest(unittest.TestCase):
    def setUp(self):
        for setting in [
            patch.dict(os.environ, {"IMAGE_PROVIDER": "cursor", "DASHSCOPE_API_KEY": "test", "CURSOR_API_KEY": "test"}, clear=True),
            patch("cost_tracker.record_image"),
        ]:
            setting.start()
            self.addCleanup(setting.stop)

    @patch("wan_image.render_image")
    @patch("cursor_image.render_image")
    def test_disabled_by_default_even_with_keys(self, primary, backup):
        del os.environ["IMAGE_PROVIDER"]
        for config in ({}, {"IMAGE_PROVIDER": "none"}):
            with patch.dict(os.environ, config):
                self.assertEqual(image_client.model(), "none")
                with self.assertRaisesRegex(RuntimeError, "explainer"):
                    image_client.generate_image("apple")
        primary.assert_not_called()
        backup.assert_not_called()
        cost_tracker.record_image.assert_not_called()

    @patch("wan_image.render_image")
    @patch("cursor_image.render_image", return_value=b"png")
    def test_explicit_cursor(self, primary, backup):
        result = image_client.generate_image("apple")
        self.assertEqual(result["provider"], "cursor")
        self.assertEqual(result["model"], "grok-4.7")
        self.assertEqual(primary.call_args.kwargs["model"], result["model"])
        cost_tracker.record_image.assert_called_once_with(None, model=result["model"])
        self.assertEqual(base64.b64decode(result["b64_json"]), b"png")
        primary.assert_called_once()
        backup.assert_not_called()

    @patch("wan_image.render_image", return_value=b"backup")
    @patch("cursor_image.render_image", side_effect=cursor_image.CursorImageError("unavailable"))
    def test_fallback(self, primary, backup):
        result = image_client.generate_image("apple")
        self.assertEqual(result["provider"], "wan")
        self.assertEqual(result["model"], "wan2.7-image")
        self.assertEqual(base64.b64decode(result["b64_json"]), b"backup")
        primary.assert_called_once()
        backup.assert_called_once()
        cost_tracker.record_image.assert_called_once_with(None, model="wan2.7-image")

    @patch("wan_image.render_image")
    @patch("cursor_image.render_image")
    def test_model_unavailable_uses_grok_records_actual_model(self, primary, backup):
        os.environ["CURSOR_IMAGE_MODEL"] = "claude-opus-5-6"
        primary.side_effect = [cursor_image.CursorModelUnavailable("no image tool"), b"grok"]
        result = image_client.generate_image("apple")
        self.assertEqual([call.kwargs["model"] for call in primary.call_args_list],
                         ["claude-opus-5-6", "grok-4.7"])
        self.assertEqual((result["provider"], result["model"]), ("cursor", "grok-4.7"))
        cost_tracker.record_image.assert_called_once_with(None, model="grok-4.7")
        backup.assert_not_called()

    @patch("wan_image.render_image", return_value=b"wan")
    @patch("cursor_image.render_image", side_effect=cursor_image.CursorModelUnavailable("invalid_model"))
    def test_fallback_chain_deduplicates_and_can_be_disabled(self, primary, backup):
        os.environ["CURSOR_IMAGE_MODEL"] = "grok-4.7"
        os.environ["CURSOR_IMAGE_MODEL_FALLBACKS"] = " grok-4.7,claude-opus-5-6, ,claude-opus-5-6"
        result = image_client.generate_image("apple")
        self.assertEqual([call.kwargs["model"] for call in primary.call_args_list],
                         ["grok-4.7", "claude-opus-5-6"])
        self.assertEqual((result["provider"], result["model"]), ("wan", "wan2.7-image"))
        cost_tracker.record_image.assert_called_once_with(None, model="wan2.7-image")
        backup.assert_called_once()
        primary.reset_mock()
        os.environ["CURSOR_IMAGE_MODEL_FALLBACKS"] = ""
        image_client.generate_image("apple")
        primary.assert_called_once()

    @patch("wan_image.render_image", return_value=b"wan")
    @patch("cursor_image.render_image")
    def test_timeout_stops_cursor_and_moderation_stops_all_fallbacks(self, primary, backup):
        os.environ["CURSOR_IMAGE_MODEL_FALLBACKS"] = "grok-4.7,grok-4.5"
        primary.side_effect = cursor_image.CursorImageError("timeout")
        image_client.generate_image("apple")
        primary.assert_called_once()
        backup.assert_called_once()
        primary.reset_mock()
        backup.reset_mock()
        cost_tracker.record_image.reset_mock()
        primary.side_effect = [cursor_image.CursorModelUnavailable("invalid_model"),
                               cursor_image.CursorModerationBlocked("blocked")]
        with self.assertRaises(image_client.ModerationBlocked):
            image_client.generate_image("apple")
        self.assertEqual(primary.call_count, 2)
        backup.assert_not_called()
        cost_tracker.record_image.assert_not_called()

    @patch("wan_image.render_image")
    @patch("cursor_image.render_image", side_effect=cursor_image.CursorModerationBlocked("blocked"))
    def test_moderation(self, primary, backup):
        with self.assertRaises(image_client.ModerationBlocked):
            image_client.generate_image("apple")
        primary.assert_called_once()
        backup.assert_not_called()

    @patch("wan_image.render_image", side_effect=wan_image.WanModerationBlocked("blocked"))
    @patch("cursor_image.render_image")
    def test_explicit_wan(self, primary, backup):
        os.environ["IMAGE_PROVIDER"] = "wan"
        with self.assertRaises(image_client.ModerationBlocked):
            image_client.generate_image("apple")
        primary.assert_not_called()
        backup.assert_called_once()
