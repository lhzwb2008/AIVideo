"""Check the final quote against actual spoken text and timing."""
import unittest

if __package__:
    from .ingest import closing_note
else:
    from ingest import closing_note


class ClosingTest(unittest.TestCase):
    def setUp(self):
        self.cues = [dict(at=3, text="先看前提"), dict(at=6, text="如果按克计费"),
                     dict(at=7.3, text="总价还要加上1,200元工费")]

    def test_complete_qualifier_and_amount(self):
        text = "如果按克计费，总价还要加上1,200元工费"
        self.assertEqual(closing_note("先看前提。" + text + "。", self.cues, 11),
                         {"at": 6, "text": text})

    def test_never_guess_a_quote_or_cut_to_fit(self):
        for candidate in ("", "如果按克计费，总价还要加上1,230元工费。",
                          "请大家点赞关注再转发到评论区看看。",
                          "如果按克计费，总价还要加上1,200元工费？", "非常重要" * 18):
            self.assertIsNone(closing_note(candidate, self.cues, 11))
        self.assertIsNone(closing_note("如果按克计费，总价还要加上1,200元工费。", self.cues, 7.5))

    def test_keep_conditional_trade_language(self):
        line = "这只是交易设想，球队尚未确认"
        cues = [dict(at=35, text="这只是交易设想"), dict(at=36, text="球队尚未确认")]
        self.assertEqual(closing_note(line, cues, 39), {"at": 35, "text": line})
        self.assertIsNone(closing_note(line, cues[1:], 39))
