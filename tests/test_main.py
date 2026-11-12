import ctypes
import runpy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import main


class StartupTests(unittest.TestCase):
    def test_admin_status_uses_windows_result(self):
        with patch.object(ctypes.windll, "shell32") as shell:
            shell.IsUserAnAdmin.return_value = 1
            self.assertEqual(main.is_admin(), 1)

    def test_expected_admin_query_errors_fall_back(self):
        for error in (AttributeError("unavailable"), OSError("denied")):
            with (
                self.subTest(error=error),
                patch.object(ctypes.windll, "shell32") as shell,
            ):
                shell.IsUserAnAdmin.side_effect = error
                self.assertFalse(main.is_admin())

    def test_programming_errors_are_not_swallowed(self):
        with patch.object(ctypes.windll, "shell32") as shell:
            shell.IsUserAnAdmin.side_effect = RuntimeError("unexpected")
            with self.assertRaises(RuntimeError):
                main.is_admin()

    def test_failed_relaunch_is_logged_and_exits_with_failure(self):
        with (
            patch.object(ctypes.windll, "shell32") as shell,
            patch.object(sys, "frozen", True, create=True),
            patch("logging.exception") as log,
            patch("core.instance.SingleInstance") as instance,
        ):
            shell.IsUserAnAdmin.return_value = 0
            shell.ShellExecuteW.side_effect = OSError("launch failed")
            with self.assertRaises(SystemExit) as stopped:
                runpy.run_path(str(Path(main.__file__)), run_name="__main__")
            self.assertEqual(stopped.exception.code, 1)
            log.assert_called_once_with("Failed to relaunch VASR as administrator")
            instance.assert_not_called()
