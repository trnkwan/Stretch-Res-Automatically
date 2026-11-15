import os
import re
import ctypes
import threading
from datetime import datetime, timezone
import customtkinter as ctk
import keyboard
import psutil
from core.display import set_windows_resolution
from core.optimizer import set_ultimate_power_plan, apply_process_tuning
from core.config import load_config, save_config
from core.color import ColorEngine
from ui.instalock_panel import InstalockPanel
from core.instalock_controller import InstalockController
from ui.instalock_overlay import InstalockOverlayManager, is_picker_hotkey
from ui.log_overlay import HOTKEY, LogOverlay
from ui.account import open_account
from ui.appearance import CliWallpaper, apply_saved_theme, open_customize

user32 = ctypes.windll.user32
def get_valorant_process_start():
    """Return the game start time, 0 when absent, or None when unreadable."""
    try:
        for process in psutil.process_iter(['name', 'create_time']):
            if (process.info['name'] or '').casefold() == 'valorant-win64-shipping.exe':
                return process.info['create_time'] or None
        return 0
    except psutil.Error:
        return None

def reverse_log_lines(stream):
    offset = stream.seek(0, os.SEEK_END)
    carry = b""
    while offset:
        size = min(offset, 262144)
        offset -= size
        stream.seek(offset)
        lines = (stream.read(size) + carry).split(b"\n")
        carry = lines[0]
        yield from reversed(lines[1:])
    yield carry


def get_valorant_state_from_log(started_at=0):
    log_path = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'VALORANT', 'Saved', 'Logs', 'ShooterGame.log')
    if not os.path.exists(log_path):
        return ""
    try:
        with open(log_path, 'rb') as f:
            for raw_line in reverse_log_lines(f):
                if not any(marker in raw_line for marker in (
                    b'Loopstate changed from', b'PlayerCameraReady: TRUE',
                    b'Gameplay started at local time'
                )):
                    continue
                line = raw_line.decode('utf-8', errors='ignore')
                if started_at:
                    # Unreal log timestamps are UTC; reject events from older game processes.
                    stamp = re.match(r'^\[(\d{4}\.\d{2}\.\d{2}-\d{2}\.\d{2}\.\d{2}:\d+)\]', line)
                    if not stamp:
                        continue
                    try:
                        event_time = datetime.strptime(stamp[1], '%Y.%m.%d-%H.%M.%S:%f').replace(tzinfo=timezone.utc).timestamp()
                    except ValueError:
                        continue
                    if event_time < started_at:
                        continue
                if "Loopstate changed from" in line and "to MENUS" in line: return "MENUS"
                if "Loopstate changed from" in line and "to PREGAME" in line: return "PREGAME"
                if "PlayerCameraReady: TRUE" in line or "Gameplay started at local time" in line: return "INGAME"
                if "Loopstate changed from" in line and "to INGAME" in line: return "LOADING"
    except Exception:
        pass
    return ""

class ConsolePanel(ctk.CTkFrame):
    def __init__(self, parent):
        super().__init__(parent, fg_color="#0a0a0a", corner_radius=0, border_width=1, border_color="#2b2b2b")
        self.left_panel = None
        self.stop_event = threading.Event()
        self.resolution_hotkey_handle = None
        self.config_error = None
        self.color_engine = ColorEngine()
        self.color_poll_id = None

        # Đọc cấu hình từ file JSON
        self.saved_cfg = self.load_json_config()
        self.current_hotkey = self.saved_cfg.get("hotkey", "f9")
        self.console_hotkey = self.saved_cfg.get("console_hotkey", HOTKEY)
        if not isinstance(self.console_hotkey, str):
            self.console_hotkey = HOTKEY
        self.listening_for_hotkey = False
        is_auto = self.saved_cfg.get("log_watcher", True)

        self.config_state = {
            "cpu_power": True,
            "cpu_prio": True,
            "cpu_affinity": True,
            "log_watcher": is_auto,
            "auto_vibrance": False
        }

        # 1. Header & Tab Selector (Top)
        self.top_bar = ctk.CTkFrame(self, fg_color="#111111", height=48, corner_radius=0)
        self.top_bar.pack(fill="x")
        self.top_bar.pack_propagate(False)

        ctk.CTkLabel(self.top_bar, text="root@sr:~#", font=ctk.CTkFont(family="Consolas", size=15, weight="bold"), text_color="#ff2a2a").pack(side="left", padx=6)

        self.btn_tab_cli = ctk.CTkButton(
            self.top_bar, text=">_ CLI", width=64, height=40, corner_radius=0,
            font=ctk.CTkFont(family="Consolas", size=16, weight="bold"),
            command=lambda: self.switch_dock_tab("cli")
        )
        self.btn_tab_cli.pack(side="left", fill="x", expand=True, padx=3, pady=4)

        self.btn_tab_tuning = ctk.CTkButton(
            self.top_bar, text="⚙ TUNING", width=86, height=40, corner_radius=0,
            font=ctk.CTkFont(family="Consolas", size=16, weight="bold"),
            command=lambda: self.switch_dock_tab("tuning")
        )
        self.btn_tab_tuning.pack(side="left", fill="x", expand=True, padx=3, pady=4)

        ctk.CTkButton(
            self.top_bar, text="ACCOUNT", width=76, height=40, corner_radius=0,
            font=("Consolas", 14, "bold"), fg_color="transparent",
            hover_color="#333333", text_color="#00f0ff",
            command=lambda: open_account(self._root()),
        ).pack(side="left", fill="x", expand=True, padx=3, pady=4)

        self.btn_tab_color = ctk.CTkButton(
            self.top_bar, text="◐ COLOR", width=74, height=40, corner_radius=0,
            font=ctk.CTkFont(family="Consolas", size=16, weight="bold"),
            command=lambda: self.switch_dock_tab("color")
        )
        self.btn_tab_color.pack(side="left", fill="x", expand=True, padx=3, pady=4)

        self.btn_tab_instalock = ctk.CTkButton(
            self.top_bar, text="INSTALOCK", width=85, height=40, corner_radius=0,
            font=ctk.CTkFont(family="Consolas", size=16, weight="bold"),
            command=lambda: self.switch_dock_tab("instalock")
        )
        self.btn_tab_instalock.pack(side="left", fill="x", expand=True, padx=3, pady=4)

        ctk.CTkButton(
            self.top_bar, text="[CLEAR]", width=65, height=30, corner_radius=0,
            font=ctk.CTkFont(family="Consolas", size=16, weight="bold"),
            fg_color="transparent", hover_color="#333333", text_color="#71717a",
            command=self.clear_console
        ).pack(side="right", padx=6, pady=4)

        # 2. Khung gõ lệnh CLI (Ghim đáy cố định)
        self.cli_dock = ctk.CTkFrame(self, fg_color="#0d0d0d", corner_radius=0, border_width=1, border_color="#1f1f23", height=32)
        self.cli_dock.pack(side="bottom", fill="x", padx=4, pady=(0, 4))
        self.cli_dock.pack_propagate(False)

        ctk.CTkLabel(self.cli_dock, text="SR_DRV_CLI:~#", font=ctk.CTkFont(family="Consolas", size=11, weight="bold"), text_color="#ff2a2a").pack(side="left", padx=8)

        self.cmd_entry = ctk.CTkEntry(
            self.cli_dock, fg_color="transparent", border_width=0,
            font=ctk.CTkFont(family="Consolas", size=11), text_color="#00C950",
            placeholder_text="Enter instruction ('help', 'match', 'lobby', 'desktop', 'hotkey')..."
        )
        self.cmd_entry.pack(side="left", fill="x", expand=True, padx=4)
        self.cmd_entry.bind("<Return>", self.execute_command)

        # 3. Bảng Tuning + Hotkey Bind
        self.tuning_view = ctk.CTkFrame(self, fg_color="#0d0d0d", corner_radius=0, border_width=1, border_color="#1f1f23")
        self.build_tuning_matrix(self.tuning_view)

        self.color_view = ctk.CTkFrame(self, fg_color="#0d0d0d", corner_radius=0,
                                      border_width=1, border_color="#1f1f23")
        self.build_color_matrix(self.color_view)

        self.instalock_controller = InstalockController(self.saved_cfg, self.save_json_config)
        self.instalock_view = InstalockPanel(self, self.instalock_controller)

        # 4. Console log output
        self.console_box = ctk.CTkTextbox(
            self, fg_color="#000000", border_width=0, corner_radius=0,
            text_color="#00C950", font=ctk.CTkFont(family="Consolas", size=14), wrap="word"
        )
        self.console_box.wallpaper = CliWallpaper(self.console_box)
        self.console_box.pack(fill="both", expand=True, padx=4, pady=(4, 2))

        terminal_banner = [
            r"__   __ _   ___ ___ ",
            r"\ \ / //_\ / __| _ \ ",
            r" \ V // _ \\__ \   / ",
            r"  \_//_/ \_\___/_|_\ ",
            "--------------------------------------------------",
            "[*] HYBRID_CONSOLE v1.1.0 // ONLINE",
            f"[*] Manual Shortcut Bound: [{self.current_hotkey.upper()}]",
            f"[*] COLOR: {self.color_engine.status_message}",
            "[*] Type 'help' in CLI or open '⚙ TUNING' to configure.",
            "--------------------------------------------------"
        ]
        for line in terminal_banner:
            self.write_log(line)
        if self.config_error:
            self.write_log(self.config_error)

        self.switch_dock_tab("cli")
        self.setup_hotkey(self.current_hotkey)
        self.instalock_manager = InstalockOverlayManager(self.winfo_toplevel(), self.instalock_controller, self.write_log)
        self.instalock_manager.refresh_hotkey(self.current_hotkey)
        if self.console_key_conflicts(self.console_hotkey):
            self.console_hotkey = ""
            self.write_log("[-] CONSOLE OVERLAY: Hotkey conflict. Set another key in TUNING.")
        self.log_overlay = LogOverlay(self, self.console_hotkey)
        if self.log_overlay.handle is None:
            self.console_hotkey = ""
        self.instalock_manager.console_hotkey = self.console_hotkey
        self.update_console_hotkey_label()
        self.bind("<Destroy>", self.cleanup_hotkeys, add="+")
        threading.Thread(target=self.api_watcher_thread, daemon=True).start()

    def bind_left_panel(self, left_panel_instance):
        self.left_panel = left_panel_instance

    def load_json_config(self):
        try:
            return load_config()
        except (OSError, ValueError) as exc:
            self.config_error = f"[-] CONFIG load failed: {exc}"
            return {}

    def save_json_config(self, key, val):
        try:
            save_config({key: val})
            if key in ("hotkey", "instalock_overlay_hotkey"):
                bridge = getattr(self.winfo_toplevel(), "music_overlay", None)
                if bridge is not None:
                    bridge.resolution_applied(None)
        except (OSError, ValueError) as exc:
            self.write_log(f"[-] CONFIG save failed: {exc}")

    def get_carousel_color(self, val_str):
        active_keywords = ["ENABLED", "ACTIVE", "HIGH", "SKIP CORE 0", "ON"]
        clean = val_str.replace("[", "").replace("]", "").strip()
        return "#ffffff" if any(kw == clean for kw in active_keywords) else "#eab308"

    def create_inline_carousel(self, parent, label_text, options, default_val, on_change_callback):
        box = ctk.CTkFrame(parent, fg_color="#000000", border_width=1, border_color="#27272a", corner_radius=0, height=36)
        box.pack(fill="both", expand=True, pady=2, padx=2)
        box.pack_propagate(False)

        ctk.CTkLabel(
            box, text=label_text, anchor="w",
            font=ctk.CTkFont(family="Consolas", size=15, weight="bold"), text_color="#a1a1aa"
        ).pack(side="left", padx=(12, 2))

        state = {"idx": options.index(default_val) if default_val in options else 0}
        initial_val = options[state["idx"]]

        ctrl_box = ctk.CTkFrame(box, fg_color="transparent")
        ctrl_box.pack(side="right", padx=(0, 4))

        btn_prev = ctk.CTkButton(
            ctrl_box, text="<", width=20, height=26, fg_color="transparent", hover_color="#18181b",
            text_color="#ffffff", font=ctk.CTkFont(family="Consolas", size=15, weight="bold"),
            corner_radius=0
        )
        btn_prev.pack(side="left", padx=1)

        val_lbl = ctk.CTkLabel(
            ctrl_box, text=initial_val, width=146, anchor="center",
            font=ctk.CTkFont(family="Consolas", size=15, weight="bold"),
            text_color=self.get_carousel_color(initial_val)
        )
        val_lbl.pack(side="left", padx=1)

        btn_next = ctk.CTkButton(
            ctrl_box, text=">", width=20, height=26, fg_color="transparent", hover_color="#18181b",
            text_color="#ffffff", font=ctk.CTkFont(family="Consolas", size=15, weight="bold"),
            corner_radius=0
        )
        btn_next.pack(side="left", padx=1)

        def update(direction):
            shown = val_lbl.cget("text")
            if shown in options:
                state["idx"] = options.index(shown)
            else:
                numbers = re.findall(r"\d+", shown)
                if numbers:
                    for index, option in enumerate(options):
                        candidate = re.findall(r"\d+", option)
                        if candidate and candidate[0] == numbers[0]:
                            state["idx"] = index
                            break
            state["idx"] = (state["idx"] + direction) % len(options)
            chosen = options[state["idx"]]
            show_value(chosen)
            on_change_callback(chosen)

        def show_value(value):
            val_lbl.configure(text=value, text_color=self.get_carousel_color(value))
            apply_saved_theme(val_lbl)

        btn_prev.configure(command=lambda: update(-1))
        btn_next.configure(command=lambda: update(1))
        val_lbl._carousel_buttons = (btn_prev, btn_next)
        return val_lbl, show_value

    def build_color_matrix(self, parent):
        # Header thông tin Driver
        head = ctk.CTkFrame(parent, fg_color="#111111", height=32, corner_radius=0)
        head.pack(fill="x", padx=2, pady=(2, 4))
        head.pack_propagate(False)

        self.color_header = ctk.CTkLabel(
            head, text=f"[ {self.color_engine.backend_name.upper()} | {'READY' if self.color_engine.supported else 'VIBRANCE UNAVAILABLE'} ]",
            font=ctk.CTkFont(family="Consolas", size=11, weight="bold"),
            text_color="#00f0ff"
        )
        self.color_header.pack(side="left", padx=8)
        self.color_rescan_button = ctk.CTkButton(
            head, text="[ RESCAN ]", width=78, height=20, corner_radius=0,
            fg_color="transparent", hover_color="#123035",
            border_width=1, border_color="#30383a", text_color="#a1a1aa",
            font=ctk.CTkFont(family="Consolas", size=10, weight="bold"),
            command=self.rescan_color)
        self.color_rescan_button.pack(side="right", padx=6, pady=4)
        self.color_rescan_button.bind("<Enter>", lambda e: self.color_rescan_button.configure(
            border_color="#00f0ff", text_color="#00f0ff"))
        self.color_rescan_button.bind("<Leave>", lambda e: self.color_rescan_button.configure(
            border_color="#30383a", text_color="#a1a1aa"))

        grid = ctk.CTkFrame(parent, fg_color="transparent")
        grid.pack(fill="both", expand=True, padx=4, pady=2)

        col1 = ctk.CTkFrame(grid, fg_color="transparent")
        col1.pack(fill="both", expand=True, padx=2)
        col2 = ctk.CTkFrame(grid, fg_color="transparent")
        col2.pack(fill="both", expand=True, padx=2)

        vibrance_opts = [
            "100% (DEFAULT)", "120%", "140%", "150% (ESPORTS)", "160%", "175%", "200% (MAX)"
        ]
        self.lbl_vibrance, self.set_vibrance_ui = self.create_inline_carousel(
            col1, "VIBRANCE LEVEL:", vibrance_opts, "100% (DEFAULT)",
            lambda v: self.on_vibrance_selected(v)
        )

        auto_opts = [
            "[ DISABLED ]", "[ 140% IN-GAME ]", "[ 150% IN-GAME ]", "[ 175% IN-GAME ]", "[ 200% IN-GAME ]"
        ]
        self.lbl_auto_vibrance, self.set_auto_vibrance_ui = self.create_inline_carousel(
            col2, "AUTO-VIBRANCE:", auto_opts, "[ DISABLED ]",
            lambda v: self.on_auto_vibrance_selected(v)
        )

        self.color_presets = []
        # Hàng nút Quick Presets
        presets_row = ctk.CTkFrame(parent, fg_color="transparent", height=72)
        presets_row.pack(fill="x", padx=4, pady=(4, 4))
        presets_row.grid_columnconfigure((0, 1), weight=1, uniform="presets")

        self.create_color_action_btn(presets_row, "100% DEFAULT", lambda: self.apply_vibrance_raw(100))
        self.create_color_action_btn(presets_row, "150% ESPORTS", lambda: self.apply_vibrance_raw(150))
        self.create_color_action_btn(presets_row, "175% ULTRA", lambda: self.apply_vibrance_raw(175))
        self.create_color_action_btn(presets_row, "200% MAX", lambda: self.apply_vibrance_raw(200))

        extra_row = ctk.CTkFrame(parent, fg_color="transparent")
        extra_row.pack(fill="both", expand=True, padx=4, pady=(2, 0))
        self.lbl_extra_saturation, self.set_extra_saturation_ui = self.create_inline_carousel(
            extra_row, "VALORANT SATURATION:",
            ["[ OFF ]", "125%", "150%", "175%", "200%"], "[ OFF ]",
            self.on_extra_saturation_selected)
        tip_lbl = ctk.CTkLabel(
            parent, text="Chỉ bật khi Valorant ở phía trước; Alt-Tab trả màu cũ. Hiệu ứng tác động toàn màn hình khi bật. Ưu tiên Borderless.",
            font=ctk.CTkFont(family="Consolas", size=10), text_color="#71717a", wraplength=400)
        tip_lbl.pack(fill="x", padx=6, pady=(0, 2))
        self.extra_color_status = ctk.CTkLabel(parent, text="[ OFF ]",
            font=ctk.CTkFont(family="Consolas", size=10), text_color="#71717a")
        self.extra_color_status.pack(fill="x", padx=6, pady=(0, 2))
        self.color_poll_id = self.after(250, self.poll_extra_color)
        self.refresh_color_ui()


    def create_color_action_btn(self, parent, text, cmd):
        btn = ctk.CTkButton(
            parent, text=f"[ {text} ]", height=30, corner_radius=0,
            fg_color="#000000", hover_color="#27272a", text_color="#00f0ff",
            border_width=1, border_color="#3f3f46",
            font=ctk.CTkFont(family="Consolas", size=11, weight="bold"),
            command=cmd
        )
        btn.bind("<Enter>", lambda e: btn.configure(border_color="#00f0ff"))
        btn.bind("<Leave>", lambda e: btn.configure(border_color="#3f3f46"))
        index = len(self.color_presets)
        btn.grid(row=index // 2, column=index % 2, sticky="ew", padx=2, pady=2)
        self.color_presets.append(btn)

    def on_extra_saturation_selected(self, value):
        numbers = re.findall(r"\d+", value)
        percent = int(numbers[0]) if numbers else 100
        controller = self.color_engine.focus_saturation
        message = controller.select(percent)
        self.set_extra_saturation_ui("[ OFF ]" if controller.level == 100 else f"{controller.level}%")
        self.extra_color_status.configure(text=f"[ {controller.status} ]")
        if message:
            self.write_log(message)

    def poll_extra_color(self):
        self._color_poll_count = getattr(self, "_color_poll_count", 0) + 1
        if self._color_poll_count % 4 == 0:
            self.refresh_color_ui()
        controller = self.color_engine.focus_saturation
        message = controller.tick()
        self.extra_color_status.configure(text=f"[ {controller.status} ]",
            text_color="#00f0ff" if controller.status.startswith("ACTIVE") else "#71717a")
        apply_saved_theme(self.extra_color_status)
        if message:
            self.write_log(message)
        self.color_poll_id = self.after(250, self.poll_extra_color)

    def refresh_color_ui(self):
        enabled = self.color_engine.supported
        self.color_header.configure(text=f"[ {self.color_engine.backend_name.upper()} | {'READY' if enabled else 'VIBRANCE UNAVAILABLE'} ]")
        value = self.color_engine.get_vibrance()
        self.set_vibrance_ui(f"{value}%" if value is not None else "UNAVAILABLE")
        for label in (self.lbl_vibrance, self.lbl_auto_vibrance):
            for button in label._carousel_buttons:
                button.configure(state="normal" if enabled else "disabled")
        for button in self.color_presets:
            button.configure(state="normal" if enabled else "disabled")
        self.set_auto_vibrance_ui(
            f"[ {self.color_engine.boost_target}% IN-GAME ]"
            if enabled and self.color_engine.auto_boost_active else "[ DISABLED ]")

    def rescan_color(self):
        self.color_engine.refresh()
        self.refresh_color_ui()
        self.write_log("[*] COLOR: " + self.color_engine.status_message)

    def on_vibrance_selected(self, val_str):
        nums = re.findall(r"\d+", val_str)
        if nums:
            pct = int(nums[0])
            self.apply_vibrance_raw(pct)

    def on_auto_vibrance_selected(self, val_str):
        if "DISABLED" in val_str:
            ok, msg = self.color_engine.disable_auto_boost()
            self.write_log(("[*] COLOR: " if ok else "[-] COLOR: ") + msg)
            self.config_state["auto_vibrance"] = False
            self.write_log("[*] COLOR: Auto-Vibrance in-game deactivated.")
        else:
            if not self.color_engine.supported:
                self.refresh_color_ui()
                self.write_log("[-] COLOR: " + self.color_engine.status_message)
                return
            ok, message = self.color_engine.disable_auto_boost()
            if not ok:
                self.write_log("[-] COLOR: " + message)
                return
            self.color_engine._auto_failed = False
            nums = re.findall(r"\d+", val_str)
            target = int(nums[0]) if nums else 150
            self.color_engine.auto_boost_active = True
            self.color_engine.boost_target = target
            self.config_state["auto_vibrance"] = True
            self.write_log(f"[✓] COLOR: Auto-Vibrance activated: {target}% when Valorant is online.")

    def apply_vibrance_raw(self, pct: int):
        ok, msg = self.color_engine.disable_auto_boost()
        if not ok:
            self.write_log("[-] COLOR: " + msg)
            return
        self.config_state["auto_vibrance"] = False
        self.set_auto_vibrance_ui("[ DISABLED ]")
        ok, msg = self.color_engine.set_vibrance(pct)
        self.refresh_color_ui()
        prefix = "[✓] COLOR:" if ok else "[-] COLOR:"
        self.write_log(f"{prefix} {msg}")

    def build_tuning_matrix(self, parent):
        grid = ctk.CTkFrame(parent, fg_color="transparent")
        grid.pack(fill="both", expand=True, padx=4, pady=(4, 2))

        col1 = ctk.CTkFrame(grid, fg_color="transparent")
        col1.pack(fill="both", expand=True, padx=2)
        col2 = ctk.CTkFrame(grid, fg_color="transparent")
        col2.pack(fill="both", expand=True, padx=2)

        default_watcher = "[ ACTIVE ]" if self.config_state["log_watcher"] else "[ MANUAL ]"

        self.create_inline_carousel(
            col1, "CPU POWER:", ["[ ENABLED ]", "[ DISABLED ]"], "[ ENABLED ]",
            lambda v: self.toggle_cpu_power(v)
        )
        self.create_inline_carousel(
            col1, "CPU AFFINITY:", ["[ SKIP CORE 0 ]", "[ ALL CORES ]"], "[ SKIP CORE 0 ]",
            lambda v: self.toggle_cpu_affinity(v)
        )
        self.create_inline_carousel(
            col2, "CPU PRIORITY:", ["[ HIGH ]", "[ NORMAL ]"], "[ HIGH ]",
            lambda v: self.toggle_cpu_priority(v)
        )
        self.create_inline_carousel(
            col2, "LOG WATCHER:", ["[ ACTIVE ]", "[ MANUAL ]"], default_watcher,
            lambda v: self.toggle_log_watcher(v)
        )

        self.hk_btn = self.create_hotkey_row(
            parent, "MATCH / NATIVE HOTKEY", self.start_listen_hotkey,
        )
        self.hk_btn.configure(text=f"[ {self.current_hotkey.upper()} ]")
        self.console_hk_btn = self.create_hotkey_row(
            parent, "CONSOLE HOTKEY", lambda: self.start_listen_hotkey(console=True),
        )
        self.update_console_hotkey_label()
        ctk.CTkButton(parent, text="[ CUSTOMIZE ]", fg_color="#111111", text_color="#00f0ff",
                      corner_radius=0, command=lambda: open_customize(self._root())).pack(pady=4)

    def create_hotkey_row(self, parent, label, command):
        row = ctk.CTkFrame(
            parent, fg_color="#000000", border_width=1, border_color="#27272a",
            corner_radius=0,
        )
        row.pack(fill="x", padx=6, pady=(0, 6))
        font = ctk.CTkFont(family="Consolas", size=15, weight="bold")
        button = ctk.CTkButton(
            row, width=182, height=34, corner_radius=0, fg_color="#111111",
            hover_color="#27272a", border_width=1, border_color="#3f3f46",
            text_color="#00f0ff", font=font, command=command,
        )
        button.pack(side="right", padx=8, pady=6)
        ctk.CTkLabel(row, text=label, text_color="#a1a1aa", font=font).pack(
            side="left", padx=12,
        )
        return button

    def update_console_hotkey_label(self):
        key = self.console_hotkey.upper() or "UNBOUND"
        self.console_hk_btn.configure(text=f"[ {key} ]")

    def console_key_conflicts(self, key):
        return any(is_picker_hotkey(key, other) for other in (
            self.current_hotkey, self.instalock_controller.overlay_hotkey,
        ))

    def finish_console_hotkey(self, key):
        self.console_hk_btn.configure(state="normal")
        self.update_console_hotkey_label()
        if not key or key == "esc":
            return
        if self.console_key_conflicts(key):
            self.write_log("[-] CONSOLE OVERLAY: Hotkey conflicts with resolution or agent picker.")
            return
        if self.log_overlay.handle is not None and is_picker_hotkey(key, self.console_hotkey):
            return
        try:
            self.log_overlay.bind_hotkey(key, save=save_config)
        except (ValueError, OSError) as exc:
            self.write_log(f"[-] CONSOLE OVERLAY: {exc}")
            return
        self.console_hotkey = key
        self.instalock_manager.console_hotkey = key
        self.update_console_hotkey_label()
        self.write_log(f"[*] CONSOLE OVERLAY: {key.upper()}")

    # --- Xử lý Bắt phím tắt (Hotkey) ---
    def setup_hotkey(self, key_str):
        if hasattr(self, "log_overlay") and self.console_hotkey and is_picker_hotkey(key_str, self.console_hotkey):
            self.write_log("[-] SHORTCUT: Hotkey already used by console overlay.")
            return False
        if is_picker_hotkey(key_str, self.instalock_controller.overlay_hotkey) and not is_picker_hotkey(self.current_hotkey, self.instalock_controller.overlay_hotkey):
            self.write_log("[-] SHORTCUT: Hotkey này đang dùng cho bảng agent.")
            return False
        if self.resolution_hotkey_handle is not None and key_str == self.current_hotkey:
            return True
        try:
            handle = keyboard.add_hotkey(key_str, self.trigger_hotkey_toggle)
            if self.resolution_hotkey_handle is not None:
                try:
                    keyboard.remove_hotkey(self.resolution_hotkey_handle)
                except Exception:
                    keyboard.remove_hotkey(handle)
                    raise
            self.resolution_hotkey_handle = handle
            return True
        except Exception:
            return False

    def start_listen_hotkey(self, console=False):
        if self.listening_for_hotkey:
            return
        self.listening_for_hotkey = True
        button = self.console_hk_btn if console else self.hk_btn
        button.configure(text="[ PRESS KEY... ]", state="disabled")
        finish = self.finish_console_hotkey if console else self.finish_listen_hotkey
        def listen():
            try:
                hk = keyboard.read_hotkey(suppress=False)
            except Exception:
                hk = None
            self.after(0, self.finish_hotkey_capture, finish, hk)
        threading.Thread(target=listen, daemon=True).start()

    def finish_hotkey_capture(self, finish, key):
        self.listening_for_hotkey = False
        finish(key)

    def finish_listen_hotkey(self, new_key):
        self.hk_btn.configure(state="normal", fg_color="#111111", text_color="#00f0ff")
        apply_saved_theme(self.hk_btn)
        if new_key:
            try:
                if self.setup_hotkey(new_key):
                    self.current_hotkey = new_key
                    self.save_json_config("hotkey", new_key)
                    self.hk_btn.configure(text=f"[ {new_key.upper()} ]")
                    self.write_log(f"[*] SHORTCUT: Manual toggle hotkey mapped to [{new_key.upper()}]")
                    self.instalock_manager.refresh_hotkey(new_key)
                    return
            except Exception:
                pass
        self.setup_hotkey(self.current_hotkey)
        self.hk_btn.configure(text=f"[ {self.current_hotkey.upper()} ]")
        self.write_log("[-] SHORTCUT: Failed to bind key, reverted to previous.")

    def cleanup_hotkeys(self, event):
        if event.widget is not self:
            return
        self.log_overlay.shutdown()
        self.instalock_manager.shutdown()
        if self.resolution_hotkey_handle is not None:
            try:
                keyboard.remove_hotkey(self.resolution_hotkey_handle)
            except (KeyError, ValueError):
                pass
            self.resolution_hotkey_handle = None

    def trigger_hotkey_toggle(self):
        if not self.left_panel:
            return
        curr_w = user32.GetSystemMetrics(0)
        curr_h = user32.GetSystemMetrics(1)
        match_str = self.left_panel.match_resolution.split(" ")[0]
        try:
            mw, mh = map(int, match_str.split("x"))
        except Exception:
            mw, mh = 1080, 1080

        # Đảo qua lại giữa MATCH_RES và NATIVE_DESKTOP khi bấm phím tắt
        if (curr_w, curr_h) == (mw, mh):
            self.after(0, lambda: self.left_panel.apply_profile_res("NATIVE_DESKTOP"))
        else:
            self.after(0, lambda: self.left_panel.apply_profile_res("MATCH_RES"))

    # --- Luồng Auto Switch theo Log Game (Method: ACTIVE) ---
    def api_watcher_thread(self):
        last_state = ""
        previous_start = 0

        while not self.stop_event.is_set():
            started_at = get_valorant_process_start()
            if started_at is None:
                self.stop_event.wait(2)
                continue
            running = bool(started_at)
            just_closed = bool(previous_start) and not running

            if running and started_at != previous_start:
                last_state = ""
                self.after(0, lambda: self.write_log("[+] TARGET PROCESS FOUND: VALORANT-Win64-Shipping.exe"))
            elif just_closed:
                self.after(0, lambda: self.write_log("[-] TARGET PROCESS TERMINATED -> Reverting to Native Desktop."))
                if self.left_panel:
                    self.after(0, lambda: self.left_panel.apply_profile_res("NATIVE_DESKTOP"))
                last_state = ""

            if self.config_state.get("auto_res_paused_for") == started_at:
                last_state = ""
            elif self.config_state["log_watcher"] and running and self.left_panel:
                current_state = get_valorant_state_from_log(started_at)
                if current_state and current_state != last_state:
                    if current_state in ["MENUS", "PREGAME", "LOADING"]:
                        self.after(0, lambda s=current_state: self.write_log(f"[API_HOOK] State: {s} -> Engaging LOBBY_RES"))
                        self.after(0, lambda: self.left_panel.apply_profile_res("LOBBY_RES"))
                        last_state = current_state
                    elif current_state == "INGAME":
                        self.after(0, lambda: self.write_log("[API_HOOK] Target deployed -> EXECUTING MATCH_RES OVERRIDE!"))
                        self.after(0, lambda: self.left_panel.apply_profile_res("MATCH_RES"))
                        last_state = current_state

            previous_start = started_at
            self.after(0, self.update_auto_color, running)
            self.stop_event.wait(2)

    def update_auto_color(self, running):
        message = self.color_engine.trigger_auto_boost(running)
        if message:
            self.write_log(message)

    def toggle_cpu_power(self, val):
        enabled = "ENABLED" in val
        self.config_state["cpu_power"] = enabled
        ok, msg = set_ultimate_power_plan(enabled)
        self.write_log(f"[*] TUNING: {msg}")

    def toggle_cpu_priority(self, val):
        high = "HIGH" in val
        self.config_state["cpu_prio"] = high
        self.trigger_live_process_tune()

    def toggle_cpu_affinity(self, val):
        skip0 = "SKIP" in val
        self.config_state["cpu_affinity"] = skip0
        self.trigger_live_process_tune()

    def toggle_log_watcher(self, val):
        active = "ACTIVE" in val
        self.config_state["log_watcher"] = active
        self.save_json_config("log_watcher", active)
        mode_desc = "Auto API Log Hook" if active else f"Manual Shortcut Only [{self.current_hotkey.upper()}]"
        self.write_log(f"[*] METHOD SWITCHED: {val} ({mode_desc})")

    def trigger_live_process_tune(self):
        ok, msg = apply_process_tuning(
            set_high_prio=self.config_state["cpu_prio"],
            skip_core_0=self.config_state["cpu_affinity"]
        )
        prefix = "[✓] PROC_HOOK:" if ok else "[-] PROC_HOOK:"
        self.write_log(f"{prefix} {msg}")

    def switch_dock_tab(self, tab):
        self.after_idle(apply_saved_theme, self)
        self.instalock_view.pack_forget()
        self.btn_tab_instalock.configure(fg_color="transparent", text_color="#71717a", border_width=0)
        self.color_view.pack_forget()
        self.btn_tab_color.configure(fg_color="transparent", text_color="#71717a", border_width=0)
        if tab == "instalock":
            self.console_box.pack_forget()
            self.cli_dock.pack_forget()
            self.tuning_view.pack_forget()
            self.instalock_view.pack(fill="both", expand=True, padx=4, pady=4)
            self.btn_tab_cli.configure(fg_color="transparent", text_color="#71717a", border_width=0)
            self.btn_tab_tuning.configure(fg_color="transparent", text_color="#71717a", border_width=0)
            self.btn_tab_instalock.configure(fg_color="#000000", text_color="#00f0ff", border_width=1, border_color="#00f0ff")
        elif tab == "cli":
            self.tuning_view.pack_forget()
            self.cli_dock.pack(side="bottom", fill="x", padx=4, pady=(0, 4))
            self.console_box.pack(fill="both", expand=True, padx=4, pady=(4, 2))
            self.btn_tab_cli.configure(fg_color="#000000", text_color="#00C950", border_width=1, border_color="#00C950")
            self.btn_tab_tuning.configure(fg_color="transparent", text_color="#71717a", border_width=0)
        elif tab == "tuning":
            self.console_box.pack_forget()
            self.cli_dock.pack_forget()
            self.tuning_view.pack(fill="both", expand=True, padx=4, pady=4)
            self.btn_tab_tuning.configure(fg_color="#000000", text_color="#00f0ff", border_width=1, border_color="#00f0ff")
            self.btn_tab_cli.configure(fg_color="transparent", text_color="#71717a", border_width=0)
        elif tab == "color":
            self.console_box.pack_forget()
            self.cli_dock.pack_forget()
            self.tuning_view.pack_forget()
            self.color_view.pack(fill="both", expand=True, padx=4, pady=4)
            self.btn_tab_cli.configure(fg_color="transparent", text_color="#71717a", border_width=0)
            self.btn_tab_tuning.configure(fg_color="transparent", text_color="#71717a", border_width=0)
            self.btn_tab_color.configure(fg_color="#000000", text_color="#00f0ff",
                                         border_width=1, border_color="#00f0ff")
        if tab == "cli":
            self.cmd_entry.focus_set()

    def write_log(self, text):
        self.console_box.configure(state="normal")
        self.console_box.insert("end", text + "\n")
        self.console_box.see("end")
        self.console_box.configure(state="disabled")
        self.console_box.wallpaper.refresh()

    def clear_console(self):
        self.console_box.configure(state="normal")
        self.console_box.delete("1.0", "end")
        self.console_box.configure(state="disabled")
        self.console_box.wallpaper.refresh()

    def execute_command(self, event=None):
        raw_cmd = self.cmd_entry.get()
        self.cmd_entry.delete(0, "end")
        self.run_command(raw_cmd)

    def run_command(self, raw_cmd):
        raw_cmd = raw_cmd.strip()
        if not raw_cmd:
            return
        self.write_log(f"\nroot@sr-driver:~# {raw_cmd}")
        cmd = raw_cmd.lower()

        if cmd in ["clear", "cls"]:
            self.clear_console()
        elif cmd == "help":
            for l in [
                "==================================================",
                " DRIVER INTERACTIVE INSTRUCTION SET:",
                "   help             - Hiển thị danh sách câu lệnh",
                "   clear / cls      - Dọn sạch màn hình console",
                "   match            - Ép Resolution theo profile MATCH STRETCH",
                "   auto pause       - Tạm dừng auto-res đến khi thoát game",
                "   auto resume      - Bật lại auto-res cho phiên hiện tại",
                "   undo res         - Khôi phục preset MATCH_RES trước đó",
                "   lobby            - Ép Resolution theo profile LOBBY STRETCH",
                "   desktop          - Trả lại Native Resolution theo NATIVE DESKTOP",
                "   vibrance <0-200> - Chỉnh hardware vibrance",
                "   color info      - Xem trạng thái COLOR",
                "   color reset     - Tắt Auto/Saturation, khôi phục màu tạm",
                "   tune             - Quét và ép Priority + Core Affinity cho Valorant",
                "   boost <on|off>   - Bật/tắt Ultimate Performance Scheme",
                "   exit             - Thoát driver",
                "=================================================="
            ]:
                self.write_log(l)
        elif cmd.split()[0] in ("vibrance", "sat"):
            parts = cmd.split()
            if len(parts) == 2 and parts[1].isdigit() and 0 <= int(parts[1]) <= 200:
                self.apply_vibrance_raw(int(parts[1]))
            else:
                self.write_log("[!] Syntax: vibrance <0-200>")
        elif cmd in ("color", "color info"):
            self.rescan_color()
            self.write_log(f"[*] COLOR: {self.color_engine.get_vibrance()}%")
        elif cmd in ("color reset", "reset color"):
            ok, msg = self.color_engine.reset_color()
            self.config_state["auto_vibrance"] = False
            self.set_auto_vibrance_ui("[ DISABLED ]")
            self.set_extra_saturation_ui("[ OFF ]")
            self.refresh_color_ui()
            self.write_log(("[✓] COLOR: " if ok else "[-] COLOR: ") + msg)
        elif cmd == "auto pause":
            started_at = get_valorant_process_start()
            if started_at:
                self.config_state["auto_res_paused_for"] = started_at
                self.write_log("[*] AUTO RES paused until VALORANT exits.")
            else:
                self.write_log("[!] Open VALORANT before pausing auto-res.")
        elif cmd == "auto resume":
            self.config_state.pop("auto_res_paused_for", None)
            self.write_log("[*] AUTO RES pause cleared.")
        elif cmd == "undo res":
            if self.left_panel:
                self.left_panel.undo_match_res()
        elif cmd == "match":
            if self.left_panel:
                self.left_panel.apply_profile_res("MATCH_RES")
        elif cmd == "lobby":
            if self.left_panel:
                self.left_panel.apply_profile_res("LOBBY_RES")
        elif cmd == "desktop":
            if self.left_panel:
                self.left_panel.apply_profile_res("NATIVE_DESKTOP")
        elif cmd in ["tune", "optimize"]:
            self.trigger_live_process_tune()
        elif cmd.startswith("boost"):
            arg = cmd.replace("boost", "").strip()
            if arg == "on":
                self.toggle_cpu_power("[ ENABLED ]")
            elif arg == "off":
                self.toggle_cpu_power("[ DISABLED ]")
            else:
                self.write_log("[!] Syntax error: Dùng 'boost on' hoặc 'boost off'")
        elif cmd == "exit":
            self.winfo_toplevel().quit_app()
        else:
            self.write_log(f"[!] Lệnh không xác định: '{raw_cmd}'. Gõ 'help' để xem trợ giúp.")
