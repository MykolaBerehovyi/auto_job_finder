import hashlib
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout

from playwright.sync_api import sync_playwright

import config
import database
import main
import stats_report


START = "2026-10-21T03:00:00+00:00"


def transcript(body, *, sent=1, failed=0):
    return (f"Started (UTC): {START}\nPHASE 1 / 3 — Collecting vacancies\n"
            "PHASE 2 / 3 — Exclusion checks\n" + body +
            f"\nFinished\nFound: 3\nNew vacancies: 1\nApplications sent: {sent}\n"
            f"Failed: {failed}\nAI check failures: 0\nEnded (UTC): {START}\n")


class StatisticsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = self.root / "workua.db"
        self.logs = self.root / "logs"
        self.logs.mkdir()
        for name, value in [("DB_PATH", self.db), ("LOG_DIR", self.logs)]:
            patcher = patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def populate(self):
        database.init_db()
        for number, title in [(1, "=1+1"), (2, "Same title"), (3, "Same title")]:
            database.save_vacancy({"url": f"https://www.work.ua/jobs/{number}/", "title": title,
                                   "company": "<img src=x onerror=alert(1)>", "search_query": "python",
                                   "description": "</script><script>window.INJECTED=1</script>"})
        database.mark_as_applied("https://www.work.ua/jobs/1/")
        database.save_ai_review("https://www.work.ua/jobs/2/", "civilian", "test",
                               {"exclude": True, "reason": "Военная служба"})

    def test_missing_database_is_not_created(self):
        result = stats_report.build_snapshot(include_schedule=False)
        self.assertFalse(self.db.exists())
        self.assertFalse(result["database_exists"])
        self.assertEqual(result["jobs"], [])

    def test_report_does_not_change_database_and_preserves_resolved_failure(self):
        self.populate()
        self.logs.joinpath("run-20261021.log").write_text(transcript(
            "Applying [1/1]: =1+1\nApplication failed: https://www.work.ua/jobs/1/: no confirmation",
            sent=0, failed=1), encoding="utf-8")
        before = hashlib.sha256(self.db.read_bytes()).hexdigest()
        report = stats_report.write_report(include_schedule=False)
        result = stats_report.build_snapshot(include_schedule=False)
        self.assertEqual(hashlib.sha256(self.db.read_bytes()).hexdigest(), before)
        job = next(j for j in result["jobs"] if j["url"].endswith("/1/"))
        self.assertEqual(job["applied"], 1)
        self.assertEqual(job["attempts"][0]["status"], "failed")
        self.assertEqual(job["attempts"][0]["matched_by"], "url")
        self.assertTrue(report.exists())

    def test_ambiguous_historical_titles_are_not_assigned_to_a_vacancy(self):
        self.populate()
        self.logs.joinpath("run-20261021.log").write_text(transcript(
            "Applying [1/1]: Same title\nApplication sent"), encoding="utf-8")
        result = stats_report.build_snapshot(include_schedule=False)
        self.assertTrue(all(not j["attempts"] for j in result["jobs"]))
        self.assertEqual(result["runs"][0]["summary"]["sent"], 1)
        self.assertIsNone(result["runs"][0]["attempts"][0]["url"])

    def test_future_log_urls_resolve_duplicate_titles(self):
        run = stats_report.parse_run(transcript(
            "Applying [1/1]: Same title\nVacancy URL: https://www.work.ua/jobs/2/\nApplication sent"), "a.log")
        self.assertEqual(run["attempts"][0]["url"], "https://www.work.ua/jobs/2/")
        self.assertEqual(run["attempts"][0]["matched_by"], "url")

    def test_manual_action_and_traceback_override_finished_summary(self):
        run = stats_report.parse_run(transcript("Manual action required: CAPTCHA", sent=0), "a.log")
        self.assertEqual(run["status"], "attention")
        run = stats_report.parse_run(transcript("", sent=0) + "Traceback (most recent call last):", "a.log")
        self.assertEqual(run["status"], "errors")

    def test_connection_check_before_phase_two_does_not_relabel_working_run_as_search(self):
        text = (f"Started (UTC): {START}\n"
                'Run options: {"search_only": false, "unattended": true}\n'
                "PHASE 1 / 3 — Collecting vacancies\nSearching: python / Київ\n"
                "Finished\nFound: 0\nApplications sent: 0\n"
                "Manual action required: CAPTCHA\nRun result: 2\n"
                f"Ended (UTC): {START}\n")
        run = stats_report.parse_run(text, "blocked.log")
        self.assertEqual((run["kind"], run["status"], run["exit_code"]), ("applications", "attention", 2))
        search = stats_report.parse_run(text.replace('"search_only": false', '"search_only": true'), "search.log")
        self.assertEqual((search["kind"], search["status"]), ("search", "attention"))

    def test_diagnostics_include_paid_failures_but_never_raw_response(self):
        data = {"recorded_at": START, "model": "gpt-5-nano", "run_log": r"C:\test\run-a.log",
                "outcome": "failed", "error": "invalid response", "vacancies": {},
                "response": {"usage": {"input_tokens": 1000, "output_tokens": 100},
                             "output": [{"encrypted_content": "PRIVATE_RAW_RESPONSE"}]}}
        self.logs.joinpath("ai-one.json").write_text(json.dumps(data), encoding="utf-8")
        self.logs.joinpath("ai-broken.json").write_text("{", encoding="utf-8")
        snapshot = stats_report.build_snapshot(include_schedule=False)
        self.assertEqual(snapshot["batches"][0]["run_id"], "run-a.log")
        self.assertAlmostEqual(snapshot["batches"][0]["estimated_cost"], .00009)
        self.assertNotIn("PRIVATE_RAW_RESPONSE", json.dumps(snapshot))
        self.assertEqual(len(snapshot["warnings"]), 1)

    def test_embedding_cannot_end_json_script_and_redacts_keys(self):
        encoded = stats_report.safe_json({"text": "</script>&", "key": "sk-this_is_a_fake_test_key_12345"})
        self.assertNotIn("</script>", encoded)
        self.assertNotIn("sk-this", encoded)
        self.assertEqual(json.loads(encoded)["text"], "</script>&")

    def test_no_open_cli_does_not_launch_browser(self):
        with patch.object(stats_report, "read_schedule", return_value={}), \
                patch.object(stats_report.webbrowser, "open") as browser, redirect_stdout(io.StringIO()):
            self.assertEqual(stats_report.main(["--no-open"]), 0)
        browser.assert_not_called()

    def test_finished_run_refresh_failure_cannot_change_bot_exit_code(self):
        def worker(argv):
            print("PHASE 1 / 3 — Collecting vacancies")
            return 1
        with patch.object(main, "_main", side_effect=worker), \
                patch.object(stats_report, "write_report", side_effect=OSError("report locked")), \
                redirect_stdout(io.StringIO()):
            self.assertEqual(main.main([]), 1)
        self.assertIn("Run result: 1", self.logs.joinpath("latest.log").read_text(encoding="utf-8"))
        self.assertFalse(self.db.exists())

    def test_dashboard_filters_details_csv_and_inert_vacancy_html(self):
        self.populate()
        self.logs.joinpath("run-test.log").write_text(transcript(
            "Applying [1/1]: =1+1\nVacancy URL: https://www.work.ua/jobs/1/\nApplication failed: no confirmation",
            sent=0, failed=1), encoding="utf-8")
        report = stats_report.write_report(include_schedule=False)
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            try:
                page = browser.new_page(accept_downloads=True)
                errors, network = [], []
                page.on("pageerror", lambda err: errors.append(str(err)))
                page.on("request", lambda req: network.append(req.url) if req.url.startswith("http") else None)
                page.goto(report.as_uri())
                self.assertEqual(page.locator("#metrics .metric-value").all_text_contents()[:3], ["3", "1", "1"])
                self.assertIsNone(page.evaluate("window.INJECTED"))
                page.get_by_role("button", name="Вакансии", exact=True).click()
                page.locator("#status").select_option("failed")
                self.assertEqual(page.locator("#jobs-heading").inner_text(), "Вакансии · 0")
                page.locator("#status").select_option("applied")
                page.get_by_role("button", name="=1+1", exact=True).click()
                self.assertTrue(page.get_by_role("dialog").is_visible())
                self.assertIn("Позже отклик подтверждён", page.locator("#detail-content").inner_text())
                self.assertEqual(page.locator("#detail-content script").count(), 0)
                page.get_by_role("button", name="Закрыть", exact=True).click()
                with page.expect_download() as received:
                    page.get_by_role("button", name="Скачать CSV ↓", exact=True).click()
                csv_text = Path(received.value.path()).read_text(encoding="utf-8-sig")
                self.assertIn('"\'=1+1"', csv_text)
                self.assertNotIn("Same title", csv_text)
                page.locator("#status").select_option("excluded")
                self.assertIn("Военная служба", page.locator("#jobs-table").inner_text())
                page.locator("#mode").select_option("unfiltered")
                self.assertEqual(page.locator("#jobs-heading").inner_text(), "Вакансии · 0")
                page.locator("#reset").click()
                page.locator("#search").fill("Военная служба")
                self.assertEqual(page.locator("#jobs-heading").inner_text(), "Вакансии · 1")
                page.get_by_role("button", name="Запуски", exact=True).click()
                self.assertIn("С ошибками", page.locator("#runs-table").inner_text())
                self.assertEqual(errors, [])
                self.assertEqual(network, [])
            finally:
                browser.close()


if __name__ == "__main__":
    unittest.main()
