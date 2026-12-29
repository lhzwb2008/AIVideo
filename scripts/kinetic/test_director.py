"""Offline finance fixtures. No real API, credential, publishing or live media access."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

if __package__:
    from . import director, film, production
else:
    import director
    import film
    import production


class DirectorTests(unittest.TestCase):
    def setUp(self):
        self.data = dict(cues=[dict(at=i + .5, end=i + 1, text=f"第{i + 1}批芯片") for i in range(12)],
                         total=15, chapters=[dict(type="content", start=7), dict(type="end", start=12)],
                         title="芯片从哪里来", brand="AI财知道", outro_headline="下次再聊", outro_subline="科普",
                         palette={"pop": "#FFDD57", "deep": "#6947AA"})
        self.layer = dict(kind="chip", action="swing", keys=[[0, 150, 400, 200, 3, 100],
                                                           [100, 514, 590, 410, 0, 100]])

    def test_original_timeline(self):
        shots = director.blocks(self.data)
        self.assertEqual(shots[0]["start"], 0)
        self.assertEqual(shots[-1]["end"], self.data["total"])
        self.assertEqual(shots[-1]["start"], 12)
        self.assertTrue(all(a["end"] == b["start"] for a, b in zip(shots, shots[1:])))
        self.assertEqual([cue for s in shots for cue in s["cues"]], self.data["cues"])

    def test_opening_holds_then_cuts_cleanly(self):
        for end, expected in [(2.8, 3), (3, 3), (3.25, 3.25), (5, 3)]:
            self.assertEqual(director.cover_seconds([{"end": end}, {"end": 9}]), expected)
        self.assertEqual(director.cover_seconds([{"end": 1.7}]), 1.7)

    def test_covered_actions_do_not_trigger_sounds(self):
        shot = dict(start=0, end=5, layers=[dict(self.layer, action="hit", when=t) for t in (40, 80)])
        visible = production.motion_events([shot], visible_from=3)
        self.assertEqual([e["t"] for e in visible], [4])
        self.assertEqual([e["t"] for e in production.motion_events([shot])], [2, 4])

    def test_retain_signed_values_units_dates_and_qualifiers(self):
        for source, quote in [
            ("全年的数字是−2.75％", "-2.75%"),
            ("本月变动+2.5个百分点", "+2.5个百分点"),
            ("总计1,200.5万美元", "1200.5万美元"),
            ("当季收入￥3.2亿元", "￥3.2亿元"),
            ("计划于2026年12月31日实施", "2026年12月31日"),
            ("截至2026-12-31", "2026-12-31"),
            ("预计营收同比增长3%", "预计营收同比增长3%"),
            ("成本下降25个基点", "下降25个基点"),
            ("一季度下滑三成", "下滑三成"),
            ("区间3%-5%", "3%-5%"),
        ]:
            with self.subTest(source=source, quote=quote):
                self.assertEqual(director.checked(quote, source), quote)

    def test_refuse_fabricated_or_misleading_fragments(self):
        for source, quote in [
            ("利润-2.75%", "2.75%"), ("利润+2.75%", "-2.75%"),
            ("利润2.75个百分点", "2.75%"), ("收入3.2亿元", "3.2亿"),
            ("总计1,200.5万美元", "200.5万美元"), ("成本3，500人", "3500人"),
            ("股价下跌3%", "股价上涨3%"), ("股价下跌3%", "3%"),
            ("收入增长3%，成本下降7%", "收入下降7%"),
            ("成本没有下降", "下降"), ("预计营收增长3%", "营收增长3%"),
            ("预计营收增长3%", "增长3%"), ("大约3万台", "3万台"),
            ("截至2026-12-31", "12-31"), ("2026年3月1日", "3月1日"),
            ("这是行业展望", "行业创新高"), ("利润3%至5%", "利润3%"),
            ("区间3%-5%", "3%"), ("区间3%-5%", "-5%"),
            ("股价不一定上涨", "上涨"), ("一季度下滑三成", "下滑三"),
        ]:
            with self.subTest(source=source, quote=quote):
                self.assertEqual(director.checked(quote, source), "")

    def test_forbid_recommendations_and_tickers_even_if_quoted(self):
        for quote in ["明天必涨", "建议买入", "加 仓", "跟我买", "免费荐股", "保本", "600519", "00700.HK", "(NVDA)"]:
            with self.subTest(quote=quote):
                self.assertEqual(director.checked(quote, quote), "")

    def test_bounded_draw_and_motion(self):
        validate = director.sanitize_layer
        self.assertIsNone(validate(dict(self.layer, kind="script"), ""))
        self.assertIsNone(validate(dict(self.layer, keys=[[0, 0, 0, 0, 0, 0], [100, 4, float("nan"), 0, 0, 0]]), ""))
        self.assertIsNone(validate(dict(self.layer, kind="paint", paint=[["invalid", "red", 20, 35, 3]]), ""))
        self.assertIsNone(validate(dict(self.layer, kind="stamp", text="暴涨"), "没有变化"))
        self.assertEqual(validate(dict(self.layer, kind="report", text="49万元"), "4万元")["text"], "")
        q = validate(dict(self.layer, kind="paint", paint=[["line", "red", -35, 2, 103, 30]]), "")
        self.assertEqual(q["paint"], [["line", "gold", 0, 2, 100, 30]])

    def test_models_map_to_cues_and_keep_cover(self):
        n = len(director.blocks(self.data))

        def stub(out, name, prompt, tokens, offline):
            self.assertTrue(offline)
            if name == "outline":
                rows = [dict(n=i, head="利好消息", concept="芯片装进手机") for i in range(1, n + 1)]
                return dict(model="kimi-k3", data=dict(shots=rows[::-1]))
            index = int(name.split("-")[1])
            if index == 1:
                self.assertIn('"visibleFrom": 67', prompt)
            return dict(model="grok-4.7", data=dict(shots=[dict(n=index, emph="3100万", layers=[self.layer])]))

        with tempfile.TemporaryDirectory() as tmp, patch.object(director, "request", side_effect=stub):
            result = director.design(self.data, Path(tmp), offline=True)
            self.assertEqual(result["palette"], self.data["palette"])
            self.assertEqual(result["coverSeconds"], 3)
            with self.assertRaisesRegex(ValueError, "cover.png"):
                film.render(Path(tmp) / "board.json", None, Path(tmp) / "test.mp4", preview_only=True)
            self.assertEqual(result["shots"][0]["emph"], "")
            self.assertIn(result["shots"][0]["head"], result["shots"][0]["text"])
            self.assertEqual(result["shots"][0]["model"], "grok-4.7")
            self.assertEqual(result["shots"][-1]["emph"], "下次再聊")
            self.assertEqual(len(result["shots"]), n)
            self.assertTrue((Path(tmp) / "board.json").exists())

    def test_offline_cache_scoped_to_prompt_and_configured_models(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            path = director.cache_path(out, "test", "原句")
            path.write_text(json.dumps({"model": "kimi-k3", "data": {}}), encoding="utf-8")
            self.assertEqual(director.request(out, "test", "原句", 100, offline=True)["model"], "kimi-k3")
            with self.assertRaises(RuntimeError):
                director.request(out, "test", "原句变了", 100, offline=True)
            path.write_text(json.dumps({"model": "other", "data": {}}), encoding="utf-8")
            with self.assertRaises(ValueError):
                director.request(out, "test", "原句", 100, offline=True)

    def test_duplicate_id_refused(self):
        with self.assertRaises(ValueError):
            director.request_rows({"shots": [{"n": 1}, {"n": 1}]}, range(1, 3))


if __name__ == "__main__":
    unittest.main()
