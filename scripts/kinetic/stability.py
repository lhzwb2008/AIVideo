"""Replay a saved daily storyboard offline and locate possible frame-to-frame jitter."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import subprocess
import time

from PIL import Image, ImageChops, ImageStat

if __package__:
    from . import film, ingest, review
else:
    import film
    import ingest
    import review

LOGS = Path(__file__).resolve().parents[2] / "logs" / "zh"
FPS = 30


def difference(a, b):
    return ImageStat.Stat(ImageChops.difference(a, b)).mean[0]


def inspect(movie, board, count, label):
    # Downsample the illustration only. Exclude subtitles, cover and shot boundaries.
    cmd = [film.ffmpeg_executable(), "-nostdin", "-v", "error", "-xerror",
           "-protocol_whitelist", "file", "-i", str(movie), "-an", "-vsync", "0",
           "-vf", "crop=960:720:60:560,scale=320:240:flags=area,format=gray",
           "-frames:v", str(count), "-f", "rawvideo", "pipe:1"]
    shots = board["shots"]
    hold = board.get("coverSeconds", 3)
    hits = [[] for _ in shots]
    tested = moving = i = decoded = 0
    a = b = None
    last = 0
    with subprocess.Popen(cmd, stdout=subprocess.PIPE) as process:
        for n in range(count):
            raw = process.stdout.read(320 * 240)
            if len(raw) != 320 * 240:
                break
            decoded += 1
            t = n / FPS
            while i + 1 < len(shots) and t >= shots[i]["end"]:
                i += 1
            shot = shots[i]
            if t < max(hold, shot["start"]) + .1 or t >= shot["end"] - .35:
                a = b = None
                continue
            c = Image.frombytes("L", (320, 240), raw)
            step = difference(b, c) if b is not None else 0
            if a is not None:
                tested += 1
                # A->B->A has two large changes but little net change. Ignore
                # small codec noise and one-sided changes from a sudden stop.
                if min(step, last) >= 1:
                    moving += 1
                    if difference(a, c) < .5 * (last + step):
                        hits[i].append(n - 1)
            a, b, last = b, c, step
    if process.returncode or decoded != count:
        raise ValueError(f"{label}: decoded {decoded}/{count} frames, exit={process.returncode}")
    flagged = sum(map(len, hits))
    rate = f"{flagged/tested:.2%}" if tested else "n/a"
    print(f"[{label}] frames={decoded} tested={tested} moving={moving} possible reversals={flagged} ({rate})")
    # Report the densest one-second cluster per shot, at most three shots.
    peaks = []
    for index, frames in enumerate(hits, 1):
        if frames:
            size, start = max((sum(n <= k < n + FPS for k in frames), n) for n in frames)
            end = max(k for k in frames if k < start + FPS)
            peaks.append((size, index, start, end))
    for size, index, start, end in sorted(peaks, reverse=True)[:3]:
        print(f"  shot {index:02}  {start/FPS:.2f}-{(end+1)/FPS:.2f}s  {size} candidate frames")


def watch(original, replay, seconds):
    """Loop a muted 3s comparison at real time with two strips of consecutive frames."""
    from PIL import ImageTk
    import tkinter as tk

    root = tk.Tk()
    root.withdraw()
    # The RDP desktop may report logical dimensions at 150% or 200% scaling.
    # Reserve taskbar and title-bar space before fitting both rows of stills.
    scale = min(1., (root.winfo_screenwidth()-60)/1500, (root.winfo_screenheight()-175)/870)
    unit = max(1, int(30*scale))
    w, h = 9*unit, 16*unit
    size = w*h*3

    def clip(path):
        buf = subprocess.check_output([
            film.ffmpeg_executable(), "-nostdin", "-v", "error", "-protocol_whitelist", "file",
            "-ss", str(seconds), "-i", str(path), "-an", "-vf", f"scale={w}:{h}",
            "-frames:v", str(3*FPS), "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"
        ], timeout=60)
        return [Image.frombytes("RGB", (w,h), buf[i:i+size]) for i in range(0, len(buf), size)]

    versions = [clip(p) for p in (original, replay)]
    count = min(map(len, versions))
    if count < 6:
        raise ValueError("Need at least six frames from each movie, choose an earlier time")
    root.title(f"Original vs replay | {seconds:.2f}s | 1x | six successive frames below")
    root.bind("<Escape>", lambda _: root.destroy())
    labels = []
    for col, title in enumerate(("ORIGINAL", "REPLAY")):
        tk.Label(root, text=title).grid(row=0, column=col*3, columnspan=3)
        label = tk.Label(root)
        label.grid(row=1, column=col*3, columnspan=3)
        labels.append(label)
    for row, images in enumerate(versions):
        for col in range(6):
            image = ImageTk.PhotoImage(images[col].crop((w//27, h*125//480, w-w//27, h*320//480)))
            label = tk.Label(root, image=image)
            label.image = image
            label.grid(row=2+row, column=col)
    root.deiconify()
    started = time.monotonic()

    def tick():
        elapsed = (time.monotonic()-started)*FPS
        for label, images in zip(labels, versions):
            label.image = ImageTk.PhotoImage(images[int(elapsed) % count])
            label.configure(image=label.image)
        root.after(max(1, round(1000*(1-elapsed%1)/FPS)), tick)
    tick()
    root.update_idletasks()
    root.geometry(f"+{max(0,(root.winfo_screenwidth()-root.winfo_reqwidth())//2)}+20")
    root.after(22000,root.destroy)
    root.mainloop()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("board", nargs="?", type=Path, help="compose/<episode>/kinetic/board.json")
    cli.add_argument("--seconds", type=float, help="Only render and inspect the first N seconds")
    cli.add_argument("--show", action="store_true", help="Show the storyboard contact sheet for 15s")
    cli.add_argument("--watch", type=float, metavar="START", help="Review existing original and replay at START seconds without rendering")
    args = cli.parse_args()
    board_path = args.board or max((LOGS / "compose").glob("*/kinetic/board.json"),
                                   key=lambda p: p.stat().st_mtime, default=None)
    if not board_path:
        cli.error("No saved storyboard found in logs/zh/compose")
    board = json.loads(board_path.read_text(encoding="utf-8-sig"))
    folder = board_path.resolve().parents[1]
    ex = folder / "explainer"
    audio = ingest._media(LOGS.parents[1], ex, ingest._manifest(LOGS, folder.name))
    out = LOGS / "kinetic-proof/stability" / (folder.name + ".mp4")
    if args.watch is not None:
        if not out.is_file() or audio.suffix.lower() != ".mp4" or args.watch < 0:
            cli.error("Provide a nonnegative time and render a replay with an MP4 original first")
        for i, shot in enumerate(board["shots"], 1):
            if shot["start"] <= args.watch < shot["end"]:
                print(f"Shot {i}  {shot['start']:.2f}-{shot['end']:.2f}s")
                for layer in shot["layers"]:
                    print(layer["kind"], layer["action"], layer["when"], layer["keys"], flush=True)
                break
        return watch(audio, out, args.watch)
    print("[replay]", folder.name, flush=True)
    film.render(board_path, audio, out, cover=folder / "cover.png", badge=ex / "badge.png",
                fps=FPS, max_seconds=args.seconds)
    seconds = board["shots"][-1]["end"]
    count = math.ceil(min(seconds, args.seconds or seconds) * FPS - 1e-8)
    print("Visual review hints only. Intentional motion can also trigger a reversal.")
    if audio.suffix.lower() == ".mp4":
        inspect(audio, board, count, "original")
    inspect(out, board, count, "replay")
    print(out, flush=True)
    if args.show:
        review.review(out.with_suffix(".jpg"), 15)


if __name__ == "__main__":
    main()
