#!/usr/bin/env python3
"""固定五槽位日更：搜索材料 → Opus 5.5 自己定一个观点写稿 → Opus 深读 → 短视频改编。

槽位顺序（每天按序，可接昨日进度续排）：
  1. astock_market  — A股收盘概述（指数/成交/结构）【日更自动队列已关闭】
  2. astock_sector  — A股热点与新闻
  3. domestic       — 国内财经新闻分析
  4. ai             — AI 新闻热点分析
  5. world          — 世界财经新闻分析
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from cursor_client import create_agent, create_run, model_id, run_with_stream
from paths import ROOT
from research import deep_read_article, load_env

# 固定每日顺序；超过 5 条时循环
CURSOR_SLOT_ORDER = (
    "astock_market",
    "astock_sector",
    "domestic",
    "ai",
    "world",
)

SLOT_LABEL: dict[str, str] = {
    "astock_market": "A股收盘概述",
    "astock_sector": "A股热点与新闻",
    "domestic": "国内财经新闻分析",
    "ai": "AI新闻热点分析",
    "world": "世界财经新闻分析",
}

SLOT_TO_CATEGORY: dict[str, str] = {
    "astock_market": "astock",
    "astock_sector": "astock",
    "domestic": "astock",
    "ai": "ai",
    "world": "hkus",
}

_CN_TZ_OFFSET = timedelta(hours=8)
ASTOCK_MARKET_SLOT = "astock_market"
ASTOCK_SECTOR_SLOT = "astock_sector"
OFFDAY_SKIP_SLOTS = frozenset({ASTOCK_MARKET_SLOT, ASTOCK_SECTOR_SLOT})
PRE_CLOSE_SKIP_SLOTS = frozenset({ASTOCK_MARKET_SLOT})
# 日更自动队列永久跳过的槽位
DAILY_DISABLED_SLOTS = frozenset({ASTOCK_MARKET_SLOT})


def active_slot_order() -> tuple[str, ...]:
    """日更实际会跑的槽（去掉永久关闭的大盘概述）。"""
    return tuple(s for s in CURSOR_SLOT_ORDER if s not in DAILY_DISABLED_SLOTS)


def china_now() -> datetime:
    """中国时区（UTC+8）下的当前时刻（naive datetime，数值即北京时间）。"""
    return (datetime.now(timezone.utc) + _CN_TZ_OFFSET).replace(tzinfo=None)


def china_today() -> date:
    """中国时区（UTC+8）下的日历日期。"""
    return china_now().date()


def _cn_holiday_dates() -> set[date]:
    """可选：.env 里 AIVIDEO_CN_HOLIDAYS=2026-01-01,2026-02-18 补充法定节假日。"""
    raw = os.environ.get("AIVIDEO_CN_HOLIDAYS", "").strip()
    out: set[date] = set()
    for part in raw.replace("，", ",").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            out.add(date.fromisoformat(part))
        except ValueError:
            continue
    return out


def is_cn_workday(d: date | None = None) -> bool:
    """是否为中国工作日（周一至周五，且不在 AIVIDEO_CN_HOLIDAYS 列表）。"""
    d = d or china_today()
    if d in _cn_holiday_dates():
        return False
    return d.weekday() < 5


def _force_astock_market() -> bool:
    return os.environ.get("AIVIDEO_FORCE_ASTOCK_MARKET", "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def should_skip_astock_market_today() -> bool:
    """非工作日跳过 A股大盘与热点板块槽位；AIVIDEO_FORCE_ASTOCK_MARKET=1 可强制保留大盘。"""
    if os.environ.get("AIVIDEO_SKIP_ASTOCK_MARKET_OFFDAY", "1").strip().lower() in (
        "0",
        "false",
        "no",
    ):
        return False
    if _force_astock_market():
        return False
    return not is_cn_workday()


def astock_market_close_at(d: date | None = None) -> datetime:
    """A 股收盘时刻（北京时间），默认 15:00。可用 AIVIDEO_ASTOCK_CLOSE_HOUR/MINUTE 覆盖。"""
    d = d or china_today()
    hour = int(os.environ.get("AIVIDEO_ASTOCK_CLOSE_HOUR", "15"))
    minute = int(os.environ.get("AIVIDEO_ASTOCK_CLOSE_MINUTE", "0"))
    return datetime(d.year, d.month, d.day, hour, minute)


def should_skip_astock_market_before_close() -> bool:
    """交易日 15:00 前跳过大盘报盘槽位（尚未收盘，写收评不合理）。"""
    if os.environ.get("AIVIDEO_SKIP_ASTOCK_MARKET_PRE_CLOSE", "1").strip().lower() in (
        "0",
        "false",
        "no",
    ):
        return False
    if _force_astock_market():
        return False
    if not is_cn_workday():
        return False
    return china_now() < astock_market_close_at()


def fixed_market_video_title(d: date | None = None) -> str:
    """第一槽位固定视频/文章标题，如「6月4日A股大盘分析」。"""
    d = d or date.today()
    return f"{d.month}月{d.day}日A股大盘分析"


def astock_market_cold_open(d: date | None = None) -> str:
    d = d or date.today()
    return f"{d.month}月{d.day}日收评，先看三大指数和成交"


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _md_to_date(month: int, day: int) -> date | None:
    """只有「M月D日」时按当前年份推断；若推断出未来日期则回退到去年。"""
    today = date.today()
    d = _safe_date(today.year, month, day)
    if d and d > today:
        d = _safe_date(today.year - 1, month, day)
    return d


def _extract_trading_date(markdown: str) -> date | None:
    """从大盘报盘草稿里解析「最近已收盘交易日」（不是今天）。

    优先级：机器标记 > 明确描述「已收盘/对应…交易日」> 通用年月日（排除被描述为未收盘的今天）。
    """
    if not markdown:
        return None

    # 1) 机器可读标记：交易日：YYYY-MM-DD
    m = re.search(r"交易日[：:]\s*(\d{4})-(\d{1,2})-(\d{1,2})", markdown)
    if m:
        d = _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if d:
            return d

    # 2) 明确描述「已完整收盘的交易日为 …」/「对应 … 交易日」/「收盘数据对应 …」
    desc_patterns = (
        r"已(?:完整)?收盘的交易日为\s*(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日",
        r"对应\s*(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日\s*(?:交易日|收盘)",
        r"收盘数据(?:主要)?(?:对应|为|来自)\s*(?:(\d{4})年)?(\d{1,2})月(\d{1,2})日",
    )
    for pat in desc_patterns:
        m = re.search(pat, markdown)
        if m:
            year = int(m.group(1)) if m.group(1) else None
            month, day = int(m.group(2)), int(m.group(3))
            d = _safe_date(year, month, day) if year else _md_to_date(month, day)
            if d:
                return d

    # 3) 通用兜底：收集所有「YYYY年M月D日」，排除被描述为「尚未收盘/盘中」的今天
    today = date.today()
    candidates: list[date] = []
    for ym in re.finditer(r"(\d{4})年(\d{1,2})月(\d{1,2})日", markdown):
        d = _safe_date(int(ym.group(1)), int(ym.group(2)), int(ym.group(3)))
        if not d or d > today:
            continue
        # 若该日期紧邻「尚未收盘/未收盘/盘中/早间」等字样，视为今天、跳过
        ctx = markdown[max(0, ym.start() - 10): ym.end() + 16]
        if d == today and re.search(r"尚未收盘|未收盘|盘中|早间|开盘", ctx):
            continue
        candidates.append(d)
    if candidates:
        # 取最近的一个已收盘交易日（最大但 ≤ 今天；优先非今天）
        non_today = [d for d in candidates if d != today]
        pool = non_today or candidates
        return max(pool)
    return None


def _prev_cn_workday(d: date) -> date:
    cur = d - timedelta(days=1)
    while not is_cn_workday(cur):
        cur -= timedelta(days=1)
    return cur


def expected_trading_day() -> date:
    """A 股热点/报盘槽位应写的「最近已收盘交易日」。"""
    today = china_today()
    if is_cn_workday(today) and china_now() >= astock_market_close_at(today):
        return today
    if is_cn_workday(today) and china_now() < astock_market_close_at(today):
        return _prev_cn_workday(today)
    d = today
    while not is_cn_workday(d):
        d -= timedelta(days=1)
    return d


def _trading_date_violations(markdown: str) -> list[str]:
    """校验草稿交易日标记：防去年同月同日旧闻被当作今天。"""
    expected = expected_trading_day()
    current_year = china_today().year
    trading_day = _extract_trading_date(markdown)
    issues: list[str] = []
    if trading_day is None:
        issues.append("正文第一行缺少 `交易日：YYYY-MM-DD` 机器标记")
        return issues
    if trading_day.year != current_year:
        issues.append(
            f"交易日年份错误：{trading_day.isoformat()}（应为 {current_year} 年，疑似引用往年旧闻）"
        )
    if trading_day > china_today():
        issues.append(f"交易日 {trading_day.isoformat()} 晚于今天，不可用未来日期")
    if trading_day != expected:
        issues.append(
            f"交易日应为最近已收盘交易日 {expected.isoformat()}，"
            f"草稿写的是 {trading_day.isoformat()}"
        )
    return issues


def _trading_date_rewrite_prompt(violations: list[str]) -> str:
    expected = expected_trading_day().isoformat()
    year = china_today().year
    detail = "；".join(violations)
    return (
        "【重写要求】上一版 A 股草稿交易日不合格，必须整篇重写。\n"
        f"问题：{detail}\n"
        f"请重新联网检索 **{year} 年** 最近已收盘交易日（应为 {expected}）的公开报道，"
        "正文第一行输出 `交易日：YYYY-MM-DD`。\n"
        "严禁引用去年/前年同月同日旧闻或旧数据；盘面数字、新闻催化必须与标记交易日、"
        f"当前年份 {year} 一致。重新输出完整 Markdown。"
    )


def market_title_for_date(d: date) -> str:
    """长文草稿内部标题（编辑用），与对外短视频标题分离。"""
    return f"{d.month}月{d.day}日A股大盘分析"


def sanitize_market_recap_video_title(title: str, *, max_chars: int = 24) -> str:
    """短视频标题：去掉日期前缀与「大盘」等易触发限流的模板词。"""
    t = (title or "").strip()
    t = re.sub(r"^\d{4}年\d{1,2}月\d{1,2}日[：:、\s]*", "", t)
    t = re.sub(r"^\d{1,2}月\d{1,2}日[：:、\s]*", "", t)
    for bad in ("A股大盘分析", "A股大盘", "大盘分析", "大盘"):
        t = t.replace(bad, "")
    t = re.sub(r"[：:]{2,}", "：", t)
    t = re.sub(r"\s+", "", t).strip("：:、，。 ")
    if len(t) > max_chars:
        t = t[:max_chars].rstrip("：:、，")
    return t if len(t) >= 4 else ""


def derive_market_recap_video_title(markdown: str) -> str:
    """从报盘草稿提取盘面特点，生成对外短视频标题（不含「大盘」、不以日期开头）。"""
    md = markdown or ""
    one_liner = ""
    m = re.search(
        r"##\s*[二2][、.．]?\s*盘面一句话[^\n]*\n+(.+?)(?:\n##|\Z)",
        md,
        re.S | re.I,
    )
    if m:
        one_liner = re.sub(r"\*+", "", m.group(1).strip().splitlines()[0]).strip()

    trait_src = one_liner + md
    traits: list[str] = []
    if re.search(r"普跌|全线下跌|跌多涨少|超\d+.*下跌", trait_src):
        traits.append("普跌")
    elif re.search(r"普涨|全线上涨|涨多跌少", trait_src):
        traits.append("普涨")
    if re.search(r"分化|结构性|跷跷板", trait_src) and not traits:
        traits.append("分化")
    # 「而非缩量阴跌」「不是放量」等否定语境不算；放量/缩量同时出现时取未被否定的那个
    def _has_volume_trait(word: str) -> bool:
        for m in re.finditer(word, trait_src):
            ctx = trait_src[max(0, m.start() - 6): m.start()]
            if re.search(r"而非|并非|不是|不算|没有|非", ctx):
                continue
            return True
        return False

    if _has_volume_trait("放量") or _has_volume_trait("成交放大"):
        traits.append("放量")
    elif _has_volume_trait("缩量") or _has_volume_trait("成交萎缩") or _has_volume_trait("量能不足"):
        traits.append("缩量")

    sh_pct: float | None = None
    for pat in (
        r"上证指数[^。\n]{0,40}?(涨|跌|上涨|下跌)\s*([+-]?\d+\.?\d*)%",
        r"沪指[^。\n]{0,30}?(涨|跌|上涨|下跌)\s*([+-]?\d+\.?\d*)%",
        r"上证指数[^。\n]{0,40}?([+-]\d+\.?\d*)%",
        r"沪指[^。\n]{0,30}?([+-]\d+\.?\d*)%",
    ):
        m = re.search(pat, md)
        if not m:
            continue
        try:
            if m.lastindex and m.lastindex >= 2:
                value = abs(float(m.group(2)))
                sh_pct = -value if "跌" in m.group(1) else value
            else:
                sh_pct = float(m.group(1))
            break
        except ValueError:
            continue

    lead = ""
    for pat in (
        r"领涨(?:行业|板块)?[：:\s]*([^\n，,、+（(]{2,8})",
        r"([^\n，,、\d]{2,6})[（(]?[+\+]?\d+\.?\d*%",
    ):
        m = re.search(pat, md)
        if m:
            lead = re.sub(r"[（(].*", "", m.group(1)).strip()[:6]
            if lead and lead not in ("行业", "板块"):
                break
            lead = ""

    segments: list[str] = []
    if traits:
        segments.append("".join(traits[:2]))
    if sh_pct is not None:
        if sh_pct > 0:
            segments.append(f"沪指涨{sh_pct:g}%")
        elif sh_pct < 0:
            segments.append(f"沪指跌{abs(sh_pct):g}%")
        else:
            segments.append("沪指平盘")
    if lead and len(segments) < 2 and sum(len(s) for s in segments) < 14:
        segments.append(f"{lead}走强")

    if not segments and one_liner:
        short = re.sub(r"[，。；、]", "：", one_liner)
        short = re.sub(r"指数|市场|A股", "", short)
        segments.append(short[:18])

    raw = "，".join(segments) if len(segments) > 1 else (segments[0] if segments else "")
    titled = sanitize_market_recap_video_title(raw)
    if titled:
        return titled
    return sanitize_market_recap_video_title(one_liner[:18]) or "今日A股收评"


_OFFDAY_DRAFT_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"4000\s*点"), "4000点收评"),
    (re.compile(r"站上\d{3,5}点|重回\d{3,5}点"), "指数点位收评"),
    (re.compile(r"上证指数收涨|沪指收涨|沪指涨\d"), "沪指涨跌幅收评"),
    (re.compile(r"沪深两市成交额"), "两市成交额收评"),
)


def _offday_draft_violations(slot: str, markdown: str) -> list[str]:
    if slot not in ("domestic", "world") or not should_skip_astock_market_today():
        return []
    hits: list[str] = []
    for pat, label in _OFFDAY_DRAFT_PATTERNS:
        if pat.search(markdown):
            hits.append(label)
    return hits


def _slot_prompt(slot: str) -> str:
    """按槽位与是否交易日返回 Cursor 写稿 prompt。"""
    raw = _SLOT_PROMPTS[slot]
    if slot in ("domestic", "world") and should_skip_astock_market_today():
        extra = _OFFDAY_ASTOCK_BAN
        if slot == "world":
            extra += _OFFDAY_WORLD_ASTOCK_EXTRA
        raw += extra
    return raw


def topic_plan_for_slot(slot: str, *, d: date | None = None) -> dict:
    """各槽位写入 _topic_plan，供 Opus 改编时约束形态。"""
    d = d or china_today()
    if slot == "astock_market":
        return {
            "slot": slot,
            "script_mode": "daily_recap",
            "title_hint": "收盘概述：陈述句标题，由盘面特点自动生成",
            "cold_open": astock_market_cold_open(d),
            "angle": "只讲指数、成交、涨跌家数与整体结构；行业点到为止，热点留给第二槽位",
            "theme_cluster": "astock_daily_recap",
        }
    label = SLOT_LABEL.get(slot, slot)
    plan: dict = {
        "slot": slot,
        "title_hint": f"{d.isoformat()} {label}",
        "angle": label,
        "theme_cluster": f"cursor_{slot}",
    }
    if slot in ("domestic", "world") and should_skip_astock_market_today():
        plan["offday_no_astock_recap"] = True
        plan["angle"] = f"{label}；非交易日不写A股收盘/指数/4000点"
    return plan


_COMMON_RULES = """
硬性要求（全部槽位通用）：
- 必须联网检索「最新交易日/最近 48 小时」公开报道（财联社、证券时报、新浪财经、东方财富、金融界、华尔街见闻、Reuters、Bloomberg 等），交叉验证
- 禁止编造搜不到的股价、涨跌幅、成交额；不确定写「数据待核实」
- 检索时必须核对报道**发布年份=当前年**；禁止把去年/前年同月同日旧闻当作今日盘面或热点
- 禁止股票代码、荐股、目标价、买卖建议、仓位建议
- 全文中文 Markdown
- 把完整 Markdown 正文直接输出，不要只给提纲，不要说「见附件」

【一级标题·封面点击率硬性要求】（大盘报盘槽位除外）
- 一级标题会直接当短视频封面标题，必须是 **12–28 字问句**
- 优先：「为什么突然…」「…意味着什么」「…跟你有啥关系」「…怎么把…砸崩/带火」
- 尽量带**可感知钩子**：具体物体、大数字、反常盘面（独涨/逆势/午后爆发/被抢购）
- **有明确主角公司时，标题必须点出公司中文名**（海力士/英伟达/中芯国际等），不要只写板块或纯数字钩子；公司名 ≠ 荐股，有利于搜索与点击
- **禁止**教材目录式：「X是什么」「X怎么算」「X到底是个啥」
- **禁止**干巴巴报盘句当主标题：「沪指涨X%」「普涨缩量」等（那是大盘槽位的事）
- 差例：「功率半导体为什么集体涨价」可保留「为什么」但要更具体；更好：「近20家厂商一起涨价，半导体在慌什么」
- 好例：「海力士利润暴涨557%为啥股价崩了」「一块玻璃怎么把光模块股砸崩了」「国家队600亿增持能救A股吗」「氢氟酸为什么突然被抢购」

【选题·炸点优先】（大盘报盘槽位除外）短视频前 3 秒决定观众划不划走，选题时先在候选新闻里比「炸点」：
- 优先选至少占一条的：能算出普通人的个人账（每月多掏/一年少拿多少钱）、反常识（该涨没涨、越 X 越 Y）、人群对立（新老房贷、买家卖家、打工人老板）、结果惊人（暴涨暴跌、巨额罚款、一夜蒸发）
- 「某指标持平」「符合预期」「例行发布」这类没新闻的新闻，除非能挖出上面的炸点，否则换一条
- 正文最后单独写一节「## 炸点」：① 个人账：按一个典型普通人情形算出的具体金额，写清本金/年限/利率等依据，算法要对；② 3 条候选钩子句：每条 10–24 字，带数字或强烈对比，必须基于正文事实
"""

_ASTOCK_TRADING_SLOTS = frozenset({ASTOCK_MARKET_SLOT, ASTOCK_SECTOR_SLOT})

_OFFDAY_ASTOCK_BAN = """
【非交易日约束（违反则视为失败）】
今日 A 股休市，读者不会看到新收盘。本篇**禁止**写成大盘收评或把 A 股行情当主线：
- 禁止写上证指数/深成指/创业板指/科创50 收盘点位、涨跌幅、成交额、涨跌家数
- 禁止「站上4000点」「重回4000点」「沪指涨X%」「放量X万亿」等收评式表述（正文、标题、结语均不可）
- 禁止把 A 股板块轮动、领涨领跌行业当作本篇重点
- 只写本篇主线（宏观政策/监管/产业/国际事件）；若与股市有关，最多 1 句点到「风险偏好/流动性预期」，不写具体指数数字
"""

_OFFDAY_WORLD_ASTOCK_EXTRA = """
- 「与中国的关联」禁止写 A 股指数收盘与成交额；可写宏观、产业链、大宗商品、汇率影响
"""

_SLOT_PROMPTS: dict[str, str] = {
    "astock_market": """你是 A 股**收盘概述编辑**（不是板块研究员、不是个股故事写手）。
请联网核对 A 股「最近一个**已完整收盘**的交易日」的收盘数据，写一篇 **收盘概述**（全文 800–1400 字，宁可短也不要跑题）。
本篇与同日第二槽位「热点与新闻」配合：你只管全盘数字和结构，**不要**把某一板块/概念写成专题。

【交易日判定（重要）】
- 写的是「最近一个已经收盘的交易日」，不是日历上的今天。例如：周六/周日或交易日盘中、收盘前运行，都要取**上一个已收盘交易日**（周一早上跑 → 取上周五）。
- 在正文**第一行**单独输出一行机器可读标记：`交易日：YYYY-MM-DD`（你联网确认的那个已收盘交易日）。这行必须存在、放最前面。

# 一级标题
紧接着写一级标题，格式固定为「{{月}}月{{日}}日A股大盘分析」，其中「月/日」取上面那行的交易日（不是今天）。例如交易日是 2026-06-04，标题就是「6月4日A股大盘分析」。禁止写成问句或别的说法。

## 一、今日报盘（只摆数据，不超过 350 字）
必须按条目写出（有则写数字，没有则写「数据待核实」）：
- 上证指数：收盘点位、涨跌幅
- 深证成指：收盘点位、涨跌幅
- 创业板指：收盘点位、涨跌幅
- 科创50：收盘点位、涨跌幅
- 沪深两市成交额、较前一交易日缩量或放量多少
- 上涨家数 / 下跌家数 / 平盘（注明媒体口径若不一致）

## 二、盘面一句话（不超过 60 字）
用一句话概括今日市场性格（如：指数小跌、个股普跌、缩量观望、结构分化等）。

## 三、结构速览（不超过 120 字）
- 今天是普涨、普跌还是分化（1 句）
- 领涨/领跌行业各 1–2 个：只写行业名 + 涨跌幅，**每个行业不超过 8 字**，不写原因
禁止：把某一概念（MLCC、存储、CPO、某只个股）展开分析——留给第二槽位热点专题。

## 四、简单分析（不超过 350 字，共 3 点，每点 2–3 句）
只回答：
1）指数为什么这样走（结合量能/结构，不要预测明天涨跌）
2）涨跌家数说明什么情绪
3）今天是普涨、普跌还是二八分化（举 1 个行业例子即可）

## 五、明日关注（3 条 bullet，每条 1 句，客观线索，非操作建议）

【严禁跑题 — 违反则视为失败】
- 禁止问句/悬念标题（如「钱去哪了」「为什么跌」）
- 禁止单一板块/概念深度分析（MLCC、半导体涨价、存储周期等最多提 1 次、不超过 15 字）
- 禁止个股案例、龙虎榜、妖股、连板
- 禁止国际宏观（美联储、美股）占篇幅
- 禁止「加仓」「减仓」「割肉」「抄底」等操作建议措辞；资金描述用「净流入/净流出」
""" + _COMMON_RULES,
    "astock_sector": """你是 A 股**热点与新闻编辑**。请联网搜索 A 股「最近一个**已完整收盘**的交易日」最受关注的一条主线。

【交易日判定（重要，违反则视为失败）】
- 写的是「最近一个已经收盘的交易日」，不是日历上的今天。例如：周六/周日或交易日盘中、收盘前运行，都要取**上一个已收盘交易日**（周一早上跑 → 取上周五）。
- 正文**第一行**单独输出一行机器可读标记：`交易日：YYYY-MM-DD`（你联网确认的那个已收盘交易日）。这行必须存在、放最前面。
- **年份必须是当前日历年**（与【当前日期参考】同一年）；所有盘面数字、新闻催化必须以该交易日**当前年份**的公开报道为准。
- **严禁**引用去年/前年同月同日旧闻（例如把 2025-07-07 的行情、负荷数据、涨停名单写成今天）；引用前核对报道 URL/发布日期年份。

与同日第一槽位「收盘概述」分工：第一槽已讲指数/成交/整体结构，**本篇不要再写全盘收评**，只深挖当日最热的一条。

【选题偏好】优先选「反常盘面 + 具体催化」：逆势涨停、午后突然爆发、材料被抢购、政策大数字落地等；少选纯指数涨跌复述。

先判断 **唯一** 最值得写的热点（板块异动、政策消息、产业新闻等，如 MLCC、存储芯片、工业气体等），再写一篇 **热点专题**（1500–2500 字），结构：
1. **一级标题**：故事钩子问句（见下方通用标题规则），含主角公司中文名或板块/事件关键词（有明确公司时优先写公司名）
2. 约 150 字交代今日大盘背景（3–4 句即可，不重复第一槽的指数报盘）
3. 一句话结论：这条热点今天为什么上头条
4. 热点是什么、产业链位置（小白能懂，先人话后术语）
5. 今天为什么火（盘面事实 + 消息催化，要有数字）
6. 逻辑能否持续（供需/涨价/政策/海外映射）
7. 风险提示 3 条
8. 结语

只写一个热点，不要罗列多个题材，不要写成日报列表。
""" + _COMMON_RULES,
    "domestic": """你是国内财经评论员。请联网搜索中国大陆 **最近 48 小时** 最受关注的财经新闻（宏观政策、监管、产业、消费、地产、金融等，不限于股市）。

【选题偏好】优先「跟普通人钱包/工作有关」或「超大数字政策」；少选只有机构才关心的续作/配额黑话当主标题。

写一篇 **国内财经新闻分析**（1500–2500 字），结构：
1. **一级标题**：故事/后果问句（见通用标题规则），必须让路人感到「跟我有关」
2. 一句话结论
3. 事件还原（谁、何时、发生了什么）
4. 为什么重要（对产业/普通人/资金面的影响，普通人视角优先）
5. 各方可能反应（政府、企业、市场，客观陈述）
6. 后续观察点 3 条
7. 结语

优先选 **一条** 主线新闻深入写；不要堆砌多条快讯。
""" + _COMMON_RULES,
    "ai": """你是 AI 产业观察员。请联网搜索 **全球最近 48 小时** AI 领域最热新闻（大模型、芯片、监管、巨头战略、融资、开源、Agent 等）。

【选题偏好】优先「监管一键关停/出口限制/产业链卡脖子/映射 A 股主线」；少选单一海外产品发布或纯参数对比（国内观众共鸣弱）。

写一篇 **AI 新闻热点分析**（1500–2500 字），结构：
1. **一级标题**：反常/监管/产业链钩子问句（见通用标题规则），少用生僻英文产品名当唯一主角
2. 一句话结论
3. 事件还原（用大白话）
4. 技术或商业上「新在哪」
5. 对产业链/竞争格局的影响（尽量点到与中国/A股相关的映射，若有）
6. 对普通人意味着什么（客观，不夸张）
7. 风险提示或争议点 2–3 条
8. 结语

只选 **一个** 最热话题写透。
""" + _COMMON_RULES,
    "world": """你是国际财经编辑。请联网搜索 **全球最近 48 小时** 世界财经主线（美联储/欧央行、美股、美债、美元、油价、黄金、地缘、主要经济体数据等）。

【选题偏好】优先「预期 180 度转弯、暴涨暴跌、关税/大宗商品跟菜篮子有关」；标题要写清「意味着什么/跟咱有啥关系」。

写一篇 **世界财经新闻分析**（1500–2500 字），结构：
1. **一级标题**：故事/传导后果问句（见通用标题规则）
2. 一句话结论
3. 事件还原
4. 传导链条（如何影响汇率、风险偏好、新兴市场等）
5. 与中国的关联（若有，客观简述；尽量落到普通人能懂的一层）
6. 后续观察点 3 条
7. 结语

只选 **一条** 国际主线写透，不要写成日报列表。
""" + _COMMON_RULES,
}


def planned_slots(
    target: int,
    *,
    start_offset: int = 0,
    skip_astock_market: bool = False,
    skip_slots: frozenset[str] | None = None,
) -> list[str]:
    if target <= 0:
        return []
    n = len(CURSOR_SLOT_ORDER)
    slots_to_skip = skip_slots
    if slots_to_skip is None:
        slots_to_skip = OFFDAY_SKIP_SLOTS if skip_astock_market else frozenset()
    if not slots_to_skip:
        return [CURSOR_SLOT_ORDER[(start_offset + i) % n] for i in range(target)]
    out: list[str] = []
    i = 0
    while len(out) < target and i < n * max(target, 1):
        slot = CURSOR_SLOT_ORDER[(start_offset + i) % n]
        i += 1
        if slot in slots_to_skip:
            continue
        out.append(slot)
    return out


def _today_queue_offset() -> int:
    """接在今日已完成的 cursor 槽位之后续排。"""
    try:
        from batch_aivideo import recent_history
    except Exception:  # noqa: BLE001
        return 0
    local_offset = timedelta(hours=8)
    today = (datetime.now(timezone.utc) + local_offset).date()
    latest: dict | None = None
    latest_ts: datetime | None = None
    for item in recent_history(days=2):
        raw = str(item.get("made_at") or "").strip()
        if not raw:
            continue
        try:
            ts = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        if (ts.astimezone(timezone.utc) + local_offset).date() != today:
            continue
        if latest_ts is None or ts > latest_ts:
            latest_ts = ts
            latest = item
    if not latest:
        return 0
    slot = str(
        latest.get("topic_slot")
        or latest.get("direction")
        or latest.get("cursor_slot")
        or ""
    ).strip().lower()
    if slot not in CURSOR_SLOT_ORDER:
        return 0
    return (CURSOR_SLOT_ORDER.index(slot) + 1) % len(CURSOR_SLOT_ORDER)


def discover_cursor_topics(*, target: int = 5) -> list[dict]:
    """生成今日固定槽位话题列表（不调 Exa、不调 Opus 选题）。"""
    load_env()
    start = _today_queue_offset()
    skip_slots: frozenset[str] = DAILY_DISABLED_SLOTS
    if DAILY_DISABLED_SLOTS:
        skipped = "」「".join(SLOT_LABEL[s] for s in DAILY_DISABLED_SLOTS)
        print(
            f"  ⏭  日更队列已关闭槽位「{skipped}」",
            flush=True,
        )

    if should_skip_astock_market_today():
        d = china_today()
        weekday = "六日"[d.weekday() - 5] if d.weekday() >= 5 else ""
        reason = f"周{weekday}" if weekday else f"{d.isoformat()}（法定节假日）"
        skipped = "」「".join(SLOT_LABEL[s] for s in OFFDAY_SKIP_SLOTS)
        print(
            f"  ⏭  今日非工作日（{reason}），跳过槽位「{skipped}」",
            flush=True,
        )
        skip_slots = skip_slots | OFFDAY_SKIP_SLOTS
    elif (
        should_skip_astock_market_before_close()
        and ASTOCK_MARKET_SLOT not in DAILY_DISABLED_SLOTS
    ):
        close_at = astock_market_close_at()
        now = china_now()
        print(
            f"  ⏭  A股尚未收盘（当前 {now.strftime('%H:%M')}，"
            f"{close_at.strftime('%H:%M')} 前），"
            f"跳过槽位「{SLOT_LABEL[ASTOCK_MARKET_SLOT]}」",
            flush=True,
        )
        skip_slots = skip_slots | PRE_CLOSE_SKIP_SLOTS

    slots = planned_slots(target, start_offset=start, skip_slots=skip_slots)
    today = china_today().isoformat()
    topics: list[dict] = []
    for i, slot in enumerate(slots, 1):
        label = SLOT_LABEL[slot]
        plan = topic_plan_for_slot(slot)
        row = {
            "index": i,
            "slot": slot,
            "direction": slot,
            "cursor_slot": slot,
            "title_hint": plan.get("title_hint") or f"{today} {label}",
            "category": SLOT_TO_CATEGORY.get(slot, "ai"),
            "theme_cluster": plan.get("theme_cluster") or f"cursor_{slot}",
            "angle": plan.get("angle") or label,
            "reason": f"固定槽位 #{i}：{label}",
        }
        if plan.get("suggested_video_title"):
            row["suggested_video_title"] = plan["suggested_video_title"]
        if plan.get("cold_open"):
            row["cold_open"] = plan["cold_open"]
        if plan.get("script_mode"):
            row["script_mode"] = plan["script_mode"]
        topics.append(row)
    return topics


_SLOT_QUERY = {
    "astock_market": "A股 收盘 上证指数 深证成指 创业板指 科创50 成交额 涨跌家数",
    "astock_sector": "A股 热点 板块 新闻",
    "domestic": "中国 财经 政策 产业 最新新闻",
    "ai": "人工智能 AI 公司 产业 最新新闻",
    "world": "global markets economy finance news",
}

_OPUS_DRAFT_SYSTEM = """你是「AI财知道」的主笔。只把一个观点讲清楚。事实只留这个观点用得上的，不要正反来回摆。怎么组织由你决定。
不编材料里没有的数字和原话。禁止股票代码、荐股、买卖建议和目标价。
输出中文 Markdown，用一级标题开头。不要解释你的写法。"""


def _search_material(query: str) -> str:
    import exa_client

    today = china_today()
    start = (today - timedelta(days=14)).isoformat()
    results = exa_client.search(
        query,
        num_results=6,
        start_published_date=start,
        include_text=True,
        summary_query="concrete facts, dates, numbers, and quotes",
    )
    if not results:
        raise RuntimeError("搜索没有结果")
    blocks: list[str] = []
    for item in results[:5]:
        text = item.get("text") or item.get("highlights") or item.get("summary") or ""
        if not isinstance(text, str):
            text = json.dumps(text, ensure_ascii=False)
        blocks.append(
            "\n".join([
                f"标题: {str(item.get('title') or '')[:200]}",
                f"链接: {str(item.get('url') or '')[:300]}",
                f"日期: {str(item.get('publishedDate') or '')[:40]}",
                f"摘要: {str(item.get('summary') or '')[:800]}",
                f"摘录: {text[:1800]}",
            ])
        )
    return "\n---\n".join(blocks)


def research_draft_with_opus(slot: str, *, note: str = "") -> str:
    """搜索材料后由 Opus 写成草稿。报盘槽位仍要求写明交易日和盘面数字。"""
    from text_client import chat_complete, text_model

    if slot not in _SLOT_PROMPTS and slot not in SLOT_LABEL:
        raise ValueError(f"未知槽位: {slot}")
    query = _SLOT_QUERY.get(slot, "finance news analysis")
    expected = expected_trading_day().isoformat() if slot in _ASTOCK_TRADING_SLOTS else ""
    if expected:
        query = f"{query} {expected}"
    print(f"  🔎 {text_model()} 的材料搜索：{query}", flush=True)
    material = _search_material(query)
    user = (
        f"【当前日期】{china_today().isoformat()}（北京时间）\n"
        f"【话题范围】{SLOT_LABEL.get(slot, slot)}。在材料里自己选一件最值得讲的事。\n"
    )
    if slot == "astock_market":
        user += (
            f"这是收盘概述。写最近已收盘交易日 {expected} 的大盘，"
            "正文第一行必须是 `交易日：YYYY-MM-DD`。"
            "把指数、成交和涨跌家数讲清楚，行业只点名，不要展开成单个板块的长文。\n"
        )
    elif slot in _ASTOCK_TRADING_SLOTS:
        user += (
            f"A股内容必须对得上最近已收盘交易日 {expected}。"
            "正文第一行写 `交易日：YYYY-MM-DD`。不要用往年同月同日的旧闻。\n"
        )
    if slot in ("domestic", "world") and should_skip_astock_market_today():
        user += "今天不是 A 股交易日，不要写指数收盘、点位、成交额、涨跌家数。\n"
    if note.strip():
        user += f"\n{note.strip()}\n"
    user += "\n【搜到的材料】\n" + material
    body = chat_complete(system=_OPUS_DRAFT_SYSTEM, user=user, max_tokens=6000).strip()
    if len(body) < 200:
        raise RuntimeError(f"Opus 草稿过短（{len(body)} 字）")
    return body


def _extract_title(markdown: str, fallback: str) -> str:
    for line in markdown.splitlines():
        line = line.strip()
        if line.startswith("#"):
            return re.sub(r"^#+\s*", "", line).strip()[:80] or fallback
    return fallback[:80]


def _save_draft(slot: str, markdown: str, meta: dict) -> Path:
    drafts = ROOT / "logs" / "cursor_drafts"
    drafts.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = drafts / f"{stamp}_{slot}.md"
    header = (
        f"<!-- slot={slot} model={meta.get('model') or model_id()} "
        f"agent={meta.get('agent_id')} run={meta.get('run_id')} -->\n\n"
    )
    path.write_text(header + markdown.strip() + "\n", encoding="utf-8")
    meta_path = path.with_suffix(".json")
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _run_cursor_draft_once(
    slot: str,
    *,
    agent_id: str | None = None,
    on_assistant=None,
    extra_prompt: str = "",
) -> tuple[str, str, str]:
    """调用 Cloud Agent 生成该槽位 Markdown 草稿。返回 (markdown, agent_id, status)。"""
    if slot not in _SLOT_PROMPTS:
        raise ValueError(f"未知槽位: {slot}")
    today = china_today().isoformat()
    raw = _slot_prompt(slot)
    offday_note = ""
    if slot in ("domestic", "world") and should_skip_astock_market_today():
        offday_note = "（今日非 A 股交易日：禁止写指数收盘/4000点/成交额收评）\n"
    trading_note = ""
    if slot in _ASTOCK_TRADING_SLOTS:
        trading_note = (
            f"（A股报盘/热点：必须写最近已收盘交易日，年份必须是 {china_today().year}，"
            f"预计约为 {expected_trading_day().isoformat()}；"
            "正文第一行输出 `交易日：YYYY-MM-DD`，禁止引用去年同月同日旧闻）\n"
        )
    prompt = (
        f"【当前日期参考】{today}{offday_note}{trading_note}"
        f"【本任务类型】{SLOT_LABEL[slot]}\n\n"
        + raw
    )
    if extra_prompt.strip():
        prompt += f"\n\n{extra_prompt.strip()}\n"
    print(f"  ☁️  Cursor Cloud Agent · {SLOT_LABEL[slot]} · model={model_id()}", flush=True)
    if agent_id:
        run_id = create_run(agent_id, prompt)
        print(f"     复用 agent={agent_id} 新 run={run_id}", flush=True)
    else:
        agent_id, run_id = create_agent(prompt)
        print(f"     新建 agent={agent_id} run={run_id}", flush=True)

    chunks: list[str] = []

    def _on_delta(t: str) -> None:
        chunks.append(t)
        if on_assistant:
            on_assistant(t)
        else:
            sys.stdout.write(t)
            sys.stdout.flush()

    text, status = run_with_stream(agent_id, run_id, on_assistant=_on_delta)
    body = (text or "".join(chunks)).strip()
    if not body:
        raise RuntimeError(f"Cursor Agent 未返回正文（slot={slot} status={status}）")
    return body, agent_id, status


def run_cursor_draft(
    slot: str,
    *,
    agent_id: str | None = None,
    on_assistant=None,
    extra_prompt: str = "",
) -> tuple[str, str, str]:
    """Agent 出错或草稿过短（通常是中途断掉）时换新 agent 重写，避免拿残稿去改编。"""
    attempts = max(1, int(os.environ.get("CURSOR_DRAFT_ATTEMPTS", "3")))
    min_chars = int(os.environ.get("CURSOR_DRAFT_MIN_CHARS", "600"))
    last_err = ""
    for i in range(attempts):
        try:
            body, agent_id, status = _run_cursor_draft_once(
                slot, agent_id=agent_id, on_assistant=on_assistant, extra_prompt=extra_prompt,
            )
        except RuntimeError as exc:
            last_err = str(exc)
        else:
            if len(body) >= min_chars:
                if status != "FINISHED":
                    print(f"  ⚠️  Agent 状态={status}，正文完整（{len(body)} 字），继续", file=sys.stderr)
                return body, agent_id, status
            last_err = f"草稿过短（{len(body)} 字，Agent 状态={status}）"
        if i + 1 < attempts:
            print(f"\n  ↻ {last_err}，换新 agent 重写（{i + 2}/{attempts}）", file=sys.stderr, flush=True)
            agent_id = None
    raise RuntimeError(f"Cursor 写稿失败（已试 {attempts} 次）：{last_err}")


def build_cursor_topic_research(
    topic: dict,
    *,
    agent_id: str | None = None,
    on_assistant=None,
) -> tuple[dict, dict, str | None]:
    """搜索材料后由 Opus 写草稿，再深读细节。返回 (article, details, agent_id)。"""
    del on_assistant
    slot = str(topic.get("slot") or topic.get("cursor_slot") or topic.get("direction") or "").strip()
    if slot not in CURSOR_SLOT_ORDER:
        raise ValueError(f"话题缺少有效 cursor 槽位: {topic}")

    markdown = research_draft_with_opus(slot)
    status = "OPUS"
    violations = _offday_draft_violations(slot, markdown)
    if violations:
        print(
            f"  ⚠️  草稿含非交易日禁写内容（{', '.join(violations)}），让 Opus 重写…",
            flush=True,
        )
        markdown = research_draft_with_opus(
            slot,
            note=(
                "上一版不合格：非 A 股交易日禁止写指数收盘、4000点、成交额、涨跌家数。"
                "删掉这些盘面数据，只保留本篇主线。"
            ),
        )
        violations = _offday_draft_violations(slot, markdown)
        if violations:
            print(
                f"  ⚠️  重写后仍含禁写内容（{', '.join(violations)}），继续流程但改编阶段会再拦截",
                file=sys.stderr,
            )
    if slot in _ASTOCK_TRADING_SLOTS:
        td_issues = _trading_date_violations(markdown)
        if td_issues:
            print(
                f"  ⚠️  草稿交易日不合格（{'; '.join(td_issues)}），让 Opus 重写…",
                flush=True,
            )
            markdown = research_draft_with_opus(slot, note=_trading_date_rewrite_prompt(td_issues))
            td_issues = _trading_date_violations(markdown)
            if td_issues:
                raise RuntimeError(
                    "交易日校验失败，已拒绝使用疑似旧闻草稿："
                    + "；".join(td_issues)
                )

    from text_client import text_model

    meta = {
        "slot": slot,
        "status": status,
        "agent_id": "",
        "model": text_model(),
        "title_hint": topic.get("title_hint"),
    }
    draft_path = _save_draft(slot, markdown, meta)
    print(f"  ✓ Opus 草稿已保存: {draft_path} ({len(markdown)} 字)")

    plan = topic_plan_for_slot(slot)
    for key in (
        "suggested_video_title", "cold_open", "script_mode",
        "title_hint", "angle", "theme_cluster",
    ):
        if topic.get(key):
            plan[key] = topic[key]
    video_title = str(
        topic.get("suggested_video_title") or plan.get("suggested_video_title") or ""
    ).strip()

    trading_day = _extract_trading_date(markdown) if slot in _ASTOCK_TRADING_SLOTS else None

    # 大盘报盘：长文仍用日期模板标题；对外短视频标题从盘面特点推导。
    if slot == "astock_market":
        video_title = derive_market_recap_video_title(markdown)
        plan["suggested_video_title"] = video_title
        if trading_day:
            plan["cold_open"] = astock_market_cold_open(trading_day)
            print(
                f"  📅 报盘交易日：{trading_day.isoformat()} → "
                f"视频标题「{video_title}」"
            )
        else:
            print(
                f"  📌 视频标题：{video_title}（未能从草稿解析交易日，冷开场沿用计划日期）",
            )
    elif slot == "astock_sector" and trading_day:
        plan["trading_day"] = trading_day.isoformat()
        print(f"  📅 热点交易日：{trading_day.isoformat()}", flush=True)

    fallback = video_title or str(topic.get("title_hint") or SLOT_LABEL[slot])
    title = video_title or _extract_title(markdown, fallback)
    if slot == "astock_market" and video_title:
        title = video_title

    article = {
        "title": title,
        "question_title": "",
        "url": f"cursor-draft://{draft_path.name}",
        "site": "opus-search",
        "author": meta["model"],
        "published_at": (trading_day or china_today()).isoformat(),
        "language": "zh",
        "summary_zh": markdown[:500],
        "thesis": title,
        "key_facts": [],
        "narrative_arc": "A股每日收盘报盘",
        "source_type": f"cursor:{slot}",
        "_cursor_draft": str(draft_path),
        "_compliance_relaxed": True,
        "_topic_plan": plan,
    }
    if video_title:
        article["_suggested_video_title"] = video_title

    print("  🤖 Opus 深读草稿（抽取短视频素材）…")
    details, _ = deep_read_article(article, agent_id=None, full_text=markdown)
    return article, details, agent_id
