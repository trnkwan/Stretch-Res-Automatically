import unittest
from unittest.mock import patch

from core.cloud_settings import portable_settings, save_backup


class CloudSettingsTests(unittest.TestCase):
    def test_only_portable_settings_are_uploaded(self):
        config = {"MATCH_RES": "1080x1080", "hotkey": "f9", "spotify_token": "private",
                  "appearance": {"accent": "#00f0ff", "image": "C:/private.png"}}
        self.assertEqual(portable_settings(config), {
            "MATCH_RES": "1080x1080", "hotkey": "f9", "appearance": {"accent": "#00f0ff"},
        })
        with patch("core.cloud_settings.request", return_value={"id": "new-backup"}) as request:
            self.assertEqual(save_backup("session", config), "new-backup")
            data = request.call_args.kwargs["data"]
            self.assertIn(b"appDataFolder", data)
            self.assertNotIn(b"private", data)
