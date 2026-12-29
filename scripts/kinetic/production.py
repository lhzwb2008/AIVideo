"""Render a daily Finance episode from the freshly prepared explainer timeline and mix."""
from __future__ import annotations

import argparse
from pathlib import Path

if __package__:
    from . import director, film, ingest
else:
    import director
    import film
    import ingest


def _visible_width(layer: dict, at: float) -> float:
    """Match the eased keyframe interpolation used by market.js place()."""
    keys = layer["keys"]
    for a, b in zip(keys, keys[1:]):
        if at <= b[0]:
            break
    p = max(0, min(1, (at - a[0]) / (b[0] - a[0])))
    q = .22 * p + .78 * p * p * (3 - 2 * p)
    if a[5] + q * (b[5] - a[5]) < 30:
        return 0
    return a[3] + q * (b[3] - a[3])


def motion_events(shots: list[dict], *, visible_from: float = 0) -> list[dict]:
    """Pick a few audible accents from visible motion, in absolute seconds."""
    events = []
    last_boom = -12
    for i, shot in enumerate(shots):
        start, end = shot["start"], shot["end"]
        duration = end - start
        candidates = []
        for layer in shot["layers"]:
            action, when = layer["action"], layer["when"]
            # draw reveals over the first 32%. Cancellation draws two strokes
            # around 'when', and a falling object settles just after its peak.
            if action == "draw":
                when, sound = 16, "scratch"
            elif action == "cancel":
                when, sound = when + 3, "scratch"
            elif action == "fold":
                sound = "swish"
            elif action in ("hit", "bounce", "shake", "fall"):
                when += 7 if action == "fall" else 0
                sound = "thump" if action != "shake" else "tick"
            else:
                continue  # Continuous drift, rotation and breathing have no impact.
            width = _visible_width(layer, when)
            if width < 60 or when >= 100:
                continue
            t = start + duration * when / 100
            if sound in ("scratch", "swish"):
                t = max(start, t - .09)
            impact = action == "hit" and width >= 360
            candidates.append((4 if impact else 3, width, t, sound))

        if shot.get("emph") and shot["emph"] != shot["head"]:
            # The emphasized tag fades in from -3.5% to +7.5% around emphAt.
            candidates.append((2, 0, start + duration * (shot["emphAt"] + 2) / 100, "pop"))
        if i + 1 < len(shots) and shot["cut"] != "match":
            # market.js draws the transition during the *outgoing* shot's last .26s.
            sound = {"shutter": "tick", "iris": "swish", "curtain": "swish"}.get(shot["cut"], "whoosh")
            candidates.append((1, 0, end - (.23 if sound == "swish" else .13), sound))

        selected = []
        for rank, _, t, sound in sorted(candidates, reverse=True):
            if not max(start, visible_from) <= t < end or any(abs(t - e["t"]) < .72 for e in events[-2:] + selected):
                continue
            if rank == 4 and t > 2.5 and t - last_boom >= 12:
                # Each boom also cues the existing score's riser and drum break.
                sound, last_boom = "boom", t
            selected.append({"t": round(t, 3), "k": sound})
            if len(selected) >= min(3, max(1, round(duration / 1.6))):
                break
        events.extend(sorted(selected, key=lambda e: e["t"]))
    return events


def plan_daily(folder: Path, *, offline: bool = False) -> Path:
    folder = folder.resolve()
    mix = folder / "explainer_mix.wav"
    if not mix.is_file() or mix.stat().st_size <= 44:
        raise FileNotFoundError(f"Missing daily narration mix: {mix}")
    # A retry can leave a previous MP4. Only take the timeline from ingest.
    data, _ = ingest.load_source(folder)
    work = folder.parent / "kinetic"
    work.mkdir(parents=True, exist_ok=True)
    print(f"[kinetic] 编排 {len(data['cues'])} 段字幕，{data['total']:.1f}s", flush=True)
    board = director.design(data, work, offline=offline)
    events = motion_events(board["shots"], visible_from=board["coverSeconds"])
    director.dump(work / "events.json", events)
    models = sorted({board["model"], *(shot["model"] for shot in board["shots"])})
    print(f"[kinetic] {len(board['shots'])} 镜，{len(events)} 个动作音效点，模型 {', '.join(models)}", flush=True)
    return work


def render_daily(folder: Path, *, offline: bool = False) -> Path:
    """Re-render with a mix already on disk. The daily pipeline mixes after planning."""
    work = plan_daily(folder, offline=offline)
    return film.render(work / "board.json", folder / "explainer_mix.wav", folder / "explainer_voice.mp4",
                       cover=folder.parent / "cover.png", badge=folder / "badge.png", fps=30)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="Current compose/<script>/explainer directory")
    parser.add_argument("--offline", action="store_true", help="Use only cached Kiro responses")
    parser.add_argument("--plan-only", action="store_true", help="Write the board and motion cues for scoring")
    args = parser.parse_args()
    run = plan_daily if args.plan_only else render_daily
    print("[kinetic]", run(args.folder, offline=args.offline), flush=True)
