"""Compact dropdown for the dashboard's short, fixed lists."""
import tkinter as tk

from desktop_typography import FONT


class SelectField(tk.Frame):
    def __init__(self, parent, variable, values, *, command=None, width=172, dark=False):
        super().__init__(parent, height=36, width=width, highlightthickness=1, bd=0)
        self.pack_propagate(False)
        self.variable = variable
        self.values = tuple(values)
        self.command = command
        self.disabled = False
        self.dark = dark
        self.popup = None
        self.panel_rows = []
        self.cursor = 0
        self.hover = False

        self.trigger = tk.Button(self, textvariable=variable, command=self.toggle, anchor="w",
                                 relief="flat", overrelief="flat", bd=0, highlightthickness=0,
                                 font=(FONT, 10), padx=10, pady=0, cursor="hand2", takefocus=True)
        self.trigger.pack(fill="both", expand=True, padx=(0, 24))
        self.chevron = tk.Canvas(self, width=24, height=22, highlightthickness=0, bd=0, cursor="hand2")
        self.chevron.place(relx=1, rely=.5, anchor="e")
        self.chevron.bind("<Button-1>", lambda _event: self.toggle())
        self.trigger.bind("<Down>", self.open_from_key)
        self.trigger.bind("<Up>", self.open_from_key)
        self.trigger.bind("<Return>", self.open_from_key)
        self.trigger.bind("<FocusIn>", lambda _event: self.paint())
        self.trigger.bind("<FocusOut>", lambda _event: self.paint())
        for target in (self.trigger, self.chevron):
            target.bind("<Enter>", lambda _event: self.set_hover(True))
            target.bind("<Leave>", lambda _event: self.set_hover(False))
        self.bind("<Unmap>", lambda _event: self.close(restore_focus=False))
        self.paint()

    def set_enabled(self, enabled):
        self.disabled = not enabled
        if self.disabled:
            self.close(restore_focus=False)
        self.paint()

    def set_hover(self, active):
        self.hover = active
        self.paint()

    def paint(self):
        active = bool(self.popup) or self.hover
        if self.dark:
            fill, ink = ("#343450" if active else "#292941"), "#f5f3ff"
            border, icon, muted = "#484862", "#c5c0e2", "#b1b3cb"
        else:
            fill, ink = ("#f4f1ff" if active else "#ffffff"), "#25243b"
            border, icon, muted = "#d7d9e8", "#625783", "#6b7087"
        if self.focus_get() == self.trigger or self.popup:
            border = "#795be4"
        self.configure(bg=fill, highlightbackground=border, highlightcolor=border)
        self.trigger.configure(bg=fill, fg=ink, activebackground=fill, activeforeground=ink,
                               disabledforeground=muted, cursor="" if self.disabled else "hand2",
                               state="disabled" if self.disabled else "normal")
        self.chevron.configure(bg=fill, cursor="" if self.disabled else "hand2")
        self.chevron.delete("all")
        coords = (7, 13, 11, 9, 15, 13) if self.popup else (7, 9, 11, 13, 15, 9)
        self.chevron.create_line(*coords, fill=icon, width=1.6, capstyle="round", joinstyle="round")

    def toggle(self):
        if self.popup:
            self.close()
        elif not self.disabled:
            self.open_menu()

    def open_from_key(self, _event):
        if not self.disabled and not self.popup:
            self.open_menu()
        return "break"

    def open_menu(self):
        if not self.values:
            return
        self.cursor = self.values.index(self.variable.get()) if self.variable.get() in self.values else 0
        popup = tk.Toplevel(self)
        self.popup = popup
        popup.withdraw()
        popup.overrideredirect(True)
        popup.transient(self.winfo_toplevel())
        popup.configure(bg="#d7d9e8", padx=1, pady=1)
        panel = tk.Frame(popup, bg="#ffffff", padx=4, pady=4)
        panel.pack(fill="both", expand=True)
        self.panel_rows = []
        for index, choice in enumerate(self.values):
            row = tk.Frame(panel, bg="#ffffff")
            row.pack(fill="x")
            marker = tk.Label(row, text="✓" if choice == self.variable.get() else " ",
                              font=(FONT, 10, "bold"), fg="#5d43bf", width=2, bd=0)
            marker.pack(side="left", padx=(4, 3), pady=6)
            title = tk.Label(row, text=choice, font=(FONT, 10), fg="#25243b", anchor="w", bd=0)
            title.pack(side="left", fill="x", expand=True, padx=(0, 9), pady=6)
            self.panel_rows.append((row, marker, title))
            for part in (row, marker, title):
                part.bind("<Enter>", lambda _event, i=index: self.highlight(i))
                part.bind("<ButtonRelease-1>", lambda _event, i=index: self.choose(i))
        self.highlight(self.cursor)
        popup.update_idletasks()
        width = max(self.winfo_width(), popup.winfo_reqwidth())
        height = popup.winfo_reqheight()
        x = self.winfo_rootx()
        y = self.winfo_rooty() + self.winfo_height() + 5
        if y + height > self.winfo_screenheight() - 42:
            y = self.winfo_rooty() - height - 5
        popup.geometry(f"{width}x{height}+{x}+{y}")
        popup.bind("<ButtonPress-1>", self.dismiss_outside)
        popup.bind("<Escape>", lambda _event: self.close())
        popup.bind("<Return>", lambda _event: self.choose(self.cursor))
        popup.bind("<space>", lambda _event: self.choose(self.cursor))
        popup.bind("<Up>", lambda _event: self.highlight(self.cursor - 1))
        popup.bind("<Down>", lambda _event: self.highlight(self.cursor + 1))
        popup.bind("<Home>", lambda _event: self.highlight(0))
        popup.bind("<End>", lambda _event: self.highlight(len(self.values) - 1))
        popup.bind("<Tab>", lambda _event: self.focus_next())
        popup.bind("<FocusOut>", self.focus_lost)
        popup.deiconify()
        popup.lift()
        popup.grab_set()
        popup.focus_force()
        self.paint()

    def highlight(self, index):
        self.cursor = max(0, min(index, len(self.panel_rows) - 1))
        for pos, (row, marker, title) in enumerate(self.panel_rows):
            color = "#eeebff" if pos == self.cursor else "#ffffff"
            row.configure(bg=color)
            marker.configure(bg=color)
            title.configure(bg=color)

    def choose(self, index):
        value = self.values[index]
        self.close()
        if value != self.variable.get():
            self.variable.set(value)
            if self.command:
                self.command()

    def dismiss_outside(self, event):
        popup = self.popup
        if popup and not (popup.winfo_rootx() <= event.x_root < popup.winfo_rootx() + popup.winfo_width()
                          and popup.winfo_rooty() <= event.y_root < popup.winfo_rooty() + popup.winfo_height()):
            self.close()
            return "break"

    def focus_lost(self, _event):
        self.after_idle(self.dismiss_if_unfocused)

    def dismiss_if_unfocused(self):
        if self.popup and self.focus_get() != self.popup:
            self.close(restore_focus=False)

    def focus_next(self):
        self.close(restore_focus=False)
        self.trigger.tk_focusNext().focus_set()
        return "break"

    def close(self, restore_focus=True):
        if not self.popup:
            return
        popup, self.popup = self.popup, None
        self.panel_rows = []
        if popup.grab_current() == popup:
            popup.grab_release()
        popup.destroy()
        if restore_focus and self.trigger.winfo_ismapped():
            self.trigger.focus_set()
        self.paint()

