"""Short isolated render of a fixed educational script. No publishing or live output paths."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch
import wave

from PIL import Image, ImageChops, ImageStat

if __package__:
    from . import director, film, production
else:
    import director
    import film
    import production

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'src'))
import explainer_compose as ec
from locale_env import apply_defaults

SCRIPT = dict(category="ai", title="一块芯片，为什么还要装进服务器？",
              cold_open="先看一块芯片，再把它装进服务器。", hook_line="先看一块芯片",
              slides=[dict(headline="谁在帮芯片工作", narration="芯片负责计算，服务器还要给它供电、散热。")])
PLAN = dict(cover=dict(lines=["一块芯片", "怎么跑起来？"], tags=["算力", "服务器"], stamp="拆解"),
            hook=dict(text=SCRIPT["hook_line"]), mood="warm", recap=[],
            slides=[dict(layout="points", energy=3, items=[dict(text="计算", cue=0),dict(text="供电和散热",cue=1)])])


def silence(texts, folder, directions):
    paths = []
    for i, length in enumerate((5, 5, 1)[:len(texts)]):
        path = folder / f"silence{i}.wav"
        with wave.open(str(path), "wb") as wav:
            wav.setparams((1, 2, 24000, 0, "NONE", ""))
            wav.writeframes(bytes(48000 * length))
        paths.append(path)
    return paths


def fixture(out, name, prompt, tokens, *, offline):
    """Use only in the explicitly offline test, never as a service fallback."""
    if name == "outline":
        heads = ["先看一块芯片", "芯片负责计算"]
        if not ec._flag("AIVIDEO_SPOKEN_ENDING"):
            heads.append("片尾")
        rows = [dict(n=i+1, head=head, concept="") for i, head in enumerate(heads)]
    else:
        i = int(name.split("-")[1])
        kind = ("chip", "server", "report")[i-1]
        rows = [dict(n=i, tone="ivory", back="wood" if i==1 else "burst", cut="iris",
                     layers=[dict(kind=kind, color="mint" if i==1 else "blue", action="swing",
                                  keys=[[0,230,380,390,-9,100],[58,450,410,566,5,100],[100,535,360,490,0,100]])])]
    return {"model":"fixture","data":dict(shots=rows)}


def inspect_video(movie, cover, hold):
    indices = [0, 45, 89, 120, 180]
    selector = "+".join(f"eq(n\\,{i})" for i in indices)
    raw = subprocess.check_output([film.ffmpeg_executable(), "-nostdin", "-v", "error", "-i", str(movie),
        "-an", "-vf", "select="+selector, "-vsync", "0", "-frames:v", str(len(indices)),
        "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"], timeout=70)
    ref = Image.open(cover).convert("RGB")
    size = ref.width*ref.height*3
    if len(raw) != size*len(indices) or not ec._has_audio(movie):
        raise ValueError("Missing audio, frames or incorrect frame size")
    errors = []
    for i in range(len(indices)):
        frame = Image.frombytes("RGB", ref.size, raw[size*i:size*(i+1)])
        errors.append(round(sum(ImageStat.Stat(ImageChops.difference(ref, frame)).mean)/3,2))
    print("[proof] mean pixel error vs cover at 0/1.5/2.97/4/6 seconds", errors, flush=True)
    if not 3 <= hold < 3.7 or max(errors[:3]) > 5 or min(errors[3:]) <= 5:
        raise ValueError("Title or transition check failed")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--kiro", action="store_true", help="Use Kiro for the fixed sample's storyboard")
    args = cli.parse_args()
    out = ROOT / "logs/zh/kinetic-proof" / ("kiro" if args.kiro else "offline")
    out.mkdir(parents=True, exist_ok=True)
    script_file = out / "demo.json"
    director.dump(script_file, SCRIPT)
    if args.kiro:
        ec.load_env()
    else:
        apply_defaults()
    os.environ["FFMPEG_PATH"] = film.ffmpeg_executable()
    if not ec._flag("AIVIDEO_KINETIC"):
        raise ValueError("Kinetic rendering disabled")
    with (patch.object(ec,"locale_logs_dir",return_value=out),
          patch.object(ec,"load_env",side_effect=apply_defaults),
          patch.object(ec,"_plan",return_value=PLAN),
          patch.object(ec,"_narrate",side_effect=silence),
          patch.object(ec,"art_enabled",return_value=False)):
        _, _, work, page, pages, voices, total, _, _ = ec._prepare(script_file)
        stills = ec._stills(pages,script_file,work)
        asyncio.run(ec._render(page,0,work,stills))
    ex = work / "explainer"
    mix = ec._mix_voice(voices,None,total,ex/"explainer_mix.wav")
    if args.kiro:
        folder = production.plan_daily(ex)
    else:
        with patch.object(director,"request",side_effect=fixture):
            folder = production.plan_daily(ex,offline=True)
    board = json.loads((folder/"board.json").read_text(encoding="utf-8"))
    movie = film.render(folder/"board.json",mix,out/"opening.mp4",
                        cover=work/"cover.png",badge=ex/"badge.png",max_seconds=8)
    inspect_video(movie,work/"cover.png",board["coverSeconds"])
    print("[proof] PASS",movie)


if __name__ == "__main__":
    main()
