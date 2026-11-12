from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from core import config
from core.instance import SingleInstance


class ConfigTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / "VASR" / "config.json"
        self.patcher = patch.object(config, "CONFIG_FILE", self.path)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def test_resolutions_and_console_settings_survive_each_other(self):
        config.save_config({"MATCH_RES": "1440x1080"})
        config.save_config({"hotkey": "f8", "log_watcher": False})
        config.save_config({"MATCH_RES": "1280x960"})
        saved = config.load_config()
        self.assertEqual(saved["MATCH_RES"], "1280x960")
        self.assertEqual(saved["hotkey"], "f8")
        self.assertIs(saved["log_watcher"], False)
        self.assertFalse(self.path.with_suffix(".tmp").exists())

    def test_frozen_legacy_config_comes_from_executable_directory(self):
        executable = Path(self.directory.name) / "VASR_Driver.exe"
        legacy = executable.parent / "config.json"
        legacy.write_text('{"MATCH_RES": "1440x1080"}', encoding="utf-8")
        with patch.object(config.sys, "frozen", True, create=True), patch.object(config.sys, "executable", str(executable)):
            self.assertEqual(config.load_config()["MATCH_RES"], "1440x1080")
            config.save_config({"hotkey": "f7"})
        self.assertEqual(config.load_config()["MATCH_RES"], "1440x1080")

    def test_corrupt_config_is_not_overwritten(self):
        self.path.parent.mkdir()
        self.path.write_text("broken", encoding="utf-8")
        with self.assertRaises(ValueError):
            config.save_config({"hotkey": "f8"})
        self.assertEqual(self.path.read_text(encoding="utf-8"), "broken")

    def test_failed_replace_preserves_previous_config(self):
        config.save_config({"MATCH_RES": "1440x1080"})
        with patch.object(config.os, "replace", side_effect=PermissionError("locked")):
            with self.assertRaises(PermissionError):
                config.save_config({"MATCH_RES": "1280x960"})
        self.assertEqual(config.load_config()["MATCH_RES"], "1440x1080")


class InstanceTests(unittest.TestCase):
    def make_instance(self, error):
        kernel = Mock()
        kernel.CreateEventW.return_value = 100
        kernel.CreateMutexW.return_value = 200
        with patch("core.instance.ctypes.WinDLL", return_value=kernel), patch("core.instance.ctypes.get_last_error", return_value=error):
            instance = SingleInstance()
        self.addCleanup(instance.close)
        return instance, kernel

    def test_primary_polls_for_restore(self):
        instance, kernel = self.make_instance(0)
        self.assertTrue(instance.is_primary)
        kernel.SetEvent.assert_not_called()
        kernel.WaitForSingleObject.return_value = 258
        self.assertFalse(instance.restore_requested())
        kernel.WaitForSingleObject.return_value = 0
        self.assertTrue(instance.restore_requested())

    def test_second_launch_signals_primary_and_closes_handles(self):
        instance, kernel = self.make_instance(183)
        self.assertFalse(instance.is_primary)
        kernel.SetEvent.assert_called_once_with(100)
        instance.close()
        self.assertEqual(kernel.CloseHandle.call_count, 2)
        instance.close()
        self.assertEqual(kernel.CloseHandle.call_count, 2)


if __name__ == "__main__":
    unittest.main()
