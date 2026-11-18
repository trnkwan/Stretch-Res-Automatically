from collections import deque
from types import SimpleNamespace
from unittest.mock import Mock, patch
import unittest
from ui.console_panel import ConsolePanel

class ExpiryTests(unittest.TestCase):
    def panel(self, seconds):
        panel=SimpleNamespace(
            log_expirations=deque([(0, 3),(9, 1)]),console_box=Mock(),after=Mock(),
            _root=lambda: SimpleNamespace(vasr_theme={"cli_auto_clear": seconds}),
            expire_console_lines=Mock(),
        )
        return panel

    def test_only_old_lines_expire_and_manual_clear_discards_old_timers(self):
        panel=self.panel(10)
        with patch("ui.console_panel.monotonic",return_value=15):
            ConsolePanel.expire_console_lines(panel)
        panel.console_box.delete.assert_called_once_with("1.0","4.0")
        self.assertEqual(list(panel.log_expirations),[(9,1)])
        ConsolePanel.clear_console(panel)
        self.assertFalse(panel.log_expirations)

    def test_off_preserves_lines(self):
        panel=self.panel(0)
        ConsolePanel.expire_console_lines(panel)
        panel.console_box.delete.assert_not_called()
        self.assertEqual(len(panel.log_expirations),2)
