"""Settings, cover letter and practice dialogs for the desktop app."""
from datetime import datetime, timezone
from pathlib import Path
import queue
import re
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import config
from desktop_view import BG, FONT, GLOW, INK, LINE, MUTED, SURFACE_RAISED, label
import job_workflow
from run_logging import redact
import workflow_store as store


class Dialog:
    def __init__(self, parent, title, size):
        self.window = tk.Toplevel(parent)
        self.window.title(title)
        self.window.geometry(size)
        self.window.transient(parent)
        self.window.configure(bg=BG)
        self.window.protocol("WM_DELETE_WINDOW", self.close)
        self.body = tk.Frame(self.window, bg=BG, padx=18, pady=14)
        self.body.pack(fill="both", expand=True)
        self.status = label(self.body, bg=BG, fg=MUTED, wraplength=560, justify="left")
        self.status.pack(side="bottom", fill="x", pady=(8, 0))
        self.busy = False
        self.buttons = []

    def close(self):
        if not self.busy:
            self.window.destroy()

    def button(self, container, name, command, primary=False):
        button = ttk.Button(container, text=name, command=command,
                            style="Primary.TButton" if primary else "Secondary.TButton")
        self.buttons.append(button)
        return button

    def text(self, parent, value="", height=4, fill=False):
        box = tk.Text(parent, height=height, wrap="word", font=(FONT, 10), bg=SURFACE_RAISED, fg=INK,
                      insertbackground=GLOW, selectbackground="#1f4fb5", selectforeground="#ffffff",
                      padx=8, pady=6, highlightthickness=1, highlightbackground=LINE,
                      highlightcolor=GLOW, bd=0)
        box.insert("1.0", value)
        box.pack(fill="both" if fill else "x", expand=fill, pady=(3, 8))
        return box

    def text_value(self, box):
        return box.get("1.0", "end-1c").strip()

    def task(self, message, call, complete):
        if self.busy:
            return
        self.busy = True
        self.status.configure(text=message)
        for button in self.buttons:
            button.state(["disabled"])
        results = queue.Queue()

        def work():
            try:
                results.put((True, call()))
            except Exception as error:
                results.put((False, redact(str(error)) or type(error).__name__))

        def poll():
            try:
                success, value = results.get_nowait()
            except queue.Empty:
                self.window.after(100, poll)
                return
            self.busy = False
            for button in self.buttons:
                button.state(["!disabled"])
            if success:
                try:
                    complete(value)
                except Exception as error:
                    self.status.configure(text=redact(str(error)))
            else:
                self.status.configure(text=value)

        threading.Thread(target=work, daemon=True).start()
        self.window.after(100, poll)


class SettingsDialog(Dialog):
    def __init__(self, parent, source, schedule, refreshed):
        super().__init__(parent, "Настройки поиска", "620x690")
        self.settings = store.load_settings()
        self.source = source
        self.refreshed = refreshed
        boundary = (schedule or {}).get("start_boundary") or ""
        current = re.search(r"T(\d\d:\d\d)", boundary)
        self.time = tk.StringVar(self.window, current[1] if current else "05:00")
        self.resume = tk.StringVar(self.window, self.settings["resume_name"] or "Резюме не загружено")
        self.attach = tk.BooleanVar(self.window, self.settings["include_letter"])
        self.site_resume = tk.StringVar(self.window, self.settings["workua_resume"])
        self.motion = tk.BooleanVar(self.window, self.settings["animated_background"])
        self.count = tk.StringVar(self.window, self.settings["question_count"])
        limit = self.settings["limit"]
        self.limit = tk.StringVar(self.window, "" if limit is None else limit)

        label(self.body, "Резюме и сопроводительное", bg=BG, size=17, bold=True).pack(fill="x", pady=(0, 8))
        line = tk.Frame(self.body, bg=BG)
        line.pack(fill="x")
        self.button(line, "Загрузить резюме", self.upload).pack(side="left")
        self.button(line, "Убрать", self.remove_resume).pack(side="left", padx=(6, 8))
        label(line, variable=self.resume, bg=BG, fg=MUTED).pack(side="left")
        label(self.body, "Название сохранённого резюме на Work.ua (необязательно)", bg=BG).pack(fill="x", pady=(9, 2))
        ttk.Entry(self.body, textvariable=self.site_resume, style="Dashboard.TEntry").pack(fill="x")
        ttk.Checkbutton(self.body, text="Прикладывать сопроводительное к откликам",
                        variable=self.attach).pack(anchor="w", pady=(6, 2))
        ttk.Checkbutton(self.body, text="Анимированное звёздное небо (параллакс)",
                        variable=self.motion).pack(anchor="w", pady=(0, 2))
        label(self.body, "Шаблон письма", bg=BG).pack(fill="x")
        self.template = self.text(self.body, self.settings["letter_template"], height=4)
        label(self.body, "Как адаптировать шаблон", bg=BG).pack(fill="x")
        self.prompt = self.text(self.body, self.settings["letter_prompt"], height=3)

        inline = tk.Frame(self.body, bg=BG)
        inline.pack(fill="x", pady=(0, 6))
        label(inline, "Вопросов в тесте", bg=BG).pack(side="left")
        ttk.Spinbox(inline, textvariable=self.count, width=4, from_=1, to=10).pack(side="left", padx=(5, 14))
        label(inline, "Попыток за запуск", bg=BG).pack(side="left")
        ttk.Entry(inline, textvariable=self.limit, width=6).pack(side="left", padx=5)
        self.button(inline, "Сохранить", self.save, True).pack(side="right")
        label(self.body, "Ежедневный запуск · время Windows", bg=BG, bold=True).pack(fill="x", pady=(6, 4))
        schedule_row = tk.Frame(self.body, bg=BG)
        schedule_row.pack(fill="x")
        ttk.Entry(schedule_row, textvariable=self.time, width=7).pack(side="left", padx=(0, 5))
        self.button(schedule_row, "Сохранить время и включить",
                    lambda: self.set_schedule("Install")).pack(side="left", padx=(0, 5))
        self.button(schedule_row, "Отключить", lambda: self.set_schedule("Disable")).pack(side="left")

    def save(self):
        try:
            count = int(self.count.get())
            limit = int(self.limit.get())
            if not 1 <= count <= 10 or not 0 <= limit <= config.HARD_MAX_APPLICATIONS_PER_RUN:
                raise ValueError
        except ValueError:
            self.status.configure(
                text=f"Укажите 1–10 вопросов и 0–{config.HARD_MAX_APPLICATIONS_PER_RUN} попыток за запуск.")
            return
        template, prompt = self.text_value(self.template), self.text_value(self.prompt)
        if self.attach.get() and not (self.settings["resume_text"] and template and prompt):
            self.status.configure(text="Для сопроводительных загрузите резюме и заполните шаблон и промпт.")
            return
        self.settings.update(question_count=count, limit=limit, workua_resume=self.site_resume.get().strip(),
                             include_letter=self.attach.get(), animated_background=self.motion.get(),
                             letter_template=template, letter_prompt=prompt)
        try:
            store.save_settings(self.settings)
        except Exception as error:
            self.status.configure(text=redact(str(error)))
            return
        self.status.configure(text="Настройки сохранены.")

    def upload(self):
        path = filedialog.askopenfilename(parent=self.window, title="Выберите резюме",
                   filetypes=[("Резюме", "*.pdf *.docx *.txt *.md")])
        if path:
            self.task("Читаем резюме…", lambda: store.resume_text(path),
                      lambda text: self.use_resume(Path(path).name, text))

    def use_resume(self, name, text):
        self.settings.update(resume_name=name, resume_text=text)
        self.resume.set(name or "Резюме не загружено")
        self.status.configure(text="Нажмите «Сохранить», чтобы применить изменение.")

    def remove_resume(self):
        self.use_resume("", "")
        self.attach.set(False)

    def set_schedule(self, action):
        at = self.time.get().strip()
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", at):
            self.status.configure(text="Укажите время в формате ЧЧ:ММ.")
            return
        self.task("Обновляем задачу Windows…", lambda: self.source.schedule(action, at),
                  lambda _: self.schedule_saved())

    def schedule_saved(self):
        self.status.configure(text="Планировщик обновлён.")
        self.refreshed()


class LetterDialog(Dialog):
    def __init__(self, parent, job, apply_one):
        super().__init__(parent, "Сопроводительное письмо", "650x480")
        self.job = job
        self.apply_one = apply_one
        state = store.read_job(job["url"])
        review = state.get("review") or {}
        sent = state.get("sent_letter") if state.get("submission") == "confirmed" else None
        draft = state.get("draft") or review.get("letter", "")
        label(self.body, job["title"], bg=BG, size=14, bold=True, wraplength=580, justify="left").pack(fill="x")
        actions = tk.Frame(self.body, bg=BG)
        actions.pack(side="bottom", fill="x")
        self.box = self.text(self.body, sent or draft, fill=True)
        if job.get("applied") and sent:
            self.box.configure(state="disabled")
            self.status.configure(text="Письмо из подтверждённого отклика.")
        else:
            self.button(actions, "Сгенерировать", self.generate).pack(side="left")
            self.button(actions, "Сохранить черновик", self.save).pack(side="left", padx=6)
            if not job.get("attention") and not job.get("applied"):
                self.button(actions, "Откликнуться", self.send, True).pack(side="right")

    def generate(self):
        self.task("Готовим письмо по резюме…", lambda: job_workflow.draft_letter(self.job, store.load_settings()),
                  self.generated)

    def generated(self, letter):
        if not letter:
            raise ValueError("OpenAI вернул пустое письмо.")
        self.box.delete("1.0", "end")
        self.box.insert("1.0", letter)
        self.status.configure(text="Черновик готов. Проверьте текст и сохраните его.")

    def save(self):
        draft = self.text_value(self.box)
        if not draft:
            self.status.configure(text="Введите текст письма.")
            return False
        store.save_draft(self.job["url"], draft)
        self.status.configure(text="Черновик сохранён.")
        return True

    def send(self):
        if not store.load_settings()["include_letter"]:
            self.status.configure(text="Включите добавление сопроводительных в настройках.")
            return
        if self.save() and self.apply_one(self.job):
            self.close()


class PracticeDialog(Dialog):
    def __init__(self, parent, job):
        super().__init__(parent, "Тренировочный тест", "700x600")
        self.job = job
        self.questions = []
        self.answers = []
        self.index = 0
        self.count = tk.StringVar(self.window, store.load_settings()["question_count"])
        label(self.body, job["title"], bg=BG, size=14, bold=True, wraplength=630, justify="left").pack(fill="x")
        row = tk.Frame(self.body, bg=BG)
        row.pack(fill="x", pady=7)
        label(row, "Вопросов", bg=BG).pack(side="left")
        ttk.Spinbox(row, textvariable=self.count, width=4, from_=1, to=10).pack(side="left", padx=6)
        self.button(row, "Создать тест", self.generate, True).pack(side="left")
        self.button(row, "Последняя попытка", self.history).pack(side="right")
        self.question = label(self.body, "Создайте вопросы по требованиям вакансии.", bg=BG,
                              size=11, bold=True, wraplength=620, justify="left")
        self.question.pack(fill="x", pady=(4, 2))
        controls = tk.Frame(self.body, bg=BG)
        controls.pack(side="bottom", fill="x")
        self.previous = self.button(controls, "Назад", lambda: self.move(-1))
        self.previous.pack(side="left")
        self.next = self.button(controls, "Дальше", lambda: self.move(1))
        self.next.pack(side="left", padx=5)
        self.button(controls, "Проверить ответы", self.grade, True).pack(side="right")
        self.answer = self.text(self.body, fill=True)

    def generate(self):
        try:
            count = int(self.count.get())
        except ValueError:
            self.status.configure(text="Укажите целое число вопросов.")
            return
        if any(self.answers) or self.text_value(self.answer):
            if not messagebox.askokcancel("Новый тест", "Заменить текущие вопросы и ответы?", parent=self.window):
                return
        self.task("Создаём вопросы…", lambda: job_workflow.create_practice(self.job, count), self.show_questions)

    def show_questions(self, questions):
        self.questions = questions
        self.answers = [""] * len(questions)
        self.index = 0
        self.render_question()
        self.status.configure(text="Ответьте на каждый вопрос, затем нажмите «Проверить ответы».")

    def render_question(self):
        self.question.configure(text=f"{self.index + 1} из {len(self.questions)}   {self.questions[self.index]['question']}")
        self.answer.delete("1.0", "end")
        self.answer.insert("1.0", self.answers[self.index])

    def remember(self):
        if self.answers:
            self.answers[self.index] = self.text_value(self.answer)

    def move(self, offset):
        if not self.questions or not 0 <= self.index + offset < len(self.questions):
            return
        self.remember()
        self.index += offset
        self.render_question()

    def grade(self):
        self.remember()
        if not self.questions or any(not answer for answer in self.answers):
            self.status.configure(text="Ответьте на каждый вопрос.")
            return
        questions, answers = list(self.questions), list(self.answers)

        def check():
            results = job_workflow.grade_practice(self.job, questions, answers)
            attempt = {"at": datetime.now(timezone.utc).isoformat(),
                       "questions": questions, "answers": answers, "results": results}
            store.save_practice(self.job["url"], attempt)
            return attempt

        self.task("Проверяем ответы…", check, self.show_result)

    def history(self):
        attempts = store.practice_history(self.job["url"])
        if attempts:
            self.show_result(attempts[-1])
        else:
            self.status.configure(text="Здесь появится результат первого проверенного теста.")

    def show_result(self, attempt):
        result = Dialog(self.window, "Результат тренировки", "660x540")
        verdicts = {"correct": "Верно", "partial": "Частично", "incorrect": "Неверно"}
        entries = [f"{i}. {question['question']}\n{verdicts[grade['verdict']]}\n"
                   f"Ваш ответ: {answer}\n{grade['feedback']}\nПример ответа: {grade['example']}"
                   for i, (question, answer, grade) in enumerate(zip(
                       attempt["questions"], attempt["answers"], attempt["results"]), 1)]
        result.text(result.body, "\n\n".join(entries), fill=True).configure(state="disabled")
        self.status.configure(text="Проверка сохранена.")

