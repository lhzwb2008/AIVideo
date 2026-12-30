"""Read an existing explainer's timing and media without executing its HTML or pipeline."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path, PureWindowsPath


def _manifest(logs: Path, stem: str = "") -> dict:
    path = logs / "video_manifest.jsonl"
    if not path.is_file():
        return {}
    for line in reversed(path.read_text(encoding="utf-8-sig").splitlines()):
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue  # A running job may not have finished appending its last line.
        if not isinstance(item, dict) or item.get("compose", "explainer") != "explainer":
            continue
        name = PureWindowsPath(str(item.get("script") or "")).stem
        if name and name not in (".", "..") and (not stem or name == stem):
            return item
    return {}


def _media(root: Path, folder: Path, row: dict) -> Path:
    original = folder / "explainer_voice.mp4"
    if original.is_file():
        return original
    # Logs can come from another OS or from before the output was archived.
    name = PureWindowsPath(str(row.get("video") or "")).name
    if name.lower().endswith(".mp4"):
        for candidate in (folder / name, root / "output" / "zh" / name):
            if candidate.is_file():
                return candidate
        archive = root / "archive" / "published"
        for day in sorted(archive.glob("????????"), reverse=True):
            candidate = day / "zh" / name
            if candidate.is_file():
                return candidate
    mixed = folder / "explainer_mix.wav"
    if mixed.is_file():
        return mixed
    raise FileNotFoundError(f"No original audio or video for {folder}")


def _text(value) -> str:
    if isinstance(value, list):
        return "".join(_text(part) for part in value)
    return value.strip() if isinstance(value, str) else ""


def _title(script: Path, data: dict) -> str:
    if script.is_file():
        try:
            doc = json.loads(script.read_text(encoding="utf-8-sig"))
            title = _text(doc.get("script", doc).get("title"))
            if title:
                return title
        except (ValueError, AttributeError):
            pass  # The rendered cover remains usable without the original script.
    cover = next((s for s in data["slides"] if s.get("type") == "cover"), {})
    return _text(data.get("title")) or _text(cover.get("title")) or _text(cover.get("lines"))


def _timeline(rows: list[dict], total: float, floor: float = 0) -> list[dict]:
    """Normalize display intervals. Later captions replace earlier ones on overlap."""
    result = []
    for row in sorted(rows, key=lambda row: row["at"]):
        if not math.isfinite(row["at"]) or not math.isfinite(row["end"]):
            raise ValueError("Non-finite explainer timestamp")
        row["at"] = max(floor, row["at"])
        row["end"] = min(total, row["end"])
        if row["end"] <= row["at"]:
            continue
        if result and result[-1]["at"] == row["at"]:
            result.pop()
        if result:
            result[-1]["end"] = min(result[-1]["end"], row["at"])
        result.append(row)
    return result


def source_page(path: Path | None, root: Path) -> Path:
    """Resolve once so the timeline, cover and badge always belong to the same episode."""
    if path is not None:
        page = Path(path).resolve()
        return page / "explainer_page.html" if page.is_dir() else page
    logs = root / "logs" / "zh"
    row = _manifest(logs)
    if not row:
        raise FileNotFoundError(f"No explainer entry in {logs / 'video_manifest.jsonl'}")
    return logs / "compose" / PureWindowsPath(row["script"]).stem / "explainer" / "explainer_page.html"


def read_payload(page: Path) -> dict:
    html = page.read_text(encoding="utf-8-sig")
    marker = re.search(r"\bconst\s+DATA\s*=\s*(?=\{)", html)
    if not marker:
        raise ValueError("No embedded explainer JSON")
    data, _ = json.JSONDecoder().raw_decode(html, marker.end())
    return data


def closing_note(narration: str, cues: list[dict], total: float) -> dict | None:
    """Only promote a complete, timed final sentence. Never shorten a claim to fit."""
    text = re.split(r"(?<=[。！？!?])", narration.strip().rstrip("。！？!?"))[-1].strip()
    if not 10 <= len(text) <= 42 or narration.rstrip().endswith(("?", "？")):
        return None
    if re.search(r"点赞|评论区|关注我|转发|收藏|下期见|下条见|明天见|https?://", text):
        return None

    def bare(s):
        return re.sub(r"[\s，。！？、；：,;!?]", "", s)

    # The captioner may wrap a number or split a sentence across several cues.
    target = bare(text)
    acc = ""
    for cue in reversed(cues):
        acc = bare(cue["text"]) + acc
        if acc == target:
            if cue["at"] >= 5 and 3 <= total - cue["at"] <= 9:
                return {"at": cue["at"], "text": text}
            break
        if not target.endswith(acc):
            break
    return None


def load_source(path: Path | None = None, *, root: Path | None = None) -> tuple[dict, Path]:
    """Read an explainer folder, its HTML file, or the project's last explainer run."""
    root = Path(root).resolve() if root else Path(__file__).resolve().parents[2]
    logs = root / "logs" / "zh"
    page = source_page(path, root)
    parent = page.parent.parent if page.parent.name == "explainer" else page.parent
    stem = parent.name
    if parent.parent.name == "compose" and parent.parent.parent.name == "zh":
        logs = parent.parent.parent
        root = logs.parents[1]
    row = _manifest(logs, stem)

    data = read_payload(page)
    total = float(data["total"])
    hold = float(data.get("hold") or 0)
    if not (math.isfinite(total) and 0 <= hold < total) or not data.get("slides"):
        raise ValueError("Invalid explainer duration or slides")
    title = _title(logs / f"{stem}.json", data)
    fields = ("brand", "kicker", "tagline", "disclaimer", "outro_headline", "outro_subline", "mood")
    meta = {key: _text(data.get(key)) for key in fields}
    titles = {"cover": title, "end": meta["outro_headline"]}
    chapters = _timeline([
        dict(at=float(s["start"]), end=float(s["end"]), type=s["type"],
             title=titles.get(s["type"]) or _text(s.get("title")))
        for s in data["slides"]
    ], total)
    for chapter in chapters:
        chapter["start"] = chapter.pop("at")

    # The cover's display title and end card are visual elements, not spoken lines.
    # Only use real subtitle records, including their original gaps and cover hold.
    cues = _timeline([
        dict(at=float(s["t0"]), end=float(s["t1"]), text=text)
        for s in data.get("subs", []) if (text := _text(s.get("lines")))
    ], total, hold)
    meta.update(title=title, total=total, hold=hold, chapters=chapters, cues=cues,
                recap=data.get("recap") or [], palette=data.get("palette") or {})
    note = closing_note(_text(data.get("closing_narration")), cues, total)
    if note:
        meta["closing"] = note
    return meta, _media(root, page.parent, row)
