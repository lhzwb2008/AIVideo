"""可选的外部配图接口。日更默认禁用，封面和正文在本地渲染。"""

from __future__ import annotations

import base64
import os
import sys
import time
from pathlib import Path
from typing import Any


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


class ModerationBlocked(RuntimeError):
    """配图未通过审核。"""


def model() -> str:
    provider = _env("IMAGE_PROVIDER", "none")
    if provider == "none":
        return "none"
    if provider == "wan":
        return _env("WAN_IMAGE_MODEL") or "wan2.7-image"
    from cursor_image import DEFAULT_MODEL

    return _env("CURSOR_IMAGE_MODEL") or DEFAULT_MODEL


def image_size() -> str:
    return _env("IMAGE_SIZE", "1024x1536")


def image_quality() -> str:
    return _env("IMAGE_QUALITY", "low")


def image_timeout() -> float:
    return float(_env("IMAGE_TIMEOUT", "300"))


def comic_style_prefix(*, kind: str = "panel") -> str:
    """正文页 / 片头共用的方格纸钢笔色调，避免片头走成 3D 实拍。"""
    what = "cover" if kind == "cover" else "panel"
    return (
        f"Hand-drawn comic explainer {what} on light beige graph paper, vertical portrait 9:16 aspect ratio. "
        "Black ballpoint pen line drawing, casual manga-narration illustration style, "
        "with subtle yellow and light purple highlighter accents. "
        "Crisp clean lines, comfortable amount of empty white space, friendly and educational mood. "
        "Flat 2D ink doodle only: NOT photorealistic, NOT 3D render, NOT clay, NOT marble statue, "
        "NOT cinematic lighting, NOT a photograph. "
        "Palette matches the rest of the video: warm beige paper (#FBF6E4), black ink, yellow highlighter, light purple."
    )


def build_prompt(
    image_prompt: str,
    *,
    headline: str = "",
    chapter_title: str = "",
    on_image_text: list[str] | None = None,
    page_index: int = 0,
    total_pages: int = 5,
) -> str:
    """白板手绘漫画口播风：方格纸 + 黑色钢笔线 + 手写中文注释。"""
    lang = "Chinese"
    parts: list[str] = [
        comic_style_prefix(),
        "Important safe area for Douyin/TikTok UI: keep all meaningful text, logos, page numbers, and icons away from the top 18% of the canvas, the leftmost 8%, the rightmost 12%, and the bottom 25%. Use the middle 58% as the main information area, leaving generous empty graph-paper space above.",
        f"Page layout: {image_prompt.strip()}" if image_prompt.strip() else "",
    ]
    if chapter_title:
        parts.append(
            f"Place a small handwritten chapter tag in {lang} reading \"{chapter_title.strip()}\" near the upper-left of the safe area, around 18-22% from the top and 10-14% from the left, not at the extreme corner."
        )
    if page_index and total_pages:
        parts.append(
            f"Place a small page number handwritten as \"{page_index:02d}/{total_pages:02d}\" near the upper-right of the safe area, around 18-22% from the top and 14-18% from the right, not at the extreme corner."
        )
    labels = [str(t).strip() for t in (on_image_text or []) if str(t).strip()]
    if labels:
        joined = ", ".join(f"\"{t}\"" for t in labels)
        parts.append(
            f"Render these EXACT {lang} handwritten labels naturally placed on the drawing as part of the diagram "
            f"(annotations, callouts, comparison labels): {joined}."
        )
        parts.append(
            f"Use ONLY the listed {lang} labels above. Do not invent additional text. "
            "Spelling must match exactly. Place labels with arrows / curly braces / underlines like a real notebook."
        )
    parts.append(
        "Bottom 22% of the canvas must be left as clean empty graph paper background (no drawing, no text), "
        "to leave room for subtitle and progress bar to be added later."
    )
    parts.append("No frames, no borders, no watermarks, no signatures, no logos.")
    if headline:
        parts.append(f"(Conceptual theme, do not render as text: {headline.strip()})")
    return " ".join(p for p in parts if p)


def build_cover_prompt(
    *,
    title: str,
    subtitle: str = "",
    keyword: str = "",
    doodle_hint: str = "",
) -> str:
    """开场封面海报：方格纸 + 手写大标题 + 简单装饰；标题字必须照搬。"""
    lang = "Chinese"
    parts: list[str] = [
        comic_style_prefix(kind="cover"),
        f"Composition: a bold handwritten {lang} title fills the middle-upper portion of the page as the visual focal point.",
        f'The big handwritten {lang} title text must read EXACTLY: "{title.strip()}". '
        "Write it large in two lines if needed, with a hand-drawn yellow highlighter swipe underneath the most important keyword.",
    ]
    if subtitle.strip():
        parts.append(
            f'Below the title, a smaller handwritten {lang} subtitle reads EXACTLY: "{subtitle.strip()}". '
            "Subtitle is roughly 40% the size of the title, in plain pen, no highlight."
        )
    parts.append(
        "Around the title, sparse minimal hand-drawn doodles that hint at the topic — small icons, arrows, "
        "question marks, simple sketches. Plenty of empty graph paper space to breathe."
    )
    if doodle_hint.strip():
        parts.append(f"Doodle hint: {doodle_hint.strip()}.")
    elif keyword.strip():
        parts.append(f"Doodles should loosely reference the topic keyword: {keyword.strip()}.")
    parts.append(
        "Do NOT add any other text besides the exact title and subtitle above. "
        "Spelling must match exactly."
    )
    parts.append("No frames, no borders, no watermarks, no signatures, no logos, no photographic elements.")
    return " ".join(p for p in parts if p)


def _generate_cursor(prompt: str, selected: str, **params: Any) -> tuple[bytes, str]:
    """仅在明确拒绝当前模型或缺少工具时继续；同一模型最多调用一次。"""
    import cursor_image

    fallbacks = _env("CURSOR_IMAGE_MODEL_FALLBACKS", "grok-4.7").split(",")
    remaining = iter(dict.fromkeys(m.strip() for m in fallbacks if m.strip() and m.strip() != selected))
    while True:
        try:
            return cursor_image.render_image(prompt, model=selected, **params), selected
        except cursor_image.CursorModelUnavailable as exc:
            selected = next(remaining, "")
            if not selected:
                raise
            print(f"  [image] {exc}，改用 Cursor {selected}", file=sys.stderr, flush=True)


def generate_image(
    prompt: str,
    *,
    size: str | None = None,
    quality: str | None = None,
    timeout: float | None = None,
) -> dict[str, Any]:
    """返回适配封面、片头与各页插图的 PNG。审核拒绝交给上层处理。"""
    import cost_tracker
    import cursor_image
    import wan_image

    started = time.monotonic()
    provider = _env("IMAGE_PROVIDER", "none")
    if provider == "none":
        raise RuntimeError("外部生图已关闭，请使用本地 explainer 动画")
    if provider not in {"cursor", "wan"}:
        raise ValueError("IMAGE_PROVIDER 仅支持 none、cursor 或 wan")
    params = dict(size=size or image_size(), quality=quality or image_quality(),
                  timeout=timeout or image_timeout())
    selected = model()
    if provider == "cursor":
        try:
            png, selected = _generate_cursor(prompt, selected, **params)
        except cursor_image.CursorModerationBlocked as exc:
            raise ModerationBlocked(str(exc)) from exc
        except cursor_image.CursorImageError as exc:
            if not _env("DASHSCOPE_API_KEY"):
                raise
            print(f"  [image] {exc}，改用百炼万相", file=sys.stderr, flush=True)
            provider = "wan"
    if provider == "wan":
        selected = _env("WAN_IMAGE_MODEL") or wan_image.DEFAULT_MODEL
        try:
            png = wan_image.render_image(prompt, model=selected, **params)
        except wan_image.WanModerationBlocked as exc:
            raise ModerationBlocked(str(exc)) from exc
    cost_tracker.record_image(None, model=selected)
    return {
        "elapsed_s": round(time.monotonic() - started, 1),
        "provider": provider,
        "model": selected,
        "revised_prompt": prompt,
        "b64_json": base64.b64encode(png).decode("ascii"),
    }


def save_b64_image(b64_data: str, path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(base64.b64decode(b64_data))
    return path


