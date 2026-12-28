"""通过 Kiro CLI 的 ACP 接口完成评审、改编和脚本生成。"""
from __future__ import annotations

import os

from kiro_client import complete


def text_model() -> str:
    return os.environ.get("KIRO_TEXT_MODEL", "").strip() or "claude-opus-5.5"


def text_timeout() -> float:
    return float(os.getenv("KIRO_TEXT_TIMEOUT", "600"))


def chat_complete(
    *,
    system: str,
    user: str,
    model: str | None = None,
    temperature: float | None = None,
    max_tokens: int = 1024,
    response_format_json: bool = False,
) -> str:
    # Kept for existing callers. ACP does not expose a temperature setting.
    del temperature
    return complete(system=system, user=user, model=model or text_model(), timeout=text_timeout(),
                    max_tokens=max_tokens, response_format_json=response_format_json)
