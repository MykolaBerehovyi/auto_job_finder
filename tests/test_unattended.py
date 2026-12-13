from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import browser
import config
import main
import runtime_control


class UnattendedTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.output = io.StringIO()
        for name, value in (("BASE_DIR", self.folder), ("LOG_DIR", self.folder / "logs")):
            patched = patch.object(config, name, value)
            patched.start()
            self.addCleanup(patched.stop)
        self.page = Mock(url="https://www.work.ua/jobs/123/")
        self.mode = {"queries": ["python", "backend"], "cities": ["Київ"], "ai_prompt": None}
        self.vacancy = {"url": self.page.url, "title": "Python Developer", "description": "Test"}

    def test_no_input_or_focus_change_in_unattended_mode(self):
        with patch("builtins.input") as input_mock, browser.unattended_mode():
            with self.assertRaises(browser.ManualActionRequired) as caught:
                browser.manual_action(self.page, "CAPTCHA")
        self.assertEqual(caught.exception.url, self.page.url)
        self.assertEqual(caught.exception.reason, "CAPTCHA")
        self.page.bring_to_front.assert_not_called()
        input_mock.assert_not_called()

    def test_interactive_behavior_restored_after_unattended_error(self):
        with self.assertRaises(browser.ManualActionRequired), browser.unattended_mode():
            browser.manual_action(self.page, "Login needed")
        with patch("builtins.input", return_value="") as input_mock, redirect_stdout(self.output):
            browser.manual_action(self.page, "Login needed")
        input_mock.assert_called_once()
        self.page.bring_to_front.assert_called_once()

    def test_nested_context_restores_outer_behavior(self):
        with browser.unattended_mode():
            with browser.unattended_mode(False), patch("builtins.input", return_value=""), \
                    redirect_stdout(self.output):
                browser.manual_action(self.page, "Interactive override")
            with self.assertRaises(browser.ManualActionRequired):
                browser.manual_action(self.page, "Still unattended")

    def test_search_challenge_stops_before_next_query(self):
        with patch.object(main.workua, "get_all_vacancy_links",
                          side_effect=browser.ManualActionRequired("CAPTCHA", self.page.url)) as search, \
                redirect_stdout(self.output):
            with self.assertRaises(browser.ManualActionRequired):
                main.run(self.page, mode=self.mode)
        self.assertEqual(search.call_count, 1)

    def test_parse_challenge_stops_before_next_vacancy(self):
        with patch.object(main.workua, "get_all_vacancy_links", return_value=[self.page.url, "second"]), \
                patch.object(main.database, "get_vacancy", return_value=None), \
                patch.object(main.workua, "parse_vacancy",
                             side_effect=browser.ManualActionRequired("CAPTCHA", self.page.url)) as parse, \
                patch.object(main.database, "save_vacancy") as save, redirect_stdout(self.output):
            with self.assertRaises(browser.ManualActionRequired):
                main.run(self.page, mode=self.mode)
        self.assertEqual(parse.call_count, 1)
        save.assert_not_called()

    def test_application_manual_action_stops_without_marking_or_delay(self):
        with patch.object(main.workua, "get_all_vacancy_links", return_value=[self.page.url, "second"]), \
                patch.object(main.database, "get_vacancy", return_value=None), \
                patch.object(main.database, "save_vacancy"), \
                patch.object(main.database, "mark_as_applied") as mark, \
                patch.object(main.workua, "parse_vacancy", return_value=self.vacancy), \
                patch.object(main.workua, "already_applied_on_page", return_value=False), \
                patch.object(main.workua, "apply_to_vacancy",
                             side_effect=browser.ManualActionRequired("Missing resume", self.page.url)) as apply, \
                patch.object(main.time, "sleep") as sleep, redirect_stdout(self.output):
            with self.assertRaises(browser.ManualActionRequired):
                main.run(self.page, mode=self.mode)
        self.assertEqual(apply.call_count, 1)
        mark.assert_not_called()
        sleep.assert_not_called()

    def test_main_returns_attention_closes_browser_and_writes_status(self):
        context = Mock(pages=[self.page])
        with patch.object(main, "sync_playwright"), patch.object(main, "open_browser", return_value=context), \
                patch.object(main.database, "init_db"), \
                patch.object(main, "run", side_effect=lambda *a, **kw: browser.manual_action(self.page, "Login needed")), \
                patch("builtins.input") as input_mock, redirect_stdout(self.output):
            self.assertEqual(main._main(["--unattended", "--mode", "unfiltered"]), 2)
        input_mock.assert_not_called()
        context.close.assert_called_once()
        status = json.loads((config.LOG_DIR / "needs_attention.json").read_text(encoding="utf-8"))
        self.assertEqual((status["status"], status["reason"], status["url"]),
                         ("needs_attention", "Login needed", self.page.url))
        self.assertTrue(status["recorded_at"].endswith("+00:00"))
        with runtime_control.exclusive_run():
            pass

    def test_cleanup_error_preserves_manual_attention_exit(self):
        context = Mock(pages=[self.page])
        context.close.side_effect = RuntimeError("Driver unavailable")
        with patch.object(main, "sync_playwright"), patch.object(main, "open_browser", return_value=context), \
                patch.object(main.database, "init_db"), \
                patch.object(main, "run", side_effect=browser.ManualActionRequired("CAPTCHA", self.page.url)), \
                redirect_stdout(self.output):
            self.assertEqual(main._main(["--unattended", "--mode", "unfiltered"]), 2)

    def test_unattended_login_never_opens_chrome_or_waits(self):
        with patch.object(browser.subprocess, "Popen") as chrome, patch("builtins.input") as input_mock, \
                redirect_stdout(self.output):
            self.assertEqual(main._main(["--unattended", "--login"]), 2)
        chrome.assert_not_called()
        input_mock.assert_not_called()

    def test_active_run_prevents_database_and_browser_start(self):
        with runtime_control.exclusive_run(), patch.object(main.database, "init_db") as database, \
                patch.object(main, "sync_playwright") as browser_start, redirect_stdout(self.output):
            self.assertEqual(main._main(["--unattended", "--mode", "unfiltered"]), 3)
        database.assert_not_called()
        browser_start.assert_not_called()

    def test_modes_listing_does_not_require_lock(self):
        with runtime_control.exclusive_run(), patch.object(main.database, "init_db") as database, \
                redirect_stdout(self.output):
            self.assertEqual(main._main(["--list-modes"]), 0)
        database.assert_not_called()

    def test_success_clears_stale_attention_but_inspection_does_not(self):
        context = Mock(pages=[self.page])
        status = config.LOG_DIR / "needs_attention.json"
        result = {"failed": 0, "search_failed": 0, "ai_failed": 0}
        with patch.object(main, "sync_playwright"), patch.object(main, "open_browser", return_value=context), \
                patch.object(main.database, "init_db"), patch.object(main, "run", return_value=result), \
                redirect_stdout(self.output):
            for inspection in (["--dry-run"], ["--search-only"]):
                runtime_control.record_attention(browser.ManualActionRequired("Old login issue", self.page.url))
                self.assertEqual(main._main(["--mode", "unfiltered", "--unattended", *inspection]), 0)
                self.assertTrue(status.exists())
            self.assertEqual(main._main(["--mode", "unfiltered", "--unattended"]), 0)
            self.assertFalse(status.exists())

    def test_failed_run_preserves_attention(self):
        context = Mock(pages=[self.page])
        runtime_control.record_attention(browser.ManualActionRequired("Login issue", self.page.url))
        with patch.object(main, "sync_playwright"), patch.object(main, "open_browser", return_value=context), \
                patch.object(main.database, "init_db"), \
                patch.object(main, "run", return_value={"failed": 1, "search_failed": 0, "ai_failed": 0}), \
                redirect_stdout(self.output):
            self.assertEqual(main._main(["--mode", "unfiltered", "--unattended"]), 1)
        self.assertTrue((config.LOG_DIR / "needs_attention.json").exists())

    def test_lock_is_crossprocess_and_released_after_exception(self):
        lock_path = self.folder / "subprocess.lock"
        code = (
            "import sys; from pathlib import Path; from runtime_control import exclusive_run, AlreadyRunning; "
            "\ntry:\n with exclusive_run(Path(sys.argv[1])): pass"
            "\nexcept AlreadyRunning: sys.exit(3)"
        )
        with runtime_control.exclusive_run(lock_path):
            result = subprocess.run([sys.executable, "-c", code, str(lock_path)],
                                    cwd=str(Path(runtime_control.__file__).parent), capture_output=True, timeout=10)
            self.assertEqual(result.returncode, 3, result.stderr.decode(errors="replace"))
        with self.assertRaises(ValueError):
            with runtime_control.exclusive_run(lock_path):
                raise ValueError("test")
        result = subprocess.run([sys.executable, "-c", code, str(lock_path)],
                                cwd=str(Path(runtime_control.__file__).parent), capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))


if __name__ == "__main__":
    unittest.main()
