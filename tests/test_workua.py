import unittest
from urllib.parse import urlparse
from unittest.mock import patch

from playwright.sync_api import sync_playwright

import config
import workua


class WorkuaUITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.playwright = sync_playwright().start()
        cls.browser = cls.playwright.chromium.launch(headless=True)

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.playwright.stop()

    def setUp(self):
        delay = patch.object(config, "REQUEST_DELAY", (0, 0))
        delay.start()
        self.addCleanup(delay.stop)
        self.page = self.browser.new_page()
        self.vacancy = {"url": "https://www.work.ua/jobs/123/", "workua_id": "123"}

    def tearDown(self):
        self.page.close()

    def load_fixture(self, *, redirect=True, job_id="123", selected=True):
        # Minimal structure copied from the observed Work.ua vacancy and React modal.
        submit_action = (
            f"location.href='/jobseeker/my/resumes/sent/?job_id={job_id}';"
            if redirect else ""
        )
        radio_checked = "checked" if selected else ""
        html = f"""<!doctype html><html><body>
            <h1 id="h1-name">Python developer</h1>
            <a href="/jobs/by-company/321/" title="Робота в Example">Example</a>
            <div id="job-description">Description &amp; details.</div>
            <button data-open-react-send-resume-modal="true"
                onclick="document.querySelector('[aria-modal]').style.display='block'">
                Відгукнутися
            </button>
            <div aria-hidden="true"><div role="dialog" aria-modal="true" style="display:none">
                <h1>Відгукнутися</h1>
                <button role="tab" aria-selected="true">Вибрати збережене резюме</button>
                <form onsubmit="event.preventDefault();
                    sessionStorage.setItem('sends',String(Number(sessionStorage.getItem('sends')||0)+1));
                    sessionStorage.setItem('resume',new FormData(this).get('resume'));
                    sessionStorage.setItem('options',String(new FormData(this).has('sendFamiliar')));
                    {submit_action}">
                    <input id="resume-1" style="display:none" name="resume" type="radio" value="1" {radio_checked}>
                    <label for="resume-1">Python developer <span>Файл</span></label>
                    <input id="resume-2" style="display:none" name="resume" type="radio" value="2">
                    <label for="resume-2">Backend developer <span>Файл</span></label>
                    <input name="attachJobPosition" type="checkbox" checked>
                    <input name="sendFamiliar" type="checkbox" checked>
                    <button type="submit">Надіслати</button>
                </form>
            </div></div>
            </body></html>"""

        def route_page(route):
            path = urlparse(route.request.url).path
            body = html if path == "/jobs/123/" else f"<p>{workua.SUCCESS_TEXT}</p>"
            route.fulfill(content_type="text/html; charset=utf-8", body=body)

        self.page.route("**/*", route_page)
        self.page.goto(self.vacancy["url"])

    def test_parse_vacancy(self):
        self.load_fixture()
        vacancy = workua.parse_vacancy(self.page, self.vacancy["url"] + "?from=search", "python")
        self.assertEqual(vacancy, {
            **self.vacancy, "title": "Python developer", "company": "Example",
            "description": "Description & details.", "search_query": "python",
        })

    def test_submit_once_and_confirm_exact_vacancy(self):
        self.load_fixture()
        self.assertTrue(workua.apply_to_vacancy(self.page, self.vacancy))
        self.assertEqual(self.page.evaluate("sessionStorage.getItem('sends')"), "1")
        self.assertEqual(self.page.evaluate("sessionStorage.getItem('options')"), "false")
        self.assertFalse(workua.application_confirmed(self.page, {**self.vacancy, "workua_id": "999"}))

    def test_changed_vacancy_is_blocked_at_submit_boundary(self):
        self.load_fixture()
        self.page.locator("#h1-name").evaluate("(element) => element.textContent = 'Викладач Python'")
        with self.assertRaisesRegex(workua.VacancyExcluded, "Преподавание"):
            workua.apply_to_vacancy(self.page, self.vacancy)
        self.assertIsNone(self.page.evaluate("sessionStorage.getItem('sends')"))

    def test_unconfirmed_submit_is_not_retried(self):
        self.load_fixture(redirect=False)
        with patch.object(config, "PAGE_TIMEOUT_MS", 100):
            with self.assertRaisesRegex(RuntimeError, "did not confirm"):
                workua.apply_to_vacancy(self.page, self.vacancy)
        self.assertEqual(self.page.evaluate("sessionStorage.getItem('sends')"), "1")

    def test_select_resume_by_configured_label(self):
        self.load_fixture()
        with patch.object(config, "RESUME_TITLE", "Backend developer"):
            self.assertTrue(workua.apply_to_vacancy(self.page, self.vacancy))
        self.assertEqual(self.page.evaluate("sessionStorage.getItem('resume')"), "2")

    def test_select_first_resume_when_site_has_not_selected_one(self):
        self.load_fixture(selected=False)
        self.assertTrue(workua.apply_to_vacancy(self.page, self.vacancy))
        self.assertEqual(self.page.evaluate("sessionStorage.getItem('resume')"), "1")

    def test_prior_workua_application_prevents_new_submission(self):
        self.load_fixture()
        self.page.locator("body").evaluate(
            "(body,text) => {const p=document.createElement('p');"
            "p.id='already-sent-top';p.textContent=text;body.append(p)}",
            workua.ALREADY_APPLIED_TEXT + " 07.10.2026",
        )
        self.assertTrue(workua.apply_to_vacancy(self.page, self.vacancy))
        self.assertIsNone(self.page.evaluate("sessionStorage.getItem('sends')"))
        self.assertFalse(workua.already_applied_on_page(
            self.page, {"url": "https://www.work.ua/jobs/999/", "workua_id": "999"}
        ))

    def test_required_question_pauses_before_submission(self):
        self.load_fixture()
        self.page.locator("form").evaluate(
            "form => {const input=document.createElement('input');"
            "input.name='question';input.required=true;form.append(input)}"
        )

        def complete_question(page, message):
            self.assertIsNone(page.evaluate("sessionStorage.getItem('sends')"))
            page.locator('input[name="question"]').fill("Manual answer")

        with patch.object(workua, "manual_action", side_effect=complete_question) as manual:
            self.assertTrue(workua.apply_to_vacancy(self.page, self.vacancy))
        manual.assert_called_once()
        self.assertEqual(self.page.evaluate("sessionStorage.getItem('sends')"), "1")


if __name__ == "__main__":
    unittest.main()
