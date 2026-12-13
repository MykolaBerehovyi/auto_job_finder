import io
import json
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

import config
import run_logging


class RunLoggingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        logs = patch.object(config, "LOG_DIR", Path(directory.name) / "logs")
        logs.start()
        self.addCleanup(logs.stop)

    def test_stdout_stderr_and_prompts_are_preserved_and_secrets_redacted(self):
        secret = "sk-test-secret-value-with-enough-characters"
        with patch.dict("os.environ", {config.AI_KEY_ENV: secret}), \
                redirect_stdout(io.StringIO()) as console, redirect_stderr(io.StringIO()):
            with run_logging.capture_run() as path:
                print("Before prompt")
                print("Press Enter: ", end="", flush=True)
                print(secret)
                import sys
                print("Error details", file=sys.stderr)
            diagnostic = run_logging.save_ai_diagnostic({"error": secret})
        transcript = path.read_text(encoding="utf-8")
        self.assertIn("Before prompt\nPress Enter: [REDACTED]", transcript)
        self.assertIn("Error details", transcript)
        self.assertNotIn(secret, transcript + console.getvalue() + diagnostic.read_text())
        self.assertEqual(transcript, (config.LOG_DIR / "latest.log").read_text(encoding="utf-8"))

    def test_exception_is_saved_and_next_run_can_start(self):
        with redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(RuntimeError, "broken"):
                with run_logging.capture_run() as path:
                    raise RuntimeError("broken")
            self.assertIsNone(run_logging._active_log)
            self.assertIn("RuntimeError: broken", path.read_text(encoding="utf-8"))
            self.assertEqual(path.read_bytes(), (config.LOG_DIR / "latest.log").read_bytes())
            with run_logging.capture_run() as next_path:
                print("Next run")
        self.assertNotEqual(path, next_path)

    def test_pythonw_without_console_still_logs(self):
        with patch("sys.stdout", None), patch("sys.stderr", None):
            with run_logging.capture_run() as path:
                print("Scheduled job output")
                import sys
                print("Scheduled job error", file=sys.stderr)
        text = path.read_text(encoding="utf-8")
        self.assertIn("Scheduled job output", text)
        self.assertIn("Scheduled job error", text)


if __name__ == "__main__":
    unittest.main()
