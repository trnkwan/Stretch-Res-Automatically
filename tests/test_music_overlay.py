import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from core.music_overlay import MusicOverlayBridge
from ui.left_panel import LeftPanel
from ui.app import StretchResApp


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.directory = TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.directory.cleanup)
        self.bridge = MusicOverlayBridge(Mock())
        self.bridge.state_file = Path(self.directory.name) / "state.json"

    def test_snapshot_uses_actual_readback_not_requested_profile(self):
        with patch("core.music_overlay.get_current_resolution", return_value=(1280, 960)), patch("core.music_overlay.load_config", return_value={"NATIVE_DESKTOP": "1920x1080 (native)"}):
            state = self.bridge.publish("MATCH_RES")
        self.assertEqual((state["Width"], state["Height"]), (1280, 960))
        self.assertEqual(state["NativeWidth"], 1920)
        self.assertFalse(state["Enabled"])
        self.assertIn("f9", state["ReservedHotkeys"])
        self.assertEqual(json.loads(self.bridge.state_file.read_text()), state)
        self.assertFalse(self.bridge.state_file.with_suffix(".tmp").exists())

    def test_failed_publish_preserves_previous_snapshot(self):
        self.bridge.state_file.write_text("old")
        with patch("core.music_overlay.get_current_resolution", side_effect=OSError("readback failed")):
            self.bridge.resolution_applied("MATCH_RES")
        self.assertEqual(self.bridge.state_file.read_text(), "old")
        self.bridge.log.assert_called_once()

    def test_atomic_replace_failure_preserves_previous_snapshot(self):
        self.bridge.state_file.write_text("old")
        with patch("core.music_overlay.get_current_resolution", return_value=(1080, 1080)), patch("core.music_overlay.load_config", return_value={}), patch("core.music_overlay.os.replace", side_effect=PermissionError("locked")):
            self.bridge.resolution_applied("MATCH_RES")
        self.assertEqual(self.bridge.state_file.read_text(), "old")

    def test_helper_receives_parent_and_state_path(self):
        with patch.object(self.bridge, "publish"), patch("core.music_overlay.Path.is_file", return_value=True), patch("core.music_overlay.subprocess.Popen") as popen:
            self.assertTrue(self.bridge.start())
        command = popen.call_args.args[0]
        self.assertIn("--parent-pid", command)
        self.assertEqual(command[command.index("--vasr-state") + 1], str(self.bridge.state_file))
        self.bridge.process.poll.return_value = None
        with patch.object(self.bridge, "publish"):
            self.assertTrue(self.bridge.start())
        popen.assert_called_once()
        self.assertTrue(self.bridge.enabled)

    def test_settings_start_disabled_helper_and_publish_new_request(self):
        process = Mock()
        process.poll.return_value = None
        with patch("core.music_overlay.get_current_resolution", return_value=(1280, 1024)), patch("core.music_overlay.load_config", return_value={}), patch("core.music_overlay.Path.is_file", return_value=True), patch("core.music_overlay.subprocess.Popen", return_value=process) as launch:
            self.assertTrue(self.bridge.open_settings())
            first = json.loads(self.bridge.state_file.read_text())
            self.assertFalse(first["Enabled"])
            self.assertTrue(first["SettingsRequest"])
            self.assertTrue(self.bridge.open_settings())
            second = json.loads(self.bridge.state_file.read_text())
            self.assertNotEqual(first["SettingsRequest"], second["SettingsRequest"])
            self.assertTrue(self.bridge.start())
            self.assertTrue(json.loads(self.bridge.state_file.read_text())["Enabled"])
            launch.assert_called_once()

    def test_settings_for_enabled_helper_do_not_turn_it_off(self):
        self.bridge.process = Mock()
        self.bridge.process.poll.return_value = None
        self.bridge.enabled = True
        with patch("core.music_overlay.get_current_resolution", return_value=(1920, 1080)), patch("core.music_overlay.load_config", return_value={"hotkey": "f8", "instalock_overlay_hotkey": "f7"}):
            self.assertTrue(self.bridge.open_settings())
        state = json.loads(self.bridge.state_file.read_text())
        self.assertTrue(state["Enabled"])
        self.assertEqual(state["ReservedHotkeys"], ["f8", "f7"])

    def test_console_command_uses_advertised_capabilities_and_one_pending_slot(self):
        self.bridge.enabled = True
        self.bridge.process = Mock(pid=123)
        self.bridge.process.poll.return_value = None
        self.bridge.console_path.with_suffix(".json").write_text(
            json.dumps({"Text": "Track", "Actions": ["seek-forward", "toggle"]})
        )
        self.bridge.console_command("next")
        command = self.bridge.console_path.with_suffix(".cmd")
        self.assertFalse(command.exists())
        self.bridge.console_command("seek-forward")
        self.bridge.console_command("toggle")
        self.assertEqual(command.read_text(), "seek-forward")
        self.assertEqual(self.bridge.console_status(), ("Sending…  |  Track", ()))

    def test_failed_launch_reports_failure(self):
        with patch("core.music_overlay.Path.is_file", return_value=False):
            self.assertFalse(self.bridge.start())
        self.assertFalse(self.bridge.running)


class ResolutionHookTests(unittest.TestCase):
    def panel(self):
        return SimpleNamespace(log=Mock(), resolution_callback=Mock(), winfo_toplevel=Mock())

    def test_success_notifies_both_manual_and_auto_shared_path(self):
        panel = self.panel()
        with patch("ui.left_panel.user32.GetSystemMetrics", side_effect=[1920, 1080]), patch("ui.left_panel.set_windows_resolution", return_value=(True, "ok")), patch("ui.left_panel.OSDOverlay"):
            LeftPanel.apply_res(panel, 1080, 1080, "MATCH_RES")
        panel.resolution_callback.assert_called_once_with("MATCH_RES")

    def test_already_active_also_publishes(self):
        panel = self.panel()
        with patch("ui.left_panel.user32.GetSystemMetrics", side_effect=[1080, 1080]), patch("ui.left_panel.set_windows_resolution") as switch:
            LeftPanel.apply_res(panel, 1080, 1080, "MATCH_RES")
        switch.assert_not_called()
        panel.resolution_callback.assert_called_once_with("MATCH_RES")

    def test_failed_resolution_does_not_publish(self):
        panel = self.panel()
        with patch("ui.left_panel.user32.GetSystemMetrics", side_effect=[1920, 1080]), patch("ui.left_panel.set_windows_resolution", return_value=(False, "failed")), patch("ui.left_panel.OSDOverlay"):
            LeftPanel.apply_res(panel, 1080, 1080, "MATCH_RES")
        panel.resolution_callback.assert_not_called()


class AppMusicControlsTests(unittest.TestCase):
    def test_single_tray_routes_music_commands_to_main_thread(self):
        app = SimpleNamespace(withdraw=Mock(), tray_icon=None, create_tray_image=Mock(),
                              after=Mock(), restore_from_tray=Mock(), toggle_music_overlay=Mock(),
                              open_music_settings=Mock(), quit_app=Mock())
        with patch("ui.app.os.path.exists", return_value=False), patch("ui.app.pystray.Icon") as icon, patch("ui.app.threading.Thread"):
            StretchResApp.hide_to_tray(app)
            menu = icon.call_args.args[3]
            items = tuple(menu.items)
            self.assertEqual([item.text for item in items], ["OPEN VASR_TERMINAL", "MUSIC ON / OFF", "MUSIC SETTINGS", "EXIT"])
            items[1](None)
            app.after.assert_called_with(0, app.toggle_music_overlay)
            items[2](None)
            app.after.assert_called_with(0, app.open_music_settings)
            app.toggle_music_overlay.assert_not_called()
            app.open_music_settings.assert_not_called()
            StretchResApp.hide_to_tray(app)
            icon.assert_called_once()

    def test_settings_button_does_not_enable_overlay_or_save_toggle(self):
        bridge = Mock()
        app = SimpleNamespace(music_overlay=bridge)
        with patch("ui.app.save_config") as save:
            StretchResApp.open_music_settings(app)
        bridge.open_settings.assert_called_once()
        bridge.start.assert_not_called()
        save.assert_not_called()

    def test_toggle_enables_a_settings_only_helper(self):
        bridge = Mock(running=True, enabled=False)
        bridge.start.return_value = True
        app = SimpleNamespace(music_overlay=bridge, console_panel=Mock())
        with patch("ui.app.save_config") as save:
            StretchResApp.toggle_music_overlay(app)
        bridge.start.assert_called_once()
        bridge.stop.assert_not_called()
        save.assert_called_once_with({"music_overlay_enabled": True})

    def test_toggle_stops_an_enabled_helper(self):
        bridge = Mock(running=True, enabled=True)
        bridge.stop.return_value = True
        app = SimpleNamespace(music_overlay=bridge, console_panel=Mock())
        with patch("ui.app.save_config") as save:
            StretchResApp.toggle_music_overlay(app)
        bridge.stop.assert_called_once()
        save.assert_called_once_with({"music_overlay_enabled": False})


if __name__ == "__main__":
    unittest.main()
