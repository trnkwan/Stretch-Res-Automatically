import unittest
from unittest.mock import patch

from ui.log_overlay import LogOverlay


class LogOverlayTests(unittest.TestCase):
    def test_positions_at_game_edge_without_activation(self):
        overlay = LogOverlay.__new__(LogOverlay)
        overlay.hwnd = 42
        overlay.step = 4
        with patch("ui.log_overlay.user32") as win:
            def game_rect(hwnd, rect):
                rect._obj.left = -1440
                rect._obj.right = 0
                rect._obj.top = 20
                rect._obj.bottom = 1100
                return 1

            win.GetWindowRect.side_effect = game_rect
            overlay.position(99)
            win.SetWindowPos.assert_called_once_with(42, -1, -1440, 20, 1440, 360, 0x0010)


if __name__ == "__main__":
    unittest.main()
