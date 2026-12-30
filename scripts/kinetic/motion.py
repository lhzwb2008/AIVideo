"""Deterministic motion on the narration clock. No state shared between frames."""
from __future__ import annotations

import math


def _smooth(t):
    p = max(0., min(1., t))
    return p*p*(3-2*p)


def _spread(keys, seconds):
    """Give very close poses time to move, borrowing from the nearest holds."""
    keys = [list(row) for row in keys]
    spans = []
    for a, b in zip(keys, keys[1:]):
        travel = math.hypot(b[1]-a[1], b[2]-a[2])
        # Don't waste visible time on a hidden reposition between two entrances.
        change = max(travel/900, abs(b[3]-a[3])/820, abs(b[4]-a[4])/145)
        spans.append(.02 if max(a[5], b[5]) < 1 else min(.85, max(.14, change, abs(b[5]-a[5])/300)))
    scale = 100 / max(seconds, sum(spans))
    # Clamp start times backwards first, so a late arrival can still hit its cue.
    for j in reversed(range(len(spans))):
        keys[j][0] = min(keys[j][0], keys[j+1][0]-scale*spans[j])
    keys[0][0] = max(0, keys[0][0])
    for j, span in enumerate(spans):
        keys[j+1][0] = max(keys[j+1][0], keys[j][0]+scale*span)
    return keys


def _slope(a, b, c, i):
    # Monotone cubic Hermite interpolation. Adjacent sections share velocity
    # unless the track changes direction or actually stops at this key.
    left, right = b[0]-a[0], c[0]-b[0]
    v = (b[i]-a[i])/left
    w = (c[i]-b[i])/right
    if v*w <= 0:
        return 0.
    return 3*(left+right)/((2*right+left)/v + (right+2*left)/w)


def trajectory(layer, seconds):
    """Return a sampler of x, y, width, angle, opacity and impact strength."""
    keys = _spread(layer["keys"], seconds)
    tangents = [[0.]*5]
    for a, b, c in zip(keys, keys[1:], keys[2:]):
        tangents.append([_slope(a, b, c, i) for i in range(1, 6)])
    tangents.append([0.]*5)
    action = layer.get("action")
    cue = layer.get("when", 50)/100 * seconds
    # Keep writing legible and avoid adding a second rotation to a spinning ball.
    caption = bool(layer.get("text")) or layer["kind"] in ("tag", "stamp", "calendar", "report", "contract")
    rotation = max(k[4] for k in keys) - min(k[4] for k in keys)

    def sample(u):
        t = u*seconds
        at = u*100
        j = 0
        while j < len(keys)-2 and at > keys[j+1][0]:
            j += 1
        a, b = keys[j], keys[j+1]
        h = b[0]-a[0]
        p = max(0., min(1., (at-a[0])/h))
        q = _smooth(p)
        x, y, w, r, opacity = [
            v + (z-v)*q + h*p*(1-p)*((1-p)*m - p*n)
            for v, z, m, n in zip(a[1:], b[1:], tangents[j], tangents[j+1])
        ]
        # Phase only depends on shot time. A moving coordinate in a sine phase
        # aliases very badly, especially when displacement is near pi per frame.
        d = t-cue
        accent = math.exp(-(d/.19)**2)
        weight = .35 if caption else 1.
        if action == "hover":
            y += weight * 5*math.sin(1.65*t)
        elif action == "drift":
            x += weight * 8*math.sin(1.2*t)
        elif action == "swing":
            r += weight * 1.5*math.sin(1.85*t)
        elif action == "spin" and not caption and rotation < 45 and layer["kind"] != "ball":
            r += min(115, 38*seconds)*_smooth(u)
        elif action in ("hit", "shake"):
            # A single press and release with ink rays, no camera vibration.
            w *= 1 + (.052 if action == "hit" else .025)*accent
        elif action == "pulse":
            w *= 1 + .028*weight*math.exp(-(d/.38)**2)
        elif action == "fall":
            y += 30*_smooth((d+.27)/.47)
        elif action == "bounce":
            # Slide paper into place and settle at the cue. A second rise
            # looks like a glitch on a document or a stack of banknotes.
            if layer["kind"] in ("cash", "report", "contract", "pick", "tag", "calendar"):
                y -= 16*(1-_smooth((d+.43)/.43))
            elif d <= 0:
                y -= 26*(1-_smooth((d+.37)/.37))
            elif d < .46:
                y -= 12*math.sin(math.pi*d/.46)**2
        return x, y, w, r, opacity, accent
    return sample


def prepare(board):
    """Bake small time-indexed tracks for random access by every Canvas worker."""
    for shot in board["shots"]:
        duration = shot["end"]-shot["start"]
        steps = max(1, math.ceil(duration*max(60, board["fps"])))
        for layer in shot["layers"]:
            sample = trajectory(layer, duration)
            layer["track"] = [[round(x, 5) for x in sample(i/steps)] for i in range(steps+1)]
