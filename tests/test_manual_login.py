import io
import unittest
import tempfile
from pathlib import Path
from contextlib import redirect_stdout
from unittest.mock import patch

import browser
import config
import main


class ManualLoginTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        logs = patch.object(config, "LOG_DIR", Path(directory.name) / "logs")
        logs.start()
        self.addCleanup(logs.stop)

    def test_login_does_not_start_playwright(self):
        with patch.object(main, "open_manual_login", return_value=0) as login, \
                patch.object(main, "sync_playwright") as playwright:
            self.assertEqual(main.main(["--login"]), 0)
        login.assert_called_once_with()
        playwright.assert_not_called()

    def test_normal_chrome_uses_bot_profile(self):
        with patch.object(browser.Path, "is_file", return_value=True), \
                patch.object(browser.subprocess, "Popen") as launch, \
                patch("builtins.input", return_value=""), redirect_stdout(io.StringIO()):
            self.assertEqual(browser.open_manual_login(), 0)
        command = launch.call_args.args[0]
        self.assertIn(f"--user-data-dir={config.BROWSER_DATA_DIR}", command)
        self.assertIn("--profile-directory=Default", command)
        self.assertIn(f"{config.BASE_URL}/jobseeker/login/", command)
        self.assertEqual(launch.call_args.kwargs, {})


if __name__ == "__main__":
    unittest.main()
