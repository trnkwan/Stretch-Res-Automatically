"""Manual Windows smoke check; does not change resolution or tune processes."""
import subprocess
import faulthandler
import sys
import time
import threading
from pathlib import Path
from unittest.mock import Mock, PropertyMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.instance import SingleInstance
from ui.app import StretchResApp
from ui.osd import OSDOverlay
from core.desktop_color import DesktopSaturation, FocusSaturation
from test_color import ColorTests
from test_desktop_color import API
from core.instalock import AGENTS
from core.instalock_controller import InstalockController
from ui.instalock_panel import InstalockPanel


def check():
    print("Smoke: starting singleton check", flush=True)
    instance = SingleInstance()
    app = None
    try:
        assert instance.is_primary, "Close the running VASR before this smoke check"
        subprocess.run([sys.executable, "main.py"], check=True, timeout=15)
        assert instance.restore_requested(), "Second launch did not request restore"
        print("Smoke: creating GUI with fake display backends", flush=True)
        engine = ColorTests().engine()
        engine.auto_boost_active = False
        engine.nvidia.init = lambda: True
        engine.amd.init = lambda: False
        engine.amd.cleanup = lambda: None
        fake_api = API()
        focus = [False]
        engine.desktop_saturation = DesktopSaturation(fake_api)
        engine.focus_saturation = FocusSaturation(engine.desktop_saturation, lambda: focus[0])
        with patch("ui.console_panel.ColorEngine", return_value=engine), patch("ui.console_panel.ConsolePanel.api_watcher_thread"), patch("ui.console_panel.ConsolePanel.setup_hotkey"), patch("ui.left_panel.LeftPanel.telemetry_loop"), patch("ui.instalock_overlay.InstalockOverlayManager.refresh_hotkey"):
            app = StretchResApp()
        app.update()
        console = app.console_panel
        print("Smoke: checking opt-in INSTALOCK tab without network", flush=True)
        console.switch_dock_tab("instalock")
        app.update()
        assert console.instalock_view.winfo_height() > console.winfo_height() - 60
        assert not console.instalock_view.engine.running
        assert console.instalock_view.engine.stop_event.is_set()
        assert not console.console_box.winfo_manager()
        assert not console.color_view.winfo_manager()
        assert console.btn_tab_instalock.cget("text_color") == "#00f0ff"
        panel = console.instalock_view
        manager = console.instalock_manager
        assert len(panel.agent_buttons) == len(panel.agent_images) == 29
        assert not panel.asset_errors
        for geometry in ("980x700", "1280x820"):
            app.geometry(geometry)
            app.update()
            assert 2 <= panel.columns <= 5
            assert panel.controls.winfo_y() + panel.controls.winfo_height() <= panel.winfo_height()
            assert panel.delay_plus.winfo_rootx() + panel.delay_plus.winfo_width() < panel.toggle_button.winfo_rootx(), "Delay overlaps ARM"
            assert all(card.winfo_x() + card.winfo_width() <= panel.agent_grid.winfo_width() + 2 for card in panel.agent_cards.values()), "Agent cards overflow"
        fake_client = Mock()
        fake_client.subject = "smoke-player"
        entered = threading.Event()
        def read_session():
            entered.set()
            return {"subject": "smoke-player", "loopState": "MENUS"}
        fake_client.session.side_effect = read_session
        panel.engine.client = fake_client
        with patch.object(panel.controller, "save_config") as save:
            panel.agent_buttons["Jett"].invoke()
            save.assert_called_once_with("instalock_agent_id", AGENTS["Jett"])
            assert panel.agent_cards["Jett"].cget("border_color") == "#00f0ff"
            panel.delay_entry.delete(0, "end")
            panel.delay_entry.insert(0, "abc")
            panel.toggle()
            assert not panel.engine.running
            panel.delay_entry.delete(0, "end")
            panel.delay_entry.insert(0, "8")
            panel.toggle()
            assert entered.wait(1)
            panel.after_cancel(panel.poll_id)
            panel.poll()
            assert panel.engine.running and all(button.cget("state") == "disabled" for button in panel.agent_buttons.values())
            assert panel.engine.delay_seconds == 8 and panel.delay_entry.cget("state") == "disabled"
            save.assert_any_call("instalock_delay_seconds", 8)
            panel.toggle()
            panel.engine.thread.join(1)
            assert not panel.engine.running
            fake_client.choose.assert_not_called()
        restarted = InstalockPanel(console, InstalockController({"instalock_agent_id": AGENTS["Jett"], "instalock_enabled": True,
                                             "instalock_delay_seconds": 8}, Mock()))
        assert restarted.selected_agent_id == AGENTS["Jett"] and not restarted.engine.running
        assert restarted.delay_entry.get() == "8"
        assert restarted.engine.stop_event.is_set()
        restarted.destroy()
        print("Smoke: checking agent countdown overlay with fake foreground", flush=True)
        with patch("ui.instalock_overlay.valorant_foreground_window", return_value=True) as foreground, \
                patch.object(type(panel.engine), "running", new_callable=PropertyMock, return_value=True):
            panel.engine.stop_event.clear()
            panel.engine.overlay = (AGENTS["Jett"], "CHỜ 5s")
            manager.update_osd()
            app.update()
            overlay = manager.osd
            assert overlay.winfo_exists()
            assert "Jett" in overlay.title_label.cget("text")
            assert overlay.message_label.cget("text") == "CHỜ 5s"
            assert overlay._duration_ms is None
            manager.osd.destroy()
            manager.osd = None
            fake_overlay = Mock()
            def create_overlay(*args, **kwargs):
                manager.update_osd()
                return fake_overlay
            with patch("ui.instalock_overlay.InstalockOverlay", side_effect=create_overlay) as create:
                manager.update_osd()
                create.assert_called_once()
            manager.osd = None
            manager.update_osd()
            overlay = manager.osd
            panel.engine.overlay = (AGENTS["Jett"], "CHỜ 4s")
            manager.update_osd()
            assert manager.osd is overlay and overlay.message_label.cget("text") == "CHỜ 4s"
            resolution_osd = OSDOverlay(app, "RES TEST", "RESOLUTION", "MOCK")
            app.update()
            app.after(30, app.quit)
            app.mainloop()
            assert overlay.winfo_exists() and resolution_osd.winfo_exists()
            assert overlay.winfo_y() < resolution_osd.winfo_y()
            resolution_osd.destroy()
            foreground.return_value = False
            manager.update_osd()
            assert manager.osd is None and not overlay.winfo_exists()
            foreground.return_value = True
            manager.update_osd()
            assert manager.osd is not None
            panel.engine.overlay = None
            panel.engine.verified_lock = (AGENTS["Jett"], 104)
            with patch("core.instalock_controller.time.monotonic", return_value=101):
                manager.update_osd()
                assert manager.osd.message_label.cget("text") == "LOCK VERIFIED"
                assert manager.osd.message_label.cget("text_color") == "#00c950"
            with patch("core.instalock_controller.time.monotonic", return_value=104):
                manager.update_osd()
                assert manager.osd is None
            panel.engine.stop()
            manager.update_osd()
            assert manager.osd is None
        print("Smoke: checking interactive picker shares one engine", flush=True)
        with patch("ui.instalock_overlay.valorant_foreground_window", return_value=100) as game, \
                patch.object(manager, "picker_owns_focus", return_value=True) as owns, \
                patch("ui.instalock_overlay.restore_game_focus") as restore, \
                patch.object(panel.controller, "save_config"):
            manager.show_picker()
            app.update()
            picker = manager.picker.panel
            assert picker.controller is panel.controller and picker.engine is panel.engine
            assert manager.picker_visible and not panel.engine.running
            assert manager.picker.winfo_width() <= 480 and manager.picker.winfo_height() <= 680
            picker.agent_buttons["Sova"].invoke()
            panel.sync_preferences()
            assert panel.selected_agent_id == AGENTS["Sova"]
            panel.delay_entry.delete(0, "end")
            panel.delay_entry.insert(0, "7")
            panel.on_delay_changed()
            picker.sync_preferences()
            assert picker.delay_entry.get() == "7"
            entered.clear()
            picker.toggle()
            assert entered.wait(1)
            assert picker.engine.thread is panel.engine.thread
            panel.on_agent_selected("Jett")
            assert panel.selected_agent_id == AGENTS["Sova"], "Armed selection must stay immutable"
            manager.hide_picker(True)
            assert panel.engine.running and not manager.picker_visible
            restore.assert_called_once_with(100)
            manager.show_picker()
            game.return_value = 0
            owns.return_value = False
            restore.reset_mock()
            app.after_cancel(manager.poll_id)
            manager.poll()
            assert not manager.picker_visible and panel.engine.running
            restore.assert_not_called()
            panel.toggle()
            panel.engine.thread.join(1)
            fake_client.choose.assert_not_called()
        print("Smoke: checking COLOR controls", flush=True)
        console.switch_dock_tab("color")
        faulthandler.dump_traceback_later(5, exit=True)
        app.update()
        faulthandler.cancel_dump_traceback_later()
        assert console.color_view.winfo_height() > console.winfo_height() - 60
        assert not console.console_box.winfo_manager()
        assert not console.tuning_view.winfo_manager()
        assert not console.instalock_view.winfo_manager()
        assert console.btn_tab_color.cget("text_color") == "#00f0ff"
        assert console.btn_tab_cli.cget("text_color") == "#71717a"
        for label in (console.lbl_vibrance, console.lbl_auto_vibrance, console.lbl_extra_saturation):
            title, controls = label.master.master.winfo_children()
            assert title.winfo_x() + title.winfo_width() <= controls.winfo_x(), "COLOR controls overlap"
        assert console.color_header.winfo_x() + console.color_header.winfo_width() <= console.color_rescan_button.winfo_x()
        console.color_presets[2].invoke()
        assert engine.nvidia.value == 175
        console.lbl_vibrance._carousel_buttons[0].invoke()
        assert engine.nvidia.value == 160, "Carousel did not follow preset selection"
        console.on_auto_vibrance_selected("[ 175% IN-GAME ]")
        console.update_auto_color(True)
        assert engine.nvidia.value == 175
        console.update_auto_color(False)
        assert engine.nvidia.value == 160
        console.on_auto_vibrance_selected("[ 150% IN-GAME ]")
        console.update_auto_color(True)
        console.on_auto_vibrance_selected("[ 200% IN-GAME ]")
        console.update_auto_color(True)
        assert engine.nvidia.value == 200 and engine._desktop == 160
        console.apply_vibrance_raw(175)
        assert not engine.auto_boost_active and engine.nvidia.value == 175
        console.on_extra_saturation_selected("150%")
        assert fake_api.writes == 0
        focus[0] = True
        console.on_extra_saturation_selected("150%")
        assert engine.desktop_saturation.percent == 150
        focus[0] = False
        engine.focus_saturation.tick()
        assert engine.desktop_saturation.percent == 100
        engine.nvidia.available = False
        console.refresh_color_ui()
        assert all(button.cget("state") == "disabled" for button in console.color_presets)
        engine.nvidia.available = True
        console.refresh_color_ui()
        print("Smoke: checking existing tabs and tray", flush=True)
        console.switch_dock_tab("tuning")
        app.update()
        assert not console.console_box.winfo_manager()
        assert not console.cli_dock.winfo_manager()
        assert console.tuning_view.winfo_height() > console.winfo_height() - 60
        for column in console.tuning_view.winfo_children()[0].winfo_children():
            for card in column.winfo_children():
                label, controls = card.winfo_children()
                assert label.winfo_x() + label.winfo_width() <= controls.winfo_x(), "Tuning controls overlap"
        console.switch_dock_tab("cli")
        app.update()
        assert not console.tuning_view.winfo_manager()
        assert console.console_box.winfo_height() > console.winfo_height() - 90
        with patch("ui.app.pystray.Icon"):
            app.hide_to_tray()
            assert app.state() == "withdrawn"
            app.restore_from_tray()
            app.update()
            assert app.state() == "normal"
        start = time.monotonic()
        osd = OSDOverlay(app, "VASR // TEST", "DURATION", "5 SECONDS")
        app.after(5200, app.quit)
        app.mainloop()
        print("Smoke: checking graceful exit and rollback", flush=True)
        assert not osd.winfo_exists()
        assert 5 <= time.monotonic() - start < 6
        console.on_auto_vibrance_selected("[ 200% IN-GAME ]")
        console.update_auto_color(True)
        engine.nvidia.fail = True
        app.quit_app()
        app.update()
        assert app.winfo_exists() and engine._original == 175, "Failed restore discarded recovery state"
        engine.nvidia.fail = False
        console.cmd_entry.insert(0, "exit")
        console.execute_command()
        assert engine.nvidia.value == 175 and not engine.auto_boost_active
        app = None
        print("PASS: COLOR presets, Auto-Vibrance, focus saturation, unsupported controls, CLI exit/restore, singleton, tray, tabs, 5-second OSD; all display writes mocked")
    finally:
        if app is not None:
            app.destroy()
        instance.close()


if __name__ == "__main__":
    check()
