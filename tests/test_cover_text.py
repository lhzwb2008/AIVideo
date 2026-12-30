"""Text used for the automatic three-second cover."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from explainer_plan import _Checker, _clean_cover


class CoverTextTest(unittest.TestCase):
    def cover(self, title, lines):
        script = {"title": title, "slides": []}
        return _clean_cover({"lines": lines}, script, _Checker(script, ""))["lines"]

    def test_no_truncated_question_or_amount(self):
        title = "如果每克便宜100元能省5,000元吗？"
        for lines in ([], ["如果每克", "便宜100元能省5,000元吗？"], ["买首饰", "省了5,000元"]):
            actual = self.cover(title, lines)
            self.assertEqual("".join(actual), title)
            self.assertTrue(any("5,000元" in row for row in actual))
            self.assertTrue(any("100元" in row for row in actual))

    def test_preserve_question(self):
        self.assertEqual(self.cover("得分差在哪？", ["得分", "差在哪"]), ["得分", "差在哪？"])
