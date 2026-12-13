"""Presentation for the native Windows vacancy dashboard."""

from collections import Counter
from datetime import datetime, timedelta
import tkinter as tk
from tkinter import font as tkfont, ttk

from desktop_select import SelectField
from desktop_sources import application_allowed
from desktop_space import SpaceCanvas, StarField
from desktop_typography import FONT
from workflow_store import load_settings
INK = "#e9f1ff"
MUTED = "#8ea6d3"
BG = "#050918"          # deep space behind panels
SURFACE = "#0a1330"     # solid glass panels
SURFACE_RAISED = "#0f1c45"
WHITE = "#ffffff"       # pure white: text on accent buttons
LINE = "#1c3a7a"
SIDEBAR = "#070e26"
SIDEBAR_MUTED = "#8ea6d3"
ACCENT = "#2b87ff"
ACCENT_DARK = "#7cc4ff"  # light cyan: accent text on dark panels
ACCENT_HOVER = "#59a6ff"
GLOW = "#35d0ff"
PURPLE_WASH = "#12307a"  # selected / highlighted rows
AMBER = "#ffd078"
AMBER_WASH = "#2b2210"
FOOTER = "#060b20"

JOB_STATES = {
    "Собрана": "Новая",
    "Прошла ИИ-фильтр": "Прошла отбор",
    "Исключена": "Исключена",
    "Отправка не подтверждена": "Не подтверждён",
    "Отклик подтверждён": "Отклик отправлен",
    "Требует внимания": "Требует внимания",
}
STATUS_COLORS = {
    "Собрана": "#9fb6e2",
    "Прошла ИИ-фильтр": "#6fc0ff",
    "Исключена": "#c39be0",
    "Отправка не подтверждена": AMBER,
    "Отклик подтверждён": "#4fe6b0",
    "Требует внимания": AMBER,
}
RUN_STATES = {"ok": "Завершён", "attention": "Требует внимания", "errors": "Ошибка",
              "interrupted": "Прерван", "unfinished": "Нет итога", "service": "Служебный"}
FIT_NAMES = {"match": "Подходят", "review": "Нужно проверить",
             "mismatch": "Не подходят", "unknown": "Без оценки"}
ATTENTION_PAGE = "Требуют внимания"
RUN_KINDS = {"applications": "Отклики", "search": "Поиск ссылок", "dry_run": "Поиск",
             "attention": "Проверка сайта", "service": "Запуск"}


def display_date(value):
    if not value:
        return "—"
    try:
        return datetime.fromisoformat(value).astimezone().strftime("%d.%m.%Y  %H:%M")
    except (ValueError, OverflowError, OSError):
        return "—"


def label(parent, text="", *, variable=None, bg=SURFACE, fg=INK, size=10, bold=False, **kwargs):
    return tk.Label(parent, text=text, textvariable=variable, bg=bg, fg=fg,
                    font=(FONT, size, "bold" if bold else "normal"), anchor="w", **kwargs)


def blend(first, second, amount):
    mixed = [round(int(first[i:i + 2], 16) * (1 - amount) + int(second[i:i + 2], 16) * amount)
             for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(mixed)


def card(parent):
    return tk.Frame(parent, bg=SURFACE, highlightthickness=1, highlightbackground=LINE,
                    highlightcolor=LINE)


def configure_styles(root):
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkTooltipFont"):
        tkfont.nametofont(name, root=root).configure(family=FONT, size=10)
    style = ttk.Style(root)
    style.theme_use("clam")
    for name, fill, hover, color, border in (
        ("Primary", ACCENT, ACCENT_HOVER, WHITE, "#6bb4ff"),
        ("Secondary", SURFACE_RAISED, "#17296a", INK, LINE),
        ("Alert", "#3a2d12", "#4d3b16", AMBER, "#8a6a2c"),
        ("Nav", SIDEBAR, "#0d1a45", SIDEBAR_MUTED, SIDEBAR),
        ("ActiveNav", "#10286a", "#15347f", WHITE, GLOW),
    ):
        style.configure(f"{name}.TButton", background=fill, foreground=color, bordercolor=border,
                        lightcolor=fill, darkcolor=fill, focuscolor=color, relief="flat",
                        font=(FONT, 10, "bold" if name in ("Primary", "ActiveNav", "Alert") else "normal"),
                        padding=(12, 8), anchor="w" if name in ("Nav", "ActiveNav") else "center")
        style.map(f"{name}.TButton", background=[("disabled", "#0c1534"), ("active", hover)],
                  foreground=[("disabled", "#566690")], bordercolor=[("active", GLOW)])
    style.configure("Dashboard.Treeview", background=SURFACE, fieldbackground=SURFACE, foreground=INK,
                    borderwidth=0, relief="flat", font=(FONT, 10), rowheight=36,
                    bordercolor=SURFACE, lightcolor=SURFACE, darkcolor=SURFACE)
    style.map("Dashboard.Treeview", background=[("selected", PURPLE_WASH)],
              foreground=[("selected", WHITE)])
    style.configure("Dashboard.Treeview.Heading", font=(FONT, 9, "bold"), padding=(8, 8),
                    background="#0d1a45", foreground="#9cc2ff", borderwidth=0, relief="flat")
    style.map("Dashboard.Treeview.Heading", background=[("active", "#14265f")])
    style.configure("Dashboard.TEntry", padding=(9, 7), fieldbackground=SURFACE_RAISED, foreground=INK,
                    insertcolor=GLOW, bordercolor=LINE, lightcolor=SURFACE_RAISED, darkcolor=SURFACE_RAISED)
    style.map("Dashboard.TEntry", bordercolor=[("focus", GLOW)])
    style.configure("TEntry", fieldbackground=SURFACE_RAISED, foreground=INK, insertcolor=GLOW,
                    bordercolor=LINE, lightcolor=SURFACE_RAISED, darkcolor=SURFACE_RAISED)
    style.configure("TSpinbox", fieldbackground=SURFACE_RAISED, foreground=INK, insertcolor=GLOW,
                    arrowcolor=ACCENT_DARK, background=SURFACE_RAISED, bordercolor=LINE,
                    lightcolor=SURFACE_RAISED, darkcolor=SURFACE_RAISED)
    style.configure("TCheckbutton", background=BG, foreground=INK, focuscolor=BG,
                    indicatorbackground=SURFACE_RAISED, indicatorforeground=GLOW)
    style.map("TCheckbutton", background=[("active", BG)], foreground=[("active", WHITE)],
              indicatorbackground=[("selected", ACCENT)])
    style.configure("TPanedwindow", background="#050918")
    style.configure("Sash", sashthickness=8, background="#050918", gripcount=0)
    for name in ("Dashboard.Vertical.TScrollbar", "Vertical.TScrollbar"):
        style.configure(name, background="#1d3772", troughcolor=SURFACE, bordercolor=SURFACE,
                        arrowsize=10, lightcolor="#1d3772", darkcolor="#1d3772", arrowcolor=ACCENT_DARK)
        style.map(name, background=[("active", "#2a4d9c")])


class DashboardView:
    def __init__(self, root, app):
        self.root = root
        self.app = app
        self.page = None
        self.jobs = []
        self.runs = []
        self.job_rows = {}
        self.run_rows = {}
        self.metrics = {}
        self.action_buttons = []
        self.status_filter = tk.StringVar(root, "Все статусы")
        self.search = tk.StringVar(root)
        self.fit_filter = tk.StringVar(root, "Любая оценка")
        configure_styles(root)
        self.sky = StarField(root)
        self.apply_settings()
        self.build()

    def build(self):
        self.root.configure(bg=BG)
        shell = SpaceCanvas(self.root, self.sky)
        shell.pack(fill="both", expand=True)
        sidebar = tk.Frame(shell, bg=SIDEBAR, width=200, padx=14, pady=20,
                           highlightthickness=1, highlightbackground=LINE)
        sidebar.pack(side="left", fill="y", padx=(16, 0), pady=16)
        sidebar.pack_propagate(False)
        branding = tk.Frame(sidebar, bg=SIDEBAR)
        branding.pack(fill="x", pady=(1, 28))
        logo = tk.Canvas(branding, width=40, height=40, bg=SIDEBAR, highlightthickness=0)
        logo.pack(side="left", padx=(0, 10))
        self.draw_planet(logo)
        label(branding, "Поиск работы", bg=SIDEBAR, fg=WHITE, size=12, bold=True).pack(side="left")
        self.nav = {}
        for name in ("Вакансии", ATTENTION_PAGE, "Запуски", "Статистика"):
            button = ttk.Button(sidebar, text=name, style="Nav.TButton",
                                command=lambda name=name: self.navigate(name))
            button.pack(fill="x", pady=(0, 4), ipady=2)
            self.nav[name] = button
        source_box = tk.Frame(sidebar, bg=SIDEBAR)
        source_box.pack(side="bottom", fill="x")
        tk.Frame(source_box, bg=LINE, height=1).pack(fill="x", pady=(0, 12))
        label(source_box, "Источник", bg=SIDEBAR, fg=SIDEBAR_MUTED, size=9).pack(anchor="w")
        sources = tuple(self.app.sources_by_name)
        self.selector = None
        if len(sources) > 1:
            self.selector = SelectField(source_box, self.app.source_name, sources, dark=True,
                                        command=self.app.change_source)
            self.selector.pack(fill="x", pady=(5, 1))
        else:
            label(source_box, sources[0], bg=SIDEBAR, fg=GLOW, size=11, bold=True).pack(fill="x", pady=(4, 1))
        self.action(source_box, "Настройки", self.app.settings, "ActiveNav").pack(fill="x", pady=(8, 1))

        main = SpaceCanvas(shell, self.sky)
        main.pack(side="left", fill="both", expand=True, padx=22, pady=16)
        self.header = SpaceCanvas(main, self.sky, height=62)
        self.header.pack(fill="x", pady=(0, 8))
        self.title_glow = self.header.create_text(2, 33, text="", anchor="w", fill="#1d57c9",
                                                  font=(FONT, 26, "bold"))
        self.title_text = self.header.create_text(0, 31, text="", anchor="w", fill=WHITE,
                                                  font=(FONT, 26, "bold"))
        self.header_buttons = []
        for text, command, style in (("Запустить отклики", lambda: self.app.start("run"), "Primary"),
                                     ("Только поиск", lambda: self.app.start("scan"), "Secondary"),
                                     ("Обновить", self.app.refresh, "Secondary")):
            button = self.action(self.header, text, command, style)
            window = self.header.create_window(0, 31, window=button, anchor="e")
            self.header_buttons.append((window, button))
        self.header.bind("<Configure>", self.layout_header, add="+")

        self.alert_box = tk.Frame(main, bg=AMBER_WASH, highlightthickness=1,
                                  highlightbackground="#8a6a2c", padx=12, pady=6)
        self.alert_action = self.action(self.alert_box, "Открыть вход", self.app.open_login, "Alert")
        self.alert_action.pack(side="right", padx=(10, 0))
        self.alert_text = label(self.alert_box, bg=AMBER_WASH, fg=AMBER, justify="left", wraplength=490)
        self.alert_text.pack(side="left", fill="x", expand=True)
        self.alert_box.bind("<Configure>", self.resize_alert)

        status_bar = tk.Frame(main, bg=FOOTER, padx=12, pady=5, highlightthickness=1,
                              highlightbackground=LINE)
        status_bar.pack(side="bottom", fill="x", pady=(10, 0))
        self.footer = label(status_bar, "Загрузка данных…", bg=FOOTER, fg=MUTED, size=9,
                            justify="left", wraplength=760)
        self.footer.pack(side="left", fill="x", expand=True)
        status_bar.bind("<Configure>", lambda event: self.footer.configure(wraplength=max(200, event.width - 30)))
        self.pages_container = SpaceCanvas(main, self.sky)
        self.pages_container.pack(fill="both", expand=True)
        self.pages = {name: SpaceCanvas(self.pages_container, self.sky)
                      for name in self.nav if name != ATTENTION_PAGE}
        self.pages[ATTENTION_PAGE] = self.pages["Вакансии"]
        self.build_jobs(self.pages["Вакансии"])
        self.build_runs(self.pages["Запуски"])
        self.build_stats(self.pages["Статистика"])

        self.navigate("Вакансии")
        self.root.bind("<F5>", lambda _event: self.app.refresh())
        self.root.bind("<Control-f>", self.focus_search)

    def draw_planet(self, canvas):
        """A small ringed planet; drawn from ovals so no image file is needed."""
        canvas.create_oval(8, 8, 32, 32, fill="#1f6fe0", outline="")
        canvas.create_oval(11, 10, 27, 24, fill="#3b98ff", outline="")
        canvas.create_oval(14, 11, 22, 17, fill="#9fd4ff", outline="")
        canvas.create_arc(1, 14, 39, 28, start=200, extent=140, style="arc", outline=GLOW, width=2)
        canvas.create_arc(1, 14, 39, 28, start=20, extent=140, style="arc", outline="#8fe3ff", width=2)

    def layout_header(self, event):
        x = event.width
        for window, button in self.header_buttons:
            self.header.coords(window, x, event.height // 2)
            x -= button.winfo_reqwidth() + 8
        self.header.coords(self.title_glow, 2, event.height // 2 + 2)
        self.header.coords(self.title_text, 0, event.height // 2)

    def apply_settings(self):
        try:
            self.sky.set_animated(load_settings().get("animated_background", True))
        except Exception:
            pass

    def action(self, parent, text, command, style="Secondary"):
        button = ttk.Button(parent, text=text, command=command, style=f"{style}.TButton")
        self.action_buttons.append(button)
        return button

    def navigate(self, page):
        if self.page:
            self.pages[self.page].pack_forget()
        self.page = page
        self.header.itemconfigure(self.title_text, text=page)
        self.header.itemconfigure(self.title_glow, text=page)
        self.pages[page].pack(fill="both", expand=True)
        if page == ATTENTION_PAGE:
            self.fit_row.pack(fill="x", before=self.jobs_count)
        else:
            self.fit_row.pack_forget()
        if self.pages[page] is self.pages["Вакансии"]:
            self.render_jobs()
        for name, button in self.nav.items():
            button.configure(style="ActiveNav.TButton" if name == page else "Nav.TButton")

    def focus_search(self, _event=None):
        self.navigate("Вакансии")
        self.search_entry.focus_set()
        self.search_entry.selection_range(0, "end")
        return "break"

    def resize_alert(self, event):
        self.alert_text.configure(wraplength=max(180, event.width - self.alert_action.winfo_reqwidth() - 42))

    def show_alert(self, message, button=None):
        self.alert_text.configure(text=message)
        if button:
            self.alert_action.configure(text=button)
            self.alert_action.pack(side="right", padx=(10, 0), before=self.alert_text)
        else:
            self.alert_action.pack_forget()
        if message:
            self.alert_box.pack(fill="x", pady=(0, 12), before=self.pages_container)
        else:
            self.alert_box.pack_forget()

    def set_busy(self, busy, login_ready, refresh_available=True):
        for button in self.action_buttons:
            button.configure(state="disabled" if busy else "normal")
        self.alert_action.configure(state="normal" if not busy or login_ready else "disabled")
        if self.selector:
            self.selector.set_enabled(not busy)
        self.busy = busy
        self.update_job_buttons()
        if not refresh_available:
            self.action_buttons[0].configure(state="disabled")

    def metric_row(self, parent, entries):
        row = SpaceCanvas(parent, self.sky)
        row.pack(fill="x", pady=(0, 12))
        accents = (GLOW, "#8f7bff", "#4fe6b0")
        for index, (key, name, caption) in enumerate(entries):
            tile = card(row)
            tile.grid(row=0, column=index, sticky="nsew", padx=(0, 10) if index < len(entries) - 1 else 0)
            row.columnconfigure(index, weight=1, uniform="tile")
            tk.Frame(tile, bg=accents[index % len(accents)], height=2).pack(fill="x")
            label(tile, name.upper(), fg=MUTED, size=8, bold=True).pack(fill="x", padx=14, pady=(9, 0))
            value = label(tile, "—", size=22, bold=True, fg=WHITE)
            value.pack(fill="x", padx=14)
            secondary = label(tile, caption, fg=MUTED, size=9)
            secondary.pack(fill="x", padx=14, pady=(0, 9))
            self.metrics[key] = (value, secondary)

    def metric_value(self, name, value, caption=None):
        title, secondary = self.metrics[name]
        title.configure(text=str(value))
        if caption is not None:
            secondary.configure(text=caption)

    def build_jobs(self, page):
        self.metric_row(page, (
            ("jobs", "Вакансии в базе", "Все сохранённые"),
            ("confirmed", "Отклики", "Подтверждены сайтом"),
            ("next_run", "Следующий запуск", "Планировщик Windows"),
        ))
        split = ttk.Panedwindow(page, orient="horizontal")
        split.pack(fill="both", expand=True)
        listing, detail = card(split), card(split)
        split.add(listing, weight=3)
        split.add(detail, weight=2)

        filters = tk.Frame(listing, bg=SURFACE, padx=10, pady=8)
        filters.pack(fill="x")
        label(filters, "Поиск", fg=MUTED, bold=True, size=9).pack(side="left", padx=(1, 8))
        self.search_entry = ttk.Entry(filters, textvariable=self.search, font=(FONT, 10), style="Dashboard.TEntry")
        self.search_entry.pack(side="left", fill="x", expand=True, padx=(0, 7))
        self.search_entry.bind("<Escape>", lambda _event: self.search.set(""))
        self.status_select = SelectField(filters, self.status_filter, ("Все статусы", *JOB_STATES.values()))
        self.status_select.pack(side="right")
        self.fit_row = tk.Frame(listing, bg=SURFACE, padx=10, pady=3)
        label(self.fit_row, "По резюме", fg=MUTED, size=9).pack(side="left", padx=(0, 7))
        self.fit_select = SelectField(self.fit_row, self.fit_filter, ("Любая оценка", *FIT_NAMES.values()))
        self.fit_select.pack(side="left")
        self.jobs_count = label(listing, "Поиск по названию, компании и описанию", fg=MUTED, size=9)
        self.jobs_count.pack(fill="x", padx=12, pady=(0, 5))
        table_host = tk.Frame(listing, bg=SURFACE)
        table_host.pack(fill="both", expand=True, padx=1, pady=(0, 1))
        self.job_table = self.tree(table_host, (
            ("title", "Вакансия", 245, True), ("company", "Компания", 105, True),
            ("status", "Статус", 143, False),
        ))
        for state, color in STATUS_COLORS.items():
            self.job_table.tag_configure(state, foreground=color)
        self.job_table.bind("<<TreeviewSelect>>", self.show_job)
        self.job_table.bind("<Return>", self.open_job)
        self.job_empty = label(table_host, "Загружаем вакансии…", fg=MUTED, size=11)
        self.job_empty.place(relx=.5, rely=.48, anchor="center")
        self.search.trace_add("write", self.render_jobs)
        self.status_filter.trace_add("write", self.render_jobs)
        self.fit_filter.trace_add("write", self.render_jobs)

        body = tk.Frame(detail, bg=SURFACE, padx=13, pady=12)
        body.pack(fill="both", expand=True)
        self.job_badge = label(body, "ВЫБЕРИТЕ ВАКАНСИЮ", fg=ACCENT_DARK, bg=PURPLE_WASH,
                               size=9, bold=True, padx=7, pady=3)
        self.job_badge.pack(anchor="w")
        self.job_title = label(body, "Описание вакансии", size=18, bold=True, justify="left", wraplength=300)
        self.job_title.pack(fill="x", pady=(7, 2))
        self.job_meta = label(body, fg=MUTED, justify="left", wraplength=300)
        self.job_meta.pack(fill="x")
        actions = tk.Frame(body, bg=SURFACE)
        actions.pack(fill="x", pady=(8, 6))
        tools = tk.Frame(body, bg=SURFACE)
        tools.pack(fill="x", pady=(0, 8))
        self.job_button = ttk.Button(actions, text="Открыть на сайте ↗", command=self.open_job,
                                     style="Secondary.TButton", state="disabled")
        self.job_button.configure(width=0)
        self.job_button.pack(side="left")
        self.review_button = self.action(actions, "Проверить", lambda: self.job_action("review"))
        self.review_button.configure(width=0)
        self.review_button.pack(side="left", padx=(5, 0))
        self.letter_button = ttk.Button(tools, text="Письмо", style="Secondary.TButton",
                                        command=lambda: self.job_action("letter"))
        self.letter_button.configure(width=0)
        self.letter_button.grid(row=0, column=0, sticky="w")
        self.practice_button = ttk.Button(tools, text="Тест", style="Secondary.TButton",
                                          command=lambda: self.job_action("practice"))
        self.practice_button.configure(width=0)
        self.practice_button.grid(row=0, column=1, padx=(5, 0), sticky="w")
        self.send_button = self.action(tools, "Откликнуться", lambda: self.job_action("apply"))
        self.send_button.configure(width=0)
        self.send_button.grid(row=0, column=2, padx=(5, 0), sticky="w")
        tools.bind("<Configure>", self.layout_job_tools)
        tk.Frame(body, bg=LINE, height=1).pack(fill="x")
        self.job_description = self.text_box(body)
        body.bind("<Configure>", lambda event: self.wrap_job_detail(event.width))

    def layout_job_tools(self, event):
        needed = sum(button.winfo_reqwidth() for button in
                     (self.letter_button, self.practice_button, self.send_button)) + 10
        if event.width < needed:
            self.send_button.grid_configure(row=1, column=0, columnspan=3, padx=0, pady=(4, 0))
        else:
            self.send_button.grid_configure(row=0, column=2, columnspan=1, padx=(5, 0), pady=0)

    def wrap_job_detail(self, width):
        for item in (self.job_title, self.job_meta):
            item.configure(wraplength=max(125, width - 27))

    def tree(self, parent, columns):
        tree = ttk.Treeview(parent, columns=[col[0] for col in columns], show="headings",
                            style="Dashboard.Treeview", selectmode="browse")
        for key, title, width, stretch in columns:
            tree.heading(key, text=title, anchor="w")
            tree.column(key, width=width, minwidth=64, anchor="w", stretch=stretch)
        bar = ttk.Scrollbar(parent, orient="vertical", command=tree.yview,
                            style="Dashboard.Vertical.TScrollbar")
        tree.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        tree.tag_configure("even", background="#0d1840")
        return tree

    def text_box(self, parent):
        section = tk.Frame(parent, bg=SURFACE)
        section.pack(fill="both", expand=True, pady=(8, 0))
        widget = tk.Text(section, bg=SURFACE, fg=INK, font=(FONT, 11), wrap="word",
                         relief="flat", borderwidth=0, highlightthickness=0, padx=14, pady=5,
                         insertbackground=GLOW, selectbackground="#1f4fb5", selectforeground=WHITE,
                         spacing1=2, spacing2=3, spacing3=5, width=12, height=5, state="disabled")
        bar = ttk.Scrollbar(section, orient="vertical", command=widget.yview,
                            style="Dashboard.Vertical.TScrollbar")
        widget.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        widget.pack(side="left", fill="both", expand=True)
        return widget

    def set_text(self, widget, text):
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")

    def build_runs(self, page):
        listing = card(page)
        listing.pack(fill="both", expand=True)
        actions = tk.Frame(listing, bg=SURFACE, padx=13, pady=10)
        actions.pack(fill="x")
        label(actions, "Журнал обработки", size=13, bold=True).pack(side="left")
        self.action(actions, "Войти в источник", lambda: self.app.start("login")).pack(side="right")
        self.action(actions, "Отбор без отправки", lambda: self.app.start("review")).pack(side="right", padx=6)
        table_host = tk.Frame(listing, bg=SURFACE)
        table_host.pack(fill="both", expand=True, padx=1, pady=1)
        self.run_table = self.tree(table_host, (
            ("when", "Время запуска", 165, True), ("kind", "Действие", 115, True),
            ("status", "Результат", 145, True), ("found", "Найдено", 86, False),
            ("sent", "Отправлено", 100, False),
        ))
        self.run_table.bind("<<TreeviewSelect>>", self.show_run)
        detail = card(page)
        detail.pack(fill="x", pady=(10, 0), ipady=8)
        label(detail, "Итог запуска", size=12, bold=True).pack(fill="x", padx=13)
        self.run_detail = self.text_box(detail)
        self.set_text(self.run_detail, "В журнале пока нет запусков.")

    def build_stats(self, page):
        self.metric_row(page, (
            ("stat_total", "Вакансии в базе", "Уникальные записи"),
            ("stat_confirmed", "Отклики", "Подтверждены сайтом"),
            ("stat_runs", "Запуски", "Записаны в журнал"),
        ))
        overview = card(page)
        overview.pack(fill="x")
        header = tk.Frame(overview, bg=SURFACE, padx=14, pady=12)
        header.pack(fill="x")
        label(header, "Вакансии по статусам", size=14, bold=True).pack(side="left")
        self.action(header, "Подробный отчёт ↗", lambda: self.app.start("report")).pack(side="right")
        self.bars = {}
        for state, name in JOB_STATES.items():
            row = tk.Frame(overview, bg=SURFACE)
            row.pack(fill="x", padx=15, pady=(0, 10))
            label(row, name, width=20, fg=MUTED).pack(side="left")
            value = label(row, "0", width=5, bold=True)
            value.pack(side="right", padx=(10, 0))
            track = tk.Frame(row, bg="#13224f", height=9)
            track.pack(side="left", fill="x", expand=True, padx=8)
            bar = tk.Frame(track, bg=STATUS_COLORS[state])
            self.bars[state] = (bar, value)

        weekly = card(page)
        weekly.pack(fill="both", expand=True, pady=(10, 0))
        label(weekly, "Отправки за последние 7 дней", size=13, bold=True).pack(fill="x", padx=14, pady=(10, 2))
        self.weekly_chart = tk.Canvas(weekly, bg=SURFACE, highlightthickness=0, height=132)
        self.weekly_chart.pack(fill="both", expand=True, padx=14, pady=(0, 6))
        self.weekly_chart.bind("<Configure>", lambda _event: self.draw_weekly_chart())

    def draw_weekly_chart(self):
        chart = self.weekly_chart
        chart.delete("all")
        width, height = chart.winfo_width(), chart.winfo_height()
        if width < 100 or height < 45:
            return
        today = datetime.now().date()
        dates = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
        counts = Counter()
        for run in self.runs:
            started_at = run.get("started_at")
            if not started_at:
                continue
            try:
                date = datetime.fromisoformat(started_at).astimezone().date()
            except (ValueError, OverflowError, OSError):
                continue
            if date >= dates[0]:
                counts[date] += run.get("summary", {}).get("sent", 0)
        max_day = max(1, *(counts[date] for date in dates))
        baseline = height - 23
        chart.create_line(0, baseline, width, baseline, fill=LINE)
        for index, date in enumerate(dates):
            x = width * (index + .5) / len(dates)
            bar_width = min(30, width / 22)
            amount = counts[date]
            bar_height = max(3, (baseline - 20) * amount / max_day)
            if amount:
                steps = 12
                for step in range(steps):  # vertical gradient from deep blue to cyan
                    top = baseline - bar_height + bar_height * step / steps
                    chart.create_rectangle(x - bar_width, top, x + bar_width,
                                           top + bar_height / steps + 1, outline="",
                                           fill=blend("#35d0ff", "#1f5fe0", step / (steps - 1)))
            else:
                chart.create_rectangle(x - bar_width, baseline - 3, x + bar_width, baseline,
                                       fill=LINE, outline="")
            chart.create_text(x, baseline - bar_height - 9, text=str(amount),
                              fill=WHITE if amount else "#566690",
                              font=(FONT, 9, "bold"))
            chart.create_text(x, baseline + 11, text=date.strftime("%d.%m"), fill=MUTED, font=(FONT, 9))

    def set_data(self, jobs, runs, schedule):
        if jobs != self.jobs:
            self.jobs = jobs
            self.render_jobs()
        if runs != self.runs:
            self.runs = runs
            self.render_runs()
        self.draw_weekly_chart()
        total = len(jobs)
        confirmed = sum(job["applied"] for job in jobs)
        for name, value in (("jobs", total), ("confirmed", confirmed), ("stat_total", total),
                            ("stat_confirmed", confirmed), ("stat_runs", len(runs))):
            self.metric_value(name, value)
        self.update_schedule(schedule or {})
        counts = Counter(job["status"] for job in jobs)
        for state, (bar, value) in self.bars.items():
            count = counts[state]
            value.configure(text=str(count))
            if count and total:
                bar.place(relx=0, rely=0, relwidth=count / total, relheight=1)
            else:
                bar.place_forget()

    def update_schedule(self, schedule):
        if not schedule.get("exists"):
            self.metric_value("next_run", "—", schedule.get("note") or "Расписание не настроено")
        elif not schedule.get("this_project"):
            self.metric_value("next_run", "—", "Задача из другой папки")
        elif schedule.get("state") == "Disabled":
            self.metric_value("next_run", "Выкл.", "Расписание отключено")
        else:
            date, _, time = display_date(schedule.get("next_run")).partition("  ")
            self.metric_value("next_run", time or "—", date if time else "Планировщик Windows")

    def render_jobs(self, *_args):
        selected = self.selected(self.job_table, self.job_rows)
        query = self.search.get().casefold().strip()
        status = self.status_filter.get()
        self.job_table.delete(*self.job_table.get_children())
        self.job_rows = {}
        match_iid = None
        is_queue = self.page == ATTENTION_PAGE
        visible = self.jobs
        if is_queue:
            ranking = {fit: n for n, fit in enumerate(("match", "review", "unknown", "mismatch"))}
            visible = sorted((job for job in self.jobs if job.get("attention")),
                             key=lambda job: ranking.get(job.get("fit"), 2))
        for job in visible:
            if is_queue and self.fit_filter.get() not in ("Любая оценка", FIT_NAMES.get(job.get("fit", "unknown"))):
                continue
            state = job["status"]
            name = JOB_STATES.get(state, state)
            if status != "Все статусы" and name != status:
                continue
            if query and not any(query in job[field].casefold() for field in ("title", "company", "description")):
                continue
            tags = (state, "even") if len(self.job_rows) % 2 else (state,)
            iid = self.job_table.insert("", "end", values=(job["title"], job["company"], name), tags=tags)
            self.job_rows[iid] = job
            if selected and job["url"] == selected["url"]:
                match_iid = iid
        self.jobs_count.configure(text=f"Показано {len(self.job_rows)} из {len(visible)}")
        if self.job_rows:
            self.job_empty.place_forget()
            self.select_row(self.job_table, match_iid or next(iter(self.job_rows)))
        else:
            no_match = "Нет вакансий для проверки" if is_queue and not visible else (
                "Ничего не найдено" if self.jobs else "Нет сохранённых вакансий")
            self.job_empty.configure(text=no_match)
            self.job_empty.place(relx=.5, rely=.48, anchor="center")
        self.show_job()

    def render_runs(self):
        selected = self.selected(self.run_table, self.run_rows)
        self.run_table.delete(*self.run_table.get_children())
        self.run_rows = {}
        match_iid = None
        for index, run in enumerate(self.runs):
            summary = run.get("summary", {})
            iid = self.run_table.insert("", "end", values=(
                display_date(run.get("started_at")), RUN_KINDS.get(run.get("kind"), "Запуск"),
                RUN_STATES.get(run.get("status"), "—"), summary.get("found", 0), summary.get("sent", 0),
            ), tags=("even",) if index % 2 else ())
            self.run_rows[iid] = run
            if selected and run["id"] == selected["id"]:
                match_iid = iid
        if self.run_rows:
            self.select_row(self.run_table, match_iid or next(iter(self.run_rows)))
        self.show_run()

    def select_row(self, table, iid):
        table.selection_set(iid)
        table.focus(iid)
        table.see(iid)

    def selected(self, table, rows):
        selected = table.selection()
        return rows.get(selected[0]) if selected else None

    def show_run(self, _event=None):
        run = self.selected(self.run_table, self.run_rows)
        if not run:
            self.set_text(self.run_detail, "В журнале пока нет запусков.")
            return
        summary = run.get("summary", {})
        lines = [f"Найдено {summary.get('found', 0)}   ·   Новых {summary.get('new', 0)}   ·   "
                 f"Исключено {summary.get('excluded', 0)}   ·   Отправлено {summary.get('sent', 0)}   ·   "
                 f"Требуют внимания {summary.get('manual', 0)}"]
        lines.append(f"Уже были отклики: {summary.get('already_applied', 0)}   ·   "
                     f"Сбоев обработки: {sum(summary.get(key, 0) for key in ('failed', 'ai_failed', 'search_failed'))}")
        if "attempts" in summary:
            cap = f" из {summary['cap']}" if "cap" in summary else ""
            lines.append(f"Прошли отбор: {summary['eligible']}   ·   Использовано попыток: {summary['attempts']}{cap}")
        lines.extend(run.get("errors") or [])
        self.set_text(self.run_detail, "\n\n".join(lines))

    def show_job(self, _event=None):
        job = self.selected(self.job_table, self.job_rows)
        self.update_job_buttons()
        if not job:
            self.job_badge.configure(text="ВАКАНСИЯ", fg=ACCENT_DARK)
            self.job_title.configure(text="Описание вакансии")
            self.job_meta.configure(text="")
            self.job_button.configure(state="disabled")
            self.set_text(self.job_description, "Выберите вакансию в списке.")
            return
        status = job["status"]
        self.job_badge.configure(text=JOB_STATES.get(status, status), fg=STATUS_COLORS.get(status, MUTED))
        self.job_title.configure(text=job["title"])
        fit = FIT_NAMES.get(job.get("fit", "unknown"))
        self.job_meta.configure(text=f"{job['company']}  ·  {self.app.source.name}  ·  {fit}")
        self.job_button.configure(state="normal" if self.app.source.vacancy_url(job["url"]) else "disabled")
        self.set_text(self.job_description, "\n\n".join(filter(None, (job["reason"], job["description"]))))

    def update_job_buttons(self):
        job = self.selected(self.job_table, self.job_rows)
        ready = bool(job and not getattr(self, "busy", False))
        self.review_button.configure(state="normal" if ready else "disabled")
        self.send_button.configure(state="normal" if ready and application_allowed(job) else "disabled")
        self.letter_button.configure(state="normal" if job else "disabled")
        self.practice_button.configure(state="normal" if job else "disabled")

    def job_action(self, action):
        if job := self.selected(self.job_table, self.job_rows):
            if action == "review":
                self.app.start("review", job["url"])
            elif action == "apply":
                self.app.apply_one(job)
            elif action == "letter":
                self.app.open_letter(job)
            elif action == "practice":
                self.app.open_practice(job)

    def open_job(self, _event=None):
        if job := self.selected(self.job_table, self.job_rows):
            self.app.open_vacancy(job["url"])

