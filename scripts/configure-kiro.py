"""Configure this checkout's .env locally. Never pass credentials as arguments."""

from __future__ import annotations

import codecs
import getpass
import os
import re
import stat
import sys
import tempfile
import warnings
from pathlib import Path


ENV = Path(__file__).resolve().parents[1] / ".env"
KEY = re.compile(rb"ksk_[A-Za-z0-9_-]{16,512}")
SETTING = re.compile(rb"\s*(?:export\s+)?(AIHUBMIX_\w*|KIRO_API_KEY)\s*=", re.I)
SECTION = re.compile(rb"\s*#==\s*section:\s*(\w+)\s*==", re.I)


def read_key(hex_input: bool) -> bytes:
    if not sys.stdin.isatty():
        raise ValueError("Run in an interactive terminal. Piped input is disabled.")
    format_note = "lowercase hex, " if hex_input else ""
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        value = getpass.getpass(f"KIRO_API_KEY ({format_note}hidden): ")
    if hex_input:
        if not re.fullmatch(r"(?:[0-9a-f]{2}){20,516}", value):
            raise ValueError("Expected the full key encoded as lowercase hex.")
        key = bytes.fromhex(value)
    else:
        key = value.encode("ascii", errors="replace")
    if not KEY.fullmatch(key):
        raise ValueError("Invalid Kiro key format.")
    return key


def inspect_env(raw: bytes) -> tuple[bool, bool]:
    valid = False
    legacy = False
    section = b"shared"
    for line in raw.removeprefix(codecs.BOM_UTF8).splitlines():
        if header := SECTION.match(line):
            section = header[1].lower()
        elif setting := SETTING.match(line):
            if setting[1].upper().startswith(b"AIHUBMIX_"):
                legacy = True
            elif section in (b"shared", b"zh"):
                value = line[setting.end() :].strip()
                if value[:1] in (b"'", b'"') and value[-1:] == value[:1]:
                    value = value[1:-1]
                valid = bool(KEY.fullmatch(value))
    return valid, legacy


def migrate(raw: bytes, key: bytes) -> bytes:
    """Keep unrelated lines byte-for-byte, including comments and section headers."""
    bom = codecs.BOM_UTF8 if raw.startswith(codecs.BOM_UTF8) else b""
    body = raw[len(bom) :]
    first_break = re.search(rb"\r\n|\n|\r", body)
    newline = first_break[0] if first_break else os.linesep.encode("ascii")
    lines = [
        line for line in body.splitlines(keepends=True) if not SETTING.match(line)
    ]
    # Put one key in shared scope so a locale-specific duplicate cannot override it.
    position = len(lines)
    for i, line in enumerate(lines):
        if section := SECTION.match(line):
            position = i + int(section[1].lower() == b"shared")
            break
    before, after = b"".join(lines[:position]), b"".join(lines[position:])
    if (bom or before) and not before.endswith((b"\r", b"\n")):
        before += newline
    ending = newline if after or not raw or body.endswith((b"\r", b"\n")) else b""
    if after and not body.endswith((b"\r", b"\n")):
        # The last setting removed may have been the only unterminated line.
        after = re.sub(rb"(?:\r\n|[\r\n])\Z", b"", after)
    return bom + before + b"KIRO_API_KEY=" + key + ending + after


def disable_external(raw: bytes) -> bytes:
    """Comment out only external provider settings, preserving encoding and line endings."""
    bom = codecs.BOM_UTF8 if raw.startswith(codecs.BOM_UTF8) else b""
    external = re.compile(rb"\s*(?:export\s+)?(?:CURSOR_|DASHSCOPE_|WAN_IMAGE_|AIVIDEO_CURSOR_)\w+\s*=", re.I)
    return bom + b"".join(
        b"# " + line if external.match(line) else line
        for line in raw[len(bom):].splitlines(keepends=True)
    )


def write_env(path: Path, data: bytes, mode: int | None) -> None:
    # The temporary file stays on the same volume and matches .env.*.local.
    tmp = tempfile.NamedTemporaryFile(
        dir=path.parent, prefix=".env.", suffix=".local", delete=False
    )
    temp_path = Path(tmp.name)
    try:
        with tmp:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        if mode is not None and os.name == "nt":
            # ReplaceFileW retains the original file's Windows access control list.
            import ctypes
            from ctypes import wintypes

            replace = ctypes.WinDLL("kernel32", use_last_error=True).ReplaceFileW
            replace.argtypes = [wintypes.LPCWSTR] * 3 + [
                wintypes.DWORD,
                ctypes.c_void_p,
                ctypes.c_void_p,
            ]
            replace.restype = wintypes.BOOL
            if not replace(str(path), str(temp_path), None, 0, None, None):
                raise ctypes.WinError(ctypes.get_last_error())
        else:
            if mode is not None:
                os.chmod(temp_path, stat.S_IMODE(mode))
            os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)


def main() -> int:
    args = sys.argv[1:]
    if args not in ([], ["--hex"], ["--check"], ["--disable-external"]):
        print(
            "Usage: configure-kiro.py [--hex | --check | --disable-external]. Do not pass a key.",
            file=sys.stderr,
        )
        return 2
    try:
        key = None if args in (["--check"], ["--disable-external"]) else read_key(args == ["--hex"])
        try:
            mode = ENV.lstat().st_mode
        except FileNotFoundError:
            mode = None
        if mode is not None and not stat.S_ISREG(mode):
            raise ValueError("Refusing to use a symlink or non-regular .env.")
        raw = ENV.read_bytes() if mode is not None else b""
        if b"\x00" in raw:
            raise ValueError("Unsupported .env encoding. Use UTF-8.")
        if args == ["--disable-external"]:
            if not inspect_env(raw)[0]:
                raise ValueError("Configure KIRO_API_KEY first.")
            updated = disable_external(raw)
            if updated != raw:
                write_env(ENV, updated, mode)
            if ENV.read_bytes() != updated:
                raise ValueError("Cannot verify updated .env.")
            print("Cursor and DashScope disabled in this project's .env.")
            return 0
        if key is None:
            valid, legacy = inspect_env(raw)
            print("KIRO_API_KEY format:", "OK" if valid else "missing or invalid")
            print("AIHUBMIX settings:", "present" if legacy else "absent")
            return 0 if valid and not legacy else 1
        updated = migrate(raw, key)
        if updated != raw:
            write_env(ENV, updated, mode)
        print("Configured KIRO_API_KEY in this project's .env.")
        return 0
    except (KeyboardInterrupt, EOFError, getpass.GetPassWarning):
        print("Input cancelled or hidden input unavailable.", file=sys.stderr)
    except OSError:
        print("Cannot read or update .env. Check file permissions and locks.", file=sys.stderr)
    except ValueError as exc:
        print(exc, file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
