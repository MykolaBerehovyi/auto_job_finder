import unittest
import queue
import signal
from unittest.mock import Mock, patch

import animated_launcher


class AnimatedLauncherArgumentsTests(unittest.TestCase):
    def test_real_run_preserves_mode_and_filter(self):
        self.assertEqual(animated_launcher.build_arguments("apply", "civilian"),
                         ["--mode", "civilian"])

    def test_dry_run_cannot_send_applications(self):
        self.assertEqual(animated_launcher.build_arguments("dry-run", "civilian", False),
                         ["--mode", "civilian", "--dry-run", "--max-vacancies", "3", "--no-ai"])

    def test_custom_mode_is_available_without_changes_to_launcher(self):
        with patch.dict(animated_launcher.config.MODES, {"custom": {"name": "Custom"}}):
            self.assertEqual(animated_launcher.build_arguments("search", "custom"),
                             ["--mode", "custom", "--search-only"])

    def test_login_only_opens_authorization(self):
        self.assertEqual(animated_launcher.build_arguments("login", "unfiltered", False),
                         ["--mode", "unfiltered", "--login", "--no-ai"])

    def test_unknown_action_cannot_fall_back_to_applying(self):
        with self.assertRaises(ValueError):
            animated_launcher.build_arguments("typo", "civilian")

    def test_unknown_mode_is_rejected(self):
        with self.assertRaises(ValueError):
            animated_launcher.build_arguments("apply", "not-configured")


class AnimatedLauncherProcessTests(unittest.TestCase):
    def window(self):
        window = animated_launcher.AnimatedLauncher.__new__(animated_launcher.AnimatedLauncher)
        window.root = Mock()
        window.process = None
        window.events = queue.Queue()
        window.waiting_input = False
        window.output_tail = ""
        window.mode_id = lambda: "civilian"
        window.ai_enabled = Mock()
        window.ai_enabled.get.return_value = True
        window.status = Mock()
        window.append_log = Mock()
        window.set_running = Mock()
        window.enter_button = Mock()
        window.stop_button = Mock()
        window.manual_entry = Mock()
        window.manual_entry.get.return_value = ""
        return window

    def test_worker_start_uses_current_python_and_no_shell(self):
        window = self.window()
        with patch.object(animated_launcher.subprocess, "Popen") as popen, \
                patch.object(animated_launcher.threading, "Thread"):
            window.start("dry-run")
            command = popen.call_args.args[0]
            self.assertEqual(command[:4], [animated_launcher.sys.executable, "-X", "utf8", "-u"])
            self.assertIn("--worker", command)
            self.assertIn("--dry-run", command)
            self.assertNotIn("shell", popen.call_args.kwargs)
            self.assertEqual(popen.call_args.kwargs["cwd"], str(animated_launcher.config.BASE_DIR))
            window.start("apply")
            self.assertEqual(popen.call_count, 1)

    def test_fragmented_prompt_enables_exactly_one_enter(self):
        window = self.window()
        window.process = Mock()
        window.send_enter()
        window.process.stdin.write.assert_not_called()
        window.events.put(("text", "Press Enter to continue (Ctrl+"))
        window.poll_process()
        self.assertFalse(window.waiting_input)
        window.events.put(("text", "C to stop): "))
        window.poll_process()
        self.assertTrue(window.waiting_input)
        window.send_enter()
        window.process.stdin.write.assert_called_once_with("\n")
        window.process.stdin.flush.assert_called_once()
        self.assertFalse(window.waiting_input)
        window.send_enter()
        self.assertEqual(window.process.stdin.write.call_count, 1)

    def test_input_text_is_not_copied_into_log(self):
        window = self.window()
        window.process = Mock()
        window.waiting_input = True
        window.manual_entry.get.return_value = "private input"
        window.send_enter()
        self.assertNotIn("private input", str(window.append_log.call_args))

    def test_exit_releases_handles_and_reenables_actions(self):
        window = self.window()
        process = window.process = Mock()
        window.events.put(("text", "Finished\n"))
        window.events.put(("exit", 0))
        window.poll_process()
        self.assertIsNone(window.process)
        process.stdin.close.assert_called_once()
        process.stdout.close.assert_called_once()
        window.set_running.assert_called_once_with(False)

    def test_stop_sends_interrupt_instead_of_terminating(self):
        window = self.window()
        window.process = Mock()
        window.process.poll.return_value = None
        window.stop()
        expected = signal.CTRL_BREAK_EVENT if animated_launcher.os.name == "nt" else signal.SIGINT
        window.process.send_signal.assert_called_once_with(expected)
        window.process.terminate.assert_not_called()

    def test_windows_worker_handles_break_as_keyboard_interrupt(self):
        with patch.object(animated_launcher.signal, "signal") as register, \
                patch("main.main", return_value=0) as run:
            self.assertEqual(animated_launcher.run_worker(["--list-modes"]), 0)
            if hasattr(signal, "SIGBREAK"):
                register.assert_called_once_with(signal.SIGBREAK, signal.default_int_handler)
            run.assert_called_once_with(["--list-modes"])


if __name__ == "__main__":
    unittest.main()
