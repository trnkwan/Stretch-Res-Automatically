import ctypes
import threading
from tkinter import TclError

import customtkinter as ctk
import keyboard

from core.desktop_color import valorant_foreground_window
from core.instalock import AGENTS
from ui.instalock_panel import InstalockPanel
from ui.osd import InstalockOverlay


PICKER_HOTKEY = "ctrl+shift+i"
user32 = ctypes.WinDLL("user32", use_last_error=True)
user32.GetForegroundWindow.restype = ctypes.c_void_p
user32.GetAncestor.argtypes = [ctypes.c_void_p, ctypes.c_uint]
user32.GetAncestor.restype = ctypes.c_void_p
user32.IsWindow.argtypes = [ctypes.c_void_p]
user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]


def is_picker_hotkey(key, picker_key=PICKER_HOTKEY):
    parts = {part.strip().lower().replace("control", "ctrl").removeprefix("left ").removeprefix("right ") for part in key.split("+")}
    expected = {part.strip().lower().replace("control", "ctrl").removeprefix("left ").removeprefix("right ") for part in picker_key.split("+")}
    return parts == expected


def restore_game_focus(hwnd):
    if hwnd and user32.IsWindow(hwnd):
        user32.SetForegroundWindow(hwnd)


class AgentPickerWindow(ctk.CTkToplevel):
    def __init__(self, master, controller, on_close):
        super().__init__(master)
        self.withdraw()
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(fg_color="#030405")
        self._screen_size = None
        bar = ctk.CTkFrame(self, fg_color="#111111", height=30, corner_radius=0)
        bar.pack(fill="x")
        self.hotkey_label = ctk.CTkLabel(bar, text=f"VASR // PICKER · {controller.overlay_hotkey.upper()}", font=("Consolas", 11))
        self.hotkey_label.pack(side="left", padx=10)
        ctk.CTkButton(bar, text="×", width=30, height=26, corner_radius=0, fg_color="transparent", command=on_close).pack(side="right", padx=4)
        self.panel = InstalockPanel(self, controller)
        self.panel.pack(fill="both", expand=True)
        self.protocol("WM_DELETE_WINDOW", on_close)
        self.bind("<Escape>", lambda event: on_close())
        from ui.appearance import apply_saved_theme
        self._vasr_overlay = True
        apply_saved_theme(self)
        self.place_on_screen()

    def place_on_screen(self):
        scale = self._get_window_scaling()
        size = self.winfo_screenwidth(), self.winfo_screenheight(), scale
        if size != self._screen_size:
            self._screen_size = size
            width, height = min(480, int((size[0] - 32) / scale)), min(680, int((size[1] - 64) / scale))
            self.geometry(f"{width}x{height}+{max(0, size[0] - round(width * scale) - 16)}+{max(0, (size[1] - round(height * scale)) // 2)}")


class InstalockOverlayManager:
    def __init__(self, root, controller, log):
        self.root, self.controller, self.log = root, controller, log
        self.toggle_requested = threading.Event()
        self.hotkey_handle = None
        self.console_hotkey = ""
        self.conflict = None
        self.resolution_key = "f9"
        controller.change_hotkey = self.set_hotkey
        self.picker = None
        self.picker_visible = False
        self.creating_picker = False
        self.game_hwnd = 0
        self.osd = None
        self.creating_osd = False
        self.closed = False
        self.poll_id = None
        self.root.bind("<Destroy>", self.on_destroy, add="+")
        self.poll()

    def refresh_hotkey(self, resolution_key):
        self.resolution_key = resolution_key
        conflict = is_picker_hotkey(resolution_key, self.controller.overlay_hotkey)
        if conflict:
            self.remove_hotkey()
            if self.conflict is not True:
                self.log("[-] PICKER: Hotkey trùng resolution; đổi một trong hai hotkey.")
        elif self.hotkey_handle is None:
            try:
                # Hook thread only signals; all Tk work happens in poll().
                self.hotkey_handle = keyboard.add_hotkey(self.controller.overlay_hotkey, self.toggle_requested.set, trigger_on_release=True)
                self.log(f"[*] PICKER: {self.controller.overlay_hotkey.upper()} mở/đóng bảng agent khi đang ở game.")
            except Exception:
                self.log("[-] PICKER: Không đăng ký được Ctrl+Shift+I.")
        self.conflict = conflict

    def set_hotkey(self, key):
        key = key.strip().lower()
        if not key or "," in key:
            raise ValueError("Nhập một phím hoặc tổ hợp, ví dụ ctrl+shift+i.")
        if self.console_hotkey and is_picker_hotkey(key, self.console_hotkey):
            raise ValueError("Hotkey already used by console overlay.")
        if is_picker_hotkey(key, self.resolution_key):
            raise ValueError("Hotkey overlay đang trùng hotkey resolution.")
        try:
            keyboard.parse_hotkey(key)
            if is_picker_hotkey(key, self.controller.overlay_hotkey) and self.hotkey_handle is not None:
                return
            handle = keyboard.add_hotkey(key, self.toggle_requested.set, trigger_on_release=True)
            try:
                self.remove_hotkey()
            except Exception:
                keyboard.remove_hotkey(handle)
                raise
        except Exception as exc:
            raise ValueError("Không đăng ký được hotkey; giữ nguyên phím cũ.") from exc
        self.hotkey_handle = handle
        self.toggle_requested.clear()
        self.controller.overlay_hotkey = key
        self.controller.revision += 1
        self.controller.save_config("instalock_overlay_hotkey", key)
        self.conflict = False
        if self.picker is not None:
            self.picker.hotkey_label.configure(text=f"VASR // PICKER · {key.upper()}")
        self.log(f"[*] PICKER: Hotkey đổi thành {key.upper()}.")

    def remove_hotkey(self):
        if self.hotkey_handle is not None:
            try:
                keyboard.remove_hotkey(self.hotkey_handle)
            except (KeyError, ValueError):
                pass
            self.hotkey_handle = None

    def picker_owns_focus(self):
        if self.picker is None:
            return False
        try:
            hwnd = user32.GetAncestor(self.picker.winfo_id(), 2)
            return bool(hwnd and hwnd == user32.GetForegroundWindow())
        except TclError:
            return False

    def show_picker(self):
        if self.closed or self.creating_picker:
            return
        game = valorant_foreground_window()
        if not game:
            return
        self.game_hwnd = game
        if self.picker is None:
            self.creating_picker = True
            try:
                self.picker = AgentPickerWindow(self.root, self.controller, lambda: self.hide_picker(True))
            finally:
                self.creating_picker = False
        if not valorant_foreground_window() and not self.picker_owns_focus():
            return
        self.picker.place_on_screen()
        self.picker_visible = True
        self.picker.deiconify()
        self.picker.lift()
        self.picker.focus_force()

    def hide_picker(self, return_focus=False):
        if self.picker is None or not self.picker_visible:
            return
        owned_focus = self.picker_owns_focus()
        self.picker_visible = False
        self.picker.withdraw()
        if return_focus and owned_focus:
            restore_game_focus(self.game_hwnd)

    def update_osd(self):
        if self.creating_osd:
            return
        engine = self.controller.engine
        payload = self.controller.overlay_payload()
        if payload is not None and engine.running and not engine.stop_event.is_set() and valorant_foreground_window():
            agent_id, status = payload
            agent = next((name for name, uid in AGENTS.items() if uid == agent_id), "?")
            if self.osd is None:
                self.creating_osd = True
                try:
                    self.osd = InstalockOverlay(self.root, f"INSTALOCK // {agent}", status, color="#00f0ff")
                finally:
                    self.creating_osd = False
            self.osd.update_state(agent, status)
        elif self.osd is not None:
            self.osd.destroy()
            self.osd = None

    def poll(self):
        if self.closed:
            return
        if self.toggle_requested.is_set() and not self.creating_picker:
            self.toggle_requested.clear()
            if self.picker_visible:
                self.hide_picker(True)
            else:
                self.show_picker()
        if self.picker_visible and not self.creating_picker:
            if not valorant_foreground_window() and not self.picker_owns_focus():
                self.hide_picker(False)
            else:
                self.picker.place_on_screen()
        self.update_osd()
        self.poll_id = self.root.after(100, self.poll)

    def shutdown(self):
        if self.closed:
            return
        self.closed = True
        self.toggle_requested.clear()
        self.remove_hotkey()
        self.controller.engine.stop()
        if self.poll_id is not None:
            try:
                self.root.after_cancel(self.poll_id)
            except TclError:
                pass
            self.poll_id = None
        for window in (self.picker, self.osd):
            if window is not None:
                try:
                    window.destroy()
                except TclError:
                    pass
        self.picker = self.osd = None
        self.picker_visible = False

    def on_destroy(self, event):
        if event.widget is self.root:
            self.shutdown()
