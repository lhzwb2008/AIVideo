"""百炼北京地域的万相 2.7 同步文生图。每次只请求一张，下载后返回指定尺寸的 PNG。

https://help.aliyun.com/zh/model-studio/wan-image-generation-and-editing-api-reference
"""

from __future__ import annotations

import math
import os
import re
import threading
import time
from io import BytesIO
from urllib.parse import urlsplit

import requests
from PIL import Image, ImageOps

DEFAULT_MODEL = "wan2.7-image"
_MODELS = {DEFAULT_MODEL: 2048, "wan2.7-image-pro": 4096}
_SLOTS = threading.BoundedSemaphore(3)
_MAX_BYTES = 64 * 1024 * 1024
_PROMPT_LIMIT = 5000


class WanModerationBlocked(RuntimeError):
    """输入或生成结果未通过百炼内容审核。"""


def _endpoint() -> str:
    base = os.environ.get("DASHSCOPE_BASE_URL", "").strip().rstrip("/") or "https://dashscope.aliyuncs.com"
    # TTS 和 Qwen 也使用此变量，可能带有 OpenAI 兼容路径。
    for suffix in ("/compatible-mode/v1", "/compatible-mode", "/api/v1"):
        if base.endswith(suffix):
            base = base[:-len(suffix)]
            break
    if not re.fullmatch(
        r"https://(?:dashscope|[a-zA-Z0-9-]+\.cn-beijing\.maas)\.aliyuncs\.com", base
    ):
        raise ValueError("万相需要北京地域的百炼 HTTPS 地址，请检查 DASHSCOPE_BASE_URL")
    return base + "/api/v1/services/aigc/multimodal-generation/generation"


def _dimensions(size: str, model: str) -> tuple[tuple[int, int], str]:
    match = re.fullmatch(r"([1-9][0-9]{0,3})\s*[xX*×]\s*([1-9][0-9]{0,3})", size.strip())
    if not match:
        raise ValueError("万相图片尺寸请使用宽x高，例如 1024x1536")
    w, h = map(int, match.groups())
    if max(w, h) > 4096 or max(w, h) > 8 * min(w, h):
        raise ValueError("图片边长上限 4096，宽高比范围为 1:8 至 8:1")
    # 万相按总像素限制尺寸，不要求每条边都在 768 到 2048 之间。
    area = w * h
    if area < 768**2:
        scale = 768 / math.sqrt(area)
        rw, rh = math.ceil(w * scale), math.ceil(h * scale)
    elif area > _MODELS[model]**2:
        scale = _MODELS[model] / math.sqrt(area)
        rw, rh = math.floor(w * scale), math.floor(h * scale)
        rw, rh = min(rw, 8 * rh), min(rh, 8 * rw)
    else:
        rw, rh = w, h
    return (w, h), f"{rw}*{rh}"


def _brief(prompt: str) -> str:
    """超长时保留模板首尾、人物限制和场景开头，避免服务端直接截掉尾部标签。"""
    text = prompt.strip()
    if not text:
        raise ValueError("万相生图提示词为空")
    if len(text) <= _PROMPT_LIMIT:
        return text
    text = " ".join(text.split())
    if len(text) <= _PROMPT_LIMIT:
        return text

    # 两仓的插画风格和安全区在开头，指定上屏文字和禁止项在结尾。
    # 在中间另留窗口，确保即使模板很长也保留场景、标题、禁止画真人等约束。
    spans = [(0, 1450), (len(text) - 1400, len(text))]
    for pattern, length in (
        (r"Do NOT depict any real|Characters are fictional|禁止描绘真人", 640),
        (r"title text must read EXACTLY|Render these EXACT", 430),
        (r"Scene:|Page layout:|Doodle hint:|场景[：:]", 1040),
    ):
        marker = re.search(pattern, text, re.IGNORECASE)
        if marker:
            spans.append((marker.start(), min(len(text), marker.start() + length)))
    parts, last = [], 0
    for start, end in sorted(spans):
        if end <= last:
            continue
        if start > last:
            parts.append(" … ")
        parts.append(text[max(start, last):end])
        last = end
    return "".join(parts)


def _image_url(status: int, data: dict) -> str:
    output = data.get("output")
    if not isinstance(output, dict):
        output = {}
    code = str(data.get("code") or output.get("code") or "")
    if "datainspectionfailed" in code.lower().replace("_", ""):
        raise WanModerationBlocked("万相内容审核未通过")
    if status != 200 or code:
        # 不回显错误体、URL 或远端返回的任意字符串，避免签名和密钥出现在日志。
        hint = {
            400: "请检查模型和图片参数",
            401: "请检查 DASHSCOPE_API_KEY 和北京地域",
            403: "请检查账号余额和模型访问权限",
            404: "请检查模型可用性和接口地址",
            429: "请求受限，请检查额度或降低并发",
        }.get(status, "请检查百炼服务状态")
        raise RuntimeError(f"万相生成失败（HTTP {status}），{hint}")
    for choice in output.get("choices") or []:
        if not isinstance(choice, dict):
            continue
        if choice.get("finish_reason") == "content_filter":
            raise WanModerationBlocked("万相生成结果未通过内容审核")
        message = choice.get("message")
        if isinstance(message, dict):
            for item in message.get("content") or []:
                if isinstance(item, dict) and isinstance(item.get("image"), str) and item["image"]:
                    return item["image"]
    raise RuntimeError("万相未返回可用的图片地址")


def _remaining(deadline: float) -> float:
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError("万相生图超时")
    return left


def _download(url: str, deadline: float) -> bytes:
    try:
        target = urlsplit(url)
    except ValueError:
        raise RuntimeError("万相返回的图片地址无效") from None
    if target.scheme != "https" or not re.fullmatch(
        r"[a-zA-Z0-9.-]+\.(?:aliyuncs|alicdn)\.com", target.netloc
    ):
        raise RuntimeError("万相返回的图片地址不是阿里云 HTTPS 地址")
    # 签名 URL 自带下载权限。不复用带有 Authorization 的生成请求或会话。
    raw = bytearray()
    try:
        with requests.get(url, stream=True, timeout=_remaining(deadline), allow_redirects=False) as resp:
            if resp.status_code != 200:
                raise RuntimeError(f"万相图片下载失败（HTTP {resp.status_code}）")
            for chunk in resp.iter_content(64 * 1024):
                _remaining(deadline)
                if len(raw) + len(chunk) > _MAX_BYTES:
                    raise RuntimeError("万相图片大小超出限制")
                raw.extend(chunk)
    except requests.RequestException:
        raise RuntimeError("万相图片下载失败，请检查网络或超时设置") from None
    return bytes(raw)


def _png(raw: bytes, target: tuple[int, int]) -> bytes:
    try:
        with Image.open(BytesIO(raw), formats=("PNG", "JPEG", "WEBP")) as source:
            if source.width * source.height > 20_000_000:
                raise ValueError
            image = ImageOps.exif_transpose(source).convert("RGB")
            if image.size != target:
                image = ImageOps.fit(image, target, method=Image.Resampling.LANCZOS)
            buf = BytesIO()
            image.save(buf, "PNG")
            return buf.getvalue()
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
        raise RuntimeError("万相返回的图片无效或尺寸超限") from None


def render_image(prompt: str, *, size: str, quality: str, model: str, timeout: float) -> bytes:
    """提交一次同步生成请求，避免对结果未知的付费请求进行重复提交。"""
    model = model.strip() or DEFAULT_MODEL
    if model not in _MODELS:
        raise ValueError("万相支持 wan2.7-image 和 wan2.7-image-pro")
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("万相超时秒数无效")
    target, request_size = _dimensions(size, model)
    body = {
        "model": model,
        "input": {"messages": [{"role": "user", "content": [{"text": _brief(prompt)}]}]},
        "parameters": {"n": 1, "size": request_size, "thinking_mode": quality.lower() != "low"},
    }
    endpoint = _endpoint()
    key = os.environ.get("DASHSCOPE_API_KEY", "").strip()
    if not key:
        raise RuntimeError("万相生图缺少 DASHSCOPE_API_KEY")
    deadline = time.monotonic() + timeout
    if not _SLOTS.acquire(timeout=timeout):
        raise TimeoutError("万相生图等待并发名额超时")
    try:
        try:
            with requests.post(endpoint, headers={"Authorization": f"Bearer {key}"}, json=body,
                               allow_redirects=False, timeout=_remaining(deadline)) as resp:
                try:
                    data = resp.json()
                except ValueError:
                    data = {}
                url = _image_url(resp.status_code, data if isinstance(data, dict) else {})
        except (requests.RequestException, UnicodeError):
            raise RuntimeError("万相请求失败，请检查网络、超时设置和百炼配置") from None
        if key in url:
            raise RuntimeError("万相图片地址包含敏感信息")
        return _png(_download(url, deadline), target)
    finally:
        _SLOTS.release()
