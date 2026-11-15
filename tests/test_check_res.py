import unittest
from core.display import check_presets


class CheckResTests(unittest.TestCase):
    def test_reports_missing_modes_and_ignores_display_suffix(self):
        self.assertEqual(
            check_presets({"MATCH_RES": "1080x1080", "NATIVE_DESKTOP": "1920x1080 (native)"},
                          ["1920x1080"]),
            {"MATCH_RES": "1080x1080"},
        )
from unittest.mock import Mock, call, patch

from ui.left_panel import LeftPanel


class TrialTests(unittest.TestCase):
    def test_timeout_restores_original_without_persisting_trial(self):
        panel = Mock(res_trial=False, temporary_match=None)
        dialog = Mock()
        with patch("ui.left_panel.get_supported_resolutions", return_value=["1080x1080"]), patch(
            "ui.left_panel.get_current_resolution", side_effect=[(1920, 1080), (1080, 1080)]
        ), patch("ui.left_panel.set_windows_resolution", return_value=(True, "")) as switch, patch(
            "ui.left_panel.tk.Toplevel", return_value=dialog
        ), patch("ui.left_panel.ttk"):
            LeftPanel.try_resolution(panel, Mock(), "1080x1080")
        dialog.after.assert_called_once_with(10000, dialog.destroy)
        self.assertEqual(switch.call_args_list, [
            call(1080, 1080, temporary=True), call(1920, 1080, temporary=True)
        ])
        self.assertIsNone(panel.temporary_match)
        self.assertFalse(panel.res_trial)
from unittest.mock import patch

from core.display import get_primary_display_adapter


class AdapterTests(unittest.TestCase):
    def test_skips_secondary_adapter(self):
        def enumerate_device(_name, index, pointer, _flags):
            pointer._obj.DeviceString = ("Secondary", "Microsoft Basic Display Adapter")[index]
            pointer._obj.StateFlags = (0, 4)[index]
            return True

        with patch("core.display.user32.EnumDisplayDevicesW", side_effect=enumerate_device):
            self.assertEqual(get_primary_display_adapter(), "Microsoft Basic Display Adapter")
