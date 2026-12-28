"""万相离线测试，全程模拟百炼与 OSS 请求。"""

from __future__ import annotations

import sys
import traceback
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock, patch

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import wan_image as wan


_KEY = "fake-api-credential"
_URL = "https://dashscope-result.oss-cn-beijing.aliyuncs.com/image.png?Signature=private-token"
_ARGS = dict(size="80x120", quality="low", model="wan2.7-image", timeout=90.0)


def _response(url=_URL):
    return {"output": {"choices": [{"message": {"content": [{"text": "note"}, {"image": url}]}}]}}


class WanImageTests(unittest.TestCase):
    def setUp(self):
        self.env = {"DASHSCOPE_API_KEY": _KEY, "DASHSCOPE_BASE_URL": "https://dashscope.aliyuncs.com/compatible-mode/v1"}
        for name, mock in (
            ("os", Mock(environ=self.env)),
            ("requests.post", None),
            ("requests.get", None),
        ):
            ctx = patch("wan_image." + name, mock) if mock else patch("wan_image." + name)
            ctx.start()
            self.addCleanup(ctx.stop)
        self.post = wan.requests.post.return_value.__enter__.return_value
        self.post.status_code = 200
        self.post.json.return_value = _response()
        self.get = wan.requests.get.return_value.__enter__.return_value
        self.get.status_code = 200
        # A 2:1 input with an 80x120 center band, distinguish cropping from stretching.
        img = Image.new("RGB", (240, 120), "red")
        img.paste("green", (80, 0, 160, 120))
        buffer = BytesIO()
        img.save(buffer, "JPEG", quality=100)
        self.get.iter_content.return_value = [buffer.getvalue()[:32], buffer.getvalue()[32:]]

    def test_request_and_signed_download_are_separate(self):
        result = wan.render_image("一张海报", **_ARGS)
        wan.requests.post.assert_called_once()
        req = wan.requests.post.call_args
        self.assertEqual(req.args[0], "https://dashscope.aliyuncs.com/api/v1/services/aigc/multimodal-generation/generation")
        self.assertEqual(req.kwargs["headers"]["Authorization"], "Bearer " + _KEY)
        self.assertFalse(req.kwargs["allow_redirects"])
        body = req.kwargs["json"]
        self.assertEqual(body["model"], wan.DEFAULT_MODEL)
        self.assertEqual(body["input"]["messages"], [{"role": "user", "content": [{"text": "一张海报"}]}])
        self.assertEqual(body["parameters"]["n"], 1)
        self.assertFalse(body["parameters"]["thinking_mode"])
        self.assertNotIn("quality", body["parameters"])
        wan.requests.get.assert_called_once()
        download = wan.requests.get.call_args
        self.assertEqual(download.args[0], _URL)
        self.assertNotIn(_KEY, str(download))
        self.assertFalse(download.kwargs["allow_redirects"])
        self.assertLessEqual(download.kwargs["timeout"], req.kwargs["timeout"])
        with Image.open(BytesIO(result)) as img:
            self.assertEqual((img.format, img.size), ("PNG", (80, 120)))
            self.assertLess(img.getpixel((8, 60))[0], 15)
            self.assertGreater(img.getpixel((8, 60))[1], 110)

    def test_workspace_endpoint_with_high_quality(self):
        self.env["DASHSCOPE_BASE_URL"] = "https://ws-123.cn-beijing.maas.aliyuncs.com/api/v1/"
        wan.render_image("示例", **{**_ARGS, "quality": "high", "model": "wan2.7-image-pro"})
        req = wan.requests.post.call_args
        self.assertTrue(req.args[0].startswith("https://ws-123.cn-beijing.maas.aliyuncs.com/api/v1/services/"))
        self.assertTrue(req.kwargs["json"]["parameters"]["thinking_mode"])

    def test_size_adaptation(self):
        for value in ("1024x1536", "1536*1024", "1080×1920", "512x512", "3200x4000", "4096x512", "1x8"):
            (w, h), size = wan._dimensions(value, wan.DEFAULT_MODEL)
            rw, rh = map(int, size.split("*"))
            self.assertLessEqual(768**2, rw * rh)
            self.assertLessEqual(rw * rh, 2048**2)
            self.assertLessEqual(max(rw, rh), 8 * min(rw, rh))
            self.assertAlmostEqual((rw / rh) / (w / h), 1, delta=0.005)
            if 768**2 <= w * h <= 2048**2:
                self.assertEqual((w, h), (rw, rh))

    def test_scene_and_constraints_survive_long_prompt(self):
        for phrase in ("Scene: 侧身起跳", "Page layout: 电子黑板", "Doodle hint: 红色钞票"):
            text = "Absolutely no text. " + "甲" * 5100 + " Do NOT depict any real athlete. " + "乙" * 3000
            text += f" {phrase}. " + "丙" * 6000 + ' Render these EXACT labels: "涨幅". No logos.'
            result = wan._brief(text)
            self.assertLessEqual(len(result), 5000)
            for snippet in ("Absolutely no text", "Do NOT depict any real athlete", phrase, "涨幅", "No logos."):
                self.assertIn(snippet, result)

    def test_invalid_inputs_rejected_before_generation(self):
        for change in ({"size": "0x0"}, {"size": "4097x1"}, {"size": "1x9"},
                       {"timeout": -1}, {"model": "unconfigured"}):
            with self.assertRaises(ValueError):
                wan.render_image("test", **{**_ARGS, **change})
        with self.assertRaises(ValueError):
            wan.render_image("", **_ARGS)
        self.env["DASHSCOPE_BASE_URL"] = "https://dashscope.aliyuncs.com.example.com/"
        with self.assertRaises(ValueError):
            wan.render_image("test", **_ARGS)
        self.env.clear()
        with self.assertRaisesRegex(RuntimeError, "DASHSCOPE_API_KEY"):
            wan.render_image("test", **_ARGS)
        wan.requests.post.assert_not_called()

    def test_moderation_raises_distinct_error(self):
        for status, data in (
            (400, {"code": "DataInspectionFailed"}),
            (400, {"code": "data_inspection_failed"}),
            (200, {"output": {"code": "OutputDataInspectionFailed"}}),
            (200, {"output": {"choices": [{"finish_reason": "content_filter"}]}}),
        ):
            self.post.status_code = status
            self.post.json.return_value = data
            with self.assertRaises(wan.WanModerationBlocked):
                wan.render_image("test", **_ARGS)
        wan.requests.get.assert_not_called()

    def test_redaction_no_repeated_paid_request(self):
        secret = f"{_KEY} {_URL}"
        for stage in ("submit", "response", "download", "payload", "untrusted_url"):
            self.post.status_code = 401 if stage == "response" else 200
            self.post.json.return_value = {
                "response": {"code": secret, "message": secret},
                "untrusted_url": _response("https://example.org/?q=" + _KEY),
            }.get(stage, _response())
            wan.requests.post.side_effect = wan.requests.Timeout(secret) if stage == "submit" else None
            wan.requests.get.side_effect = wan.requests.ConnectionError(secret) if stage == "download" else None
            self.get.iter_content.return_value = [secret.encode()]
            try:
                wan.render_image("test", **_ARGS)
            except RuntimeError:
                error = traceback.format_exc()
                self.assertNotIn(_KEY, error)
                self.assertNotIn("private-token", error)
            else:
                self.fail(stage)
        self.assertEqual(wan.requests.post.call_count, 5)
        self.assertEqual(wan.requests.get.call_count, 2)

    def test_concurrency_timeout_precedes_submission(self):
        with patch.object(wan, "_SLOTS") as slots:
            slots.acquire.return_value = False
            with self.assertRaises(TimeoutError):
                wan.render_image("test", **_ARGS)
            slots.release.assert_not_called()
            wan.requests.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
