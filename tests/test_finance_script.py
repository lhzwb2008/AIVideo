"""Exercise the scheduled script prompts and existing checks without calling Kiro."""
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
import research


def fixture():
    answer = "只有按期交货的订单，才可能变成当季收入。"
    return {
        "title": "光模块订单为何要排队？", "keyword": "光模块",
        "cold_open": "光模块缺货，谁在排队等交货？", "open_mode": "question",
        "hook_line": "光模块缺货", "question": "谁在等交货？", "answer": answer,
        "slides": [
            {"headline": "买家在等什么货", "narration": "等货的是设备厂。供应商披露的交货时间，从上月的两周延长到了四周。"},
            {"headline": "产线要时间", "narration": "新增产线还在测试，暂时没有对外供货，现有产线还要完成老订单。"},
            {"headline": "交付有条件", "narration": "排队名单不能当成财报里的收入。" + answer},
        ],
    }


@patch.dict(os.environ, {}, clear=True)
class FinanceScriptTest(unittest.TestCase):
    def test_opening_hook_only_recovers_a_unique_verbatim_span(self):
        recover = research._verbatim_hook
        self.assertEqual(recover("每克便宜100元", "第二家每克金价便宜100元。"), "每克金价便宜100元")
        self.assertEqual(recover("每克便宜100元", "每克金价便宜10元"), "每克便宜100元")
        self.assertEqual(recover("每克便宜100元", "每克金价便宜100元，每克工费便宜100元"), "每克便宜100元")
        self.assertEqual(recover("每克便宜100元", "每克，工费便宜100元"), "每克便宜100元")

    def test_kiro_draft_to_script(self):
        article = {"title": "设备厂等交货", "source_type": "cursor:open", "url": "cursor-draft://example"}
        source = "供应商交货期从两周延至四周。"
        draft = fixture()
        with patch.object(research, "chat_complete", side_effect=[
            json.dumps({"all_numbers": [source]}), json.dumps(draft)
        ]) as model:
            details, _ = research.deep_read_article(article, agent_id=None, full_text=source)
            script, _ = research.adapt_article_to_script(article, details=details)
        read, write = model.call_args_list
        self.assertIn("产业、公司新闻不要折算成个人账", read.kwargs["user"])
        prompt = write.kwargs["system"] + write.kwargs["user"]
        for part in (source, "前 3 秒", "第 5 秒", "前 15 秒", "70–95 秒", "同一变化只讲一次", "12–36 字"):
            self.assertIn(part, prompt)
        self.assertNotIn("1000 字", prompt)
        self.assertNotIn("有用就收藏", prompt)
        self.assertTrue(script["slides"][-1]["narration"].endswith(script["answer"]))
        self.assertEqual(script["cold_open"], draft["cold_open"])

    def test_compliance_retry_keeps_editorial_instructions_and_source(self):
        article = {"url": "https://example.org/story"}
        bad = fixture()
        bad["slides"][1]["narration"] += "跟我买。"
        with patch.object(research, "chat_complete", side_effect=[json.dumps(bad), json.dumps(fixture())]) as model:
            script, _ = research.adapt_article_to_script(article, details={})
        self.assertEqual(model.call_count, 2)
        retry = model.call_args.kwargs["user"]
        self.assertIn("校验错误", retry)
        self.assertIn("前 15 秒", retry)
        self.assertNotIn("5-8 页", retry)
        self.assertEqual(script["source"]["url"], article["url"])

    def test_daily_recap_preserves_four_pages_and_its_own_opening(self):
        article = {"source_type": "cursor:astock_market", "url": "cursor-draft://close"}
        prompt = research._build_adapt_user_message(article, {})
        self.assertIn("固定 4 页", prompt)
        self.assertIn("陈述句", prompt)
        self.assertIn("先看三大指数", prompt)
        self.assertNotIn("70–95 秒", prompt)
        self.assertNotIn("前 15 秒", prompt)

    def test_complex_script_is_not_truncated_at_target(self):
        draft = fixture()
        draft["slides"][1]["narration"] *= 17
        with patch.object(research, "chat_complete", return_value=json.dumps(draft)) as model:
            script, _ = research.adapt_article_to_script({"url": "https://example.org/story"}, details={})
        self.assertGreater(len(draft["slides"][1]["narration"]), 420)
        self.assertEqual(script["slides"][1]["narration"], draft["slides"][1]["narration"])
        self.assertEqual(model.call_count, 1)
