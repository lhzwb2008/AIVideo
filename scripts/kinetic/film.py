"""Offline 1080x1920 Canvas renderer. Requires Playwright, Chrome/Edge and Pillow.

    python film.py board.json film.mp4 --preview-only --cover cover.png --badge badge.png
    python film.py board.json narration.wav film.mp4 --cover cover.png --badge badge.png

Both modes write a two-frame-per-shot contact sheet beside the MP4 (film.jpg).
Only the local scripts in SCRIPTS are executable. They must implement a seekable
window.paintFrame(seconds) using window.board and the page's single 2D canvas.
FFMPEG_PATH, LOCAL_CHROME_PATH and KINETIC_WORKERS are optional process settings.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time

from PIL import Image, ImageDraw
from playwright.async_api import Error as BrowserError, async_playwright

if __package__:
    from . import motion
else:
    import motion

HERE = Path(__file__).resolve().parent
SCRIPTS = ("market_art.js", "market.js")
WIDTH, HEIGHT = 1080, 1920
THUMB = (297, 528)
FONT = HERE.parents[1] / "assets/fonts/LXGWMarkerGothic-Regular.ttf"


def ffmpeg_executable() -> str:
    """Handle scheduled tasks with a minimal PATH as well as local development."""
    name = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    for key in ("FFMPEG_PATH", "FFMPEG", "IMAGEIO_FFMPEG_EXE"):
        value = os.getenv(key, "").strip().strip('"')
        if value:
            p = Path(value).expanduser()
            for candidate in (p, p / name, p / "bin" / name):
                if candidate.is_file():
                    return str(candidate.resolve())
    for directory in (HERE, HERE.parent.parent / "vendor" / "ffmpeg"):
        if (directory / name).is_file():
            return str(directory / name)
    found = shutil.which("ffmpeg")
    if found:
        return found
    if os.name == "nt":
        local = Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData/Local")
        folders = [Path("C:/ffmpeg/bin"), local / "Microsoft/WinGet/Links",
                   Path.home() / "scoop/shims", Path("C:/ProgramData/chocolatey/bin")]
        for key in ("ProgramFiles", "ProgramFiles(x86)"):
            root = Path(os.getenv(key) or "C:/Program Files")
            folders.append(root / "ffmpeg/bin")
            folders.extend((root / "Gyan.FFmpeg").glob("*/bin"))
        folders.extend((local / "Microsoft/WinGet/Packages").glob("Gyan.FFmpeg*/**/bin"))
        for base in folders:
            if (base / name).is_file():
                return str(base / name)
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        return get_ffmpeg_exe()
    except (ImportError, RuntimeError) as exc:
        raise FileNotFoundError("Install FFmpeg or set FFMPEG_PATH to its executable.") from exc


def _source(source: Path) -> list[str]:
    if not source.is_file():
        raise FileNotFoundError(source)
    return ["-protocol_whitelist", "file", "-format_whitelist",
            "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,wav,mp3,flac,aac,aiff,ogg",
            "-vn", "-sn", "-dn", "-i", str(source.resolve())]


def _audio_options(ffmpeg, audio, seconds):
    """Check the first audio stream without decoding or requiring ffprobe."""
    args = [ffmpeg, "-nostdin", "-hide_banner", "-nostats", "-progress", "pipe:1",
            *_source(audio), "-map", "0:a:0", "-c:a", "copy", "-f", "null", "-"]
    result = subprocess.run(args, capture_output=True, timeout=90)
    timings = re.findall(rb"out_time_us=(\d+)", result.stdout)
    info = result.stderr.decode("utf-8", errors="replace")
    if result.returncode or not timings or int(timings[-1]) <= 0:
        raise ValueError(f"Audio stream missing or unreadable: {audio}. {info[-400:]}")
    length = int(timings[-1]) / 1_000_000
    aac = re.search(r"(?m)^\s*Stream #0:0[^\n]*Audio: aac\b", info.rsplit("Output #0", 1)[-1])
    if aac and length >= seconds - .06:
        print(f"[film] Copying original AAC ({length:.3f}s)", flush=True)
        return ["-c:a", "copy"]
    print(f"[film] Encoding AAC ({length:.3f}s source, {seconds:.3f}s film)", flush=True)
    return ["-af", "aresample=48000:async=1:first_pts=0,apad", "-c:a", "aac", "-ac", "2", "-b:a", "192k"]


def extract_audio(source: Path, destination: Path) -> Path:
    """Optional standalone PCM extraction. render() also accepts an MP4 directly."""
    source, destination = Path(source), Path(destination)
    if destination.suffix.lower() != ".wav" or source.resolve() == destination.resolve():
        raise ValueError("Choose a separate .wav destination.")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as temp:
        wav = Path(temp) / "sound.wav"
        args = [ffmpeg_executable(), "-nostdin", "-v", "error", "-xerror", *_source(source),
                "-map", "0:a:0", "-af", "aresample=48000:async=1:first_pts=0",
                "-ac", "2", "-c:a", "pcm_s16le", str(wav)]
        subprocess.run(args, check=True, timeout=600)
        if wav.stat().st_size < 100:
            raise ValueError("No audio samples decoded.")
        wav.replace(destination)
    return destination


def _read_board(path: Path, fps: int) -> dict:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    shots = data.get("shots") if isinstance(data, dict) else None
    if not isinstance(shots, list) or not shots:
        raise ValueError("board.shots must be a non-empty list.")

    def valid(t):
        return type(t) in (int, float) and math.isfinite(t) and t >= 0

    last = -1
    for i, shot in enumerate(shots, 1):
        if not (isinstance(shot, dict) and valid(shot.get("start")) and valid(shot.get("end"))
                and last < shot["end"] and shot["start"] < shot["end"]
                and isinstance(shot.get("cues"), list)):
            raise ValueError(f"Invalid timing or cues in shot {i}.")
        for cue in shot["cues"]:
            if not (isinstance(cue, dict) and valid(cue.get("at")) and valid(cue.get("end"))
                    and cue["at"] <= cue["end"] and isinstance(cue.get("text"), str)):
                raise ValueError(f"Invalid subtitle cue in shot {i}.")
        last = shot["end"]
    data.update(fps=fps, size=[WIDTH, HEIGHT])
    return data


async def _launch(engine):
    custom = os.getenv("LOCAL_CHROME_PATH", "").strip().strip('"')
    choices = [{"channel": "chrome"}, {"channel": "msedge"}, {}]
    if custom and Path(custom).is_file():
        choices.insert(0, {"executable_path": custom})
    for options in choices:
        try:
            return await engine.launch(**options, headless=True, args=[
                "--disable-gpu", "--disable-background-networking", "--disable-component-update",
                "--host-resolver-rules=MAP * ~NOTFOUND", "--no-first-run"])
        except BrowserError as exc:
            last = exc
    raise RuntimeError("Could not launch Chrome, Edge or Chromium. Check LOCAL_CHROME_PATH.") from last


def _assets(cover, badge):
    """Load only caller-supplied local PNGs and the bundled typeface, never model URLs."""
    def uri(path, kind):
        return f"data:{kind};base64," + base64.b64encode(Path(path).read_bytes()).decode("ascii")

    def png(path, size):
        if path is None:
            return None
        with Image.open(path, formats=["PNG"]) as im:
            if im.size != size:
                raise ValueError(f"Expected {size} PNG: {path}")
            im.verify()
        return uri(path, "image/png")

    return dict(font=uri(FONT, "font/ttf"), cover=png(cover, (WIDTH, HEIGHT)), badge=png(badge, (WIDTH, 400)))


async def _page(browser, board_json, scripts, assets):
    page = await browser.new_page(viewport={"width": WIDTH, "height": HEIGHT},
                                  offline=True, service_workers="block")
    await page.route("**/*", lambda route: route.abort())
    await page.set_content(
        '<meta charset="utf-8"><meta http-equiv="Content-Security-Policy" '
        'content="default-src \'none\'; script-src \'unsafe-inline\'; img-src data:; font-src data:">'
        f'<canvas width="{WIDTH}" height="{HEIGHT}"></canvas>')
    await page.evaluate("""raw => {
        window.board = JSON.parse(raw);
        document.querySelector("canvas").getContext("2d", {alpha:false});
    }""", board_json)
    await page.evaluate("""async ({font, cover, badge}) => {
        const marker = new FontFace("Marker", "url(" + font + ")");
        document.fonts.add(await marker.load());
        async function decode(src) {
            if (!src) return null;
            const image = new Image();
            image.src = src;
            await image.decode();
            return image;
        }
        [window.coverImage, window.badgeImage] = await Promise.all([decode(cover), decode(badge)]);
    }""", assets)
    for source in scripts:
        await page.add_script_tag(content=source)
    await page.evaluate("""async ([w,h]) => {
        if (typeof window.paintFrame !== 'function') throw Error('Missing window.paintFrame(t)');
        await document.fonts.ready;
        const cv = document.querySelector('canvas');
        const thumb = document.createElement('canvas');
        thumb.width=w; thumb.height=h;
        const ctx=thumb.getContext('2d',{alpha:false});
        ctx.imageSmoothingQuality='high';
        window.captureFrame = (t, small) => {
            window.paintFrame(t);
            if (small) ctx.drawImage(cv,0,0,w,h);
            return (small ? thumb : cv).toDataURL('image/jpeg',.98).split(',')[1];
        };
    }""", THUMB)
    return page


async def _preview(page, shots, destination):
    w, h = THUMB
    gap, bar = 6, 24
    columns = 2 if len(shots) == 1 else 6 if len(shots) % 3 == 0 else 4
    rows = math.ceil(len(shots) * 2 / columns)
    bg = "#101923"
    sheet = Image.new("RGB", ((w + gap) * columns + gap, (h + bar + gap) * rows + gap), bg)
    draw = ImageDraw.Draw(sheet)
    for i, shot in enumerate(shots):
        for j, ratio in enumerate((.28, .78)):
            t = shot["start"] + ratio * (shot["end"] - shot["start"])
            b64 = await page.evaluate("t => window.captureFrame(t,true)", t)
            row, col = divmod(i * 2 + j, columns)
            x, y = gap + col * (w + gap), gap + row * (h + bar + gap)
            with Image.open(io.BytesIO(base64.b64decode(b64))) as im:
                sheet.paste(im, (x, y))
            draw.text((x + 4, y + h + 5), f"SHOT {i + 1:02d}    {t:06.2f} s", fill="#F0F5F7")
    sheet.save(destination, quality=94, subsampling=0)


async def _frames(pages, count, fps):
    """Keep only one short batch per worker in flight and emit in frame order."""
    step = 2
    pending = {}
    try:
        for block in range(0, count, step):
            while len(pending) < len(pages):
                k = block + len(pending) * step
                if k >= count:
                    break
                page = pages[(k // step) % len(pages)]
                times = [i / fps for i in range(k, min(count, k + step))]
                task = page.evaluate("ts => ts.map(t=>window.captureFrame(t,false))", times)
                pending[k] = asyncio.create_task(task)
            batch = await asyncio.wait_for(pending.pop(block), timeout=60)
            for frame in batch:
                yield base64.b64decode(frame, validate=True)
    finally:
        for task in pending.values():
            task.cancel()
        await asyncio.gather(*pending.values(), return_exceptions=True)


async def _encode(pages, audio, temp, seconds, fps):
    count = max(1, math.ceil(seconds * fps - 1e-8))
    movie = temp / "movie.mp4"
    # Chromium JPEG is full-range. Convert to the HD video matrix before H.264.
    ffmpeg = ffmpeg_executable()
    sound = _audio_options(ffmpeg, audio, count / fps)
    args = [ffmpeg, "-nostdin", "-v", "error", "-xerror", "-nostats",
            "-progress", "pipe:1", "-f", "image2pipe", "-framerate", str(fps),
            "-vcodec", "mjpeg", "-i", "pipe:0", *_source(audio),
            "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
            "-vf", "scale=in_range=pc:out_range=tv:in_color_matrix=bt601:out_color_matrix=bt709,format=yuv420p",
            "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-c:v", "libx264", "-preset", "veryfast", "-threads:v", "4", "-crf", "16",
            "-g", str(2 * fps), *sound, "-t", f"{count/fps:.9f}",
            "-movflags", "+faststart", str(movie)]
    before = time.monotonic()
    progress, log = temp / "progress", temp / "ffmpeg.log"
    with progress.open("wb") as out, log.open("wb") as err:
        proc = await asyncio.create_subprocess_exec(*args, stdin=subprocess.PIPE, stdout=out, stderr=err)
        frames = _frames(pages, count, fps)
        try:
            try:
                n = 0
                async for jpg in frames:
                    proc.stdin.write(jpg)
                    await asyncio.wait_for(proc.stdin.drain(), timeout=60)
                    n += 1
                    if n % (5 * fps) == 0 or n == count:
                        print(f"[film] {n}/{count} frames, {time.monotonic() - before:.1f}s", flush=True)
            except (BrokenPipeError, ConnectionResetError):
                pass  # Report the decoder/encoder error below.
            proc.stdin.close()
            await asyncio.wait_for(proc.wait(), timeout=120)
        finally:
            if proc.returncode is None:
                proc.kill()
                await proc.wait()
            await frames.aclose()
    stats = dict(line.split("=", 1) for line in progress.read_text().splitlines() if "=" in line)
    if (proc.returncode or n != count or int(stats.get("frame", 0)) != count
            or stats.get("progress") != "end" or not movie.is_file() or not movie.stat().st_size):
        reason = log.read_text(encoding="utf-8", errors="replace")[-1200:]
        raise RuntimeError(f"FFmpeg did not finish ({stats.get('frame', 0)}/{count} frames). {reason}")
    elapsed = time.monotonic() - before
    print(f"[film] Encoded {count} frames in {elapsed:.1f}s ({count / elapsed:.1f} fps)", flush=True)
    return movie


async def _run(board, source, output, preview_only, temp, assets, seconds):
    workers = 1 if preview_only else max(1, min(6, int(os.getenv("KINETIC_WORKERS", "2"))))
    scripts = [(HERE / name).read_text(encoding="utf-8-sig") for name in SCRIPTS]
    motion.prepare(board)
    payload = json.dumps(board, ensure_ascii=False, allow_nan=False)
    async with async_playwright() as playwright:
        browser = await _launch(playwright.chromium)
        try:
            pages = await asyncio.gather(*(_page(browser, payload, scripts, assets) for _ in range(workers)))
            sheet = output.with_suffix(".jpg")
            await _preview(pages[0], board["shots"], temp / "sheet.jpg")
            (temp / "sheet.jpg").replace(sheet)
            print(f"[film] {sheet}", flush=True)
            if preview_only:
                return sheet
            movie = await _encode(pages, source, temp, seconds, board["fps"])
            movie.replace(output)
            return output
        finally:
            await browser.close()


def render(board_path: Path, audio_path: Path, output_path: Path, *,
           cover=None, badge=None, preview_only=False, fps=30, max_seconds=None) -> Path:
    """Render to MP4, or return the overview JPG only. Timing follows the last shot."""
    if type(fps) is not int or not 1 <= fps <= 120:
        raise ValueError("fps must be an integer from 1 to 120.")
    output = Path(output_path)
    source = Path(audio_path) if audio_path is not None else None
    if output.suffix.lower() != ".mp4":
        raise ValueError("output_path must end with .mp4.")
    if not preview_only and (source is None or not source.is_file()):
        raise FileNotFoundError(f"Audio source not found: {source}")
    destinations = {output.resolve(), output.with_suffix(".jpg").resolve()}
    if any(path.resolve() in destinations for path in (Path(board_path), source) if path):
        raise ValueError("Input and output paths must be different.")
    board = _read_board(Path(board_path), fps)
    if cover is None and board.get("coverSeconds"):
        raise ValueError("This storyboard requires the episode's cover.png (--cover).")
    if cover is not None:
        board.setdefault("coverSeconds", 3.0)
        print(f"[film] Opening title {board['coverSeconds']:.3f}s | {Path(cover).name}", flush=True)
    assets = _assets(cover, badge)
    seconds = board["shots"][-1]["end"]
    if max_seconds is not None:
        if not 0 < max_seconds:
            raise ValueError("max_seconds must be positive")
        seconds = min(seconds, max_seconds)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        return asyncio.run(_run(board, source, output, preview_only, Path(temp), assets, seconds))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("board", type=Path)
    cli.add_argument("audio", nargs="?", type=Path, help="WAV, MP3, MP4 or other audio source")
    cli.add_argument("output", type=Path)
    cli.add_argument("--preview-only", action="store_true", help="Write only the overview JPG")
    cli.add_argument("--cover", type=Path, help="Episode's full-resolution cover.png")
    cli.add_argument("--badge", type=Path, help="Transparent explainer/badge.png")
    cli.add_argument("--fps", type=int, default=30)
    options = cli.parse_args()
    if options.audio is None and not options.preview_only:
        cli.error("an audio source is required to render a movie")
    print(render(options.board, options.audio, options.output, cover=options.cover, badge=options.badge,
                 preview_only=options.preview_only, fps=options.fps))
