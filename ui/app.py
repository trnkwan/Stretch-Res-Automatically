import ctypes
import logging
import os
import threading

import customtkinter as ctk
import pystray
from PIL import Image, ImageDraw

from core.config import load_config, save_config
from core.music_overlay import MusicOverlayBridge
from core.resources import get_resource_path
from ui.console_panel import ConsolePanel
from ui.left_panel import LeftPanel
from ui.appearance import apply_saved_theme, apply_title_bar, load_theme

# Ép Windows nhận diện AppID độc lập để hiển thị đúng icon trên Taskbar
try:
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("VASR.StretchResDriver.1.1.0")
except (AttributeError, OSError) as exc:
    logging.debug("Unable to set the Windows AppUserModelID: %s", exc)

class StretchResApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.overrideredirect(False)
        width = max(980, min(1280, self.winfo_screenwidth() - 40))
        height = max(700, min(820, self.winfo_screenheight() - 80))
        self.geometry(f"{width}x{height}")
        self.minsize(980, 700)
        self.configure(fg_color="#000000")
        self.title("[SR] STRETCH_RES_DRIVER // CONTROL PANEL")

        # Khởi tạo khung giao diện chính (Chỉ gọi đúng 1 lần)
        self.body_frame = ctk.CTkFrame(self, fg_color="#000000", corner_radius=0)
        self.body_frame.pack(fill="both", expand=True)

        self.console_panel = ConsolePanel(self.body_frame)
        self.music_overlay = MusicOverlayBridge(self.console_panel.write_log)
        self.console_panel.log_overlay.music = self.music_overlay
        self.left_panel = LeftPanel(self.body_frame, log_callback=self.console_panel.write_log,
                                    resolution_callback=self.music_overlay.resolution_applied)
        self.console_panel.bind_left_panel(self.left_panel)
        
        self.left_panel.pack(side="left", fill="y", padx=(0, 10))
        self.console_panel.pack(side="right", fill="both", expand=True)

        self.vasr_theme = load_theme()
        apply_saved_theme(self)
        self.protocol("WM_DELETE_WINDOW", self.hide_to_tray)
        self.tray_icon = None

        # Delay việc chỉnh Dark Mode và gắn Icon sau 250ms 
        # (Để tránh lỗi crash 'body_frame' và đè bẹp cơ chế tự đổi icon ở mốc 200ms của CustomTkinter)
        self.after(50, self.apply_dark_title_bar)
        self.after(250, self.apply_custom_icon)
        if load_config().get("music_overlay_enabled", False):
            self.after(500, self.music_overlay.start)

    def toggle_music_overlay(self):
        if self.music_overlay.running and self.music_overlay.enabled:
            stopped = self.music_overlay.stop()
            enabled = not stopped
            if stopped:
                self.console_panel.write_log("[*] MUSIC OVERLAY stopped.")
        else:
            enabled = self.music_overlay.start()
        try:
            save_config({"music_overlay_enabled": enabled})
        except (OSError, ValueError) as exc:
            self.console_panel.write_log(f"[-] MUSIC OVERLAY preference was not saved: {exc}")

    def open_music_settings(self):
        self.music_overlay.open_settings()

    def apply_custom_icon(self):
        icon_path = get_resource_path("vasr_icon.ico")
        if os.path.exists(icon_path):
            try:
                self.wm_iconbitmap(icon_path)
                
                hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
                if not hwnd:
                    hwnd = self.winfo_id()
                
                hicon = ctypes.windll.user32.LoadImageW(
                    None, icon_path, 1, 0, 0, 0x00000010 | 0x00008000
                )
                if hicon:
                    ctypes.windll.user32.SendMessageW(hwnd, 0x0080, 0, hicon)
                    ctypes.windll.user32.SendMessageW(hwnd, 0x0080, 1, hicon)
            except Exception:
                logging.debug("Unable to apply the Windows app icon", exc_info=True)

    def apply_dark_title_bar(self):
        try:
            apply_title_bar(self, self.vasr_theme["mode"])
        except Exception:
            logging.debug("Unable to apply the dark Windows title bar", exc_info=True)

    def create_tray_image(self):
        image = Image.new('RGB', (64, 64), color=(0, 0, 0))
        dc = ImageDraw.Draw(image)
        dc.rectangle((8, 8, 56, 56), outline=(0, 255, 102), width=4)
        dc.text((20, 24), "V", fill=(0, 255, 102))
        return image

    def hide_to_tray(self):
        self.withdraw()
        if self.tray_icon is not None:
            return
        
        icon_path = get_resource_path("vasr_icon.ico")
        if os.path.exists(icon_path):
            try:
                tray_image = Image.open(icon_path)
            except Exception:
                logging.debug("Unable to load tray icon; using fallback", exc_info=True)
                tray_image = self.create_tray_image()
        else:
            tray_image = self.create_tray_image()

        menu = pystray.Menu(
            pystray.MenuItem('OPEN VASR_TERMINAL', lambda icon, item: self.after(0, self.restore_from_tray), default=True),
            pystray.MenuItem('MUSIC ON / OFF', lambda icon, item: self.after(0, self.toggle_music_overlay)),
            pystray.MenuItem('MUSIC SETTINGS', lambda icon, item: self.after(0, self.open_music_settings)),
            pystray.MenuItem('EXIT', self.quit_app)
        )
        self.tray_icon = pystray.Icon("VASR", tray_image, "VASR // STRETCH_TOOL", menu)
        threading.Thread(target=self.tray_icon.run, daemon=True).start()

    def restore_from_tray(self, icon=None, item=None):
        if self.tray_icon is not None:
            try:
                threading.Thread(target=self.tray_icon.stop, daemon=True).start()
            except Exception:
                logging.debug("Unable to start tray cleanup", exc_info=True)
            self.tray_icon = None

        self.deiconify()
        self.state("normal")
        self.lift()
        self.attributes("-topmost", True)
        self.after(10, lambda: self.attributes("-topmost", False))
        self.after(50, self.apply_dark_title_bar)
        self.after(250, self.apply_custom_icon)

    def quit_app(self, icon=None, item=None):
        if threading.current_thread() is not threading.main_thread():
            self.after(0, self.quit_app)
            return
        self.console_panel.instalock_view.engine.stop()
        if self.console_panel.instalock_view.engine.running:
            self.after(100, self.quit_app)
            return
        ok, message = self.console_panel.color_engine.reset_color()
        self.console_panel.write_log(("[*] COLOR: " if ok else "[-] COLOR: ") + message)
        if not ok:
            self.restore_from_tray()
            self.console_panel.switch_dock_tab("cli")
            return
        if self.console_panel.color_poll_id is not None:
            self.console_panel.after_cancel(self.console_panel.color_poll_id)
            self.console_panel.color_poll_id = None
        self.console_panel.stop_event.set()
        self.music_overlay.stop()
        self.console_panel.instalock_view.shutdown()
        self.left_panel.hud_running = False
        self.console_panel.color_engine.amd.cleanup()
        if self.tray_icon is not None:
            try:
                self.tray_icon.stop()
            except Exception:
                logging.debug("Unable to stop tray icon during exit", exc_info=True)
        self.destroy()
