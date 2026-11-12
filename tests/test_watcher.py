from datetime import datetime, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import psutil
from ui import console_panel as watcher


def timestamp(hour, minute=0):
    return datetime(2026, 10, 17, hour, minute, tzinfo=timezone.utc).timestamp()


class LogStateTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.log = root / 'VALORANT' / 'Saved' / 'Logs' / 'ShooterGame.log'
        self.log.parent.mkdir(parents=True)
        patcher = patch.dict(watcher.os.environ, {'LOCALAPPDATA': str(root)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def write(self, text):
        self.log.write_text(text, encoding='utf-8')

    def test_play_ignores_old_match_until_new_lobby_arrives(self):
        self.write('[2026.10.17-18.00.00:000] PlayerCameraReady: TRUE\n'
                   '[2026.10.17-19.00.01:000] Starting game engine\n')
        self.assertEqual(watcher.get_valorant_state_from_log(timestamp(19)), '')
        with self.log.open('a', encoding='utf-8') as stream:
            stream.write('[2026.10.17-19.00.10:000] Loopstate changed from INVALID to MENUS\n')
        self.assertEqual(watcher.get_valorant_state_from_log(timestamp(19)), 'MENUS')

    def test_current_match_is_detected_when_tool_opens_midgame(self):
        self.write('[2026.10.17-19.00.10:000] Loopstate changed from MENUS to INGAME\n')
        self.assertEqual(watcher.get_valorant_state_from_log(timestamp(19)), 'LOADING')
        with self.log.open('a', encoding='utf-8') as stream:
            stream.write('[2026.10.17-19.00.20:000] Gameplay started at local time 0.2\n')
        self.assertEqual(watcher.get_valorant_state_from_log(timestamp(19)), 'INGAME')

    def test_current_match_survives_log_noise_beyond_tail_window(self):
        self.write('[2026.10.17-19.00.20:000] PlayerCameraReady: TRUE\n'
                   + 'Unrelated diagnostic line\n' * 30000)
        self.assertEqual(watcher.get_valorant_state_from_log(timestamp(19)), 'INGAME')
        self.assertEqual(watcher.get_valorant_state_from_log(timestamp(20)), '')

    def test_new_lobby_wins_over_previous_camera_ready(self):
        self.write('[2026.10.17-19.00.20:000] PlayerCameraReady: TRUE\n'
                   '[2026.10.17-19.01.00:000] Loopstate changed from INGAME to MENUS\n')
        self.assertEqual(watcher.get_valorant_state_from_log(timestamp(19)), 'MENUS')

    def test_missing_log_and_untimestamped_events_do_not_trigger_match(self):
        self.assertEqual(watcher.get_valorant_state_from_log(timestamp(19)), '')
        self.write('PlayerCameraReady: TRUE\n[2026.99.99-19.00.00:000] PlayerCameraReady: TRUE\n')
        self.assertEqual(watcher.get_valorant_state_from_log(timestamp(19)), '')


class ProcessTests(unittest.TestCase):
    def test_launcher_is_not_the_game(self):
        launcher = Mock(info={'name': 'VALORANT.exe', 'create_time': 10})
        with patch.object(watcher.psutil, 'process_iter', return_value=[launcher]):
            self.assertEqual(watcher.get_valorant_process_start(), 0)

    def test_exact_game_returns_session_start(self):
        game = Mock(info={'name': 'VALORANT-Win64-Shipping.exe', 'create_time': 20})
        with patch.object(watcher.psutil, 'process_iter', return_value=[game]):
            self.assertEqual(watcher.get_valorant_process_start(), 20)

    def test_scan_failure_is_unknown_not_game_exit(self):
        with patch.object(watcher.psutil, 'process_iter', side_effect=psutil.AccessDenied()):
            self.assertIsNone(watcher.get_valorant_process_start())


class WatcherRoutingTests(unittest.TestCase):
    def test_pause_skips_current_game_but_not_exit_or_next_game(self):
        panel = Mock()
        panel.config_state = {"log_watcher": True, "auto_res_paused_for": 100}
        panel.after.side_effect = lambda delay, callback, *args: callback(*args)
        panel.stop_event.is_set.side_effect = [False, False, False, True]
        with patch.object(watcher, "get_valorant_process_start", side_effect=[100, 0, 200]), patch.object(
            watcher, "get_valorant_state_from_log", return_value="INGAME"
        ) as read:
            watcher.ConsolePanel.api_watcher_thread(panel)
        read.assert_called_once_with(200)
        self.assertEqual([call.args[0] for call in panel.left_panel.apply_profile_res.call_args_list],
                         ["NATIVE_DESKTOP", "MATCH_RES"])

    def test_start_match_relaunch_and_exit(self):
        panel = Mock()
        panel.config_state = {'log_watcher': True}
        panel.after.side_effect = lambda delay, callback, *args: callback(*args)
        panel.stop_event.is_set.side_effect = [False] * 7 + [True]
        with patch.object(watcher, 'get_valorant_process_start', side_effect=[0, 100, 100, None, 200, 200, 0]), \
             patch.object(watcher, 'get_valorant_state_from_log', side_effect=['', 'INGAME', '', 'MENUS']) as read:
            watcher.ConsolePanel.api_watcher_thread(panel)
        self.assertEqual([call.args[0] for call in panel.left_panel.apply_profile_res.call_args_list],
                         ['MATCH_RES', 'LOBBY_RES', 'NATIVE_DESKTOP'])
        self.assertEqual([call.args[0] for call in read.call_args_list], [100, 100, 200, 200])
        self.assertEqual(panel.stop_event.wait.call_count, 7)


if __name__ == '__main__':
    unittest.main()
