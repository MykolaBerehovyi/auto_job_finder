"""Animated night-sky backdrop for the desktop app: nebula, parallax stars, meteors.

One StarField owns the sky in window coordinates. Every SpaceCanvas registers
with it and draws the part of the sky that lies behind that widget, so stars
continue seamlessly behind and between the solid panels. Layers move with the
pointer at different speeds (parallax) plus a slow idle drift. Everything is
plain Tk: no extra dependencies, and no work while the window is minimised.
"""
import math
import os
import random
import tkinter as tk

SKY = "#040714"
FRAME_MS = 40  # 25 frames per second
# (pointer parallax in px, idle drift in px) per depth layer: far, middle, near.
LAYERS = ((3.0, 2.5), (9.0, 5.0), (21.0, 9.0))
MARGIN = 40  # stars are kept this far outside a canvas so shifted layers never show a gap
NEBULA = (  # x, y as fractions of the screen, radius fraction, (r, g, b) at the core
    (0.16, 0.22, 0.34, (16, 58, 140)),
    (0.82, 0.18, 0.30, (62, 28, 120)),
    (0.55, 0.78, 0.40, (6, 64, 110)),
    (0.95, 0.88, 0.28, (80, 24, 96)),
)


def reduced_motion():
    return os.environ.get("WORKUA_REDUCE_MOTION", "").strip().lower() in ("1", "true", "yes")


def make_stars(width, height, seed=11):
    """Deterministic stars as (x, y, layer, size, bright, dim, sparkle)."""
    rng = random.Random(seed)
    palette = (
        ("#ffffff", "#8ea3d6"), ("#d8ecff", "#7894cc"), ("#9fdcff", "#5a92cf"), ("#efe3ff", "#8f7bc0"),
    )
    stars = []
    for layer, (count, sizes) in enumerate(((330, (1, 2)), (120, (2,)), (34, (2, 3)))):
        count = int(count * max(0.6, width * height / (1600 * 1000)))
        for _ in range(count):
            bright, dim = rng.choice(palette)
            stars.append((rng.uniform(-MARGIN, width + MARGIN), rng.uniform(-MARGIN, height + MARGIN),
                          layer, rng.choice(sizes), bright, dim, layer == 2 and rng.random() < 0.35))
    return stars


def nebula_image(master, width, height, scale=6):
    """Soft colour clouds. Generated at low resolution and enlarged, so it costs a few tens of ms."""
    small_w, small_h = max(8, width // scale), max(8, height // scale)
    image = tk.PhotoImage(master=master, width=small_w, height=small_h)
    base = (4, 7, 20)
    blobs = [(fx * small_w, fy * small_h, (fr * small_w) ** 2, color) for fx, fy, fr, color in NEBULA]
    ratio = small_w / small_h
    for y in range(small_h):
        row = []
        for x in range(small_w):
            red, green, blue = base
            for cx, cy, radius_sq, (cr, cg, cb) in blobs:
                weight = math.exp(-(((x - cx) ** 2) + ((y - cy) * ratio) ** 2) / radius_sq)
                red += cr * weight
                green += cg * weight
                blue += cb * weight
            row.append("#%02x%02x%02x" % (min(255, int(red)), min(255, int(green)), min(255, int(blue))))
        image.put("{" + " ".join(row) + "}", to=(0, y))
    return image.zoom(scale, scale)


class StarField:
    def __init__(self, root, animated=True):
        self.root = root
        self.canvases = []
        self.animated = animated and not reduced_motion()
        width, height = max(1280, root.winfo_screenwidth()), max(800, root.winfo_screenheight())
        self.width, self.height = width, height
        self.stars = make_stars(width, height)
        self.nebula = None
        self.pointer = (0.0, 0.0)  # -1..1 from the window centre
        self.current = [[0.0, 0.0] for _ in LAYERS]
        self.tick_count = 0
        self.meteor = None
        self.next_meteor = 140
        self.rng = random.Random()
        self.job = None
        root.bind("<Motion>", self.on_motion, add="+")
        root.bind("<Destroy>", self.on_destroy, add="+")
        root.after(30, self.build_nebula)
        self.set_animated(self.animated)

    def build_nebula(self):
        try:
            self.nebula = nebula_image(self.root, self.width, self.height)
        except tk.TclError:
            return
        for canvas in self.canvases:
            canvas.schedule_redraw(0)

    def register(self, canvas):
        self.canvases.append(canvas)

    def unregister(self, canvas):
        if canvas in self.canvases:
            self.canvases.remove(canvas)

    def on_destroy(self, event):
        if event.widget is self.root:
            self.set_animated(False)

    def on_motion(self, event):
        width, height = max(1, self.root.winfo_width()), max(1, self.root.winfo_height())
        self.pointer = (max(-1.0, min(1.0, (event.x_root - self.root.winfo_rootx()) / width * 2 - 1)),
                        max(-1.0, min(1.0, (event.y_root - self.root.winfo_rooty()) / height * 2 - 1)))

    def set_animated(self, enabled):
        self.animated = bool(enabled) and not reduced_motion()
        if self.job:
            try:
                self.root.after_cancel(self.job)
            except tk.TclError:
                pass
            self.job = None
        if self.animated:
            self.job = self.root.after(FRAME_MS, self.tick)
        else:
            self.apply_offsets([[0.0, 0.0]] * len(LAYERS))

    def target(self):
        seconds = self.tick_count * FRAME_MS / 1000
        result = []
        for index, (pointer, drift) in enumerate(LAYERS):
            phase = seconds / (22 + index * 7) * math.tau
            result.append([-self.pointer[0] * pointer + math.sin(phase) * drift,
                           -self.pointer[1] * pointer + math.cos(phase * 0.8 + index) * drift * 0.6])
        return result

    def apply_offsets(self, offsets):
        self.current = [list(offset) for offset in offsets]
        for canvas in self.canvases:
            canvas.set_offsets(self.current)

    def tick(self):
        self.job = None
        try:
            if self.root.state() != "iconic" and self.root.winfo_viewable():
                self.tick_count += 1
                goals = self.target()
                for layer, goal in enumerate(goals):  # ease toward the pointer for smooth motion
                    for axis in (0, 1):
                        self.current[layer][axis] += (goal[axis] - self.current[layer][axis]) * 0.14
                self.apply_offsets(self.current)
                self.twinkle()
                self.fly_meteor()
        except tk.TclError:
            return
        if self.animated:
            self.job = self.root.after(FRAME_MS, self.tick)

    def twinkle(self):
        if self.tick_count % 2:
            return
        for _ in range(3):
            index = self.rng.randrange(len(self.stars))
            if self.stars[index][2] == 0:
                continue
            bright = self.rng.random() < 0.5
            for canvas in self.canvases:
                canvas.paint_star(index, bright)

    def fly_meteor(self):
        if self.meteor is None:
            self.next_meteor -= 1
            if self.next_meteor > 0:
                return
            start_x = self.rng.uniform(0.25, 1.0) * self.width * 0.8
            speed = self.rng.uniform(26, 34)
            self.meteor = {"x": start_x, "y": self.rng.uniform(0, 0.25) * self.height,
                           "dx": -speed, "dy": speed * 0.62, "life": 26}
            for canvas in self.canvases:
                canvas.start_meteor(self.meteor)
            return
        meteor = self.meteor
        meteor["x"] += meteor["dx"]
        meteor["y"] += meteor["dy"]
        meteor["life"] -= 1
        for canvas in self.canvases:
            canvas.move_meteor(meteor)
        if meteor["life"] <= 0:
            self.meteor = None
            self.next_meteor = self.rng.randint(300, 600)  # every 12-24 seconds
            for canvas in self.canvases:
                canvas.end_meteor()


class SpaceCanvas(tk.Canvas):
    """A canvas that shows the part of the shared sky behind itself; children are packed onto it."""

    def __init__(self, parent, field, **options):
        options.setdefault("bg", SKY)
        options.setdefault("highlightthickness", 0)
        options.setdefault("bd", 0)
        super().__init__(parent, **options)
        self.field = field
        self.items = {}
        self.applied = [[0.0, 0.0] for _ in LAYERS]
        self.origin = (0, 0)
        self.redraw_job = None
        field.register(self)
        self.bind("<Configure>", lambda _event: self.schedule_redraw(), add="+")
        self.bind("<Map>", lambda _event: self.schedule_redraw(), add="+")
        self.bind("<Destroy>", lambda _event: field.unregister(self), add="+")

    def schedule_redraw(self, delay=50):
        if self.redraw_job:
            self.after_cancel(self.redraw_job)
        self.redraw_job = self.after(delay, self.redraw)

    def redraw(self):
        self.redraw_job = None
        if not self.winfo_exists() or not self.winfo_ismapped():
            return
        root = self.winfo_toplevel()
        ox, oy = self.winfo_rootx() - root.winfo_rootx(), self.winfo_rooty() - root.winfo_rooty()
        self.origin = (ox, oy)
        width, height = self.winfo_width(), self.winfo_height()
        self.delete("sky")
        self.items = {}
        if self.field.nebula is not None:
            self.create_image(-ox - MARGIN, -oy - MARGIN, image=self.field.nebula, anchor="nw",
                              tags=("sky", "L0"))
            self.tag_lower("sky")
        for index, (x, y, layer, size, bright, dim, sparkle) in enumerate(self.field.stars):
            px, py = x - ox, y - oy
            if not (-MARGIN <= px <= width + MARGIN and -MARGIN <= py <= height + MARGIN):
                continue
            tags = ("sky", f"L{layer}")
            if sparkle:
                arm = size + 3
                ids = (self.create_line(px - arm, py, px + arm, py, fill=bright, tags=tags),
                       self.create_line(px, py - arm, px, py + arm, fill=bright, tags=tags),
                       self.create_rectangle(px - 1, py - 1, px + 1, py + 1, fill="#ffffff", outline="", tags=tags))
                self.items[index] = ids
            else:
                self.items[index] = (self.create_rectangle(px, py, px + size, py + size, fill=bright,
                                                           outline="", tags=tags),)
        # Panels packed onto this canvas stay above the sky; keep the sky at the bottom.
        self.tag_lower("sky")
        self.applied = [[0.0, 0.0] for _ in LAYERS]
        self.set_offsets(self.field.current)

    def set_offsets(self, offsets):
        for layer, (x, y) in enumerate(offsets):
            dx, dy = x - self.applied[layer][0], y - self.applied[layer][1]
            if abs(dx) > 0.05 or abs(dy) > 0.05:
                self.move(f"L{layer}", dx, dy)
                self.applied[layer] = [x, y]

    def paint_star(self, index, bright):
        ids = self.items.get(index)
        if ids:
            _, _, _, _, bright_color, dim_color, _ = self.field.stars[index]
            self.itemconfigure(ids[0], fill=bright_color if bright else dim_color)

    def start_meteor(self, meteor):
        ox, oy = self.origin
        x, y = meteor["x"] - ox, meteor["y"] - oy
        self.delete("meteor")
        length = 4  # tail length in frames of travel; the head is the brightest segment
        colors = ("#ffffff", "#bfe3ff", "#6fb4ff", "#2f6fd8", "#16346e")
        for step, color in enumerate(colors):
            near, far = length * step / len(colors), length * (step + 1) / len(colors)
            self.create_line(x - meteor["dx"] * near, y - meteor["dy"] * near,
                             x - meteor["dx"] * far, y - meteor["dy"] * far,
                             fill=color, width=max(1, 3 - step // 2), capstyle="round", tags=("meteor",))
        self.tag_raise("meteor", "sky")

    def move_meteor(self, meteor):
        self.move("meteor", meteor["dx"], meteor["dy"])

    def end_meteor(self):
        self.delete("meteor")
