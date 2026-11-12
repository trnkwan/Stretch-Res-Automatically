"""Exercise the two VASR music buttons without display writes or helper launches."""
import sys
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import customtkinter as ctk
from ui.left_panel import LeftPanel


def check():
    root = ctk.CTk()
    root.toggle_music_overlay = Mock()
    root.open_music_settings = Mock()
    try:
        with patch.object(LeftPanel, "telemetry_loop"), patch("ui.left_panel.get_supported_resolutions", return_value=["1920x1080"]):
            panel = LeftPanel(root)
        panel.pack(side="left", fill="y")

        def descendants(widget):
            for child in widget.winfo_children():
                yield child
                yield from descendants(child)

        buttons = {button.cget("text"): button for button in descendants(panel) if isinstance(button, ctk.CTkButton)}
        left = buttons["[ MUSIC ON / OFF ]"]
        right = buttons["[ SETTINGS / SPOTIFY API ]"]
        for size in ("980x700", "1280x820"):
            root.geometry(size)
            root.update()
            assert left.master == right.master
            assert left.winfo_y() == right.winfo_y()
            assert left.winfo_x() + left.winfo_width() <= right.winfo_x()
            for button in (left, right):
                assert button.cget("font").measure(button.cget("text")) < button.winfo_width() - 12
        left.invoke()
        right.invoke()
        root.toggle_music_overlay.assert_called_once()
        root.open_music_settings.assert_called_once()
        print("PASS: split buttons fit both VASR window sizes and invoke independent actions; no helper/display writes")
    finally:
        root.destroy()


if __name__ == "__main__":
    check()
