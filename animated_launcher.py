"""Illustrated and abstract animated launchers. Python standard library only."""

import argparse
import math
import os
from pathlib import Path
import queue
import random
import signal
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

import config
from animated_scenes import BACKGROUNDS, draw_scene


THEMES = {
    "jade": {
        "name": "Нефритовая луна", "en": "JADE MOON", "symbol": "月",
        "subtitle": "Тихая вода. Точный удар.",
        "bg": "#07151c", "panel": "#0d2029", "card": "#132e35",
        "accent": "#7df4d0", "secondary": "#d9bd83", "ink": "#edf9f5",
        "muted": "#93aaa9", "sky": "#0c303a", "mountain": "#173f43",
        "dark": "#06191d", "glow": "#326b67", "particle": "#96f8db",
    },
    "phoenix": {
        "name": "Алый феникс", "en": "CRIMSON PHOENIX", "symbol": "焰",
        "subtitle": "Искра становится легендой.",
        "bg": "#1b101a", "panel": "#281722", "card": "#3a222c",
        "accent": "#ffb173", "secondary": "#ff7085", "ink": "#fff2e8",
        "muted": "#c5a39e", "sky": "#512735", "mountain": "#572635",
        "dark": "#23121f", "glow": "#925147", "particle": "#ffd19b",
    },
    "storm": {
        "name": "Грозовой клинок", "en": "STORM BLADE", "symbol": "雷",
        "subtitle": "Поймай мгновение молнии.",
        "bg": "#100f25", "panel": "#1c1935", "card": "#272347",
        "accent": "#bba6ff", "secondary": "#76e8ff", "ink": "#f3efff",
        "muted": "#aaa4c5", "sky": "#25244e", "mountain": "#333262",
        "dark": "#12162f", "glow": "#5d5995", "particle": "#b7eaff",
    },
    "rgb": {
        "name": "RGB-калейдоскоп", "en": "CHROMATIC INFINITY", "symbol": "∞",
        "subtitle": "Цвет. Симметрия. Бесконечное движение.",
        "bg": "#080c19", "panel": "#10192a", "card": "#1b2941",
        "accent": "#75f9df", "secondary": "#ff85d8", "ink": "#f0f6ff",
        "muted": "#9baac7", "sky": "#151132", "glow": "#3c3b75",
    },
    "aurora": {
        "name": "Полярное сияние", "en": "AURORA FLOW", "symbol": "≈",
        "subtitle": "Световые ленты в медленном танце.",
        "bg": "#07151c", "panel": "#0d242d", "card": "#153a42",
        "accent": "#8bf5d5", "secondary": "#cba6ff", "ink": "#effffb",
        "muted": "#a0b9bb", "sky": "#071b29", "glow": "#30626d",
    },
    "cosmos": {
        "name": "Космос", "en": "DEEP SPACE OBSERVATORY", "symbol": "✧",
        "subtitle": "Своя орбита среди тысяч звёзд.",
        "bg": "#090c1c", "panel": "#111b30", "card": "#1d2944",
        "accent": "#adc5ff", "secondary": "#efabff", "ink": "#f3f5ff",
        "muted": "#a0aeca", "sky": "#14132e", "glow": "#3b4b75",
    },
}


def build_arguments(action, mode_id, ai_enabled=True):
    """Keep every skin on exactly the same bot entry point and CLI options."""
    if mode_id not in config.MODES:
        raise ValueError("Неизвестный режим")
    options = {
        "apply": [], "dry-run": ["--dry-run", "--max-vacancies", "3"],
        "search": ["--search-only"], "login": ["--login"],
    }
    if action not in options:
        raise ValueError("Неизвестное действие")
    args = ["--mode", mode_id, *options[action]]
    if not ai_enabled:
        args.append("--no-ai")
    return args


def blend(first, second, amount):
    a = tuple(int(first[i:i + 2], 16) for i in (1, 3, 5))
    b = tuple(int(second[i:i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(x + (y - x) * amount):02x}" for x, y in zip(a, b))


def run_worker(argv):
    # CREATE_NEW_PROCESS_GROUP permits a Windows break without stopping the UI.
    # main.py already handles KeyboardInterrupt and closes Playwright in finally.
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, signal.default_int_handler)
    import main
    return main.main(argv)


class AnimatedLauncher:
    def __init__(self, root, theme):
        self.root, self.theme_id, self.colors = root, theme, THEMES[theme]
        self.abstract = theme in ("rgb", "aurora", "cosmos")
        self.process = None
        self.waiting_input = False
        self.output_tail = ""
        self.events = queue.Queue()
        self.paused = False
        self.motion_time = 0.0
        self.previous_tick = time.perf_counter()
        self.last_strike = -4.1
        self.strike_number = 0
        self.last_frame = -1
        self.frames = []
        self.frame_sources = []
        self.sprite_scale = None
        self.background_source = None
        self.background_image = None
        self.background_scale = None
        self.scene_size = (0, 0)
        self.mode_ids = list(config.MODES)
        self.action_buttons = []
        self.random = random.Random(28)
        self.particles = [(self.random.random(), self.random.random(),
                           self.random.uniform(0.2, 1), self.random.random()) for _ in range(42)]
        self.ai_enabled = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value="Готово к новому поиску")
        root.title(f"{self.colors['name']} · Work.ua")
        width = min(1280, root.winfo_screenwidth() - 60)
        height = min(850, root.winfo_screenheight() - 90)
        self.compact = height < 930
        root.geometry(f"{width}x{height}+{max(0, (root.winfo_screenwidth()-width)//2)}+30")
        root.minsize(min(1120, width), min(740, height))
        root.configure(bg=self.colors["bg"])
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.configure_styles()
        self.build_ui()
        if not self.abstract:
            self.load_frames()
        self.load_background()
        self.update_mode()
        root.bind("<space>", self.space_strike)
        root.after(0, self.dark_titlebar)
        root.after(40, self.tick)
        root.after(60, self.poll_process)

    def configure_styles(self):
        c = self.colors
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("Fantasy.TCombobox", fieldbackground=c["card"], background=c["card"],
                        foreground=c["ink"], bordercolor=c["glow"], arrowcolor=c["accent"],
                        lightcolor=c["card"], darkcolor=c["card"], padding=8)
        style.map("Fantasy.TCombobox", fieldbackground=[("readonly", c["card"])],
                  foreground=[("readonly", c["ink"]), ("disabled", c["muted"])],
                  selectbackground=[("readonly", c["card"])],
                  selectforeground=[("readonly", c["ink"])])
        self.root.option_add("*TCombobox*Listbox.background", c["panel"])
        self.root.option_add("*TCombobox*Listbox.foreground", c["ink"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", c["glow"])
        self.root.option_add("*TCombobox*Listbox.font", "{Segoe UI} 11")

    def label(self, parent, text, size=11, color=None, **options):
        return tk.Label(parent, text=text, bg=parent.cget("bg"), fg=color or self.colors["ink"],
                        font=("Segoe UI", size), **options)

    def button(self, parent, text, command, primary=False, **options):
        c = self.colors
        button = tk.Button(parent, text=text, command=command, font=("Segoe UI", 11, "bold"),
                           bg=c["accent"] if primary else c["card"],
                           fg=c["bg"] if primary else c["ink"],
                           activebackground=c["secondary"] if primary else c["glow"],
                           activeforeground=c["bg"] if primary else c["ink"],
                           disabledforeground=c["muted"], relief="flat", bd=0,
                           cursor="hand2", padx=15, pady=7 if self.compact else 10, **options)
        return button

    def build_ui(self):
        c = self.colors
        top = tk.Frame(self.root, bg=c["bg"], padx=28, pady=12 if self.compact else 18)
        top.grid(row=0, column=0, sticky="ew")
        brand = "S P E C T R U M   S T U D I O" if self.abstract else "S W O R D   &   S C R O L L"
        self.label(top, brand, 10, c["accent"]).pack(side="left")
        self.label(top, "WORK.UA  /  ЛИЧНЫЙ ПАВИЛЬОН", 9, c["muted"]).pack(side="right")
        body = tk.Frame(self.root, bg=c["bg"])
        body.grid(row=1, column=0, sticky="nsew", padx=24)
        body.columnconfigure(0, weight=1)
        body.columnconfigure(1, weight=0, minsize=380)
        body.rowconfigure(0, weight=1)
        stage = tk.Frame(body, bg=c["bg"])
        stage.grid(row=0, column=0, sticky="nsew", padx=(0, 22))
        self.canvas = tk.Canvas(stage, bg=c["sky"], highlightthickness=1,
                                highlightbackground=c["glow"], cursor="hand2")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", self.resize_scene)
        self.canvas.bind("<Button-1>", lambda event: self.strike())
        controls = tk.Frame(stage, bg=c["bg"], pady=10)
        controls.pack(fill="x")
        self.hit_button = self.button(controls, "Импульс  ·  Space" if self.abstract else "Удар  ·  Space", self.strike)
        self.hit_button.pack(side="left")
        self.pause_button = self.button(controls, "Ⅱ  Пауза", self.toggle_pause)
        self.pause_button.pack(side="left", padx=9)
        self.label(controls, "Нажми на сцену" if self.abstract else "Нажми на героиню", 9, c["muted"]).pack(side="right")

        panel = tk.Frame(body, bg=c["panel"], padx=22, pady=12, width=388)
        panel.grid(row=0, column=1, sticky="nsew", pady=(0, 10))
        self.label(panel, "01  /  СВИТОК ПОИСКА", 9, c["secondary"]).pack(anchor="w")
        self.label(panel, "Выбери свой путь", 18 if self.compact else 20).pack(anchor="w", pady=(3, 8))
        self.mode_picker = ttk.Combobox(panel, state="readonly", style="Fantasy.TCombobox",
                                      font=("Segoe UI", 11), width=28,
                                      values=[config.MODES[key]["name"] for key in self.mode_ids])
        self.mode_picker.current(self.mode_ids.index(config.DEFAULT_MODE))
        self.mode_picker.pack(fill="x")
        self.mode_picker.bind("<<ComboboxSelected>>", lambda event: self.update_mode())
        self.mode_details = self.label(panel, "", 10, c["muted"], justify="left", anchor="w",
                                       wraplength=320)
        self.mode_details.pack(fill="x", pady=(8, 4))
        self.ai_check = tk.Checkbutton(panel, text="ИИ-фильтрация", variable=self.ai_enabled,
                                      bg=c["panel"], fg=c["ink"], activebackground=c["panel"],
                                      activeforeground=c["accent"], selectcolor=c["card"],
                                      font=("Segoe UI", 11), cursor="hand2", anchor="w")
        self.ai_check.pack(fill="x", pady=(0, 4))
        self.ai_note = self.label(panel, "", 9, c["muted"], wraplength=320, justify="left", anchor="w")
        self.ai_note.pack(fill="x", pady=(0, 8))
        tk.Frame(panel, bg=c["glow"], height=1).pack(fill="x", pady=(0, 8))
        self.label(panel, "02  /  НАЧНИ ПУТЕШЕСТВИЕ", 9, c["secondary"]).pack(anchor="w", pady=(0, 7))
        for action, title, primary in (
            ("apply", "Отправлять отклики   →", True),
            ("dry-run", "Проверить 3 вакансии", False),
            ("search", "Собрать ссылки", False),
            ("login", "Авторизация", False),
        ):
            button = self.button(panel, title, lambda chosen=action: self.start(chosen), primary)
            button.configure(pady=5)
            button.pack(fill="x", pady=(0, 5))
            self.action_buttons.append(button)
        self.label(panel, "Проверка и сбор ссылок не отправляют отклики.", 9, c["muted"],
                   wraplength=320, justify="left").pack(anchor="w", pady=(0, 5))
        limit = min(config.HARD_MAX_APPLICATIONS_PER_RUN,
                    config.MAX_APPLICATIONS_PER_RUN or config.HARD_MAX_APPLICATIONS_PER_RUN)
        self.label(panel, f"Лимит попыток: {limit}",
                   9, c["secondary"]).pack(anchor="w", pady=(5, 0))

        log_box = tk.Frame(self.root, bg=c["panel"], padx=15, pady=10)
        log_box.grid(row=2, column=0, sticky="ew", padx=24, pady=(5, 17))
        log_header = tk.Frame(log_box, bg=c["panel"])
        log_header.pack(fill="x", pady=(0, 7))
        self.label(log_header, "ЖУРНАЛ ПУТЕШЕСТВИЯ", 9, c["secondary"]).pack(side="left")
        tk.Label(log_header, textvariable=self.status, bg=c["panel"], fg=c["accent"],
                 font=("Segoe UI", 9)).pack(side="right")
        text_row = tk.Frame(log_box, bg=c["panel"])
        text_row.pack(fill="x")
        self.log = tk.Text(text_row, height=3 if self.compact else 5, bg=c["bg"], fg=c["muted"],
                           insertbackground=c["accent"], relief="flat", bd=0,
                           font=("Cascadia Mono", 10), wrap="word", padx=10, pady=7)
        self.log.pack(side="left", fill="x", expand=True)
        scroll = ttk.Scrollbar(text_row, orient="vertical", command=self.log.yview)
        scroll.pack(side="right", fill="y")
        self.log.configure(yscrollcommand=scroll.set, state="disabled")
        self.log.tag_configure("notice", foreground=c["accent"])
        self.log.tag_configure("error", foreground="#ff8998")
        self.append_log("Выбери режим и действие. Во время работы журнал покажет следующие шаги.\n", "notice")
        input_row = tk.Frame(log_box, bg=c["panel"])
        input_row.pack(fill="x", pady=(7, 0))
        self.manual_entry = tk.Entry(input_row, bg=c["card"], fg=c["ink"], relief="flat",
                                      disabledbackground=c["card"], disabledforeground=c["muted"],
                                      insertbackground=c["accent"], font=("Segoe UI", 10))
        self.manual_entry.pack(side="left", fill="x", expand=True, ipady=7)
        self.manual_entry.bind("<Return>", lambda event: self.send_enter())
        self.enter_button = self.button(input_row, "Отправить Enter", self.send_enter)
        self.enter_button.configure(pady=6)
        self.enter_button.pack(side="left", padx=8)
        self.stop_button = self.button(input_row, "Остановить процесс", self.stop)
        self.stop_button.configure(pady=6, state="disabled")
        self.stop_button.pack(side="left")
        self.enter_button.configure(state="disabled")
        self.manual_entry.configure(state="disabled")

    def load_frames(self):
        asset = config.BASE_DIR / "assets" / "launchers" / f"{self.theme_id}.png"
        if not asset.exists():
            self.append_log(f"Иллюстрация не найдена: {asset.name}. Проверь папку assets/launchers.\n", "error")
            return
        try:
            source = tk.PhotoImage(file=str(asset), master=self.root)
            width, height = source.width() // 4, source.height() // 2
            for index in range(8):
                frame = tk.PhotoImage(width=width, height=height, master=self.root)
                x, y = index % 4 * width, index // 4 * height
                frame.tk.call(frame, "copy", source, "-from", x, y, x + width, y + height)
                self.frame_sources.append(frame)
        except tk.TclError as error:
            self.append_log(f"Не удалось открыть иллюстрацию: {error}\n", "error")

    def load_background(self):
        asset = config.BASE_DIR / "assets" / "launchers" / f"{self.theme_id}-background.png"
        if asset.exists():
            try:
                self.background_source = tk.PhotoImage(file=str(asset), master=self.root)
            except tk.TclError:
                pass  # The gradient is a complete fallback for missing/invalid artwork.

    def dark_titlebar(self):
        if os.name != "nt":
            return
        try:
            import ctypes
            from ctypes import wintypes
            user32, dwm = ctypes.windll.user32, ctypes.windll.dwmapi
            user32.GetParent.argtypes = [wintypes.HWND]
            user32.GetParent.restype = wintypes.HWND
            handle = user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            dwm.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD,
                                                 ctypes.c_void_p, wintypes.DWORD]
            dark = ctypes.c_int(1)
            dwm.DwmSetWindowAttribute(handle, 20, ctypes.byref(dark), ctypes.sizeof(dark))
            color = self.colors["bg"]
            caption = ctypes.c_uint(sum(int(color[i:i+2], 16) << shift
                                        for i, shift in ((1, 0), (3, 8), (5, 16))))
            dwm.DwmSetWindowAttribute(handle, 35, ctypes.byref(caption), ctypes.sizeof(caption))
        except (AttributeError, OSError, tk.TclError):
            pass  # Older Windows versions keep their normal native title bar.

    def fit_frames(self):
        if not self.frame_sources:
            return
        width, height = self.scene_size
        source = self.frame_sources[0]
        target = min(1.5, width*.75/source.width(), max(90, height-165)/source.height())
        choices = [(n/d, n, d) for n in range(1, 6) for d in range(1, 9) if n/d <= target]
        _, numerator, denominator = max(choices, default=(1/8, 1, 8), key=lambda item: (item[0], -item[1]))
        ratio = numerator, denominator
        if ratio != self.sprite_scale:
            self.sprite_scale = ratio
            self.frames = []
            for source in self.frame_sources:
                frame = source.zoom(numerator) if numerator != 1 else source
                self.frames.append(frame.subsample(denominator) if denominator != 1 else frame)

    def resize_scene(self, event):
        if (event.width, event.height) != self.scene_size:
            self.scene_size = event.width, event.height
            self.fit_frames()
            self.draw_background()
            self.draw_motion()

    def draw_background(self):
        canvas, c = self.canvas, self.colors
        width, height = self.scene_size
        canvas.delete("all")
        if self.abstract:
            canvas.create_rectangle(0, 0, width, height, fill=BACKGROUNDS[self.theme_id], outline="")
        else:
            for y in range(0, height, 5):
                canvas.create_rectangle(0, y, width, y + 5, fill=blend(c["sky"], c["bg"], y / max(1, height)), outline="")
        if self.background_source is not None:
            source = self.background_source
            target = max(width/source.width(), height/source.height())
            options = [(n/d, n, d) for n in range(1, 4) for d in range(1, 9) if n/d >= target]
            _, numerator, denominator = min(options, default=(3, 3, 1), key=lambda item: (item[0], item[1]))
            ratio = numerator, denominator
            if ratio != self.background_scale:
                self.background_scale = ratio
                scaled = source.zoom(numerator) if numerator != 1 else source
                self.background_image = scaled.subsample(denominator) if denominator != 1 else scaled
            canvas.create_image(width/2, height/2, image=self.background_image, anchor="center")
        # The paintings leave the upper left quiet; text shadows keep it legible.
        canvas.create_text(29, 54, anchor="nw", text=c["name"], fill=c["bg"], font=("Segoe UI", 28, "bold"))
        canvas.create_text(29, 30, anchor="nw", text=c["en"], fill=c["accent"], font=("Segoe UI", 9, "bold"))
        canvas.create_text(27, 52, anchor="nw", text=c["name"], fill=c["ink"], font=("Segoe UI", 28, "bold"))
        canvas.create_text(29, 96, anchor="nw", text=c["subtitle"], fill=c["muted"], font=("Segoe UI", 11))
        canvas.create_text(width-25, 33, anchor="ne", text=c["symbol"], fill=c["glow"], font=("Microsoft YaHei UI", 42))
        canvas.create_rectangle(0, height-47, width, height, fill=c["bg"], outline="")
        canvas.create_line(29, height-47, width-29, height-47, fill=c["glow"], width=1)
        canvas.create_text(29, height-29, anchor="w", text="01 — СОБЕРИ     02 — ПРОВЕРЬ     03 — ОТКЛИКНИСЬ",
                           fill=c["muted"], font=("Segoe UI", 9))
        canvas.create_text(width-27, height-29, anchor="e", text="✦", fill=c["accent"], font=("Segoe UI", 15))
        self.hero_item = canvas.create_image(width*.50, height*.58, anchor="center", tags="hero")

    def draw_motion(self):
        canvas, c, t = self.canvas, self.colors, self.motion_time
        width, height = self.scene_size
        if width < 10 or height < 10:
            return
        canvas.delete("motion")
        age = t - self.last_strike
        if self.abstract:
            draw_scene(canvas, self.theme_id, width, height, t, max(0, 1-age/1.8))
            return
        attacking = 0 <= age < 1.02
        frame_number = min(7, int(age / .12)) if attacking else 0
        x = width*.50 + (math.sin(age*math.pi) * 12 if attacking else 0)
        hero_height = self.frames[0].height() if self.frames else 280
        y = min(height*.61, height-53-hero_height/2) + math.sin(t*1.9)*3
        if self.frames:
            canvas.itemconfigure(self.hero_item, image=self.frames[frame_number])
            canvas.coords(self.hero_item, x, y)
        else:
            canvas.create_text(x, y, text="✦", fill=c["accent"], font=("Segoe UI", 150), tags="motion")
        # Drifting petals / embers / rain shards; the three styles move differently.
        for index, (px, py, speed, phase) in enumerate(self.particles):
            xx = (px*width + math.sin(t*.3 + phase*6)*26 + t*speed*5) % width
            yy = (py*height - t*speed*13) % height
            color = c["particle"] if index % 4 == 0 else c["glow"]
            if self.theme_id == "jade":
                canvas.create_oval(xx, yy, xx+3+speed*3, yy+2, fill=color, outline="", tags="motion")
            elif self.theme_id == "phoenix":
                canvas.create_line(xx, yy, xx+2, yy+5*speed, fill=color, width=2, tags="motion")
            else:
                canvas.create_line(xx, yy, xx-4, yy+9, fill=color, width=1, tags="motion")
        # A luminous, expanding sword arc follows the impact, never flashes white.
        if attacking and .27 < age < .87:
            progress = (age-.27)/.6
            radius = 104 + progress*105
            trail_y = y + 80
            canvas.create_arc(x-radius*1.25, trail_y-radius*.46,
                              x+radius*1.25, trail_y+radius*.46,
                              start=15-progress*65, extent=155, style="arc",
                              outline=c["accent"], width=1.5, tags="motion")
            for i in range(16):
                angle = (i/16*math.pi*1.7) + .4
                distance = progress * 150 + 45
                sx, sy = x+math.cos(angle)*distance, trail_y+math.sin(angle)*distance*.6
                canvas.create_line(sx, sy, sx+math.cos(angle)*8, sy+math.sin(angle)*8,
                                   fill=c["secondary"], width=2, tags="motion")
        elif self.theme_id == "storm":
            for i in range(3):
                angle = t*.30+i*math.tau/3
                xx, yy = x+math.cos(angle)*167, y+math.sin(angle)*103
                canvas.create_polygon(xx, yy-5, xx+3, yy, xx, yy+5, xx-3, yy,
                                      fill=c["secondary"], outline="", tags="motion")

    def tick(self):
        now = time.perf_counter()
        if not self.paused:
            self.motion_time += min(.1, now-self.previous_tick)
            if self.motion_time-self.last_strike >= 5.5:
                self.strike()
            if self.root.state() != "iconic":
                self.draw_motion()
        self.previous_tick = now
        self.root.after(33, self.tick)

    def strike(self):
        if self.motion_time-self.last_strike < .95:
            return
        self.last_strike = self.motion_time
        self.strike_number += 1
        if self.paused:
            self.toggle_pause()

    def space_strike(self, event):
        if isinstance(self.root.focus_get(), (tk.Entry, ttk.Combobox, tk.Text, tk.Button, tk.Checkbutton)):
            return
        self.strike()
        return "break"

    def toggle_pause(self):
        self.paused = not self.paused
        self.pause_button.configure(text="▷  Продолжить" if self.paused else "Ⅱ  Пауза")

    def mode_id(self):
        return self.mode_ids[self.mode_picker.current()]

    def update_mode(self):
        mode = config.MODES[self.mode_id()]
        self.mode_details.configure(text="Поиск: " + " · ".join(mode["queries"]) + "\n" +
                                   "Города: " + " · ".join(mode.get("cities", config.DEFAULT_CITIES)))
        has_prompt = bool((mode.get("ai_prompt") or "").strip())
        self.ai_enabled.set(has_prompt)
        self.ai_check.configure(state="normal" if has_prompt and not self.process else "disabled")
        self.ai_note.configure(text=f"Модель: {config.AI_MODEL}" if has_prompt else "В этом режиме нет ИИ-промпта.")

    def append_log(self, text, tag=None):
        self.log.configure(state="normal")
        self.log.insert("end", text, tag or ())
        # Keep a long-running session responsive without losing recent context.
        if int(self.log.index("end-1c").split(".")[0]) > 4000:
            self.log.delete("1.0", "1000.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def set_running(self, running):
        for button in self.action_buttons:
            button.configure(state="disabled" if running else "normal")
        self.mode_picker.configure(state="disabled" if running else "readonly")
        has_prompt = bool((config.MODES[self.mode_id()].get("ai_prompt") or "").strip())
        self.ai_check.configure(state="normal" if has_prompt and not running else "disabled")
        self.stop_button.configure(state="normal" if running else "disabled")
        self.enter_button.configure(state="normal" if running and self.waiting_input else "disabled")
        self.manual_entry.configure(state="normal" if running and self.waiting_input else "disabled")

    def start(self, action):
        if self.process is not None:
            return
        args = build_arguments(action, self.mode_id(), self.ai_enabled.get())
        command = [sys.executable, "-X", "utf8", "-u", str(Path(__file__).resolve()), "--worker", *args]
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        try:
            process = subprocess.Popen(command, cwd=str(config.BASE_DIR), stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                       text=True, encoding="utf-8", errors="replace", bufsize=1,
                                       creationflags=flags)
        except OSError as error:
            messagebox.showerror("Не удалось запустить", str(error), parent=self.root)
            return
        self.process = process
        self.waiting_input = False
        self.output_tail = ""
        self.set_running(True)
        self.status.set("Выполняется · журнал обновляется")
        titles = {"apply": "Отправка откликов", "dry-run": "Проверка 3 вакансий",
                  "search": "Сбор ссылок", "login": "Ручная авторизация"}
        self.append_log(f"\n──────── {titles[action]} · {config.MODES[self.mode_id()]['name']} ────────\n", "notice")
        self.append_log("Если скрипт просит Enter: выполни действие в браузере и нажми «Отправить Enter».\n", "notice")

        def read_output():
            try:
                # input() prompts have no newline; read them as they arrive.
                while True:
                    text = process.stdout.read(1)
                    if not text:
                        break
                    self.events.put(("text", text))
            finally:
                self.events.put(("exit", process.wait()))
        threading.Thread(target=read_output, daemon=True).start()

    def poll_process(self):
        chunks = []
        exit_code = None
        for _ in range(16000):
            try:
                kind, content = self.events.get_nowait()
            except queue.Empty:
                break
            if kind == "text":
                chunks.append(content)
            else:
                exit_code = content
        if chunks:
            output = "".join(chunks)
            self.append_log(output)
            self.output_tail = (self.output_tail + output)[-800:]
            if "Press Enter to continue (Ctrl+C to stop): " in self.output_tail:
                self.waiting_input = True
                self.enter_button.configure(state="normal")
                self.manual_entry.configure(state="normal")
                self.status.set("Нужно действие в браузере · затем Enter")
                self.output_tail = ""
        if exit_code is not None:
            if self.process is not None:
                for stream in (self.process.stdin, self.process.stdout):
                    if stream:
                        stream.close()
            self.process = None
            self.waiting_input = False
            self.set_running(False)
            self.status.set("Готово" if exit_code == 0 else f"Процесс завершён · код {exit_code}")
            self.append_log(f"\nПроцесс завершён. Код: {exit_code}\n", "notice" if exit_code == 0 else "error")
        self.root.after(60, self.poll_process)

    def send_enter(self):
        if self.process is None or not self.waiting_input:
            return
        try:
            self.process.stdin.write(self.manual_entry.get() + "\n")
            self.process.stdin.flush()
            self.manual_entry.delete(0, "end")
            self.waiting_input = False
            self.enter_button.configure(state="disabled")
            self.manual_entry.configure(state="disabled")
            self.status.set("Выполняется · журнал обновляется")
            self.append_log("\n[Enter отправлен]\n", "notice")
        except (BrokenPipeError, OSError, ValueError):
            self.append_log("Процесс уже завершён; ввод не отправлен.\n", "error")

    def stop(self):
        if self.process is None or self.process.poll() is not None:
            return
        try:
            self.process.send_signal(signal.CTRL_BREAK_EVENT if os.name == "nt" else signal.SIGINT)
            self.status.set("Остановка · закрываем браузер")
            self.stop_button.configure(state="disabled")
        except OSError as error:
            self.append_log(f"Остановить процесс не удалось: {error}\n", "error")

    def close(self):
        if self.process is not None and self.process.poll() is None:
            if not messagebox.askyesno("Скрипт ещё работает", "Остановить скрипт и закрыть окно?",
                                        parent=self.root):
                return
            self.stop()
            self.root.after(100, self.close_after_worker)
            return
        self.root.destroy()

    def close_after_worker(self):
        if self.process is not None and self.process.poll() is None:
            self.root.after(100, self.close_after_worker)
        else:
            self.root.destroy()


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "--worker":
        return run_worker(argv[1:])
    parser = argparse.ArgumentParser(description="Animated Work.ua launcher")
    parser.add_argument("--theme", choices=THEMES, default="jade")
    parser.add_argument("--preview-seconds", type=float, help="close the idle preview after this many seconds")
    args = parser.parse_args(argv)
    root = tk.Tk()
    window = AnimatedLauncher(root, args.theme)
    if args.preview_seconds is not None:
        def close_idle_preview():
            if window.process is None:
                root.destroy()
            else:
                root.after(1000, close_idle_preview)
        root.after(max(100, round(args.preview_seconds*1000)), close_idle_preview)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
