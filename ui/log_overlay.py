import ctypes
import tkinter as tk
from time import monotonic
from ctypes import wintypes

import keyboard
import win32gui

from ui.appearance import apply_saved_theme
from ui.instalock_overlay import restore_game_focus, user32, valorant_foreground_window


HOTKEY = "ctrl+`"
user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
user32.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]
user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
user32.SetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_long]


def native_hotkey(key):
    modifiers = {"alt": 1, "ctrl": 2, "shift": 4, "windows": 8}
    flags, vk = 0x4000, 0  # MOD_NOREPEAT
    for name in key.lower().split("+"):
        name = keyboard.normalize_name(name.strip()).removeprefix("left ").removeprefix("right ")
        if name in modifiers:
            flags |= modifiers[name]
        elif vk:
            raise ValueError("Use one key with optional Ctrl, Shift, Alt or Windows.")
        elif len(name) == 1:
            mapped = user32.VkKeyScanW(ord(name))
            if mapped == -1:
                raise ValueError(f"Key unavailable in the current layout: {name}")
            vk = mapped & 0xff
            flags |= ((mapped >> 8) & 1) * 4 | ((mapped >> 8) & 2) | ((mapped >> 8) & 4) // 4
        else:
            vk = user32.MapVirtualKeyW(keyboard.key_to_scan_codes(name)[0] & 0xff, 1)
    if not vk:
        raise ValueError("Choose a non-modifier key.")
    return flags, vk


user32.VkKeyScanW.restype = ctypes.c_short
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]


class LogOverlay:
    def __init__(self, panel, key=HOTKEY):
        self.panel = panel
        self.window = None
        self.open = False
        self.game = None
        self.step = 0
        self.last_log = None
        self.music = None
        self.music_status = None
        self.next_music_refresh = 0
        self.handle = None
        self.binding = None
        self.timer = None
        window_class = win32gui.WNDCLASS()
        window_class.lpszClassName = f"VASRConsoleHotkey{id(self)}"
        window_class.lpfnWndProc = self.on_message
        self.window_class = win32gui.RegisterClass(window_class)
        self.listener = win32gui.CreateWindow(
            self.window_class, "", 0, 0, 0, 0, 0, -3, 0, 0, None,
        )
        if key:
            try:
                self.bind_hotkey(key)
            except (ValueError, OSError) as exc:
                panel.write_log(f"[-] CONSOLE OVERLAY: {exc}")
        self.timer = panel.after(100, self.poll)

    def bind_hotkey(self, key, save=None):
        binding = native_hotkey(key)
        handle = self.handle
        if binding != self.binding:
            handle = 2 if self.handle == 1 else 1
            if not user32.RegisterHotKey(self.listener, handle, *binding):
                raise OSError("Windows could not register this hotkey. Try another combination.")
        try:
            if save is not None:
                save({"console_hotkey": key})
        except (OSError, ValueError):
            if handle != self.handle:
                user32.UnregisterHotKey(self.listener, handle)
            raise
        if self.handle is not None and handle != self.handle:
            user32.UnregisterHotKey(self.listener, self.handle)
        self.handle, self.binding = handle, binding

    def on_message(self, hwnd, message, wparam, lparam):
        if message == 0x0312 and wparam == self.handle:
            if self.timer is not None:
                self.panel.after_cancel(self.timer)
            self.poll(requested=True)
            return 0
        return win32gui.DefWindowProc(hwnd, message, wparam, lparam)

    def create_window(self):
        self.window = tk.Toplevel(self.panel)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes("-alpha", 0.94)
        self.window._vasr_overlay = True
        self.window.configure(bg="#16181b")
        header = tk.Label(
            self.window, text="VASR // CONSOLE   |   Enter: run   Esc: close   F6/F7/F8: seek-/play/seek+", bg="#16181b", fg="#67e8f9",
            font=("Consolas", 11, "bold"), anchor="w",
        )
        header.pack(fill="x", padx=12, pady=4)
        music_row = tk.Frame(self.window, bg="#22262b")
        music_row.pack(fill="x", padx=12, pady=(0, 4))
        self.music_buttons = {}
        for label, action in reversed((("<<", "previous"), ("-10s", "seek-back"),
                                       ("> / ||", "toggle"), ("+10s", "seek-forward"), (">>", "next"), ("AUTO", "source"))):
            button = tk.Button(music_row, text=label, width=6, takefocus=False,
                               bg="#16181b", fg="#67e8f9", disabledforeground="#71717a",
                               activebackground="#67e8f9", activeforeground="#16181b",
                               font=("Consolas", 10, "bold"), relief="flat", overrelief="flat",
                               borderwidth=0, highlightthickness=0,
                               command=lambda action=action: self.music_click(action))
            button.pack(side="right", padx=2, pady=2)
            self.music_buttons[action] = button
        self.music_label = tk.Label(music_row, anchor="w", bg="#22262b", fg="#67e8f9",
                                    font=("Consolas", 10))
        self.music_label.pack(side="left", fill="both", expand=True, padx=6)
        for key, action in (("F6", "seek-back"), ("F7", "toggle"), ("F8", "seek-forward")):
            self.window.bind(f"<{key}>", lambda event, action=action: self.music_click(action))
        self.refresh_music()
        self.entry = tk.Entry(
            self.window, bg="#22262b", fg="#67e8f9", insertbackground="#67e8f9",
            font=("Consolas", 12), relief="flat",
        )
        self.entry.pack(side="bottom", fill="x", padx=12, pady=(0, 8), ipady=4)
        self.entry.bind("<Return>", self.submit)
        self.window.bind("<Escape>", lambda event: self.hide(return_focus=True))
        self.output = tk.Text(
            self.window, bg="#16181b", fg="#e4e4e7", font=("Consolas", 11),
            relief="flat", highlightthickness=0, state="disabled",
        )
        self.output.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        apply_saved_theme(self.window)
        self.window.update_idletasks()
        self.hwnd = user32.GetAncestor(self.window.winfo_id(), 2)
        style = user32.GetWindowLongW(self.hwnd, -20)
        # Keep the console out of Alt-Tab while allowing it to receive input.
        user32.SetWindowLongW(self.hwnd, -20, style | 0x00000080)

    def music_click(self, action):
        if self.music is not None:
            message = self.music.console_command(action)
            self.panel.write_log(f"[*] MUSIC: {message}")
        self.refresh_music()
        return "break"

    def refresh_music(self):
        self.next_music_refresh = monotonic() + 0.25
        status = self.music.console_status() if self.music is not None else ("Music off", ())
        source = self.music.console_source if self.music is not None else "AUTO"
        self.music_buttons["source"].configure(text=source[:10], width=10)
        if status != self.music_status:
            self.music_status = status
            title, actions = status
            self.music_label.configure(text=f"[MUSIC]  {title}")
            for action, button in self.music_buttons.items():
                button.configure(state="normal" if action in actions else "disabled")

    def submit(self, event=None):
        command = self.entry.get()
        self.entry.delete(0, "end")
        self.panel.run_command(command)
        return "break"

    def owns_focus(self):
        return self.window is not None and user32.GetForegroundWindow() == self.hwnd

    def position(self, game):
        rect = wintypes.RECT()
        if not user32.GetWindowRect(game, ctypes.byref(rect)):
            return False
        width, height = rect.right - rect.left, rect.bottom - rect.top
        if width <= 0 or height <= 0:
            return False
        return bool(user32.SetWindowPos(
            self.hwnd, -1, rect.left, rect.top, width, max(1, height * self.step // 12), 0x0010,
        ))

    def poll(self, requested=False):
        game = valorant_foreground_window() if requested or self.step else None
        if requested:
            if self.open:
                self.open = False
            elif game:
                self.game = game
                self.open = True
        if (game or self.owns_focus()) and (self.open or self.step > 1):
            if self.window is None:
                self.create_window()
            self.step = min(4, self.step + 1) if self.open else self.step - 1
            if self.position(self.game):
                if self.window.state() == "withdrawn":
                    self.window.deiconify()
                    self.window.update_idletasks()
                    user32.SetForegroundWindow(self.hwnd)
                    self.entry.focus_force()
                if monotonic() >= self.next_music_refresh:
                    self.refresh_music()
                log = self.panel.console_box.get("end-151l linestart", "end-1c")
                if log != self.last_log:
                    self.output.configure(state="normal")
                    self.output.delete("1.0", "end")
                    self.output.insert("1.0", log)
                    self.output.see("end")
                    self.output.configure(state="disabled")
                    self.last_log = log
            else:
                self.hide()
        else:
            self.hide(return_focus=True)
        self.timer = self.panel.after(25 if self.step else 100, self.poll)

    def hide(self, return_focus=False):
        owned_focus = self.owns_focus()
        self.open = False
        if self.step:
            self.window.withdraw()
            self.step = 0
        if return_focus and owned_focus:
            restore_game_focus(self.game)

    def shutdown(self):
        if self.step and self.window.winfo_exists():
            self.hide(return_focus=True)
        if self.timer is not None:
            self.panel.after_cancel(self.timer)
        if self.handle is not None:
            user32.UnregisterHotKey(self.listener, self.handle)
        win32gui.DestroyWindow(self.listener)
        win32gui.UnregisterClass(self.window_class, None)
        if self.window is not None and self.window.winfo_exists():
            self.window.destroy()
