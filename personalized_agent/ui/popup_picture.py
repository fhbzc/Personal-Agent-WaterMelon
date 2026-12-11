"""THE PICTURE ON A POPUP'S LEFT - AS A STEAM ACHIEVEMENT'S (ui/popups.py; the user, 2026-12-05: "steam style是一个图片，
差不多要占30%左右的总面积"; "你这个图你设计一下，现在这个算什么").

The Achievements tab's own medal (api/web/achievements.js `achBadge`, styles.css .ach-badge), drawn here as a picture:
a rim by tier (bronze, silver, gold), a face by category in a light-to-deep gradient, the badge's own line icon on it
in white with a soft shadow - read from achievements.js (`ACH_ICONS`), so an achievement's popup shows the badge it
has in the tab. It sits on a dark tile lit from behind in the face's colour, filling the square. The report has a
medal of its own: the paper icon on slate blue, a silver rim.

Drawn four times larger and taken down, so its edges are smooth; nothing but Pillow and numpy.
"""
from __future__ import annotations

import math
import re
from functools import lru_cache
from pathlib import Path
from typing import Dict, List, Optional, Tuple

#: Each category's face (styles.css .ach-cat-*), and the report's.
CATEGORIES = {
    "together": ("#d9534f", "#a8322f"), "talking": ("#e39b2d", "#b0711a"), "work": ("#4e9a3b", "#346f26"),
    "matters": ("#9161b8", "#683f8c"), "features": ("#2f8fa8", "#1e667a"), "report": ("#4f7fc4", "#2b4f86"),
}
#: Each tier's rim (styles.css .ach-tier-*): bronze, silver, gold.
TIERS = {1: ("#d39a62", "#8f5427"), 2: ("#eef1f4", "#98a3af"), 3: ("#ffe08a", "#c38d16")}
#: What each kind of popup shows when it brings nothing of its own.
DEFAULTS = {"report": {"icon": "paper", "category": "report", "tier": 2},
            "achievement": {"icon": "trophy", "category": "together", "tier": 3}}
#: Drawn this many times larger, then taken down.
OVER = 4
#: The face's line icon: white, its stroke as the tab's (1.8 of 24), its shadow.
INK, SHADOW = (255, 250, 240, 255), (0, 0, 0, 70)
STROKE = 1.8
_WEB = Path(__file__).resolve().parent.parent / "api" / "web" / "achievements.js"


def _rgb(hex_colour: str) -> Tuple[int, int, int]:
    text = hex_colour.lstrip("#")
    return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)


def _mix(one: Tuple[int, ...], other: Tuple[int, ...], share: float) -> Tuple[int, int, int]:
    """`one` with `share` of `other` in it."""
    return tuple(int(round(a + (b - a) * share)) for a, b in zip(one[:3], other[:3]))  # type: ignore[return-value]


@lru_cache(maxsize=1)
def icons() -> Dict[str, str]:
    """THE BADGES' ICONS AS THE TAB DRAWS THEM: name -> its SVG elements (24 x 24), read from achievements.js."""
    try:
        text = _WEB.read_text(encoding="utf-8")
    except OSError:
        return {}
    block = re.search(r"const ACH_ICONS = \{(.*?)\n\};", text, re.S)
    if not block:
        return {}
    return {name: body for name, body in re.findall(r"^\s*(\w+):\s*'([^']*)',?\s*$", block.group(1), re.M)}


# -- the icon's lines, from its SVG ----------------------------------------------------------------------------------
_NUMBER = r"-?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?"


def _arc(x1: float, y1: float, rx: float, ry: float, turn: float, large: bool, sweep: bool, x2: float,
         y2: float) -> List[Tuple[float, float]]:
    """An SVG arc as points (the endpoint form taken to its centre, SVG 1.1 F.6.5)."""
    if rx == 0 or ry == 0:
        return [(x2, y2)]
    rx, ry = abs(rx), abs(ry)
    phi = math.radians(turn)
    cos, sin = math.cos(phi), math.sin(phi)
    dx, dy = (x1 - x2) / 2, (y1 - y2) / 2
    xp, yp = cos * dx + sin * dy, -sin * dx + cos * dy
    grow = (xp * xp) / (rx * rx) + (yp * yp) / (ry * ry)
    if grow > 1:
        rx, ry = rx * math.sqrt(grow), ry * math.sqrt(grow)
    top = rx * rx * ry * ry - rx * rx * yp * yp - ry * ry * xp * xp
    bottom = rx * rx * yp * yp + ry * ry * xp * xp
    factor = math.sqrt(max(0.0, top / bottom)) if bottom else 0.0
    if large == sweep:
        factor = -factor
    cxp, cyp = factor * rx * yp / ry, -factor * ry * xp / rx
    cx = cos * cxp - sin * cyp + (x1 + x2) / 2
    cy = sin * cxp + cos * cyp + (y1 + y2) / 2

    def angle(ux: float, uy: float, vx: float, vy: float) -> float:
        return math.atan2(ux * vy - uy * vx, ux * vx + uy * vy)
    start = angle(1, 0, (xp - cxp) / rx, (yp - cyp) / ry)
    span = angle((xp - cxp) / rx, (yp - cyp) / ry, (-xp - cxp) / rx, (-yp - cyp) / ry)
    if not sweep and span > 0:
        span -= 2 * math.pi
    elif sweep and span < 0:
        span += 2 * math.pi
    steps = max(4, int(abs(span) / (math.pi / 16)))
    out = []
    for n in range(1, steps + 1):
        t = start + span * n / steps
        x, y = rx * math.cos(t), ry * math.sin(t)
        out.append((cos * x - sin * y + cx, sin * x + cos * y + cy))
    return out


def _bezier(points: List[Tuple[float, float]], steps: int = 12) -> List[Tuple[float, float]]:
    out = []
    for n in range(1, steps + 1):
        t = n / steps
        row = list(points)
        while len(row) > 1:
            row = [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for a, b in zip(row, row[1:])]
        out.append(row[0])
    return out


def path_lines(d: str) -> List[Tuple[List[Tuple[float, float]], bool]]:
    """An SVG path's lines: each part's points, and whether it is closed."""
    tokens = re.findall(r"[MmLlHhVvCcSsQqTtAaZz]|" + _NUMBER, d)
    lines: List[Tuple[List[Tuple[float, float]], bool]] = []
    points: List[Tuple[float, float]] = []
    x = y = sx = sy = 0.0
    last_control: Optional[Tuple[float, float]] = None
    command, at = "", 0

    def take() -> float:
        nonlocal at
        value = float(tokens[at])
        at += 1
        return value

    def finish(closed: bool) -> None:
        nonlocal points
        if len(points) > 1:
            lines.append((points, closed))
        points = []
    while at < len(tokens):
        if re.fullmatch(r"[A-Za-z]", tokens[at]):
            command = tokens[at]
            at += 1
            if command in "Zz":
                finish(True)
                x, y = sx, sy
                points = []
                last_control = None
                continue
        if not command:
            break
        rel = command.islower()
        kind = command.upper()
        ox, oy = (x, y) if rel else (0.0, 0.0)
        control: Optional[Tuple[float, float]] = None
        if kind == "M":
            finish(False)
            x, y = ox + take(), oy + take()
            sx, sy = x, y
            points = [(x, y)]
            command = "l" if rel else "L"                      # pairs after a move are lines
        elif kind == "L":
            x, y = ox + take(), oy + take()
            points.append((x, y))
        elif kind == "H":
            x = ox + take()
            points.append((x, y))
        elif kind == "V":
            y = oy + take()
            points.append((x, y))
        elif kind == "C":
            c1 = (ox + take(), oy + take())
            c2 = (ox + take(), oy + take())
            end = (ox + take(), oy + take())
            points += _bezier([(x, y), c1, c2, end])
            control, (x, y) = c2, end
        elif kind == "S":
            c1 = (2 * x - last_control[0], 2 * y - last_control[1]) if last_control else (x, y)
            c2 = (ox + take(), oy + take())
            end = (ox + take(), oy + take())
            points += _bezier([(x, y), c1, c2, end])
            control, (x, y) = c2, end
        elif kind == "Q":
            c1 = (ox + take(), oy + take())
            end = (ox + take(), oy + take())
            points += _bezier([(x, y), c1, end])
            control, (x, y) = c1, end
        elif kind == "T":
            c1 = (2 * x - last_control[0], 2 * y - last_control[1]) if last_control else (x, y)
            end = (ox + take(), oy + take())
            points += _bezier([(x, y), c1, end])
            control, (x, y) = c1, end
        elif kind == "A":
            rx, ry, turn = take(), take(), take()
            large, sweep = bool(take()), bool(take())
            end = (ox + take(), oy + take())
            if not points:
                points = [(x, y)]
            points += _arc(x, y, rx, ry, turn, large, sweep, end[0], end[1])
            x, y = end
        else:
            break
        last_control = control
    finish(False)
    return lines


def _circle(cx: float, cy: float, r: float) -> List[Tuple[float, float]]:
    return [(cx + r * math.cos(2 * math.pi * n / 48), cy + r * math.sin(2 * math.pi * n / 48)) for n in range(48)]


def _rounded(x: float, y: float, w: float, h: float, r: float) -> List[Tuple[float, float]]:
    r = max(0.0, min(r, w / 2, h / 2))
    if not r:
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    out: List[Tuple[float, float]] = []
    for cx, cy, start in ((x + w - r, y + r, -90), (x + w - r, y + h - r, 0), (x + r, y + h - r, 90),
                          (x + r, y + r, 180)):
        out += [(cx + r * math.cos(math.radians(start + 90 * n / 8)),
                 cy + r * math.sin(math.radians(start + 90 * n / 8))) for n in range(9)]
    return out


def icon_lines(body: str) -> List[Tuple[List[Tuple[float, float]], bool]]:
    """An icon's SVG elements (path, rect, circle) as lines in its 24 x 24 box."""
    out: List[Tuple[List[Tuple[float, float]], bool]] = []
    for tag, attrs in re.findall(r"<(path|rect|circle)\s([^>]*?)/?>", body):
        said = dict(re.findall(r'([\w-]+)="([^"]*)"', attrs))
        try:
            if tag == "path":
                out += path_lines(said.get("d", ""))
            elif tag == "circle":
                out.append((_circle(float(said["cx"]), float(said["cy"]), float(said["r"])), True))
            else:
                out.append((_rounded(float(said.get("x", 0)), float(said.get("y", 0)), float(said["width"]),
                                     float(said["height"]), float(said.get("rx", 0))), True))
        except (KeyError, ValueError, IndexError):
            continue
    return out


# -- the picture ------------------------------------------------------------------------------------------------------
@lru_cache(maxsize=16)
def picture(kind: str, size: int, icon: str = "", category: str = "", tier: int = 0):
    """The square picture, `size` pixels a side (a Pillow image, RGB; kept, drawn on Tk's thread - not to be changed)."""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    default = DEFAULTS.get(kind, DEFAULTS["achievement"])
    icon = icon if icon in icons() else default["icon"]
    face, deep = (_rgb(one) for one in CATEGORIES.get(category or default["category"], CATEGORIES["together"]))
    rim_light, rim_deep = (_rgb(one) for one in TIERS.get(int(tier or default["tier"]), TIERS[2]))
    big = max(16, int(size)) * OVER
    # THE TILE: dark, in the face's own hue, lit from behind the medal.
    yy, xx = np.mgrid[0:big, 0:big].astype(np.float32) / big
    top, bottom = np.array(_mix(deep, (0, 0, 0), 0.55), np.float32), np.array(_mix(deep, (0, 0, 0), 0.82), np.float32)
    tile = top[None, None, :] * (1 - yy[..., None]) + bottom[None, None, :] * yy[..., None]
    glow = np.clip(1 - np.hypot(xx - 0.5, yy - 0.47) / 0.62, 0, 1) ** 2 * 0.55
    tile = tile * (1 - glow[..., None]) + np.array(face, np.float32)[None, None, :] * glow[..., None]
    image = Image.fromarray(np.clip(tile, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    # THE MEDAL'S SHADOW, soft, a little below it
    across = big * 0.78
    left = (big - across) / 2
    up = (big - across) / 2 - big * 0.015
    shade = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    ImageDraw.Draw(shade).ellipse((left, up + big * 0.035, left + across, up + across + big * 0.035),
                                  fill=(0, 0, 0, 130))
    image.alpha_composite(shade.filter(ImageFilter.GaussianBlur(big * 0.03)))
    # THE RIM: light and deep turning about it, as the tab's conic gradient (from 210 degrees, twice round)
    my, mx = yy * big - (up + across / 2), xx * big - (left + across / 2)
    turn = (np.degrees(np.arctan2(mx, -my)) - 210) % 360 / 90.0           # 0..4: light, deep, light, deep, light
    share = np.abs((turn % 2) - 1)                                       # 1 at light, 0 at deep
    rim = (np.array(rim_deep, np.float32)[None, None, :] * (1 - share[..., None])
           + np.array(rim_light, np.float32)[None, None, :] * share[..., None])
    inside = np.hypot(mx, my) <= across / 2
    medal = np.zeros((big, big, 4), np.uint8)
    medal[..., :3] = np.clip(rim, 0, 255).astype(np.uint8)
    medal[..., 3] = inside.astype(np.uint8) * 255
    # THE FACE: light at its upper left, the colour at the middle, deep at its edge (the tab's radial gradient)
    radius = across / 2 * (1 - 0.172)
    fx, fy = mx + radius * 0.32, my + radius * 0.44                     # its light at 34% across, 28% down
    reach = np.clip(np.hypot(fx, fy) / (radius * 1.55), 0, 1)
    light = np.array(_mix(face, (255, 255, 255), 0.55), np.float32)
    middle, edge = np.array(face, np.float32), np.array(deep, np.float32)
    near = np.clip(reach / 0.48, 0, 1)[..., None]
    far = np.clip((reach - 0.48) / 0.52, 0, 1)[..., None]
    colour = np.where(reach[..., None] < 0.48, light * (1 - near) + middle * near, middle * (1 - far) + edge * far)
    on_face = np.hypot(mx, my) <= radius
    medal[on_face, :3] = np.clip(colour[on_face], 0, 255).astype(np.uint8)
    # its inner shading: darker toward the bottom edge, a light line at the top (the tab's inset shadows)
    edge_band = on_face & (np.hypot(mx, my) > radius * 0.86)
    darker = np.clip((my / radius), 0, 1)
    lighter = np.clip((-my / radius), 0, 1)
    shaded = medal[..., :3].astype(np.float32)
    shaded[edge_band] = (shaded[edge_band] * (1 - 0.28 * darker[edge_band][:, None])
                         + 255 * 0.22 * lighter[edge_band][:, None])
    medal[..., :3] = np.clip(shaded, 0, 255).astype(np.uint8)
    image.alpha_composite(Image.fromarray(medal, "RGBA"))
    # THE ICON on the face, 56% of it across, in white over its soft shadow
    box = radius * 2 * 0.56
    ox, oy = left + across / 2 - box / 2, up + across / 2 - box / 2
    unit = box / 24.0
    width = max(2, int(round(STROKE * unit)))
    lines = icon_lines(icons().get(icon, ""))
    for colour_, shift in ((SHADOW, unit), (INK, 0.0)):
        layer = Image.new("RGBA", (big, big), (0, 0, 0, 0))
        pen = ImageDraw.Draw(layer)
        for points, closed in lines:
            placed = [(ox + px * unit, oy + py * unit + shift) for px, py in points]
            if closed:
                placed.append(placed[0])
            pen.line(placed, fill=colour_, width=width, joint="curve")
            for px, py in (placed[0], placed[-1]):                         # round ends
                pen.ellipse((px - width / 2, py - width / 2, px + width / 2, py + width / 2), fill=colour_)
        if shift:
            layer = layer.filter(ImageFilter.GaussianBlur(unit * 0.6))
        image.alpha_composite(layer)
    return image.convert("RGB").resize((int(size), int(size)), Image.LANCZOS)


__all__ = ["picture", "icons", "icon_lines", "path_lines", "CATEGORIES", "TIERS", "DEFAULTS"]
