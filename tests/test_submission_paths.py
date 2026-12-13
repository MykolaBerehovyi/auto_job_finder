"""Every route that can send an application, checked on synthetic data only.

Nothing here talks to Work.ua or OpenAI, starts the Windows scheduler or sends a
real application: pages are local fixtures and the AI answer is a stub.
"""
import contextlib
import io
import os
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import MagicMock, patch
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

import config
import database
import desktop_sources
import job_workflow
import main
import workflow_store as store
import workua
from vacancy_rules import hard_exclusion, special_instruction


def job(number, title="Python Backend", text="Розробка REST API на Python.", company="Example"):
    return {"url": f"https://www.work.ua/jobs/{number}/", "workua_id": str(number),
            "title": title, "company": company, "description": text, "search_query": "python"}


# What a careless model might answer: "fine, apply" for everything.
LAX_AI = {"role_type": "civilian_python_backend", "exclude": False, "manual": False, "fit": "match",
          "reason": "ok", "evidence": "", "next_step": "", "letter": ""}

BLOCKED_BY_RULES = {
    "defense_ministry": job(11, text="Python. Клієнт — Міністерство оборони України."),
    "armed_forces": job(12, text="Python-розробка для Збройних Сил України."),
    "defense_sector": job(13, text="Python backend у сфері оборони."),
    "milTech_company": job(14, company="DefTech Labs"),
    "military_software": job(15, text="We build military software in Python."),
    "teacher_title": job(16, title="Викладач Python"),
    "mentor_title": job(17, title="Python mentor"),
    "teach_juniors": job(18, text="Python. Ви будете навчати джуніорів та вести курс."),
    "school_title": job(19, title="Python для дитячої школи програмування"),
}
MANUAL_BY_RULES = {
    "telegram": job(21, text="Python.\nПишіть у Telegram @hr_boss"),
    "email_cv": job(22, text="Python.\nНадішліть резюме на hr@company.com"),
    "external_form": job(23, text="Python.\nАнкета за посиланням: https://forms.office.com/r/abc"),
    "google_form": job(24, text="Python.\nhttps://docs.google.com/forms/d/e/1/viewform"),
    "test_task": job(25, text="Python.\nОбов'язкове тестове завдання."),
    "hackerrank": job(26, text="Python.\nПройдіть тест на HackerRank."),
    "viber": job(27, text="Python.\nТелефонуйте або пишіть у Viber +380501234567"),
    "apply_elsewhere": job(28, text="Python.\nПодайте заявку на https://company.com/careers/42"),
}
ORDINARY = job(1)


class PathsCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        base = Path(folder.name)
        for name, value in (("DB_PATH", base / "test.db"), ("BASE_DIR", base), ("LOG_DIR", base / "logs")):
            patcher = patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        environment = patch.dict(os.environ, {config.AI_KEY_ENV: "test-key-not-real"})
        environment.start()
        self.addCleanup(environment.stop)
        database.init_db()

    def quiet(self):
        return contextlib.redirect_stdout(io.StringIO())


class RuleTests(PathsCase):
    def test_military_and_teaching_are_blocked_by_rules(self):
        for name, vacancy in BLOCKED_BY_RULES.items():
            with self.subTest(name):
                self.assertTrue(hard_exclusion(vacancy))

    def test_ordinary_civilian_vacancies_still_pass(self):
        for text in ("Розробка API. Пропонуємо навчання та бронювання.",
                     "Компанія допомагає армії через благодійний фонд. Python backend.",
                     "Mentoring is a plus; we provide training for you.",
                     "Посилання на сайт https://company.com"):
            with self.subTest(text):
                self.assertEqual(hard_exclusion(job(2, text="Python. " + text)), "")
                self.assertEqual(special_instruction(job(2, text="Python. " + text)), "")

    def test_external_form_test_assignment_and_direct_contact_need_manual_review(self):
        for name, vacancy in MANUAL_BY_RULES.items():
            with self.subTest(name):
                self.assertTrue(special_instruction(vacancy))

    def test_wrong_ai_answer_cannot_release_blocked_vacancy(self):
        settings = store.DEFAULTS | {"resume_text": "Python engineer"}
        with patch.object(job_workflow, "request_json", return_value=dict(LAX_AI)) as ask:
            for name, vacancy in BLOCKED_BY_RULES.items():
                with self.subTest(name):
                    review = job_workflow.assess(vacancy, settings)
                    self.assertTrue(review["exclude"])
                    self.assertEqual(review["letter"], "")
            ask.assert_not_called()
            for name, vacancy in MANUAL_BY_RULES.items():
                with self.subTest(name):
                    review = job_workflow.assess(vacancy, settings)
                    self.assertTrue(review["manual"])
                    self.assertTrue(review["evidence"])

    def test_model_saying_teaching_or_military_role_is_excluded_even_with_exclude_false(self):
        settings = store.DEFAULTS | {"resume_text": "Python engineer"}
        for number, role in enumerate(("teaching", "military", "other_role"), 40):
            with self.subTest(role), patch.object(
                    job_workflow, "request_json", return_value={**LAX_AI, "role_type": role}):
                self.assertTrue(job_workflow.assess(job(number), settings)["exclude"])

    def test_cached_review_from_before_a_rule_is_rechecked(self):
        settings = store.DEFAULTS | {"resume_text": "Python engineer"}
        vacancy = MANUAL_BY_RULES["email_cv"]
        with patch.object(job_workflow, "request_json", return_value=dict(LAX_AI)) as ask:
            with patch.object(job_workflow, "special_instruction", return_value=""):
                self.assertFalse(job_workflow.assess(vacancy, settings)["manual"])
            self.assertTrue(job_workflow.assess(vacancy, settings)["manual"])
            self.assertEqual(ask.call_count, 1)  # re-checked from cache, no second AI call
            self.assertTrue(store.read_job(vacancy["url"])["review"]["manual"])


class FakeSite:
    """Patches the Work.ua side of main.run; records which vacancies were opened for sending."""

    def __init__(self, case, vacancies, apply_result=True):
        self.vacancies = {item["url"]: item for item in vacancies}
        self.applied = []
        self.apply_result = apply_result
        self.case = case

    def __enter__(self):
        def apply(_page, vacancy, **kwargs):
            self.applied.append(vacancy["url"])
            if kwargs.get("on_submit"):
                kwargs["on_submit"]()
            return self.apply_result

        self.patches = [
            patch.object(workua, "get_all_vacancy_links", return_value=list(self.vacancies)),
            patch.object(workua, "parse_vacancy", side_effect=lambda _p, url, _q: self.vacancies[url]),
            patch.object(workua, "already_applied_on_page", return_value=False),
            patch.object(workua, "apply_to_vacancy", side_effect=apply),
            patch.object(job_workflow, "request_json", return_value=dict(LAX_AI)),
            patch.object(main.time, "sleep"),
            patch.object(main, "open_browser", return_value=MagicMock(pages=[MagicMock()])),
            patch.object(main, "sync_playwright", MagicMock()),
        ]
        for patcher in self.patches:
            patcher.start()
        return self

    def __exit__(self, *exc):
        for patcher in reversed(self.patches):
            patcher.stop()


class EntryPointTests(PathsCase):
    """The same vacancies through the scheduler, the app's run button and the single-vacancy button."""

    def command_line(self, route):
        popen = MagicMock()
        with patch.object(desktop_sources.subprocess, "Popen", popen):
            if route == "app_run":
                desktop_sources.WorkuaSource().start("run")
            elif route == "app_apply_one":
                desktop_sources.WorkuaSource().start("apply_one", ORDINARY["url"])
            elif route == "app_review":
                desktop_sources.WorkuaSource().start("review", ORDINARY["url"])
        arguments = popen.call_args.args[0]
        self.assertEqual(arguments[4], "main.py")
        return arguments[4:]

    def scheduled_arguments(self):
        text = (Path(__file__).resolve().parent.parent / "schedule.ps1").read_text(encoding="utf-8")
        line = re.search(r"-Argument \('([^']*)'", text).group(1)
        self.assertNotIn("--limit", line)
        self.assertNotIn("--no-ai", line)
        self.assertNotIn("--dry-run", line)
        return line.split('"{0}"')[1].split()

    def prepare(self, vacancies):
        settings = store.DEFAULTS | {"limit": 500}  # a stored value above the ceiling
        store.save_settings(settings)
        for vacancy in vacancies:
            database.save_vacancy(vacancy)

    def test_command_lines_of_every_route(self):
        self.assertEqual(self.scheduled_arguments(), ["--mode", "civilian", "--unattended"])
        self.assertEqual(self.command_line("app_run"), ["main.py", "--unattended"])
        self.assertEqual(self.command_line("app_apply_one"),
                         ["main.py", "--unattended", "--limit", "1", "--vacancy", ORDINARY["url"]])
        self.assertEqual(self.command_line("app_review"),
                         ["main.py", "--unattended", "--dry-run", "--vacancy", ORDINARY["url"]])

    def test_scheduled_and_app_runs_apply_only_to_the_ordinary_vacancy(self):
        everything = [ORDINARY, *BLOCKED_BY_RULES.values(), *MANUAL_BY_RULES.values()]
        routes = {"schedule": self.scheduled_arguments(), "app": self.command_line("app_run")[1:]}
        for route, arguments in routes.items():
            with self.subTest(route):
                self.tearDown_database()
                self.prepare([])
                with FakeSite(self, everything) as site, self.quiet():
                    status = main._main(arguments)
                self.assertEqual(site.applied, [ORDINARY["url"]])
                self.assertEqual(status, 0)

    def tearDown_database(self):
        config.DB_PATH.unlink(missing_ok=True)
        database.init_db()

    def test_single_vacancy_route_refuses_blocked_vacancies(self):
        arguments = self.command_line("app_apply_one")[1:]
        for name, vacancy in {**BLOCKED_BY_RULES, **MANUAL_BY_RULES}.items():
            with self.subTest(name):
                self.tearDown_database()
                self.prepare([vacancy])
                with FakeSite(self, [vacancy]) as site, self.quiet():
                    main._main([*arguments[:-1], vacancy["url"]])
                self.assertEqual(site.applied, [])

    def test_single_vacancy_route_sends_the_ordinary_one_once(self):
        arguments = self.command_line("app_apply_one")[1:]
        self.prepare([ORDINARY])
        with FakeSite(self, [ORDINARY]) as site, self.quiet():
            self.assertEqual(main._main(arguments), 0)
            main._main(arguments)
        self.assertEqual(site.applied, [ORDINARY["url"]])

    def test_limit_of_50_is_a_ceiling_for_every_route(self):
        vacancies = [job(1000 + number, text=f"Python backend API {number}.") for number in range(70)]
        for label, arguments in (("schedule", self.scheduled_arguments()),
                                 ("app", self.command_line("app_run")[1:]),
                                 ("cli --limit 500", ["--mode", "civilian", "--unattended", "--limit", "500"]),
                                 ("no ai", ["--no-ai", "--unattended"])):
            with self.subTest(label):
                self.tearDown_database()
                self.prepare([])
                with FakeSite(self, vacancies) as site, self.quiet():
                    main._main(arguments)
                self.assertEqual(len(site.applied), 50)

    def test_failing_attempts_use_up_the_limit_too(self):
        vacancies = [job(2000 + number, text=f"Python backend API {number}.") for number in range(70)]
        self.prepare([])
        with FakeSite(self, vacancies, apply_result=False) as site, self.quiet():
            main._main(["--mode", "civilian", "--unattended"])
        self.assertEqual(len(site.applied), 50)

    def test_effective_limit(self):
        self.assertEqual([main.effective_limit(value) for value in (None, 0, 1, 50, 51, 500)],
                         [50, 0, 1, 50, 50, 50])


class NoRetryTests(PathsCase):
    def test_unconfirmed_send_is_not_repeated_in_any_mode(self):
        for label, arguments in (("civilian", ["--mode", "civilian", "--unattended"]),
                                 ("no ai", ["--no-ai", "--unattended"]),
                                 ("unfiltered", ["--mode", "unfiltered", "--unattended"])):
            with self.subTest(label):
                config.DB_PATH.unlink(missing_ok=True)
                database.init_db()
                with FakeSite(self, [ORDINARY], apply_result=False) as site, self.quiet():
                    first = main._main(arguments)
                    second = main._main(arguments)
                    third = main._main([*arguments, "--vacancy", ORDINARY["url"]] if label == "civilian"
                                       else arguments)
                self.assertEqual(site.applied, [ORDINARY["url"]])
                self.assertEqual(first, 1)
                self.assertEqual(database.get_vacancy(ORDINARY["url"])["applied"], 0)
                self.assertEqual(store.read_job(ORDINARY["url"])["submission"], "pending")

    def test_second_attempt_on_a_started_submission_is_manual_not_failed(self):
        store.start_submission(ORDINARY["url"], "", "")
        with self.assertRaises(store.SubmissionAlreadyStarted):
            store.start_submission(ORDINARY["url"], "", "")
        with FakeSite(self, [ORDINARY]) as site, self.quiet():
            result = main.run(object(), mode={"queries": ["python"], "cities": ["Вся Україна"]})
        self.assertEqual((result["manual"], result["failed"], site.applied), (1, 0, []))

    def test_failure_before_the_click_stays_retryable(self):
        calls = []

        def apply(_page, vacancy, **_kwargs):
            calls.append(vacancy["url"])
            if len(calls) == 1:
                raise RuntimeError("Work.ua did not open the application form")
            return True

        with FakeSite(self, [ORDINARY]), patch.object(workua, "apply_to_vacancy", side_effect=apply), self.quiet():
            mode = {"queries": ["python"], "cities": ["Вся Україна"]}
            self.assertEqual(main.run(object(), mode=mode)["failed"], 1)
            self.assertEqual(main.run(object(), mode=mode)["sent"], 1)
        self.assertEqual(len(calls), 2)


FORM = """<h1 id="h1-name">Python backend</h1><div id="job-description">{description}</div>
  <button data-open-react-send-resume-modal="true" onclick="this.nextElementSibling.hidden=false">Apply</button>
  <div role="dialog" aria-modal="true" hidden><form onsubmit="event.preventDefault();
    sessionStorage.setItem('clicks', 1 + Number(sessionStorage.getItem('clicks') || 0));
    {after}">
  <label><input name="resume" type="radio" checked value="1">CV</label>
  <button type="submit">Надіслати</button></form></div>"""


class LivePageTests(PathsCase):
    """Real Chromium against local HTML: the click is the thing being counted."""

    @contextlib.contextmanager
    def session(self):
        with sync_playwright() as playwright:
            self.browsers = []
            try:
                yield playwright
            finally:
                for browser in self.browsers:
                    browser.close()

    def open_page(self, playwright, number, description="Develop APIs", after="", missing_title=False):
        browser = playwright.chromium.launch()
        self.browsers.append(browser)
        page = browser.new_page()
        body = FORM.format(description=description, after=after)
        if missing_title:
            body = body.replace('id="h1-name"', 'id="other"')
        page.route("**/*", lambda route: route.fulfill(
            content_type="text/html; charset=utf-8",
            body=body if urlparse(route.request.url).path == f"/jobs/{number}/" else workua.SUCCESS_TEXT))
        page.goto(f"https://www.work.ua/jobs/{number}/")
        return page

    def clicks(self, page):
        return int(page.evaluate("sessionStorage.getItem('clicks') || 0"))

    def test_live_page_that_turned_military_or_external_is_not_sent(self):
        cases = (("military", "Develop APIs for the Ukrainian army. Python.", workua.VacancyExcluded),
                 ("telegram", "Python. Пишіть у Telegram @hr_boss", workua.VacancyRequiresAttention),
                 ("form", "Python. Заповніть анкету: https://forms.gle/abc", workua.VacancyRequiresAttention))
        with self.session() as playwright:
            for number, (label, description, error) in enumerate(cases, 1):
                for hook in (True, False):
                    with self.subTest(label, hook=hook):
                        page = self.open_page(playwright, number, description)
                        recorded = []
                        with self.assertRaises(error):
                            workua.apply_to_vacancy(
                                page, job(number), on_submit=(lambda: recorded.append(1)) if hook else None)
                        self.assertEqual((self.clicks(page), recorded), (0, []))

    def test_unreadable_page_is_never_sent_even_without_the_hook(self):
        with self.session() as playwright:
            page = self.open_page(playwright, 7, missing_title=True)
            with self.assertRaises(workua.VacancyRequiresAttention):
                workua.apply_to_vacancy(page, job(7))
            self.assertEqual(self.clicks(page), 0)

    def test_unconfirmed_click_happens_once_across_runs(self):
        mode = {"queries": ["python"], "cities": ["Вся Україна"]}
        vacancy = job(9)
        with self.session() as playwright, patch.object(config, "PAGE_TIMEOUT_MS", 1200), \
                patch.object(workua, "get_all_vacancy_links", return_value=[vacancy["url"]]), \
                patch.object(workua, "parse_vacancy", return_value=vacancy), patch.object(main.time, "sleep"), \
                self.quiet():
            page = self.open_page(playwright, 9)  # the site never shows its confirmation
            first = main.run(page, mode=mode)
            second = main.run(page, mode=mode)
            self.assertEqual((first["failed"], second["failed"], second["manual"]), (1, 0, 1))
            self.assertEqual(self.clicks(page), 1)
            self.assertEqual(database.get_vacancy(vacancy["url"])["applied"], 0)

    def test_confirmed_click_is_recorded_and_not_repeated(self):
        mode = {"queries": ["python"], "cities": ["Вся Україна"]}
        vacancy = job(10)
        done = "location.href='/jobseeker/my/resumes/sent/?job_id=10'"
        with self.session() as playwright, patch.object(config, "PAGE_TIMEOUT_MS", 3000), \
                patch.object(workua, "get_all_vacancy_links", return_value=[vacancy["url"]]), \
                patch.object(workua, "parse_vacancy", return_value=vacancy), patch.object(main.time, "sleep"), \
                self.quiet():
            page = self.open_page(playwright, 10, after=done)
            first = main.run(page, mode=mode)
            second = main.run(page, mode=mode)
            self.assertEqual((first["sent"], second["sent"], second["already_applied"]), (1, 0, 1))
            self.assertEqual(database.get_vacancy(vacancy["url"])["applied"], 1)


class InterfaceTests(unittest.TestCase):
    def test_app_does_not_start_blocked_vacancies(self):
        allowed = {"status": "Прошла ИИ-фильтр", "applied": False, "attention": False}
        self.assertTrue(desktop_sources.application_allowed(allowed))
        for change in ({"status": "Исключена"}, {"status": "Отправка не подтверждена"},
                       {"attention": True}, {"applied": True}):
            self.assertFalse(desktop_sources.application_allowed({**allowed, **change}), change)


if __name__ == "__main__":
    unittest.main()
