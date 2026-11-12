import unittest
from unittest.mock import Mock, patch

from core.instalock import AGENTS
from core.instalock_controller import InstalockController
from ui.instalock_overlay import AgentPickerWindow, InstalockOverlayManager, is_picker_hotkey
from ui.console_panel import ConsolePanel


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.save = Mock()
        self.controller = InstalockController({"instalock_agent_id": AGENTS["Jett"], "instalock_delay_seconds": 5}, self.save)

    def test_preferences_do_not_arm_or_connect(self):
        with patch.object(self.controller.engine.client, "session") as session:
            self.controller.select_agent("Sova")
            self.controller.set_delay("8")
            self.assertEqual(self.controller.selected_agent_id, AGENTS["Sova"])
            self.assertEqual(self.controller.delay_seconds, 8)
            self.assertFalse(self.controller.engine.running)
            session.assert_not_called()

    def test_armed_controller_cannot_change_preferences(self):
        with patch.object(type(self.controller.engine), "running", new_callable=lambda: property(lambda self: True)):
            self.controller.select_agent("Sova")
            self.controller.set_delay(9)
        self.assertEqual(self.controller.selected_agent_id, AGENTS["Jett"])
        self.assertEqual(self.controller.delay_seconds, 5)
        self.save.assert_not_called()

    def test_invalid_delay_does_not_corrupt_shared_value(self):
        for value in ("", "abc", -1, 61, "2.5"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.controller.set_delay(value)
        self.assertEqual(self.controller.delay_seconds, 5)

    def test_receipt_expires_without_replay_after_alt_tab(self):
        self.controller.engine.verified_lock = (AGENTS["Jett"], 104)
        with patch("core.instalock_controller.time.monotonic", return_value=101):
            self.assertEqual(self.controller.overlay_payload(), (AGENTS["Jett"], "LOCK VERIFIED"))
        with patch("core.instalock_controller.time.monotonic", return_value=104):
            self.assertIsNone(self.controller.overlay_payload())


class HotkeyTests(unittest.TestCase):
    def manager(self):
        root = Mock()
        controller = InstalockController({}, Mock())
        return InstalockOverlayManager(root, controller, Mock())

    def test_hook_only_signals_and_collision_preserves_resolution_binding(self):
        manager = self.manager()
        with patch("ui.instalock_overlay.keyboard.add_hotkey", return_value="overlay-handle") as add, \
                patch("ui.instalock_overlay.keyboard.remove_hotkey") as remove:
            manager.refresh_hotkey("f9")
            callback = add.call_args.args[1]
            callback()
            self.assertTrue(manager.toggle_requested.is_set())
            self.assertIsNone(manager.picker)
            manager.refresh_hotkey("I+Shift+Control")
            remove.assert_called_once_with("overlay-handle")
            self.assertIsNone(manager.hotkey_handle)
        manager.shutdown()

    def test_reserved_chord_recognizes_modifier_aliases(self):
        self.assertTrue(is_picker_hotkey("shift + left control + i"))
        self.assertFalse(is_picker_hotkey("ctrl+i"))

    def test_resolution_rebind_removes_only_its_previous_handle(self):
        panel = Mock(instalock_controller=InstalockController({}, Mock()), current_hotkey="f9", resolution_hotkey_handle="old-resolution")
        with patch("ui.console_panel.keyboard.add_hotkey", return_value="new-resolution"), \
                patch("ui.console_panel.keyboard.remove_hotkey") as remove, \
                patch("ui.console_panel.keyboard.unhook_all_hotkeys") as remove_all:
            self.assertTrue(ConsolePanel.setup_hotkey(panel, "f8"))
            remove.assert_called_once_with("old-resolution")
            remove_all.assert_not_called()
            self.assertEqual(panel.resolution_hotkey_handle, "new-resolution")

    def test_new_resolution_binding_cannot_steal_picker_chord(self):
        panel = Mock(instalock_controller=InstalockController({}, Mock()), current_hotkey="f9", resolution_hotkey_handle="resolution")
        with patch("ui.console_panel.keyboard.add_hotkey") as add:
            self.assertFalse(ConsolePanel.setup_hotkey(panel, "ctrl+shift+i"))
            add.assert_not_called()

    def test_hotkey_outside_game_never_opens_or_arms(self):
        manager = self.manager()
        manager.toggle_requested.set()
        with patch("ui.instalock_overlay.valorant_foreground_window", return_value=0), \
                patch("ui.instalock_overlay.AgentPickerWindow") as window:
            manager.poll()
            window.assert_not_called()
        self.assertFalse(manager.controller.engine.running)
        manager.shutdown()

    def test_reopen_reuses_picker_and_alt_tab_does_not_restore_focus(self):
        manager = self.manager()
        with patch("ui.instalock_overlay.valorant_foreground_window", return_value=100) as game, \
                patch("ui.instalock_overlay.AgentPickerWindow") as window, \
                patch.object(manager, "picker_owns_focus", return_value=True) as owns, \
                patch("ui.instalock_overlay.restore_game_focus") as restore:
            manager.show_picker()
            manager.hide_picker(True)
            restore.assert_called_once_with(100)
            manager.show_picker()
            window.assert_called_once()
            game.return_value = 0
            owns.return_value = False
            restore.reset_mock()
            manager.poll()
            restore.assert_not_called()
            self.assertFalse(manager.picker_visible)
        self.assertFalse(manager.controller.engine.running)
        manager.shutdown()

    def test_failed_resolution_unbind_rolls_back_new_registration(self):
        panel = Mock(instalock_controller=InstalockController({}, Mock()), current_hotkey="f9", resolution_hotkey_handle="old-resolution")
        with patch("ui.console_panel.keyboard.add_hotkey", return_value="new-resolution"), \
                patch("ui.console_panel.keyboard.remove_hotkey", side_effect=[ValueError(), None]) as remove:
            self.assertFalse(ConsolePanel.setup_hotkey(panel, "f8"))
            self.assertEqual([c.args[0] for c in remove.call_args_list], ["old-resolution", "new-resolution"])
            self.assertEqual(panel.resolution_hotkey_handle, "old-resolution")

    def test_custom_hotkey_persists_and_replaces_only_overlay(self):
        manager = self.manager()
        manager.hotkey_handle = "old-picker"
        manager.resolution_key = "f9"
        with patch("ui.instalock_overlay.keyboard.add_hotkey", return_value="new-picker") as add, patch("ui.instalock_overlay.keyboard.remove_hotkey") as remove:
            manager.set_hotkey("ctrl+alt+i")
            remove.assert_called_once_with("old-picker")
            self.assertEqual(add.call_args.args[0], "ctrl+alt+i")
            manager.controller.save_config.assert_called_once_with("instalock_overlay_hotkey", "ctrl+alt+i")
            restored = InstalockController({"instalock_overlay_hotkey": manager.controller.overlay_hotkey}, Mock())
            self.assertEqual(restored.overlay_hotkey, "ctrl+alt+i")
            self.assertFalse(restored.engine.running)
            manager.shutdown()

    def test_overlay_conflict_invalid_and_failed_registration_preserve_old_key(self):
        manager = self.manager()
        manager.hotkey_handle = "old-picker"
        manager.resolution_key = "ctrl+alt+i"
        with patch("ui.instalock_overlay.keyboard.add_hotkey", side_effect=ValueError()) as add, patch("ui.instalock_overlay.keyboard.remove_hotkey") as remove:
            for key in ("i+alt+control", "", "a,b", "not-a-real-key", "f8"):
                with self.subTest(key=key), self.assertRaises(ValueError):
                    manager.set_hotkey(key)
            self.assertEqual(manager.hotkey_handle, "old-picker")
            self.assertEqual(manager.controller.overlay_hotkey, "ctrl+shift+i")
            manager.controller.save_config.assert_not_called()
            remove.assert_not_called()
            manager.shutdown()

    def test_resolution_cannot_steal_custom_overlay_key(self):
        controller = InstalockController({"instalock_overlay_hotkey": "ctrl+alt+i"}, Mock())
        panel = Mock(instalock_controller=controller, current_hotkey="f9", resolution_hotkey_handle="resolution")
        with patch("ui.console_panel.keyboard.add_hotkey") as add, patch("ui.console_panel.keyboard.remove_hotkey"):
            self.assertFalse(ConsolePanel.setup_hotkey(panel, "alt+control+i"))
            add.assert_not_called()
            self.assertTrue(ConsolePanel.setup_hotkey(panel, "ctrl+shift+i"))

    def test_picker_geometry_accounts_for_dpi_and_small_primary_screen(self):
        import re
        for scale in (1, 1.25, 1.5):
            for width, height in ((1920, 1080), (1024, 768)):
                window = Mock(_screen_size=None)
                window._get_window_scaling.return_value = scale
                window.winfo_screenwidth.return_value = width
                window.winfo_screenheight.return_value = height
                AgentPickerWindow.place_on_screen(window)
                w, h, x, y = map(int, re.fullmatch(r"(\d+)x(\d+)\+(\d+)\+(\d+)", window.geometry.call_args.args[0]).groups())
                self.assertLessEqual(x + round(w * scale), width)
                self.assertLessEqual(y + round(h * scale), height)
