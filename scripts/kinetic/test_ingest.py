"""Offline tests for the explainer timeline and archived media loader."""

import json
import tempfile
import unittest
from pathlib import Path

if __package__:
    from .ingest import load_source
else:
    from ingest import load_source


class IngestTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.logs = self.root / "logs" / "zh"
        self.folder = self.logs / "compose" / "last_script_demo" / "explainer"
        self.folder.mkdir(parents=True)
        self.voice = self.folder / "explainer_voice.mp4"
        self.voice.touch()
        self.page = self.folder / "explainer_page.html"
        data = {
            "brand": "AI财知道", "hold": .5, "total": 10, "outro_headline": "再见",
            "slides": [
                {"type": "cover", "start": 0, "end": 3, "lines": ["一百", "分？"]},
                {"type": "content", "start": 2, "end": 8, "title": "正文"},
                {"type": "end", "start": 8, "end": 10},
            ],
            "subs": [
                {"t0": 2, "t1": 4, "lines": ["第", "二"]},
                {"t0": 0, "t1": 2.3, "lines": ["第一"]},
                {"t0": 4, "t1": 6, "lines": ["旧"]},
                {"t0": 4, "t1": 7, "lines": ["第三"]},
            ],
        }
        self.page.write_text("const DATA = " + json.dumps(data) + "; throw Error();", "utf-8")
        row = {"script": r"C:\project\logs\zh\last_script_demo.json",
               "video": r"C:\project\output\zh\sample.mp4", "compose": "explainer"}
        (self.logs / "video_manifest.jsonl").write_text(json.dumps(row) + "\n{", "utf-8-sig")

    def test_missing_script_and_overlaps(self):
        info, source = load_source(self.folder)
        self.assertEqual((source, info["title"]), (self.voice, "一百分？"))
        self.assertEqual(info["chapters"][0]["end"], 2)
        self.assertEqual(info["chapters"][-1]["title"], "再见")
        self.assertEqual([(c["at"], c["end"], c["text"]) for c in info["cues"]],
                         [(.5, 2, "第一"), (2, 4, "第二"), (4, 7, "第三")])
        self.assertEqual(load_source(self.page), (info, source))

    def test_windows_log_and_archived_output(self):
        (self.logs / "last_script_demo.json").write_text('{"script":{"title":"原题"}}', "utf-8")
        archived = self.root / "archive" / "published" / "20261228" / "zh" / "sample.mp4"
        archived.parent.mkdir(parents=True)
        archived.touch()
        info, media = load_source(root=self.root)
        self.assertEqual((info["title"], media), ("原题", self.voice))
        self.voice.unlink()
        self.assertEqual(load_source(root=self.root)[1], archived)

    def test_only_json_is_accepted(self):
        self.page.write_text("const DATA = getPrivateData();", "utf-8")
        with self.assertRaises(ValueError):
            load_source(self.page)


if __name__ == "__main__":
    unittest.main()
