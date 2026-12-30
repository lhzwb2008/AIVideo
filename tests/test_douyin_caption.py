"""Check auto-generated tags without starting an upload."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from douyin_caption import build_sau_fields


class FinanceTagsTest(unittest.TestCase):
    def test_consumer_topics_are_not_stock_news(self):
        self.assertEqual(build_sau_fields({"title": "三金工费怎么算？",
                                          "hashtags": ["#黄金", "工费"]})["tags"], "黄金,工费")
        for title in ("一斤苹果多少钱？", "理想的月供是多少？", "换手机怎么算亏损？"):
            self.assertEqual(build_sau_fields({"title": title})["tags"], "")

    def test_legacy_keywords(self):
        self.assertEqual(build_sau_fields({"keyword": "房贷利率"})["tags"], "房贷利率")
        self.assertEqual(build_sau_fields({"title": "  ", "keyword": None})["tags"], "")
        self.assertEqual(build_sau_fields({"keyword": "000001"})["tags"], "")

    def test_model_market_tag_requires_evidence_even_if_category_is_wrong(self):
        script = {"title": "邻居月供为什么低？", "category": "astock", "keyword": "房贷利率",
                  "hashtags": ["房贷利率", "LPR", "A股"]}
        self.assertEqual(build_sau_fields(script)["tags"], "房贷利率,LPR")
        script["slides"] = [{"narration": "这件事和A股有什么关系？"}]
        self.assertEqual(build_sau_fields(script)["tags"], "房贷利率,LPR,A股")

    def test_explicit_market_context_is_kept(self):
        self.assertEqual(build_sau_fields({"title": "天融信四连板",
                                          "hashtags": ["天融信", "网络安全"]})["tags"], "A股,天融信,网络安全")
        self.assertIn("港股", build_sau_fields({"title": "腾讯财报"})["tags"])
        self.assertEqual(build_sau_fields({"title": "股市回顾"})["tags"], "股市")

    def test_noisy_or_combined_tags(self):
        tags = build_sau_fields({"hashtags": "＃AI #黄金 #黄金，#工费，#三金，#足金"})["tags"]
        self.assertEqual(tags, "黄金,工费,三金")
