"""Run isolated Kiro smoke tests. Use synthetic inputs and print no model output."""

from __future__ import annotations

import base64
import contextlib
import io
import hashlib
import re
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path


class CheckFailed(Exception):
    """Only fixed, non-sensitive ASCII messages may be displayed."""


def prepare() -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from locale_env import load_locale_env

    load_locale_env("zh")
    if not os.environ.get("KIRO_API_KEY", "").startswith("ksk_"):
        raise CheckFailed("missing or invalid KIRO_API_KEY")
    # A partially updated checkout must not fall back to the old endpoints.
    os.environ.pop("AIHUBMIX_API_KEY", None)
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
    return "Chinese JSON verified"


def check_vision() -> str:
    from PIL import Image
    from llm_vision_client import vision_chat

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
    return "green sample verified"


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
    return f"{result['provider']} 1024x1536 PNG with red detail verified"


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
    if type(exc).__name__ in ("TransientError", "KiroError"):
        return str(exc)
    message = str(exc).lower()
    for token, hint in (
        ("401", "authentication failed"),
        ("403", "access denied"),
        ("429", "rate limited"),
        ("timeout", "timeout"),
        ("chrome", "check Chrome and Playwright"),
        ("session/prompt", "Kiro request failed"),
        ("kiro-cli", "check Kiro CLI installation and authentication"),
    ):
        if token in message:
            return hint
    return "client or response validation failed"


def diagnose() -> None:
    """Synthetic text-only probes. Print only fixed labels and model identifiers."""
    import kiro_client as client
    from text_client import text_model
    key = os.environ["KIRO_API_KEY"].strip()
    print("Key fingerprint (sha256 prefix):", hashlib.sha256(key.encode()).hexdigest()[:10], flush=True)
    original = client._rpc_error
    terms = (
        "unauthorized", "forbidden", "anonymous", "accessdenied", "exception", "blocked",
        "denied", "unsupported", "invalid", "api key", "expired", "authentication",
        "unauthenticated", "permission", "not permitted", "account", "subscription",
        "country", "region", "geographic", "location", "territory", "ip address",
        "available", "plan", "model", "profile", "endpoint", "service", "internal",
        "connection", "timeout", "network", "failed to send", "stream", "response",
        "rate limit", "throttl", "quota", "limit", "billing", "credit", "exceeded",
        "request", "token", "validation", "retry", "bad gateway", "cloudfront",
        "cloudflare", "error", "transport", "refused", "context", "capacity", "overloaded",
    )

    def diagnostic_error(method, error):
        detail = str(error).replace(key, "").lower()
        tags = [t for t in terms if t in detail]
        statuses = re.findall(r"\b[45]\d\d\b", detail)
        print("RPC indicators:", ", ".join(tags + statuses[:3]), flush=True)
        original(method, error)

    client._rpc_error = diagnostic_error
    os.environ["KIRO_MAX_ATTEMPTS"] = "1"
    try:
        for model in dict.fromkeys([text_model(), "auto", "grok-4.7"]):
            print("Testing Kiro", model if re.fullmatch(r"[a-z0-9.-]{1,36}", model) else "default", flush=True)
            try:
                value = client.complete(system="Reply with OK only.", user="Say OK.",
                                        model=model, timeout=90, max_tokens=40)
                print("[PASS]" if value.strip().upper().startswith("OK") else "[FAIL] response", flush=True)
            except Exception as exc:
                print("[FAIL]", error_hint(exc), flush=True)
            else:
                break
    finally:
        client._rpc_error = original


def main() -> int:
    if sys.argv[1:] == ["--diagnose"]:
        prepare()
        diagnose()
        return 0
    tests = {"--text": check_text, "--vision": check_vision, "--image": check_image}
    selected = set(sys.argv[1:]) or set(tests)
    if not selected.issubset(tests):
        print("Usage: python scripts/check-kiro.py [--text] [--vision] [--image] or --diagnose")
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
