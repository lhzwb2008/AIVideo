"""离线比较抖音作品的累计数据。每行是一条作品在统计时刻的快照。"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import io
from pathlib import Path
import re
from statistics import median


HEADER = "账号,作品ID,标题,发布时间,统计时间,播放量,分享次数,5秒留存率,完播率,实验组".split(",")
ALIASES = {"作品标题": "标题", "播放次数": "播放量", "5秒留存": "5秒留存率"}
CST = timezone(timedelta(hours=8))
MISSING = {"", "-", "--", "—"}


def timestamp(value):
    if ":" not in value:
        raise ValueError("时间需包含时分，如 2026-12-30 16:00")
    dt = datetime.fromisoformat(value.replace("/", "-").replace("Z", "+00:00"))
    return dt.astimezone(CST) if dt.tzinfo else dt.replace(tzinfo=CST)


def number(value):
    if value in MISSING:
        return None
    if not re.fullmatch(r"\d+|\d{1,3}(?:,\d{3})+", value):
        raise ValueError("播放量和分享次数需填非负整数，缺失留空")
    return int(value.replace(",", ""))


def fraction(value):
    if value in MISSING:
        return None
    value = value.replace("％", "%")
    rate = float(value[:-1])/100 if value.endswith("%") else float(value)
    if not 0 <= rate <= 1:
        raise ValueError("留存率和完播率请填 45% 或 0.45 这样的值")
    return rate


@dataclass(frozen=True)
class Snapshot:
    title: str
    age: float
    group: str
    plays: int | None
    shares: int | None
    retention: float | None
    completion: float | None

    @property
    def per_thousand(self):
        if self.plays and self.shares is not None:
            return 1000 * self.shares / self.plays
        return None


def read_csv(path):
    data = path.read_bytes()
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("gb18030")
    reader = csv.DictReader(io.StringIO(text, newline=""))
    fields = [ALIASES.get(h.strip(), h.strip()) for h in reader.fieldnames or []]
    missing = set(HEADER[:7]) - set(fields)
    if missing:
        raise ValueError(f"{path} 缺少 {', '.join(sorted(missing))}。分享人数不能代替分享次数")
    if len(fields) != len(set(fields)):
        raise ValueError(f"{path} 含重复表头")
    reader.fieldnames = fields
    for row in reader:
        try:
            if None in row:
                raise ValueError("列数过多，请检查标题或数字中的逗号是否已用引号包裹")
            row = {k: (v or "").strip() for k, v in row.items()}
            account, uid, title = (row[k] for k in HEADER[:3])
            if not all((account, uid, title)):
                raise ValueError("账号、作品ID、标题不能为空")
            if re.fullmatch(r"[\d.]+[eE][+-]?\d+|\d+\.0+", uid):
                raise ValueError("作品ID疑似被表格软件改写，请从原始导出按文本导入")
            age = (timestamp(row["统计时间"]) - timestamp(row["发布时间"])).total_seconds()/3600
            if age < 0:
                raise ValueError("统计时间早于发布时间")
            yield account, uid, Snapshot(
                title, age, row.get("实验组") or "未分组", number(row["播放量"]), number(row["分享次数"]),
                fraction(row.get("5秒留存率", "")), fraction(row.get("完播率", "")))
        except ValueError as exc:
            raise ValueError(f"{path} 第 {reader.line_num} 行 {exc}") from exc


def collect(paths):
    selected = {}
    skipped = duplicates = 0
    for path in paths:
        for account, uid, item in read_csv(path):
            target = next((h for h in (24, 72) if h-1 <= item.age < h+1), None)
            if target is None:
                skipped += 1
                continue
            key = account, uid, target
            prev = selected.get(key)
            if prev is not None:
                duplicates += 1
                if prev.age == item.age and prev != item:
                    raise ValueError(f"{account} 作品 {uid} 的同一时点数据冲突")
                # Choose by age only, never by performance. Prefer the later observation on a tie.
                if (abs(prev.age-target), -prev.age) <= (abs(item.age-target), -item.age):
                    continue
            selected[key] = item
    return selected, skipped, duplicates


def show(value, spec=""):
    return "缺失" if value is None else format(value, spec)


def report(paths, details=False):
    selected, skipped, duplicates = collect(paths)
    groups = {}
    for (account, uid, target), item in selected.items():
        groups.setdefault((account, target, item.group), {})[uid] = item
    print("发布后 23≤小时<25 或 71≤小时<73，取最近一次。分享按次数，每千播放分母只含有效配对。")
    print(f"保留 {len(selected)} 条，窗口外 {skipped} 条，重复 {duplicates} 条。仅描述样本，不能推断因果。")
    for (account, target, group), rows in sorted(groups.items()):
        valid = [s for s in rows.values() if s.per_thousand is not None]
        print(f"\n{account} / {target}h / {group}  作品 {len(rows)}，分享数据有效 {len(valid)}")
        for attr, label, spec in [("plays", "播放量", "g"), ("retention", "5秒留存率", ".1%"),
                                  ("completion", "完播率", ".1%"), ("per_thousand", "每千次播放的分享次数", ".2f")]:
            nums = [x for s in rows.values() if (x := getattr(s, attr)) is not None]
            if nums:
                print(f"{label}中位数 {median(nums):{spec}}  n={len(nums)}")
        if valid:
            shares, plays = sum(s.shares for s in valid), sum(s.plays for s in valid)
            print(f"每千次播放分享 {1000*shares/plays:.2f} 次（合计 {shares} 次分享 / {plays} 次播放）")
        if len(valid) < 5:
            print("有效样本不足 5 条，先看单条明细，不判胜负。")
        if details or len(valid) < 5:
            for uid, s in sorted(rows.items()):
                print(f"  {uid}  {s.title}  {s.age:.2f}h  播放 {show(s.plays)}  分享 {show(s.shares)}"
                      f"  每千播放分享 {show(s.per_thousand, '.2f')}  5秒留存 {show(s.retention, '.1%')}"
                      f"  完播 {show(s.completion, '.1%')}")


def main():
    parser = argparse.ArgumentParser(description=__doc__,
        epilog="时间用北京时间 YYYY-MM-DD HH:MM。作品ID按文本保存。最后三列选填，比率可填 45% 或 0.45。")
    parser.add_argument("csv", type=Path, nargs="*", help="UTF-8 或 GB18030 的 CSV，可同时给多个文件")
    parser.add_argument("--template", type=Path, help="新建空白 CSV 表头，拒绝覆盖已有文件")
    parser.add_argument("--details", action="store_true", help="列出全部作品明细")
    args = parser.parse_args()
    if bool(args.csv) == bool(args.template):
        parser.error("请指定 CSV 文件，或用 --template 文件名.csv 创建表头")
    try:
        if args.template:
            with args.template.open("x", encoding="utf-8-sig", newline="") as stream:
                csv.writer(stream).writerow(HEADER)
        else:
            report(args.csv, args.details)
    except (OSError, ValueError, csv.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
