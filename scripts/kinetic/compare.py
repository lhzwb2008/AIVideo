"""Offline, synchronized original / animation comparison.

    python compare.py original.mp4 dynamic.mp4 comparison.mp4
    python compare.py original.mp4 comparison.mp4 --check-audio

The left video sets the duration. The right video holds its final frame if
necessary. The original audio stream is copied intact and verified before use.
"""
from __future__ import annotations

import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

from PIL import Image, ImageDraw, ImageFont

if __package__:
    from .film import ffmpeg_executable
else:
    from film import ffmpeg_executable


WIDTH, HEIGHT, BAR = 540, 960, 80
FPS = 30
BACKGROUND = "#0E1825"


def _font(candidates, size):
    for entry in candidates:
        try:
            return ImageFont.truetype(str(entry), size)
        except OSError:
            continue
    return None


def _title(path: Path) -> None:
    """Rasterize once. FFmpeg never has to resolve a font, Unicode string or drive letter."""
    win = Path(os.getenv("WINDIR", "C:/Windows")) / "Fonts"
    mac = Path("/System/Library/Fonts")
    assets = Path(__file__).resolve().parent.parent.parent / "assets/fonts"
    cn = _font([win / "msyhbd.ttc", win / "msyh.ttc", mac / "PingFang.ttc",
                mac / "Hiragino Sans GB.ttc", assets / "LXGWMarkerGothic-Regular.ttf",
                "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc"], 60)
    en = _font([win / "arialbd.ttf", mac / "Supplemental/Arial Bold.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"], 40 if cn else 56)
    if not en:
        try:
            en = ImageFont.load_default(size=40 if cn else 56)
        except TypeError:  # Pillow 10.0
            en = cn or ImageFont.load_default()
    im = Image.new("RGB", (4 * WIDTH, 2 * BAR), BACKGROUND)
    draw = ImageDraw.Draw(im)
    draw.line((WIDTH * 2, 32, WIDTH * 2, 120), fill="#394857", width=3)
    for i, (zh, english, color) in enumerate((("原片", "ORIGINAL", "#B9D1EC"),
                                              ("动态版", "MOTION", "#FFB34D"))):
        x0 = i * WIDTH * 2
        draw.rectangle((x0, 153, x0 + WIDTH * 2 - 1, 159), fill=color)
        labels = [(english, en, color)]
        if cn:
            labels.insert(0, (zh, cn, "#FFFFFF"))
        boxes = [draw.textbbox((0, 0), text, font=font) for text, font, _ in labels]
        span = sum(r - l for l, _, r, _ in boxes) + (32 if cn else 0)
        x = x0 + WIDTH - (span + 84) // 2
        if i:
            for offset in (0, 24):
                a = x + offset
                draw.polygon([(a, 53), (a + 16, 53), (a + 36, 77), (a + 16, 101),
                              (a, 101), (a + 20, 77)], fill=color)
        else:
            draw.rounded_rectangle((x, 53, x + 56, 101), radius=11, fill=color)
            draw.polygon([(x + 22, 63), (x + 43, 77), (x + 22, 91)], fill=BACKGROUND)
        x += 84
        for (text, font, fill), (l, t, r, b) in zip(labels, boxes):
            draw.text((x - l, 77 - (t + b) // 2), text, fill=fill, font=font)
            x += r - l + 32
    im.resize((2 * WIDTH, BAR), Image.Resampling.LANCZOS).save(path)


def _input(path: Path) -> list[str]:
    if not path.is_file():
        raise FileNotFoundError(path)
    return ["-protocol_whitelist", "file", "-format_whitelist",
            "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm", "-sn", "-dn", "-threads", "2",
            "-i", str(path.resolve())]


def _audio_hash(path: Path) -> str:
    """Digest the first track's compressed packet payloads, excluding container metadata."""
    args = [ffmpeg_executable(), "-nostdin", "-hide_banner", "-v", "error", "-xerror",
            *_input(path), "-map", "0:a:0", "-c:a", "copy", "-f", "hash", "-hash", "sha256", "-"]
    result = subprocess.run(args, capture_output=True, timeout=120)
    match = re.fullmatch(rb"SHA256=([a-fA-F0-9]{64})", result.stdout.strip())
    if result.returncode or not match:
        reason = result.stderr.decode("utf-8", errors="replace")[-500:]
        raise ValueError(f"Cannot read first audio track from {path}: {reason}")
    digest = match[1].decode("ascii").lower()
    if digest == hashlib.sha256(b"").hexdigest():
        raise ValueError(f"Empty audio track: {path}")
    return digest


def same_audio(original: Path, dynamic: Path) -> bool:
    """Return whether the audio packets are identical. Missing or invalid tracks raise."""
    return _audio_hash(Path(original)) == _audio_hash(Path(dynamic))


def _filters() -> str:
    # Compute square-pixel dimensions from the display aspect ratio before padding.
    fit = (f"fps={FPS}:start_time=0,"
           f"scale=w='max(2,trunc(min({WIDTH},{HEIGHT}*dar)/2)*2)':"
           f"h='max(2,trunc(min({HEIGHT},{WIDTH}/dar)/2)*2)':flags=bicubic:out_color_matrix=bt709,"
           f"setsar=1,pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2:color=0x{BACKGROUND[1:]},format=yuv420p")
    return (f"[0:V:0]{fit}[left];"
            # Some FFmpeg builds reuse the final timestamp for the first held frame.
            f"[1:V:0]{fit},tpad=stop_mode=clone:stop=-1,settb=1/{FPS},setpts=N[right];"
            "[left][right]hstack=inputs=2:shortest=1[pair];"
            "[2:v]scale=iw:ih:out_color_matrix=bt709,setsar=1,format=yuv420p[head];"
            "[head][pair]vstack=inputs=2[video]")


def compare(original: Path, dynamic: Path, output: Path) -> Path:
    """Write a 1080x1040 H.264 MP4 using the original's first audio track."""
    original, dynamic, output = Path(original), Path(dynamic), Path(output)
    if output.suffix.lower() != ".mp4" or output.resolve() in (original.resolve(), dynamic.resolve()):
        raise ValueError("Choose a separate .mp4 destination.")
    output.parent.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        header, movie = Path(folder) / "labels.png", Path(folder) / "comparison.mp4"
        _title(header)
        args = [ffmpeg_executable(), "-nostdin", "-hide_banner", "-v", "error", "-xerror",
                *_input(original), *_input(dynamic),
                "-protocol_whitelist", "file", "-framerate", str(FPS), "-i", str(header),
                "-filter_complex_threads", "3", "-filter_complex", _filters(),
                "-map", "[video]", "-map", "0:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
                "-c:v", "libx264", "-preset", "veryfast", "-threads:v", "4", "-crf", "17",
                "-g", str(FPS * 2), "-pix_fmt", "yuv420p", "-colorspace", "bt709",
                "-color_primaries", "bt709", "-color_trc", "bt709",
                "-c:a", "copy", "-movflags", "+faststart", str(movie)]
        result = subprocess.run(args, capture_output=True, timeout=1800)
        if result.returncode or not movie.is_file():
            reason = result.stderr.decode("utf-8", errors="replace")[-1200:]
            raise RuntimeError(f"Comparison encoding failed: {reason}")
        if not same_audio(original, movie):
            raise RuntimeError("Original audio packets changed. Output was not replaced.")
        movie.replace(output)
    print(f"[compare] {output} | original audio verified | {time.monotonic() - started:.1f}s", flush=True)
    return output


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("original", type=Path)
    cli.add_argument("dynamic", type=Path)
    cli.add_argument("output", type=Path, nargs="?")
    cli.add_argument("--check-audio", action="store_true", help="Only compare the two input audio tracks")
    options = cli.parse_args()
    if options.check_audio:
        if options.output is not None:
            cli.error("omit output when using --check-audio")
        identical = same_audio(options.original, options.dynamic)
        print("Audio packets match." if identical else "Audio packets differ.")
        raise SystemExit(0 if identical else 1)
    if options.output is None:
        cli.error("provide an output MP4 or use --check-audio")
    compare(options.original, options.dynamic, options.output)
