"""VASR lifecycle and verified display snapshot for the standalone music helper."""
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

from core.config import CONFIG_FILE, load_config
from core.display import get_current_resolution
from core.resources import get_resource_path


class MusicOverlayBridge:
    def __init__(self, log):
        self.log = log
        self.process = None
        self.profile = "CURRENT"
        self.enabled = False
        self.settings_request = ""
        self.console_source = "AUTO"
        self.state_file = CONFIG_FILE.parent / "music-overlay.json"

    def publish(self, profile=None):
        if profile is not None:
            self.profile = profile
        width, height = get_current_resolution()
        config = load_config()
        native = config.get("NATIVE_DESKTOP", "1920x1080").split(" ")[0]
        native_width, native_height = map(int, native.lower().split("x"))
        if not all(320 <= n <= 16384 for n in (width, height, native_width, native_height)):
            raise ValueError("Invalid display dimensions for music overlay")
        state = {"OwnerPid": os.getpid(), "Profile": self.profile,
                 "Width": width, "Height": height,
                 "NativeWidth": native_width, "NativeHeight": native_height,
                 "Enabled": self.enabled, "SettingsRequest": self.settings_request,
                 "ReservedHotkeys": [config.get("hotkey", "f9"), config.get("instalock_overlay_hotkey", "ctrl+shift+i")]}
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.state_file.with_suffix(".tmp")
        temporary.write_text(json.dumps(state), encoding="utf-8")
        os.replace(temporary, self.state_file)
        return state

    def resolution_applied(self, profile):
        # Overlay failures must never turn a successful display switch into a failure.
        try:
            self.publish(profile)
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            self.log(f"[-] MUSIC OVERLAY sync: {exc}")

    @property
    def running(self):
        return self.process is not None and self.process.poll() is None

    @property
    def console_path(self):
        return self.state_file.with_name(f"music-console-{self.process.pid}")

    def console_status(self):
        if not self.enabled or not self.running:
            return "Music off", ()
        try:
            with self.console_path.with_suffix(".json").open(encoding="utf-8") as stream:
                status = json.load(stream)
            pending = self.console_path.with_suffix(".cmd").exists()
            result = "Sending…" if pending else status.get("Result", "")
            text = f"{result}  |  {status['Text']}" if result else status["Text"]
            source = status.get("Source", "AUTO")
            self.console_source = source
            return text, () if pending else status["Actions"]
        except (OSError, ValueError, KeyError):
            return "Connecting to music…", ()

    def console_command(self, action):
        if action not in self.console_status()[1]:
            return "Control unavailable or another command is pending."
        command = self.console_path.with_suffix(".cmd")
        temporary = command.with_suffix(".tmp")
        try:
            temporary.write_text(action, encoding="ascii")
            os.replace(temporary, command)
        except OSError as exc:
            return f"Could not send command: {exc}"
        return f"Sent {action}."

    def start(self, settings_only=False):
        previous_enabled = self.enabled
        if not settings_only:
            self.enabled = True
        if self.running:
            try:
                self.publish()
                return True
            except (OSError, ValueError, TypeError, AttributeError) as exc:
                self.enabled = previous_enabled
                self.log(f"[-] MUSIC OVERLAY sync: {exc}")
                return False
        relative = "music-overlay/MusicOverlay.exe" if getattr(sys, "frozen", False) else "music-overlay/publish-vasr/MusicOverlay.exe"
        executable = Path(get_resource_path(relative))
        try:
            if not executable.is_file():
                raise FileNotFoundError(f"Build the music helper first: {executable}")
            self.settings_request = ""
            self.publish()
            self.process = subprocess.Popen(
                [str(executable), "--vasr-state", str(self.state_file), "--parent-pid", str(os.getpid())],
                cwd=executable.parent, creationflags=subprocess.CREATE_NO_WINDOW)
            self.log("[*] MUSIC helper launched. Open the in-game console for playback controls.")
            return True
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            self.enabled = previous_enabled
            self.log(f"[-] MUSIC OVERLAY: {exc}")
            return False

    def open_settings(self):
        if not self.running and not self.start(settings_only=True):
            return False
        try:
            self.settings_request = uuid.uuid4().hex
            self.publish()
            return True
        except (OSError, ValueError, TypeError, AttributeError) as exc:
            self.log(f"[-] MUSIC SETTINGS: {exc}")
            return False

    def stop(self):
        if self.running:
            try:
                self.process.terminate()
                self.process.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired) as exc:
                self.log(f"[-] MUSIC OVERLAY stop: {exc}")
                return False
        if self.process is not None:
            for suffix in (".json", ".cmd", ".tmp", ".status-tmp"):
                try:
                    self.console_path.with_suffix(suffix).unlink(missing_ok=True)
                except OSError:
                    pass
        self.process = None
        self.enabled = False
        return True
