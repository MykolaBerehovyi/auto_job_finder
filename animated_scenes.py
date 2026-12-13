"""Smooth procedural Canvas scenes; no assets, network or extra dependencies.

Only items tagged ``abstract_motion`` belong to this module. ``pulse`` is an
optional intensity from 1 (the start of a click) down to 0 (no click effect).
"""
import colorsys
import math
import random


TAG = "abstract_motion"
TAU = math.tau
BACKGROUNDS = {"rgb": "#090d1c", "aurora": "#06141c", "cosmos": "#0b0d20"}
_random = random.Random(1408)
_STARS = tuple((_random.random(), _random.random(), _random.random(),
                _random.random() * TAU) for _ in range(66))


def _blend(first, second, amount):
    amount = max(0.0, min(1.0, amount))
    return "#" + "".join(
        f"{round(int(first[i:i + 2], 16) * (1 - amount) + int(second[i:i + 2], 16) * amount):02x}"
        for i in (1, 3, 5)
    )


def _hue(hue, saturation=0.68, value=1.0):
    return "#" + "".join(f"{round(channel * 255):02x}"
                           for channel in colorsys.hsv_to_rgb(hue % 1, saturation, value))


def _line(canvas, points, color, width=1, **options):
    return canvas.create_line(*points, fill=color, width=width, smooth=True,
                              splinesteps=12, capstyle="round", joinstyle="round",
                              tags=TAG, **options)


def _oval(canvas, x, y, radius, color, **options):
    return canvas.create_oval(x-radius, y-radius, x+radius, y+radius,
                              fill=color, outline="", tags=TAG, **options)


def _field(canvas, width, top, bottom, t, theme, count=36):
    background = BACKGROUNDS[theme]
    for x, y, size, phase in _STARS[:count]:
        px = 17 + x * (width - 34)
        py = top + 8 + y * max(1, bottom-top-16)
        # Deliberately slow and shallow breathing; the stars never blink off.
        glow = 0.28 + size * 0.31 + math.sin(t * 0.35 + phase) * 0.08
        color = _blend(background, "#bcdfff", glow)
        _oval(canvas, px, py, 0.65 + size * 0.8, color)


def _ring_points(cx, cy, radius, squash=1.0, tilt=0.0, phase=0.0, count=64):
    points = []
    ct, st = math.cos(tilt), math.sin(tilt)
    for index in range(count + 1):
        angle = TAU * index / count + phase
        x, y = radius * math.cos(angle), radius * squash * math.sin(angle)
        points.extend((cx + x*ct - y*st, cy + x*st + y*ct))
    return points


def _rgb(canvas, width, top, bottom, t):
    bg = BACKGROUNDS["rgb"]
    cx, cy = width * 0.5, (top + bottom) * 0.5
    radius = min(width * 0.405, (bottom-top) * 0.455)
    _field(canvas, width, top, bottom, t, "rgb", 30)
    # Soft concentric light establishes depth beneath the fine filigree.
    for layer in range(13, 0, -1):
        size = radius * (0.14 + layer * 0.059)
        _oval(canvas, cx, cy, size, _blend(bg, "#363360", (14-layer)*0.012))
    for layer, (petals, scale, rotation) in enumerate(((12, 1.0, 1), (8, .73, -1))):
        turning = rotation * t * 0.075 + layer * 0.15
        for petal in range(petals):
            angle = TAU * petal / petals + turning
            points = []
            for point in range(33):
                u = TAU * point / 32
                distance = radius * scale * (0.12 + 0.86 * math.sin(u / 2)**1.45)
                bend = angle + math.sin(u) * (0.18 + layer * .04)
                bend += .12 * math.sin(u/2) * math.sin(t*.23 + layer)
                points.extend((cx + distance*math.cos(bend), cy + distance*math.sin(bend)))
            color = _hue(petal / petals + t * .022 + layer * .18, .60)
            _line(canvas, points, _blend(bg, color, .13), 9)
            _line(canvas, points, _blend(bg, color, .34), 3.7)
            _line(canvas, points, _blend(color, "#ffffff", .10), 1.25)
    # Counter-rotating crystal star inside the lotus.
    points = []
    for point in range(25):
        angle = point * TAU / 24 - t * .12
        length = radius * (.30 if point % 2 == 0 else .15)
        points.extend((cx + length*math.cos(angle), cy + length*math.sin(angle)))
    _line(canvas, points, "#8075cb", 1.1)
    _line(canvas, _ring_points(cx, cy, radius*.10), "#bfaefa", 1)
    for petal in range(12):
        angle = petal * TAU / 12 + t*.045
        x, y = cx + radius*1.04*math.cos(angle), cy + radius*1.04*math.sin(angle)
        color = _hue(petal / 12 + t*.022, .50)
        _oval(canvas, x, y, 4, _blend(bg, color, .24))
        _oval(canvas, x, y, 1.5, color)
    for size, strength in ((13, .13), (7, .3), (2.7, .9)):
        _oval(canvas, cx, cy, size, _blend(bg, "#e8d7ff", strength))


def _aurora(canvas, width, top, bottom, t):
    bg = BACKGROUNDS["aurora"]
    height = bottom - top
    _field(canvas, width, top, bottom, t, "aurora", 35)
    # Each flowing band is painted as smooth, nested translucent-looking
    # contours. Colour varies continuously across the width of the ribbons.
    for ribbon in range(5):
        center = top + height*(.25 + ribbon*.105)
        amplitude = height*(.115 + .012*math.sin(ribbon))
        color = _hue(.43 + ribbon*.062 + .025*math.sin(t*.10), .69, .91)
        for layer in range(10, -1, -1):
            points = []
            for index in range(39):
                u = index / 38
                x = width*(.025+.95*u)
                envelope = math.sin(math.pi*u)**.7
                wave = math.sin(u*TAU*1.04+t*.22+ribbon*.49)
                wave += .28*math.sin(u*TAU*2.05-t*.13+ribbon*.72)
                y = center + amplitude*wave*envelope
                y += height * .0068 * layer * envelope
                points.extend((x, max(top+7, min(bottom-12, y))))
            strength = .09 + (1-layer/11)**2*.62
            _line(canvas, points, _blend(bg, color, strength), 1.2 + layer*.60)
        # A fine crest makes the transparent folds readable against the sky.
        _line(canvas, points, _blend(color, "#daffef", .30), .8)
    # A calm, much darker reflection anchors the flowing upper ribbons.
    horizon = top + height*.80
    for row in range(12):
        points = []
        for index in range(23):
            u = index/22
            x = width*(.07+.86*u)
            y = horizon+row*height*.012 + math.sin(u*TAU*2.3+t*.23+row*.4)*height*.004
            points.extend((x, min(bottom-6, y)))
        color = _blend(bg, _hue(.47+row*.014), .08*(1-row/13))
        _line(canvas, points, color, 1)
    # Slowly drifting motes follow the wind rather than moving at random.
    for index in range(13):
        u = (index/13+t*.011) % 1
        x = width*(.06+.88*u)
        y = top+height*(.35+.20*math.sin(u*TAU+index*.9+t*.12))
        color = _hue(.42+index*.019, .4)
        _oval(canvas, x, y, 3.2, _blend(bg, color, .13))
        _oval(canvas, x, y, .9, _blend(bg, color, .68))


def _cosmos(canvas, width, top, bottom, t):
    bg = BACKGROUNDS["cosmos"]
    height = bottom-top
    cx, cy = width*.49, top+height*.52
    radius = min(width*.41, height*.66)
    tilt = -.31 + math.sin(t*.035)*.08
    ct, st = math.cos(tilt), math.sin(tilt)
    _field(canvas, width, top, bottom, t, "cosmos", 66)
    # Flattened logarithmic spiral bands create a galaxy rather than circles.
    for arm in range(4):
        color = ("#6464f6", "#ec7abd", "#59d0e9", "#a192ff")[arm]
        for haze in range(8, -1, -1):
            points = []
            for index in range(58):
                u = .035+index/57*.965
                angle = arm*TAU/4 + u*TAU*1.15 + t*.055
                angle += haze*.013
                r = radius*u
                x, y = r*math.cos(angle), r*.42*math.sin(angle)
                points.extend((cx+x*ct-y*st, cy+x*st+y*ct))
            color_strength = .075+(1-haze/9)**3*.39
            _line(canvas, points, _blend(bg, color, color_strength), 1.1+haze*2.8)
    for scale in (.70, 1.03, 1.22):
        points = _ring_points(cx, cy, radius*scale, .36, tilt)
        _line(canvas, points, _blend(bg, "#88a3da", .14), .8)
    # A softly graded stellar core, constructed entirely from vector ellipses.
    for layer in range(18, 0, -1):
        rx = radius*(.012+layer*.011)
        ry = rx*.57
        color = _blend(bg, "#c1acff", (1-layer/19)**2*.85)
        canvas.create_oval(cx-rx, cy-ry, cx+rx, cy+ry,
                           fill=color, outline="", tags=TAG)
    _oval(canvas, cx, cy, 2, "#f6edff")
    # Planet and ring travel along an inclined orbit, with a smooth lit edge.
    angle = t*.07+.45
    dx, dy = radius*1.03*math.cos(angle), radius*.36*1.03*math.sin(angle)
    px, py = cx+dx*ct-dy*st, cy+dx*st+dy*ct
    planet_radius = max(7, min(16, height*.045))
    _line(canvas, _ring_points(px, py, planet_radius*1.7, .32, -.4), "#8e81b5", 1.2)
    for layer in range(10, 0, -1):
        size = planet_radius*layer/10
        color = _blend("#242246", "#b3bdf9", (1-layer/11)*.82)
        _oval(canvas, px-planet_radius*(1-layer/10)*.27,
              py-planet_radius*(1-layer/10)*.27, size, color)


def draw_scene(canvas, theme, width, height, t, pulse=0.0):
    """Redraw one animated scene without touching another owner's Canvas items."""
    if theme not in BACKGROUNDS:
        raise ValueError(f"Unknown animated scene: {theme}")
    canvas.delete(TAG)
    if width < 60 or height < 200:
        return
    top, bottom = 125.0, float(height)-50
    {"rgb": _rgb, "aurora": _aurora, "cosmos": _cosmos}[theme](
        canvas, float(width), top, bottom, max(0.0, float(t))
    )
    pulse = max(0.0, min(1.0, pulse))
    if pulse > 0:
        radius = min(width*.40, (bottom-top)*.44) * (1-pulse*.85)
        cx, cy = width*.5, (top+bottom)*.5
        for offset, strength in ((0, .70), (5, .18)):
            color = _blend(BACKGROUNDS[theme], "#c9ebff", pulse*strength)
            _line(canvas, _ring_points(cx, cy, radius+offset), color, 1+offset*.6)
    # Coordinates stay below the heading and above the caption. Keep these
    # items above the launcher's opaque background image/gradient.
