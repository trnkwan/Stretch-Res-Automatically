import customtkinter as ctk
import ctypes

class OSDOverlay(ctk.CTkToplevel):
    _active_instance = None
    _duration_ms = 5000
    _bottom_offset = 60

    def __init__(self, master, title, message, value="", color="#00c950"):
        # Nếu đang có OSD cũ hiện trên màn hình thì hủy nó đi để không bị đè nhau
        if type(self)._active_instance is not None:
            try:
                if type(self)._active_instance.winfo_exists():
                    type(self)._active_instance.destroy()
            except Exception:
                pass
        type(self)._active_instance = self

        super().__init__(master)
        
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self.configure(fg_color="#000000")
        
        # Đặt vị trí góc dưới bên phải (BottomRight)
        self.place_on_screen()
        
        # Khung viền Brutalism chuẩn mẫu Wallhack M-001
        border = ctk.CTkFrame(self, fg_color="#000000", border_width=1, border_color="#3f3f46", corner_radius=0)
        border.pack(fill="both", expand=True)
        
        # Hàng 1: Icon hình thoi ◆ + Title
        top_row = ctk.CTkFrame(border, fg_color="transparent", height=24)
        top_row.pack(fill="x", padx=16, pady=(12, 4))
        top_row.pack_propagate(False)
        
        ctk.CTkLabel(
            top_row, text="◆", 
            font=ctk.CTkFont(family="Consolas", size=13, weight="bold"), 
            text_color=color
        ).pack(side="left")
        
        self.title_label = ctk.CTkLabel(
            top_row, text=f" {title}", 
            font=ctk.CTkFont(family="Consolas", size=12, weight="bold"), 
            text_color="#ffffff"
        )
        self.title_label.pack(side="left")
        
        # Hàng 2: Nội dung (Tự động nối dấu chấm "KEY.............. VALUE" nếu truyền value)
        bot_row = ctk.CTkFrame(border, fg_color="transparent", height=24)
        bot_row.pack(fill="x", padx=16, pady=(0, 12))
        bot_row.pack_propagate(False)

        if value:
            total_chars = 35
            dots_len = max(3, total_chars - len(message) - len(value))
            display_text = f"{message}{'.' * dots_len} {value}"
        else:
            display_text = message
            
        self.message_label = ctk.CTkLabel(
            bot_row, text=display_text, 
            font=ctk.CTkFont(family="Consolas", size=11), 
            text_color="#ffffff"
        )
        self.message_label.pack(side="left")
        from ui.appearance import apply_saved_theme
        self._vasr_overlay = True
        apply_saved_theme(self)
        
        # Click xuyên qua và tự động tắt sau 5 giây.
        self.after(10, self.make_click_through)
        if self._duration_ms is not None:
            self.after(self._duration_ms, self.destroy)

    def place_on_screen(self):
        scale = self._get_window_scaling()
        size = self.winfo_screenwidth(), self.winfo_screenheight(), scale
        if size != getattr(self, "_screen_size", None):
            self._screen_size = size
            x = max(0, size[0] - round(340 * scale) - 32)
            y = max(0, size[1] - round((82 + self._bottom_offset) * scale))
            self.geometry(f"340x82+{x}+{y}")

    def make_click_through(self):
        try:
            self.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.winfo_id())
            if not hwnd:
                hwnd = self.winfo_id()
            GWL_EXSTYLE = -20
            WS_EX_TRANSPARENT = 0x00000020
            WS_EX_LAYERED = 0x00080000
            WS_EX_NOACTIVATE = 0x08000000
            
            style = ctypes.windll.user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            ctypes.windll.user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_NOACTIVATE)
        except Exception:
            pass


class InstalockOverlay(OSDOverlay):
    _active_instance = None
    _duration_ms = None
    _bottom_offset = 160

    def update_state(self, agent, status):
        self.title_label.configure(text=f" INSTALOCK // {agent}")
        self.message_label.configure(text=status, text_color="#00c950" if status == "LOCK VERIFIED" else "#ffffff")
        from ui.appearance import apply_saved_theme
        apply_saved_theme(self.message_label)
        self.place_on_screen()
