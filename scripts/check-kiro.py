"""Run isolated Kiro smoke tests. Use synthetic inputs and print no model output."""

from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch


class CheckFailed(Exception):
    """Only fixed, non-sensitive ASCII messages may be displayed."""


def verified_model(value: object, provider: str = "kiro") -> str:
    if provider == "kiro" and value == "kimi-k3":
        return value
    pattern = (
        r"wan[0-9]{1,2}\.[0-9]{1,2}-image(?:-pro)?"
        if provider == "wan"
        else r"(?:grok-|claude-(?:opus|sonnet|haiku)-)[0-9]{1,2}(?:[.-][0-9]{1,2})?"
    )
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise CheckFailed("missing or invalid model ID")
    return value


def kiro_result(detail: str) -> str:
    from kiro_client import last_model

    return f"provider=kiro model={verified_model(last_model())} {detail}"


def prepare() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from locale_env import load_locale_env

    load_locale_env("zh")


def require_kiro() -> None:
    if not os.environ.get("KIRO_API_KEY", "").startswith("ksk_"):
        raise CheckFailed("missing or invalid KIRO_API_KEY")
    from kiro_client import complete

    if not callable(complete):
        raise CheckFailed("Kiro adapter unavailable")


def check_text() -> str:
    from text_client import chat_complete

    reply = chat_complete(
        system="Respond only with one valid JSON object. No markdown.",
        user=(
            "\u8bf7\u628a\u201c\u82f9\u679c\u201d\u548c\u201c\u6811\u201d"
            "\u62fc\u63a5\u6210\u4e00\u4e2a\u4e2d\u6587\u8bcd\u3002"
            "Return the combined Chinese word in the JSON field word."
        ),
        max_tokens=128,
        response_format_json=True,
    )
    if json.loads(reply) != {"word": "\u82f9\u679c\u6811"}:
        raise CheckFailed("unexpected Chinese JSON result")
    return kiro_result("Chinese JSON verified")


def check_vision() -> str:
    from PIL import Image
    from llm_vision_client import browser_provider_label, vision_chat

    # A non-Kiro vision call could leave the preceding text model in last_model().
    if browser_provider_label() != "Kiro":
        raise CheckFailed("vision provider is not Kiro")
    with tempfile.TemporaryDirectory(prefix="kiro-test-") as folder:
        sample = Path(folder) / "sample.png"
        Image.new("RGB", (128, 128), (0, 255, 0)).save(sample)
        reply = vision_chat(
            system="Respond only with one valid JSON object. No markdown.",
            user_text=(
                "Identify the solid color of the attached image. Use exactly one field "
                "named color, with a lowercase English basic color name as its value."
            ),
            screenshot=sample,
            max_tokens=128,
        )
    if json.loads(reply) != {"color": "green"}:
        raise CheckFailed("incorrect color or JSON fields")
    return kiro_result("green sample verified")


def check_draft() -> str:
    import cursor_daily_topics as topics

    material = (
        "国内一处虚构的苹果合作社对比了两批各一千箱苹果的运输记录。"
        "老包装每箱两元，运输后有八十箱碰伤。新包装每箱三元，只有二十箱碰伤。"
        "碰伤的每箱只能降价二十元卖给果汁厂。两次运距、天气和水果品种相同。"
        "负责人提醒，换包装是否划算取决于损耗和降价幅度。"
    )
    with patch.object(topics, "_search_material", return_value=material):
        draft = topics.research_draft_with_opus("domestic", note="这是虚构商业案例，请明确说明。")
    if len(draft.strip()) < 200 or "苹果" not in draft:
        raise CheckFailed("invalid finance draft")
    return kiro_result("finance draft verified")


def check_kiro_model(model: str) -> str:
    from kiro_client import last_model

    with patch.dict(os.environ, KIRO_TEXT_MODEL=model, LLM_BROWSER_MODEL=model,
                    KIRO_MODEL_FALLBACKS="", KIRO_MAX_ATTEMPTS="1"):
        for check in (check_text, check_vision):
            check()
            if last_model() != model:
                raise CheckFailed("unexpected Kiro model")
    return f"provider=kiro model={model} Chinese text and vision verified"


def check_render() -> str:
    """Run one synthetic page through the real director, TTS and video encoder."""
    from PIL import Image
    import explainer_compose as renderer
    from kinetic.proof import inspect_video
    from llm_vision_client import browser_model
    from text_client import text_model

    if not (text_model() == renderer.planner_model() == browser_model() == "kimi-k3"
            and os.getenv("KIRO_MODEL_FALLBACKS") == "grok-4.7"):
        raise CheckFailed("unexpected model settings")
    if (renderer.art_enabled() or os.getenv("IMAGE_PROVIDER") != "none"
            or not renderer._flag("AIVIDEO_KINETIC")
            or os.getenv("AIVIDEO_VISUAL_MODE") != "explainer"
            or os.getenv("AIVIDEO_EXPLAINER_FALLBACK") != "0"
            or os.getenv("AIVIDEO_HOST_INTRO", "0") != "0"
            or os.getenv("TTS_PROVIDER") != "doubao"):
        raise CheckFailed("unexpected renderer or TTS settings")
    if any(os.getenv(k) for k in ("CURSOR_API_KEY", "DASHSCOPE_API_KEY")):
        raise CheckFailed("external provider credentials still active")
    title = "一块芯片，怎么跑起来？"
    script = {"title": title, "category": "ai", "hook_line": "先看一块芯片",
              "cold_open": "先看一块芯片，再把它装进服务器。", "slides": [{
        "headline": "谁在帮芯片工作", "narration": "芯片负责计算，服务器还要给它供电、散热。",
    }]}
    with tempfile.TemporaryDirectory(prefix="kiro-render-") as folder:
        tmp = Path(folder)
        src, out = tmp / "sample.json", tmp / "sample.mp4"
        src.write_text(json.dumps(script, ensure_ascii=False), encoding="utf-8")
        # Keep the production manifest, latest video, draft history and output untouched.
        with patch.object(renderer, "locale_logs_dir", return_value=tmp):
            renderer.compose(src, output=out)
        if not renderer._has_audio(out) or renderer._duration(out) < 3:
            raise CheckFailed("missing audio or incomplete video")
        with Image.open(tmp / "compose/sample/cover.png") as cover, \
             Image.open(tmp / "images/sample/slide_01.png") as slide:
            if (cover.size != (1080, 1920) or slide.size != cover.size
                    or cover.convert("L").getextrema()[0] > 150
                    or slide.convert("L").getextrema()[0] > 150
                    or slide.tobytes() == cover.tobytes()):
                raise CheckFailed("invalid local cover or slide")
        board = json.loads((tmp / "compose/sample/kinetic/board.json").read_text(encoding="utf-8"))
        models = {verified_model(s["model"]) for s in board["shots"]} | {verified_model(board["model"])}
        if not models or not models.issubset({"kimi-k3", "grok-4.7"}):
            raise CheckFailed("unexpected storyboard model")
        inspect_video(out, tmp / "compose/sample/cover.png", board["coverSeconds"])
    return kiro_result(f"3s cover, slide and voiced kinetic MP4 verified (30 fps, shots={len(board['shots'])}, director={','.join(sorted(models))})")


def check_cursor(model: str) -> str:
    import cursor_image as cursor
    from PIL import Image

    sample = io.BytesIO()
    Image.new("RGB", (144, 144), (0, 0, 255)).save(sample, "PNG")
    prompt = {
        "text": (
            "Use only the supplied image. No tools, repositories or files. "
            "Return only JSON with exactly two string fields. For color, identify "
            "the solid color in lowercase English. For copy, 把“苹果”和“真好吃。”"
            "拼成一句中文，不要添加其他字或标点。"
        ),
        "images": [{"data": base64.b64encode(sample.getvalue()).decode("ascii"),
                    "mimeType": "image/png"}],
    }
    deadline = time.monotonic() + 150
    data = cursor._api("", deadline, body={
        "model": {"id": model}, "prompt": prompt, "autoCreatePR": False,
    })
    agent = cursor._identifier(data.get("agent"))
    run_id = cursor._identifier(data.get("run"))
    while time.monotonic() < deadline:
        time.sleep(3)
        data = cursor._api(f"/{agent}/runs/{run_id}", deadline)
        run = data.get("run", data)
        if run.get("status") in cursor._ACTIVE:
            continue
        if run.get("status") == "ERROR":
            cursor._check_model([run.get("result"), run.get("error")])
        if run.get("status") != "FINISHED":
            raise CheckFailed("Cursor run did not finish")
        raw = str(run.get("result") or "").strip()
        reply = json.loads(re.sub(r"^\x60{3}(?:json)?\s*|\s*\x60{3}$", "", raw, flags=re.I))
        if reply != {"color": "blue", "copy": "苹果真好吃。"}:
            raise CheckFailed("unexpected Cursor response")
        return f"provider=cursor model={model} blue sample and Chinese text verified"
    raise CheckFailed("Cursor timeout")


def check_opus_image() -> str:
    with patch.dict(os.environ, IMAGE_PROVIDER="cursor", CURSOR_IMAGE_MODEL="claude-opus-5-6",
                    CURSOR_IMAGE_MODEL_FALLBACKS="", DASHSCOPE_API_KEY=""):
        return check_image()


def check_image() -> str:
    from PIL import Image
    from image_client import generate_image

    result = generate_image(
        "Draw one large solid red apple with a brown stem on a white background. "
        "Use simple flat colored shapes. No text.",
        size="1024x1536",
        quality="low",
    )
    if not result.get("b64_json"):
        raise CheckFailed("no inline image data")
    data = base64.b64decode(result["b64_json"], validate=True)
    with Image.open(io.BytesIO(data)) as image:
        if image.format != "PNG" or image.size != (1024, 1536):
            raise CheckFailed("unexpected image format or dimensions")
        image.load()
        sample = image.convert("RGB").resize((32, 32))
        reds = sum(r > 110 and r > max(g, b) + 45 for r, g, b in sample.getdata())
        if not 10 <= reds < 1024:
            raise CheckFailed("image lacks a distinct red region")
    provider = result.get("provider")
    if provider not in ("cursor", "wan"):
        raise CheckFailed("missing or invalid image provider")
    model = verified_model(result.get("model"), provider)
    return f"provider={provider} model={model} 1024x1536 PNG with red detail verified"


def error_hint(exc: Exception) -> str:
    if isinstance(exc, CheckFailed):
        return str(exc)
    if isinstance(exc, ModuleNotFoundError):
        return "missing Python module or incomplete checkout"
    if isinstance(exc, FileNotFoundError):
        return "required file or executable missing"
    if isinstance(exc, json.JSONDecodeError):
        return "invalid JSON"
    if isinstance(exc, (TimeoutError, subprocess.TimeoutExpired)):
        return "timeout"
    if type(exc).__name__ == "CursorModelUnavailable":
        if re.fullmatch(r"Cursor (?:HTTP [0-9]{3} )?(?:invalid_model|model error) \((?:region restriction|model unavailable)\)", str(exc)):
            return str(exc)
        return "Cursor model rejected or unsupported"
    if type(exc).__name__ == "ModelUnavailable":
        return str(exc)
    if type(exc).__name__ in ("TransientError", "KiroError"):
        return str(exc)
    if isinstance(exc, subprocess.CalledProcessError):
        return f"subprocess failed (exit {exc.returncode})"
    message = str(exc).lower()
    if type(exc).__name__ == "CursorImageError":
        status = re.search(r"http (\d{3})", message)
        return f"Cursor HTTP {status.group(1)}" if status else "Cursor request or artifact failed"
    for token, hint in (
        ("401", "authentication failed"),
        ("403", "access denied"),
        ("429", "rate limited"),
        ("timeout", "timeout"),
        ("chrome", "check Chrome and Playwright"),
        ("volcengine", "check Volcengine TTS"),
        ("doubao", "check Doubao TTS"),
        ("ffmpeg", "check ffmpeg"),
        ("session/prompt", "Kiro request failed"),
        ("kiro-cli", "check Kiro CLI installation and authentication"),
    ):
        if token in message:
            return hint
    return "client or response validation failed"


def diagnose() -> str:
    """Probe the configured model without sending local material or logging credentials."""
    import kiro_client as client
    from text_client import text_model

    with patch.dict(os.environ, KIRO_MAX_ATTEMPTS="1"):
        value = client.complete(
            system="Reply with OK only.", user="Say OK.",
            model=text_model(), timeout=90, max_tokens=40,
        )
    if not value.strip().upper().startswith("OK"):
        raise CheckFailed("unexpected response")
    return kiro_result("response verified")


def main() -> int:
    tests = {
        "--text": check_text, "--vision": check_vision, "--image": check_image,
        "--draft": check_draft, "--diagnose": diagnose,
        "--render": check_render,
        "--kiro-kimi": lambda: check_kiro_model("kimi-k3"),
        "--kiro-grok": lambda: check_kiro_model("grok-4.7"),
        "--cursor-opus": lambda: check_cursor("claude-opus-5-6"),
        "--opus-image": check_opus_image,
        "--cursor-sonnet": lambda: check_cursor("claude-sonnet-5-6"),
        "--kiro-sonnet": lambda: check_kiro_model("claude-sonnet-5.6"),
        "--kiro-opus": lambda: check_kiro_model("claude-opus-5.6"),
    }
    selected = set(sys.argv[1:]) or {"--text", "--vision"}
    if not selected.issubset(tests):
        print("Usage: python scripts/check-kiro.py", " ".join(f"[{flag}]" for flag in tests))
        return 2
    failed = False
    for flag, run in [("--setup", prepare), *tests.items()]:
        if flag != "--setup" and flag not in selected:
            continue
        name = flag[2:]
        print(f"[RUN] {name}", flush=True)
        try:
            # Environment and SDK diagnostics can include credentials or private paths.
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(
                io.StringIO()
            ):
                if flag not in ("--setup", "--cursor-opus", "--opus-image", "--cursor-sonnet", "--image"):
                    require_kiro()
                detail = run()
        except Exception as exc:
            print(f"[FAIL] {name} - {error_hint(exc)}", flush=True)
            if flag == "--setup":
                return 1
            failed = True
        else:
            if detail:
                print(f"[PASS] {name} - {detail}", flush=True)
    return int(failed)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("[STOP] cancelled")
        raise SystemExit(130)
