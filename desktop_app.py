"""Controller for the native Windows vacancy dashboard."""

from collections import deque
import queue
import threading
import tkinter as tk
from tkinter import messagebox
import webbrowser

from desktop_sources import application_allowed, available_sources
from desktop_view import DashboardView, display_date
from run_logging import redact
from desktop_tools import LetterDialog, PracticeDialog, SettingsDialog


class DesktopApp:
    def __init__(self, root, sources=None):
        self.root = root
        sources = sources or available_sources()
        self.sources_by_name = {source.name: source for source in sources.values()}
        self.source_name = tk.StringVar(root, next(iter(self.sources_by_name)))
        self.events = queue.Queue()
        self.loading = False
        self.process = None
        self.action = None
        self.login_ready = False
        self.snapshot = None
        self.last_result = ""
        self.load_error = ""

        root.title("Поиск работы")
        self.icon = tk.PhotoImage(master=root, width=24, height=24)
        self.icon.put("#1f6fe0", to=(0, 0, 24, 24))
        for x, y in [(5 + i, 12 + i) for i in range(5)] + [(9 + i, 16 - i) for i in range(9)]:
            self.icon.put("#ffffff", to=(x, y, x + 3, y + 3))
        root.iconphoto(True, self.icon)
        width = min(1250, root.winfo_screenwidth() - 72)
        height = min(810, root.winfo_screenheight() - 100)
        root.geometry(f"{width}x{height}")
        root.minsize(920, 570)
        root.protocol("WM_DELETE_WINDOW", self.close)

        self.view = DashboardView(root, self)
        self.refresh()
        root.after(100, self.poll)
        root.after(15000, self.periodic_refresh)

    @property
    def source(self):
        return self.sources_by_name[self.source_name.get()]

    def refresh(self):
        if self.loading:
            return
        source = self.source
        self.loading = True
        self.update_status()

        def load():
            try:
                result = source.snapshot()
                self.events.put(("snapshot", source, result))
            except Exception as error:
                self.events.put(("snapshot_error", source, redact(str(error))))

        threading.Thread(target=load, daemon=True).start()

    def periodic_refresh(self):
        self.refresh()
        self.root.after(15000, self.periodic_refresh)

    def change_source(self, _event=None):
        self.snapshot = None
        self.last_result = ""
        self.load_error = ""
        self.view.set_data([], [], {})
        self.update_status()
        self.refresh()

    def render_snapshot(self, snapshot):
        self.snapshot = snapshot
        self.load_error = ""
        runs = snapshot.get("runs")
        if runs is None:
            runs = [snapshot["last_run"]] if snapshot.get("last_run") else []
        self.view.set_data(snapshot["jobs"], runs, snapshot.get("schedule"))
        self.update_status()

    def update_status(self):
        snapshot = self.snapshot or {}
        run = snapshot.get("last_run") or {}
        schedule = snapshot.get("schedule") or {}
        attention = snapshot.get("attention")
        self.view.set_busy(bool(self.process), self.login_ready, not self.loading)

        if self.action == "login":
            if self.login_ready:
                self.view.show_alert("Войдите на сайте и закройте все окна этого профиля Chrome.",
                                     "Завершить вход")
                self.view.footer.configure(text="Ожидаем завершения ручного входа")
            else:
                self.view.show_alert("Открываем или закрываем сеанс входа…")
                self.view.footer.configure(text="Ручной вход")
            return

        if attention:
            reason = attention.get("reason") or "Проверьте авторизацию на сайте."
            self.view.show_alert(reason, "Открыть вход")
        elif self.load_error:
            self.view.show_alert(self.load_error)
        elif run.get("status") == "errors":
            reason = (run.get("errors") or ["Подробности в разделе «Запуски»."])[-1]
            self.view.show_alert(f"Последний запуск завершился с ошибкой. {reason}")
        else:
            self.view.show_alert("")

        if self.process:
            status = {"run": "Идёт обработка откликов…", "scan": "Идёт поиск вакансий…",
                      "report": "Подготавливаем отчёт…", "review": "Проверяем вакансии…",
                      "apply_one": "Обрабатываем выбранный отклик…"}[self.action]
        elif self.last_result:
            status = self.last_result
        elif schedule.get("state") == "Running" and schedule.get("this_project"):
            status = "Работает запуск по расписанию"
        elif run:
            status = f"Последний запуск  ·  {display_date(run.get('started_at'))}"
        elif self.loading:
            status = "Загружаем данные…"
        else:
            status = "Запусков пока нет"
        if not attention and not self.load_error and snapshot.get("warnings"):
            status += f"  ·  {snapshot['warnings'][0]}"
        self.view.footer.configure(text=status)

    def open_vacancy(self, raw_url):
        if url := self.source.vacancy_url(raw_url):
            webbrowser.open(url)

    def open_login(self):
        if self.login_ready:
            self.finish_login()
        else:
            self.start("login")

    def settings(self):
        def changed():
            self.view.apply_settings()
            self.refresh()

        SettingsDialog(self.root, self.source, (self.snapshot or {}).get("schedule"), changed)

    def open_letter(self, job):
        LetterDialog(self.root, job, self.apply_one)

    def open_practice(self, job):
        PracticeDialog(self.root, job)

    def apply_one(self, job):
        if not application_allowed(job):
            return False
        return self.start("apply_one", job["url"])

    def start(self, action, vacancy_url=None):
        if self.process:
            return
        prompt = ("Проверить и отправить отклик на выбранную вакансию?"
                  if action == "apply_one" else f"Запустить автоотклики на {self.source.name} с текущими настройками?")
        if action in ("run", "apply_one") and not messagebox.askokcancel(
            "Запуск откликов", prompt,
            parent=self.root,
        ):
            return
        source = self.source
        try:
            process = source.start(action, vacancy_url) if vacancy_url else source.start(action)
        except OSError as error:
            self.last_result = f"Не удалось запустить. {redact(str(error))}"
            self.update_status()
            return
        self.process = process
        self.action = action
        self.last_result = ""
        self.update_status()

        def collect():
            tail = deque(maxlen=10)
            with process.stdout:
                for line in process.stdout:
                    if line.strip():
                        tail.append(redact(line.strip()))
                    if action == "login" and source.is_login_ready(line):
                        self.events.put(("login_ready",))
            self.events.put(("finished", process.wait(), list(tail)))

        threading.Thread(target=collect, daemon=True).start()
        return True

    def finish_login(self):
        if not self.login_ready or not self.process:
            return
        self.login_ready = False
        try:
            self.process.stdin.write("\n")
            self.process.stdin.flush()
        except OSError:
            pass
        self.update_status()

    def operation_finished(self, code, tail):
        action = self.action
        if self.process.stdin:
            try:
                self.process.stdin.close()
            except OSError:
                pass
        self.process = None
        self.action = None
        self.login_ready = False
        if code == 3:
            self.last_result = "Уже выполняется другой запуск. Дождитесь его завершения."
        elif code == 2:
            self.last_result = "Запуск остановлен. Проверьте состояние браузера."
        elif code != 0:
            detail = next((line for line in reversed(tail) if not line.startswith(
                ("Ended (UTC)", "Started (UTC)", "Run result:", "Log file:", "Traceback", "File ")
            )), "")
            self.last_result = f"Ошибка (код {code}). {detail}"
        elif action == "login":
            self.last_result = "Ручной вход завершён. Сессия будет проверена при следующем отклике."
        elif action == "report":
            self.last_result = "Статистика обновлена."
            if self.source.report_path.is_file():
                webbrowser.open(self.source.report_path.resolve().as_uri())
        else:
            messages = {"scan": "Поиск завершён.", "run": "Запуск откликов завершён.",
                        "review": "Отбор завершён. Результаты в карточках вакансий.",
                        "apply_one": "Обработка завершена. Проверьте статус вакансии."}
            self.last_result = messages[action]
        self.update_status()
        self.refresh()

    def poll(self):
        while True:
            try:
                event, *args = self.events.get_nowait()
            except queue.Empty:
                break
            if event in ("snapshot", "snapshot_error"):
                self.loading = False
                source, result = args
                if source is not self.source:
                    self.refresh()
                elif event == "snapshot":
                    self.render_snapshot(result)
                else:
                    self.load_error = f"Не удалось обновить данные. {result}"
                    self.update_status()
            elif event == "login_ready":
                self.login_ready = True
                self.update_status()
            elif event == "finished":
                self.operation_finished(*args)
        self.root.after(100, self.poll)

    def close(self):
        if self.process:
            messagebox.showinfo("Идёт работа", "Дождитесь завершения операции. Если открыт вход, "
                                "закройте Chrome и нажмите «Завершить вход».", parent=self.root)
            return
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    DesktopApp(root)
    root.mainloop()

