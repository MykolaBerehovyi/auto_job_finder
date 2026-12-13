import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

import config
import database
import job_workflow
import main
import workflow_store as store
import workua


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = patch.object(config, "DB_PATH", Path(folder.name) / "test.db")
        path.start()
        self.addCleanup(path.stop)
        database.init_db()

    def job(self, number, title="Python Backend", text="Разработка REST API на Python."):
        return {"url": f"https://www.work.ua/jobs/{number}/", "workua_id": str(number),
                "title": title, "company": "Example", "description": text, "search_query": "backend"}

    def decision(self, **overrides):
        return {"role_type": "civilian_python_backend", "exclude": False, "manual": False, "fit": "match", "reason": "Подходит",
                "evidence": "", "next_step": "", "letter": "Письмо"} | overrides

    def test_required_python_special_route_and_cache(self):
        settings = store.DEFAULTS | {"resume_text": "Python engineer", "include_letter": True}
        java = self.job(1, "Backend", "Java Spring")
        telegram = self.job(2, text="Python. Напишите нам в ТГ t.me/example")
        with patch.object(job_workflow, "request_json", return_value=self.decision()) as ask:
            self.assertTrue(job_workflow.assess(java, settings)["exclude"])
            ask.assert_not_called()
            result = job_workflow.assess(telegram, settings)
            self.assertTrue(result["manual"])
            self.assertEqual(result["fit"], "match")
            self.assertIn("t.me", result["evidence"])
            job_workflow.assess(telegram, settings)
            self.assertEqual(ask.call_count, 1)
            job_workflow.assess(telegram, settings | {"resume_text": "Changed CV"})
            self.assertEqual(ask.call_count, 2)

    def test_teaching_is_blocked_before_ai_and_previous_approval(self):
        school = self.job(4184965, "Викладач Python в дитячу IT-школу",
                          "Ми шукаємо викладача з Python. Потрібно провести пробне заняття.")
        store.save_review(school["url"], "cached", self.decision(fit="unknown"))
        with patch.object(job_workflow, "request_json") as ask:
            review = job_workflow.assess(school, store.DEFAULTS)
        ask.assert_not_called()
        self.assertTrue(review["exclude"])
        self.assertIn("Преподавание", review["reason"])
        self.assertTrue(store.read_job(school["url"])["review"]["exclude"])

    def test_role_and_required_action_override_conflicting_ai_flags(self):
        settings = store.DEFAULTS | {"resume_text": "Python backend engineer"}
        role_mismatch, instructions = self.job(1), self.job(2)
        with patch.object(job_workflow, "request_json", side_effect=[
            self.decision(role_type="teaching", exclude=False),
            self.decision(manual=False, next_step="Заполните анкету работодателя."),
        ]):
            self.assertTrue(job_workflow.assess(role_mismatch, settings)["exclude"])
            self.assertTrue(job_workflow.assess(instructions, settings)["manual"])

    def test_civilian_job_offering_training_and_mobilization_reservation_is_not_blocked(self):
        job = self.job(1, text="Розробка Python API. Пропонуємо навчання і бронювання. "
                               "Компанія допомагає армії через благодійний фонд.")
        with patch.object(job_workflow, "request_json", return_value=self.decision()) as ask:
            self.assertFalse(job_workflow.assess(job, store.DEFAULTS)["exclude"])
        ask.assert_called_once()

    def test_end_to_end_pending_submission_is_not_sent_twice(self):
        ordinary, special, wrong_stack = self.job(1), self.job(2, text="Python forms.gle/test"), self.job(3, "Java", "Spring")
        vacancies = {job["url"]: job for job in (ordinary, special, wrong_stack)}
        store.save_settings(store.DEFAULTS | {"resume_text": "Python engineer", "include_letter": True})
        store.save_draft(ordinary["url"], "Моё отредактированное письмо")

        def interrupted(_page, _job, **kwargs):
            self.assertEqual(kwargs["letter"], "Моё отредактированное письмо")
            kwargs["on_submit"]()
            raise RuntimeError("no confirmation")

        mode = config.MODES["civilian"]
        with patch.object(workua, "get_all_vacancy_links", return_value=list(vacancies)), \
             patch.object(workua, "parse_vacancy", side_effect=lambda _page, url, _query: vacancies[url]), \
             patch.object(workua, "already_applied_on_page", return_value=False) as earlier, \
             patch.object(job_workflow, "request_json", return_value=self.decision()), \
             patch.object(workua, "apply_to_vacancy", side_effect=interrupted) as send, \
             patch.object(main.time, "sleep"), contextlib.redirect_stdout(io.StringIO()):
            first = main.run(None, mode=mode, mode_id="civilian", limit=50)
            second = main.run(None, mode=mode, mode_id="civilian", limit=50)
            self.assertEqual((first["failed"], first["manual"], first["excluded"]), (1, 1, 1))
            self.assertEqual(second["manual"], 2)
            self.assertEqual(send.call_count, 1)
            earlier.side_effect = lambda _page, job: job["url"] == ordinary["url"]
            main.run(None, mode=mode, mode_id="civilian", limit=50)
        self.assertEqual(store.read_job(ordinary["url"])["submission"], "confirmed")
        self.assertEqual(store.read_job(ordinary["url"])["sent_letter"], "Моё отредактированное письмо")

    def test_practice_request_validates_count_and_stores_attempt(self):
        job = self.job(1)
        questions = [{"question": str(i), "rubric": "Expected answer"} for i in range(3)]
        results = [{"verdict":"correct", "feedback":"Принято", "example":"Ответ"}] * 3
        with patch.object(job_workflow, "request_json", side_effect=[{"questions":questions}, {"results":results}]):
            self.assertEqual(job_workflow.create_practice(job, 3), questions)
            self.assertEqual(job_workflow.grade_practice(job, questions, ["a", "b", "c"]), results)
        with self.assertRaises(ValueError):
            job_workflow.grade_practice(job, questions, ["", "b", "c"])
        store.save_practice(job["url"], {"questions": questions, "results": results})
        self.assertEqual(len(store.practice_history(job["url"])), 1)

    def test_workua_letter_field_and_pre_submit_hook(self):
        url = self.job(1)["url"]
        html = """<h1 id="h1-name">Python backend</h1><div id="job-description">Develop APIs</div>
          <button data-open-react-send-resume-modal="true" onclick="this.nextElementSibling.hidden=false">Apply</button>
          <div role="dialog" aria-modal="true" hidden><form onsubmit="event.preventDefault();
            sessionStorage.setItem('letter',new FormData(this).get('message'));
            location.href='/jobseeker/my/resumes/sent/?job_id=1'">
          <label><input name="resume" type="radio" checked value="1">CV</label>
          <label><input type="checkbox" onclick="document.querySelector('textarea').hidden=!this.checked">
              Додати супровідний текст</label>
          <textarea name="message" hidden></textarea><button type="submit">Надіслати</button>
          </form></div>"""
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch()
            page = browser.new_page()
            page.route("**/*", lambda route: route.fulfill(content_type="text/html; charset=utf-8",
                body=html if urlparse(route.request.url).path == "/jobs/1/" else workua.SUCCESS_TEXT))
            page.goto(url)
            events = []
            def reserve():
                events.append(page.evaluate("sessionStorage.getItem('letter')"))
            self.assertTrue(workua.apply_to_vacancy(page, self.job(1), letter="Моё письмо", on_submit=reserve))
            self.assertEqual(events, [None])
            self.assertEqual(page.evaluate("sessionStorage.getItem('letter')"), "Моё письмо")
            browser.close()

