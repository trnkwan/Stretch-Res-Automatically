"""Saved palette shared by the VASR window and its Tk overlays."""
import ctypes
import re
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog

import customtkinter as ctk
from PIL import Image, ImageOps, ImageTk

from core.config import load_config, save_config

DEFAULT = {"mode": "Dark", "background": "#000000", "accent": "#00f0ff", "opacity": 94, "image": "", "panel_opacity": 100, "cli_auto_clear": 0}
LIGHT = {"background": "#ffffff", "accent": "#006471"}
LIGHT_TEXT = {
    "#ffffff": "#14171a", "#e4e4e7": "#20252b", "#a1a1aa": "#424a55",
    "#a7afb9": "#424a55", "#71717a": "#515763", "#65717e": "#495463",
    "#00aab5": "#006471", "#963c4d": "#a7183e", "#00c950": "#146b39", "#e11d48": "#a7183e", "#f87171": "#a7183e",
    "#fb7185": "#a7183e", "#ff2a2a": "#a7183e", "#fbbf24": "#765200",
    "#eab308": "#765200",
}
SURFACES = {
    "#000000", "#030405", "#0a0a0a", "#0d0d0d", "#111111", "#16181b",
    "#18181b", "#1f1f23", "#22262b", "#27272a", "#2b2b2b", "#333333",
    "#061c21", "#070a0d", "#07161b", "#0b0e11", "#122027", "#123035",
    "#12343a", "#292d33", "#30383a", "#3f3f46", "#3f4650",
}
ACCENTS = {"#00f0ff", "#67e8f9", "#00d9ff", "#00ffff"}
OPTIONS = (
    "fg_color", "border_color", "text_color", "hover_color", "button_color",
    "button_hover_color", "bg", "fg", "activebackground", "activeforeground",
    "insertbackground", "disabledforeground", "text_color_disabled", "progress_color",
    "placeholder_text_color", "scrollbar_button_color", "scrollbar_button_hover_color",
    "dropdown_fg_color", "dropdown_hover_color", "dropdown_text_color",
)


def valid_color(value):
    return isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value) is not None


def readable_accent(accent, background):
    def luminance(color):
        channels = [int(color[i:i+2], 16) / 255 for i in (1, 3, 5)]
        linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return sum(c * weight for c, weight in zip(linear, (0.2126, 0.7152, 0.0722)))

    base = luminance(background) + 0.05
    foreground = luminance(accent) + 0.05
    if max(base, foreground) / min(base, foreground) >= 4.5:
        return accent
    return "#14171a" if base >= 0.23 else "#ffffff"


def palette_color(original, theme):
    if not isinstance(original, str):
        return original
    color = original.lower()
    light = theme["mode"] == "Light"
    if color in ACCENTS:
        accent = original if not light and theme["accent"] == DEFAULT["accent"] else theme["accent"]
        return readable_accent(accent, theme["background"])
    if light and color in LIGHT_TEXT:
        return LIGHT_TEXT[color]
    if color in SURFACES:
        base = [int(theme["background"][i:i+2], 16) for i in (1, 3, 5)]
        offsets = [int(color[i:i+2], 16) for i in (1, 3, 5)]
        channels = [max(0, b - o) if light else min(255, b + o) for b, o in zip(base, offsets)]
        return "#{:02x}{:02x}{:02x}".format(*channels)
    return original


class CliWallpaper(tk.Canvas):
    def __init__(self, console):
        super().__init__(console, highlightthickness=0)
        self.console = console
        self.theme = DEFAULT
        self.image_key = None
        self.image_item = self.create_image(0, 0, anchor="nw")
        self.log_item = self.create_text(6, 6, anchor="nw", font=("Consolas", 12))
        self.bind("<Configure>", lambda event: self.refresh())
        self.bind("<MouseWheel>", self.scroll)
        self.bind("<Button-1>", lambda event: self.focus_set())
        self.bind("<Control-c>", self.copy_log)

    def apply(self, theme):
        self.theme = theme.copy()
        if not theme["image"] or theme["panel_opacity"] == 100:
            self.place_forget()
            self.image_key = None
            self.itemconfigure(self.image_item, image="")
            self.photo = None
            return
        self.place(x=0, y=0, relwidth=1, relheight=1)
        self.tk.call("raise", self._w)
        self.refresh()

    def refresh(self):
        if not self.winfo_manager():
            return
        size = self.winfo_width(), self.winfo_height()
        if min(size) <= 1:
            return
        theme = self.theme
        key = (theme["image"], theme["background"], theme["panel_opacity"], size)
        if self.image_key != key:
            try:
                with Image.open(theme["image"]) as source:
                    if source.width * source.height > 25_000_000:
                        raise ValueError("Image exceeds 25 megapixels.")
                    fitted = ImageOps.fit(ImageOps.exif_transpose(source).convert("RGB"), size)
                opacity = 1 - theme["panel_opacity"] / 100
                image = Image.blend(Image.new("RGB", size, theme["background"]), fitted, opacity)
            except (OSError, ValueError, Image.DecompressionBombError):
                self.place_forget()
                return
            self.photo = ImageTk.PhotoImage(image, master=self)
            self.itemconfigure(self.image_item, image=self.photo)
            self.image_key = key
        text = self.console.get("1.0", "end-1c")
        color = palette_color("#00c950", theme)
        self.itemconfigure(self.log_item, text=text, fill=color, width=max(1, size[0] - 12))
        bounds = self.bbox(self.log_item)
        self.configure(scrollregion=(0, 0, size[0], max(size[1], bounds[3] + 6 if bounds else 0)))
        self.yview_moveto(1)
        self.coords(self.image_item, 0, self.canvasy(0))

    def scroll(self, event):
        self.yview_scroll(-int(event.delta / 120), "units")
        self.coords(self.image_item, 0, self.canvasy(0))
        return "break"

    def copy_log(self, event):
        self.clipboard_clear()
        self.clipboard_append(self.console.get("1.0", "end-1c"))
        return "break"


def apply_theme(widget, theme):
    if isinstance(widget, (ctk.CTk, ctk.CTkToplevel, ctk.CTkBaseClass, tk.Toplevel, tk.Frame,
                           tk.Label, tk.Button, tk.Entry, tk.Text)):
        history = getattr(widget, "_vasr_palette", {})
        widget._vasr_palette = history
        for option in OPTIONS:
            try:
                current = widget.cget(option)
            except (ValueError, tk.TclError):
                continue
            original, applied = history.get(option, (current, current))
            if current != applied:
                original = current
            color = palette_color(original, theme)
            if color != current:
                widget.configure(**{option: color})
            if color != original:
                history[option] = (original, color)
            else:
                history.pop(option, None)
    if not isinstance(widget, ctk.CTkBaseClass) or isinstance(widget, ctk.CTkFrame):
        for child in widget.winfo_children():
            apply_theme(child, theme)
    if isinstance(widget, ctk.CTkTextbox) and hasattr(widget, "wallpaper"):
        widget.wallpaper.apply(theme)
    if getattr(widget, "_vasr_overlay", False):
        widget.attributes("-alpha", theme["opacity"] / 100)


def apply_title_bar(window, mode):
    hwnd = ctypes.windll.user32.GetParent(window.winfo_id()) or window.winfo_id()
    enabled = ctypes.c_int(mode == "Dark")
    ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(enabled), ctypes.sizeof(enabled))


def apply_saved_theme(widget):
    root = widget._root()
    if hasattr(root, "vasr_theme"):
        apply_theme(widget, root.vasr_theme)


def load_theme():
    saved = load_config().get("appearance", {})
    if not isinstance(saved, dict):
        return DEFAULT.copy()
    theme = DEFAULT.copy()
    if saved.get("mode") == "Light":
        theme.update(LIGHT, mode="Light")
    for key in ("background", "accent"):
        if valid_color(saved.get(key)):
            theme[key] = saved[key].lower()
    if isinstance(saved.get("image"), str):
        theme["image"] = saved["image"]
    panel_opacity = saved.get("panel_opacity")
    if type(panel_opacity) is int and 0 <= panel_opacity <= 100:
        theme["panel_opacity"] = panel_opacity
    auto_clear = saved.get("cli_auto_clear")
    if type(auto_clear) is int and auto_clear in (0, 10, 15):
        theme["cli_auto_clear"] = auto_clear
    opacity = saved.get("opacity")
    if type(opacity) is int and 75 <= opacity <= 100:
        theme["opacity"] = opacity
    return theme


def open_customize(root):
    existing = getattr(root, "_customize_window", None)
    if existing is not None and existing.winfo_exists():
        existing.lift()
        return
    dialog = ctk.CTkToplevel(root, fg_color="#111111")
    root._customize_window = dialog
    dialog.title("VASR // CUSTOMIZE")
    dialog.resizable(False, False)
    dialog.transient(root)
    original = root.vasr_theme.copy()
    feedback = ctk.CTkLabel(dialog, text="", text_color="#f87171")
    buttons = {}
    mode_palettes = {"Dark": {key: DEFAULT[key] for key in LIGHT}, "Light": LIGHT.copy()}
    mode_palettes[original["mode"]] = {key: original[key] for key in LIGHT}
    button_style = dict(fg_color="#000000", text_color="#00f0ff", hover_color="#18181b",
                        border_color="#3f3f46", border_width=1, corner_radius=0,
                        font=("Consolas", 12, "bold"), height=30)
    opacity = tk.IntVar(master=dialog, value=original["opacity"])
    panel_opacity = tk.IntVar(master=dialog, value=original["panel_opacity"])

    def preview(**changes):
        root.vasr_theme.update(changes)
        auto_clear.set({0: "Off", 10: "10s", 15: "15s"}[root.vasr_theme["cli_auto_clear"]])
        for key, button in buttons.items():
            button.configure(text=f"{key.title()}  {root.vasr_theme[key]}")
        path = root.vasr_theme["image"]
        image_button.configure(text=f"Image  {Path(path).name[:25]}" if path else "[ CHOOSE IMAGE ]")
        remove_image.configure(state="normal" if path else "disabled")
        panel_text.configure(text=f"CLI background opacity  {panel_opacity.get()}%")
        opacity_text.configure(text=f"Overlay opacity  {opacity.get()}%")
        mode = root.vasr_theme["mode"]
        for name, button in modes.items():
            button.configure(border_color="#00f0ff" if name == mode else "#3f3f46")
        apply_theme(root, root.vasr_theme)
        apply_title_bar(root, mode)
        apply_title_bar(dialog, mode)

    def change_mode(mode):
        current = root.vasr_theme
        if mode == current["mode"]:
            return
        mode_palettes[current["mode"]] = {key: current[key] for key in LIGHT}
        feedback.configure(text="")
        preview(mode=mode, **mode_palettes[mode])

    def pick(key):
        _, color = colorchooser.askcolor(root.vasr_theme[key], parent=dialog)
        if color is None:
            return
        channels = [int(color[i:i+2], 16) for i in (1, 3, 5)]
        feedback.configure(text="")
        if key == "background":
            luminance = sum(value * weight for value, weight in zip(channels, (0.2126, 0.7152, 0.0722)))
            change_mode("Light" if luminance >= 150 else "Dark")
        preview(**{key: color.lower()})

    def pick_image():
        path = filedialog.askopenfilename(parent=dialog, title="Choose a VASR background",
                                          filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp")])
        if not path:
            return
        try:
            with Image.open(path) as source:
                if source.width * source.height > 25_000_000:
                    raise ValueError("Image exceeds 25 megapixels.")
                source.load()
        except (OSError, ValueError, Image.DecompressionBombError) as exc:
            feedback.configure(text=f"Cannot open image. {exc}")
            return
        feedback.configure(text="")
        preview(image=path)

    def close():
        preview(**original)
        dialog.destroy()

    def reset():
        opacity.set(DEFAULT["opacity"])
        panel_opacity.set(DEFAULT["panel_opacity"])
        preview(**DEFAULT)

    def save():
        try:
            save_config({"appearance": root.vasr_theme})
        except (OSError, ValueError) as exc:
            feedback.configure(text=str(exc))
            return
        dialog.destroy()

    mode_row = ctk.CTkFrame(dialog, fg_color="transparent")
    mode_row.pack(fill="x", padx=16, pady=(12, 0))
    modes = {}
    for mode in ("Dark", "Light"):
        button = ctk.CTkButton(mode_row, text=f"[ {mode.upper()} ]", width=120,
                               command=lambda mode=mode: change_mode(mode), **button_style)
        button.pack(side="left", fill="x", expand=True, padx=2)
        modes[mode] = button
    for key in ("background", "accent"):
        button = ctk.CTkButton(dialog, command=lambda key=key: pick(key), **button_style)
        button.pack(fill="x", padx=16, pady=(10, 0))
        buttons[key] = button
    image_row = ctk.CTkFrame(dialog, fg_color="transparent")
    image_row.pack(fill="x", padx=16, pady=(10, 0))
    image_button = ctk.CTkButton(image_row, command=pick_image, **button_style)
    image_button.pack(side="left", fill="x", expand=True)
    remove_image = ctk.CTkButton(image_row, text="[ REMOVE ]", width=82,
                                command=lambda: preview(image=""), **button_style)
    remove_image.pack(side="left", padx=(4, 0))
    panel_text = ctk.CTkLabel(dialog, font=("Consolas", 12), text_color="#e4e4e7")
    panel_text.pack(pady=(10, 0))
    ctk.CTkSlider(dialog, from_=0, to=100, number_of_steps=20, variable=panel_opacity,
                  fg_color="#3f3f46", progress_color="#00f0ff", button_color="#00f0ff",
                  button_hover_color="#67e8f9", corner_radius=0,
                  command=lambda value: preview(panel_opacity=int(value))).pack(fill="x", padx=16)
    opacity_text = ctk.CTkLabel(dialog, font=("Consolas", 12), text_color="#e4e4e7")
    opacity_text.pack(pady=(10, 0))
    ctk.CTkSlider(dialog, from_=75, to=100, number_of_steps=25, variable=opacity,
                  fg_color="#3f3f46", progress_color="#00f0ff",
                  button_color="#00f0ff", button_hover_color="#67e8f9", corner_radius=0,
                  command=lambda value: preview(opacity=int(value))).pack(fill="x", padx=16)
    ctk.CTkLabel(dialog, text="CLI auto-clear", font=("Consolas", 12),
                  text_color="#e4e4e7").pack(pady=(10, 0))
    auto_clear = ctk.CTkOptionMenu(
        dialog, values=["Off", "10s", "15s"], corner_radius=0,
        font=("Consolas", 12), fg_color="#18181b", text_color="#e4e4e7",
        button_color="#27272a", button_hover_color="#333333",
        dropdown_fg_color="#18181b", dropdown_text_color="#e4e4e7",
        dropdown_hover_color="#27272a",
        command=lambda value: preview(cli_auto_clear={"Off": 0, "10s": 10, "15s": 15}[value]),
    )
    auto_clear.pack(fill="x", padx=16, pady=4)
    feedback.pack(padx=16)
    row = ctk.CTkFrame(dialog, fg_color="transparent")
    row.pack(padx=16, pady=(0, 12))
    for label, callback in (("Reset", reset), ("Cancel", close), ("Save", save)):
        ctk.CTkButton(row, text=f"[ {label.upper()} ]", width=84, command=callback,
                      **button_style).pack(side="left", padx=3)
    dialog.protocol("WM_DELETE_WINDOW", close)
    preview()
