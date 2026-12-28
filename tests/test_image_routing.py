"""Check automatic failover without contacting either paid service."""
import base64
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import cursor_image
import image_client
import wan_image


class ImageSelectionTest(unittest.TestCase):
    def setUp(self):
        for setting in [
            patch.dict(os.environ, {"DASHSCOPE_API_KEY": "test", "CURSOR_API_KEY": "test"}, clear=True),
            patch("cost_tracker.record_image"),
        ]:
            setting.start()
            self.addCleanup(setting.stop)

    @patch("wan_image.render_image")
    @patch("cursor_image.render_image", return_value=b"png")
    def test_default(self, primary, backup):
        result = image_client.generate_image("apple")
        self.assertEqual(result["provider"], "cursor")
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

    @patch("wan_image.render_image")
    @patch("cursor_image.render_image", side_effect=cursor_image.CursorModerationBlocked("blocked"))
    def test_moderation(self, primary, backup):
        with self.assertRaises(image_client.ModerationBlocked):
            image_client.generate_image("apple")
        backup.assert_not_called()

    @patch("wan_image.render_image", side_effect=wan_image.WanModerationBlocked("blocked"))
    @patch("cursor_image.render_image")
    def test_explicit_wan(self, primary, backup):
        os.environ["IMAGE_PROVIDER"] = "wan"
        with self.assertRaises(image_client.ModerationBlocked):
            image_client.generate_image("apple")
        primary.assert_not_called()
        backup.assert_called_once()
