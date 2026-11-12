from pathlib import Path
import customtkinter as ctk
from ui.appearance import apply_saved_theme
from PIL import Image
from core.resources import get_resource_path

from core.instalock import AGENTS


class InstalockPanel(ctk.CTkFrame):
    def __init__(self, parent, controller):
        super().__init__(parent, fg_color="#030405", corner_radius=0, border_width=1, border_color="#1f1f23")
        self.controller = controller
        self.seen_revision = -1
        self.poll_id = None
        self.closing = False
        self.control_running = None
        self.columns = 0
        self.agent_cards, self.agent_buttons, self.agent_images = {}, {}, {}
        self.asset_errors = []
        font = ctk.CTkFont(family="Consolas", size=11)
        small = ctk.CTkFont(family="Consolas", size=10)
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=16, pady=(16, 10))
        ctk.CTkLabel(header, text="AGENT_LOCK // CONTROL PANEL", font=font, text_color="#e4e4e7").pack(side="left")
        self.state_badge = ctk.CTkLabel(header, text="STANDBY", font=small, text_color="#71717a")
        self.state_badge.pack(side="right")
        # Only the agent library scrolls; execution controls stay pinned below it.
        self.controls = ctk.CTkFrame(self, fg_color="#070a0d", corner_radius=0, border_width=1, border_color="#27272a")
        self.controls.pack(side="bottom", fill="x", padx=12, pady=(10, 12))
        for column in range(2):
            self.controls.grid_columnconfigure(column, weight=1)
        ctk.CTkLabel(self.controls, text="02 / EXECUTION", font=small, text_color="#71717a").grid(row=0, column=0, sticky="w", padx=12, pady=(8, 0))
        self.target_label = ctk.CTkLabel(self.controls, text=self.agent_name().upper(), font=ctk.CTkFont(family="Consolas", size=20, weight="bold"), text_color="#e4e4e7")
        self.target_label.grid(row=1, column=0, sticky="w", padx=12)
        self.countdown_label = ctk.CTkLabel(self.controls, text="--", font=ctk.CTkFont(family="Consolas", size=20), text_color="#fbbf24")
        self.countdown_label.grid(row=1, column=1, sticky="e", padx=12)
        delay_row = ctk.CTkFrame(self.controls, fg_color="transparent")
        delay_row.grid(row=2, column=0, sticky="w", padx=12, pady=8)
        ctk.CTkLabel(delay_row, text="DELAY", font=small, text_color="#a1a1aa").pack(side="left", padx=(0, 8))
        self.delay_minus = ctk.CTkButton(delay_row, text="<", width=24, height=28, corner_radius=0, fg_color="#18181b", text_color="#e4e4e7", text_color_disabled="#71717a", command=lambda: self.adjust_delay(-1))
        self.delay_minus.pack(side="left")
        delay = controller.delay_seconds
        self.delay_entry = ctk.CTkEntry(delay_row, width=43, height=28, justify="center", font=font, fg_color="#070a0d", text_color="#e4e4e7", border_width=0)
        self.delay_entry.insert(0, str(delay))
        self.delay_entry.pack(side="left", padx=3)
        self.delay_entry.bind("<FocusOut>", self.on_delay_changed)
        self.delay_entry.bind("<Return>", self.on_delay_changed)
        self.delay_plus = ctk.CTkButton(delay_row, text=">", width=24, height=28, corner_radius=0, fg_color="#18181b", text_color="#e4e4e7", text_color_disabled="#71717a", command=lambda: self.adjust_delay(1))
        self.delay_plus.pack(side="left")
        ctk.CTkLabel(delay_row, text="SEC", font=small, text_color="#71717a").pack(side="left", padx=6)
        self.toggle_button = ctk.CTkButton(self.controls, text="[ ARM INSTALOCK ]", font=small, height=32, width=170, corner_radius=0, fg_color="#061c21", hover_color="#12343a", border_width=1, border_color="#00aab5", text_color="#00f0ff", command=self.toggle)
        self.toggle_button.grid(row=2, column=1, sticky="e", padx=12, pady=8)
        self.status_label = ctk.CTkLabel(self.controls, text=self.engine.status, text_color="#a1a1aa", font=small, wraplength=440, justify="left", anchor="w")
        self.status_label.grid(row=3, column=0, columnspan=2, sticky="ew", padx=12, pady=(0, 4))
        ctk.CTkLabel(self.controls, text="API thử nghiệm / Không bảo đảm an toàn tài khoản", font=small, text_color="#71717a", wraplength=440).grid(row=4, column=0, columnspan=2, sticky="w", padx=12, pady=(0, 6))
        hotkey_row = ctk.CTkFrame(self.controls, fg_color="transparent")
        hotkey_row.grid(row=5, column=0, columnspan=2, sticky="ew", padx=12, pady=(0, 8))
        ctk.CTkLabel(hotkey_row, text="OVERLAY KEY", font=small, text_color="#a1a1aa").pack(side="left", padx=(0, 8))
        self.hotkey_entry = ctk.CTkEntry(hotkey_row, width=140, height=26, font=small, fg_color="#070a0d", text_color="#e4e4e7")
        self.hotkey_entry.insert(0, controller.overlay_hotkey)
        self.hotkey_entry.pack(side="left", padx=(0, 8))
        self.hotkey_entry.bind("<Return>", self.apply_hotkey)
        ctk.CTkButton(hotkey_row, text="[ SAVE ]", font=small, width=72, height=26, corner_radius=0, fg_color="#061c21", hover_color="#12343a", border_width=1, border_color="#00aab5", text_color="#00f0ff", command=self.apply_hotkey).pack(side="left")
        self.library_label = ctk.CTkLabel(self, text="29 AGENTS · SCROLL / Ctrl+Shift+I: PICKER", font=small, text_color="#71717a", anchor="w")
        self.library_label.pack(fill="x", padx=16, pady=(0, 6))
        self.agent_grid = ctk.CTkScrollableFrame(self, fg_color="#030405", corner_radius=0, scrollbar_button_color="#3f4650", scrollbar_button_hover_color="#65717e")
        self.agent_grid.pack(fill="both", expand=True, padx=8)
        order = ["Jett", "Reyna", "Raze", "Neon", "Omen", "Clove", "Sova", "Sage", "Cypher", "Killjoy"]
        order += [name for name in AGENTS if name not in order]
        for name in order:
            card = ctk.CTkFrame(self.agent_grid, fg_color="#0b0e11", corner_radius=0, border_width=1, border_color="#292d33")
            image = None
            path = Path(get_resource_path("assets/agents/cards")) / (name.replace("/", "") + ".png")
            try:
                with Image.open(path) as source:
                    art = source.copy()
                image = ctk.CTkImage(light_image=art, dark_image=art, size=(110, 148))
                self.agent_images[name] = image
            except (OSError, ValueError):
                self.asset_errors.append(name)
            button = ctk.CTkButton(card, text=name.upper() if image else name.upper() + " / NO IMAGE", image=image, compound="top", width=118, height=182, corner_radius=0, font=small, fg_color="transparent", hover_color="#122027", text_color="#a7afb9", command=lambda n=name: self.on_agent_selected(n))
            button.pack(fill="both", expand=True, padx=3, pady=3)
            self.agent_cards[name], self.agent_buttons[name] = card, button
        if self.asset_errors:
            self.library_label.configure(text=f"01 / SELECT AGENT · {len(self.asset_errors)} IMAGE(S) MISSING")
        self.agent_grid.bind("<Configure>", self.on_grid_resize, add="+")
        self.layout_agents(3)
        self.bind("<Destroy>", self.on_destroy, add="+")
        self.poll()

    def agent_name(self):
        return next((name for name, uid in AGENTS.items() if uid == self.selected_agent_id), "CHỌN AGENT")

    def on_grid_resize(self, event):
        self.layout_agents(max(2, min(5, int(event.width // (136 * self._get_widget_scaling())))))

    def layout_agents(self, columns):
        if columns == self.columns:
            return
        self.columns = columns
        for column in range(5):
            self.agent_grid.grid_columnconfigure(column, weight=1 if column < columns else 0)
        for index, card in enumerate(self.agent_cards.values()):
            card.grid(row=index // columns, column=index % columns, padx=4, pady=4, sticky="nsew")

    def refresh_agent_styles(self, running):
        for name, card in self.agent_cards.items():
            selected = AGENTS[name] == self.selected_agent_id
            card.configure(border_color="#00f0ff" if selected else "#292d33", fg_color="#07161b" if selected else "#0b0e11")
            self.agent_buttons[name].configure(state="disabled" if running else "normal", text_color="#00f0ff" if selected else "#a7afb9")
            apply_saved_theme(card)

    def adjust_delay(self, step):
        if self.engine.running:
            return
        delay = self.on_delay_changed()
        if delay is not None:
            self.delay_entry.delete(0, "end")
            self.delay_entry.insert(0, str(max(0, min(60, delay + step))))
            self.on_delay_changed()

    @property
    def engine(self):
        return self.controller.engine

    @property
    def selected_agent_id(self):
        return self.controller.selected_agent_id

    def on_agent_selected(self, name):
        self.controller.select_agent(name)
        self.sync_preferences()

    def on_delay_changed(self, event=None):
        try:
            return self.controller.set_delay(self.delay_entry.get())
        except ValueError as exc:
            self.engine.status = str(exc)
            return None

    def apply_hotkey(self, event=None):
        try:
            if self.controller.change_hotkey is not None:
                self.controller.change_hotkey(self.hotkey_entry.get())
        except ValueError as exc:
            self.engine.status = str(exc)

    def toggle(self):
        try:
            if self.engine.running or self.on_delay_changed() is not None:
                self.controller.toggle()
        except ValueError as exc:
            self.engine.status = str(exc)

    def sync_preferences(self):
        if self.seen_revision == self.controller.revision:
            return
        self.seen_revision = self.controller.revision
        self.library_label.configure(text=f"29 AGENTS · SCROLL / {self.controller.overlay_hotkey.upper()}: PICKER")
        if self.hotkey_entry.focus_get() is not self.hotkey_entry:
            self.hotkey_entry.delete(0, "end")
            self.hotkey_entry.insert(0, self.controller.overlay_hotkey)
        self.target_label.configure(text=self.agent_name().upper())
        self.refresh_agent_styles(self.engine.running)
        # Do not overwrite an uncommitted value while this entry is being edited.
        if self.delay_entry.focus_get() is not self.delay_entry or self.engine.running:
            state = self.delay_entry.cget("state")
            self.delay_entry.configure(state="normal")
            self.delay_entry.delete(0, "end")
            self.delay_entry.insert(0, str(self.controller.delay_seconds))
            self.delay_entry.configure(state=state)

    def poll(self):
        if self.closing:
            return
        self.sync_preferences()
        running = self.engine.running
        stopping = running and self.engine.stop_event.is_set()
        if running != self.control_running:
            self.control_running = running
            self.refresh_agent_styles(running)
            for control in (self.delay_entry, self.delay_minus, self.delay_plus):
                control.configure(state="disabled" if running else "normal")
        self.toggle_button.configure(text="[ STOPPING... ]" if stopping else ("[ DISARM INSTALOCK ]" if running else "[ ARM INSTALOCK ]"),
                                     state="disabled" if stopping or (not running and self.selected_agent_id is None) else "normal",
                                     text_color="#fb7185" if running else "#00f0ff", border_color="#963c4d" if running else "#00aab5")
        self.status_label.configure(text=self.engine.status)
        payload = self.controller.overlay_payload()
        stage, color, counter = ("ARMED", "#00f0ff", "--") if running else ("STANDBY", "#71717a", "--")
        if payload:
            if payload[1] == "LOCK VERIFIED":
                stage, color = "VERIFIED", "#00c950"
            elif payload[1].startswith("CHỜ "):
                stage, color, counter = "COUNTDOWN", "#fbbf24", payload[1][4:]
            else:
                stage = "LOCKING"
        self.state_badge.configure(text=stage, text_color=color)
        self.countdown_label.configure(text=counter, text_color=color)
        for widget in (self.toggle_button, self.state_badge, self.countdown_label):
            apply_saved_theme(widget)
        self.poll_id = self.after(200, self.poll)

    def shutdown(self):
        self.closing = True
        if self.poll_id is not None:
            self.after_cancel(self.poll_id)
            self.poll_id = None

    def on_destroy(self, event):
        if event.widget is self:
            self.shutdown()
