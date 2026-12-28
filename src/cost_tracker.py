"""统计 Kiro 文本和视觉调用、Cursor 和万相生图用量。沿用原日志路径，只追加记录。"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

try:
    from paths import ROOT
except ImportError:
    ROOT = Path(__file__).resolve().parent.parent

EVENTS_FILE = ROOT / "logs" / "api_cost.jsonl"
_SESSION_START = time.time()
_lock = threading.Lock()


def _empty_summary() -> dict:
    return {
        "text": {},
        "image": {"calls": 0, "in": 0, "out": 0, "model": ""},
        "text_calls": 0,
        "image_calls": 0,
    }


_state = _empty_summary()


def reset() -> None:
    """只清空本进程的统计，保留跨进程日志。"""
    global _state
    with _lock:
        _state = _empty_summary()


def _token_count(value: object) -> int | None:
    try:
        count = int(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return count if count >= 0 else None


def _add_event(summary: dict, event: dict) -> None:
    kind = event.get("kind")
    name = str(event.get("model") or "").strip() or "未指定模型"
    if kind == "text":
        bucket = summary["text"].setdefault(name, {"calls": 0, "in": 0, "out": 0})
    elif kind == "image":
        bucket = summary["image"]
        if not bucket["model"]:
            bucket["model"] = name
        elif bucket["model"] != name:
            bucket["model"] = "多个模型"
    else:
        return

    summary[f"{kind}_calls"] += 1
    bucket["calls"] += 1
    for key in ("in", "out"):
        count = _token_count(event.get(key))
        if count is None:
            missing = f"{key}_missing"
            bucket[missing] = bucket.get(missing, 0) + 1
        else:
            bucket[key] += count


def _record(kind: str, usage: dict | None, model: str) -> None:
    usage = usage if isinstance(usage, dict) else {}
    model_env = "KIRO_TEXT_MODEL" if kind == "text" else "CURSOR_IMAGE_MODEL"
    event = {
        "ts": time.time(),
        "provider": "kiro" if kind == "text" else ("dashscope" if model.startswith("wan") else "cursor"),
        "kind": kind,
        "model": model.strip() or os.environ.get(model_env, "").strip(),
        "in": _token_count(usage.get("prompt_tokens", usage.get("input_tokens", usage.get("inputTokens")))),
        "out": _token_count(usage.get("completion_tokens", usage.get("output_tokens", usage.get("outputTokens")))),
    }
    with _lock:
        _add_event(_state, event)
        try:
            EVENTS_FILE.parent.mkdir(parents=True, exist_ok=True)
            with EVENTS_FILE.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(event, ensure_ascii=False) + "\n")
        except OSError:
            # 统计日志写入失败不应阻断制作。
            pass


def record_text(usage: dict | None, model: str = "") -> None:
    _record("text", usage, model)


def record_image(usage: dict | None, model: str = "") -> None:
    _record("image", usage, model)


def _format_usage(bucket: dict, key: str) -> str:
    missing = bucket.get(f"{key}_missing", 0)
    if missing == bucket["calls"]:
        return "未返回"
    suffix = f"（另有 {missing} 次未返回）" if missing else ""
    return f"{bucket[key]:,} token{suffix}"


def _render(summary: dict, *, videos: int, prefix: str) -> str:
    lines = [f"{prefix}模型调用统计"]
    for name, bucket in summary["text"].items():
        lines.append(
            f"  文本 {name}，{bucket['calls']} 次，"
            f"输入 {_format_usage(bucket, 'in')}，输出 {_format_usage(bucket, 'out')}"
        )
    image = summary["image"]
    if image["calls"]:
        lines.append(
            f"  生图 {image['model']}，{image['calls']} 次，"
            f"输入 {_format_usage(image, 'in')}，输出 {_format_usage(image, 'out')}"
        )
    if not summary["text_calls"] and not summary["image_calls"]:
        lines.append("  暂无调用记录")
    if videos > 0:
        lines.append(f"  已制作 {videos} 条视频")
    return "\n".join(lines)


def aggregate_since(start_ts: float) -> dict:
    """汇总本次运行及子进程的模型调用，排除未标明服务商的历史记录。"""
    summary = _empty_summary()
    try:
        with EVENTS_FILE.open("r", encoding="utf-8") as fh:
            for line in fh:
                try:
                    event = json.loads(line)
                    if not isinstance(event, dict) or event.get("provider") not in {"kiro", "cursor", "dashscope"}:
                        continue
                    if float(event.get("ts") or 0) >= start_ts:
                        _add_event(summary, event)
                except (TypeError, ValueError, OverflowError):
                    continue
    except FileNotFoundError:
        pass
    return summary


def report_window(start_ts: float, *, videos: int = 0, prefix: str = "") -> str:
    return _render(aggregate_since(start_ts), videos=videos, prefix=prefix)


def report(prefix: str = "") -> str:
    with _lock:
        return _render(_state, videos=0, prefix=prefix)


def print_session_summary(*, videos: int = 0) -> None:
    """汇总当前进程启动以来的调用，包括合成子进程的用量。"""
    summary = aggregate_since(_SESSION_START)
    if summary["text_calls"] or summary["image_calls"]:
        print("\n" + _render(summary, videos=videos, prefix=""), flush=True)
