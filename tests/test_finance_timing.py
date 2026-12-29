"""Offline checks for the captions shared by storyboarding and daily animation."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from video_compose import split_narration
from explainer_compose import _phrases


class TimingTests(unittest.TestCase):
    def test_thousands_separator_is_not_a_pause(self):
        self.assertEqual(_phrases("1,234,567.89元,这是示例。"), ["1,234,567.89元", "这是示例"])
        self.assertEqual(_phrases("先看收入,再看成本"), ["先看收入", "再看成本"])

    def test_no_break_inside_amount_or_unit(self):
        for value in ("1,200.25亿美元", "12.5个百分点", "-1.23%", "¥800万元"):
            text = "举个例子" + value + "还要看时间"
            for limit in range(5, 4+len(value)):
                with self.subTest(value=value,limit=limit):
                    parts = split_narration(text,limit)
                    self.assertEqual("".join(parts),text)
                    self.assertTrue(any(value in part for part in parts))
