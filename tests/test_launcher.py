import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import call, patch

import config
import launcher
from runtime_control import read_attention


class LauncherTests(unittest.TestCase):
    def test_missing_cities_use_default_locations_in_menu(self):
        mode = {"name": "Minimal mode", "queries": ["rust"]}
        with patch.dict(config.MODES, {"minimal": mode}), redirect_stdout(io.StringIO()) as output:
            launcher.render_menu("minimal", clear=False)
        for city in config.DEFAULT_CITIES:
            self.assertIn(city, output.getvalue())
        self.assertIn("отключён", output.getvalue())

    def test_custom_mode_is_listed_without_prompt(self):
        mode = {"name": "Custom search", "queries": ["rust"], "cities": ["Дистанційно"]}
        with (
            patch.dict(config.MODES, {"custom": mode}),
            patch("builtins.input", return_value=str(len(config.MODES))),
            redirect_stdout(io.StringIO()) as output,
        ):
            chosen = launcher.choose_mode(config.DEFAULT_MODE)
        self.assertEqual(chosen, "custom")
        self.assertIn("Custom search", output.getvalue())
        self.assertIn("без ИИ", output.getvalue())

    def test_cli_arguments_are_forwarded(self):
        with patch.object(launcher, "run_bot", return_value=0) as run_bot:
            self.assertEqual(launcher.launch(["--mode", "unfiltered", "--limit", "1"]), 0)
        run_bot.assert_called_once_with(["--mode", "unfiltered", "--limit", "1"])

    def test_statistics_cli_does_not_start_bot(self):
        with patch.object(launcher, "run_statistics", return_value=0) as statistics, \
                patch.object(launcher, "run_bot") as bot:
            self.assertEqual(launcher.launch(["--stats", "--no-open"]), 0)
        statistics.assert_called_once_with(["--no-open"])
        bot.assert_not_called()

    def test_statistics_menu_does_not_start_bot(self):
        with patch.object(launcher, "render_menu"), \
                patch("builtins.input", side_effect=["7", "", "0"]), \
                patch.object(launcher, "run_statistics", return_value=0) as statistics, \
                patch.object(launcher, "run_bot") as bot:
            self.assertEqual(launcher.launch([]), 0)
        statistics.assert_called_once_with()
        bot.assert_not_called()

    def test_reading_schedule_does_not_modify_it(self):
        with patch.object(launcher, "header"), patch("builtins.input", return_value="0"), \
                patch.object(launcher.subprocess, "run") as run, redirect_stdout(io.StringIO()):
            launcher.schedule_menu()
        self.assertEqual(run.call_count, 1)
        self.assertEqual(run.call_args.args[0][-2:], ["-Action", "Status"])

    def test_toggle_passes_no_ai_to_worker(self):
        with (
            patch.object(launcher, "render_menu"),
            patch("builtins.input", side_effect=["6", "2", "", "0"]),
            patch.object(launcher, "run_bot", return_value=0) as run_bot,
            redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(launcher.launch([]), 0)
        run_bot.assert_called_once_with([
            "--mode", config.DEFAULT_MODE, "--dry-run", "--max-vacancies", "3", "--no-ai"
        ])

    def test_each_run_starts_a_fresh_python_with_inherited_terminal(self):
        first_args = ["--mode", "civilian", "--search-only"]
        second_args = ["--mode", "unfiltered", "--dry-run", "--max-vacancies", "3"]
        with patch.object(launcher.subprocess, "run", side_effect=[
            subprocess.CompletedProcess([], 0), subprocess.CompletedProcess([], 7)
        ]) as run:
            self.assertEqual(launcher.run_bot(first_args), 0)
            self.assertEqual(launcher.run_bot(second_args), 7)

        prefix = [sys.executable, "-X", "utf8", "-u", str(config.BASE_DIR / "main.py")]
        # Exact kwargs also verify inherited stdin/stdout/stderr, no shell, and
        # a project cwd even if the launcher was opened from another directory.
        self.assertEqual(run.call_args_list, [
            call([*prefix, *first_args], cwd=str(config.BASE_DIR)),
            call([*prefix, *second_args], cwd=str(config.BASE_DIR)),
        ])

    def test_saved_challenge_is_visible_without_starting_a_bot(self):
        attention = {"status": "needs_attention", "recorded_at": "2026-11-19T04:00:10+00:00",
                     "reason": "Work.ua is showing a CAPTCHA or connection check."}
        with patch.object(launcher, "read_attention", return_value=attention), \
                patch.object(launcher, "run_bot") as bot, redirect_stdout(io.StringIO()) as output:
            launcher.render_menu(config.DEFAULT_MODE, clear=False)
        bot.assert_not_called()
        self.assertIn("Cloudflare / CAPTCHA", output.getvalue())
        self.assertIn("код 2", output.getvalue())

    def test_corrupted_attention_file_does_not_prevent_opening_menu(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(config, "LOG_DIR", Path(folder)):
            path = config.LOG_DIR / "needs_attention.json"
            for content in ("{", "[]", '{"status":"resolved"}'):
                path.write_text(content, encoding="utf-8")
                with self.subTest(content=content):
                    self.assertIsNone(read_attention())
                    with redirect_stdout(io.StringIO()):
                        launcher.render_menu(config.DEFAULT_MODE, clear=False)
            path.write_text(json.dumps({"status": "needs_attention", "reason": "CAPTCHA"}), encoding="utf-8")
            self.assertEqual(read_attention()["reason"], "CAPTCHA")

    def test_attention_exit_returns_to_menu_without_retrying_applications(self):
        with patch.object(launcher, "render_menu"), \
                patch.object(launcher, "show_attention"), \
                patch("builtins.input", side_effect=["1", "", "0"]), \
                patch.object(launcher, "run_bot", return_value=2) as bot, \
                redirect_stdout(io.StringIO()) as output:
            self.assertEqual(launcher.launch([]), 0)
        bot.assert_called_once_with(["--mode", config.DEFAULT_MODE])
        self.assertIn("нужно ручное действие", output.getvalue())


if __name__ == "__main__":
    unittest.main()
