"""Account dialog. A successful login always writes a new backup."""
import json
from concurrent.futures import ThreadPoolExecutor
from tkinter import messagebox

import customtkinter as ctk

from core import cloud_settings
from core.config import CONFIG_FILE, load_config, save_config
from ui.appearance import apply_saved_theme, apply_title_bar


def open_account(root):
    existing = getattr(root, "account_window", None)
    if existing is not None and existing.winfo_exists():
        existing.lift()
        return
    dialog = root.account_window = ctk.CTkToplevel(root, fg_color="#111111")
    dialog.title("VASR // ACCOUNT")
    dialog.transient(root)
    dialog.resizable(False, False)
    executor = ThreadPoolExecutor(max_workers=1)
    token = None
    backups = {}
    busy = False
    font = ("Consolas", 12)
    status = ctk.CTkLabel(dialog, text="Sign in to back up your current settings.",
                          font=font, text_color="#e4e4e7", wraplength=360)
    status.pack(padx=16, pady=10)
    chooser = ctk.CTkOptionMenu(
        dialog, width=360, values=[], state="disabled", corner_radius=0,
        font=font, dropdown_font=font, fg_color="#18181b", text_color="#e4e4e7",
        text_color_disabled="#71717a", button_color="#27272a", button_hover_color="#333333",
        dropdown_fg_color="#18181b", dropdown_hover_color="#27272a",
        dropdown_text_color="#e4e4e7",
    )
    chooser.set("No backups")
    chooser.pack(padx=16, pady=6)
    buttons = []

    def close():
        if not busy:
            executor.shutdown(wait=False)
            dialog.destroy()

    def run(work, done):
        nonlocal busy
        busy = True
        update_controls()
        status.configure(text="Working…")
        task = executor.submit(work)

        def poll():
            nonlocal busy
            if not task.done():
                dialog.after(100, poll)
                return
            busy = False
            try:
                done(task.result())
            except (OSError, ValueError, KeyError, TypeError) as exc:
                status.configure(text=str(exc), wraplength=390)
            finally:
                update_controls()
        dialog.after(100, poll)

    def update_controls():
        for button, enabled in zip(buttons, (not token, bool(token), bool(backups), bool(token))):
            button.configure(state="normal" if enabled and not busy else "disabled")
        chooser.configure(state="normal" if backups and not busy else "disabled")

    def show_backups(items):
        nonlocal backups
        backups = {f"{item['createdTime']} · {item['id']}": item["id"] for item in items}
        chooser.configure(values=list(backups))
        chooser.set(next(iter(backups), "No backups"))

    def login():
        def work():
            config = load_config()
            path = CONFIG_FILE.with_name("google-oauth.json")
            if not path.is_file():
                raise OSError("Google OAuth is not configured. See the setup guide in the repository.")
            with path.open(encoding="utf-8") as stream:
                client = json.load(stream)["installed"]
            session = cloud_settings.sign_in(client)
            cloud_settings.save_backup(session, config)
            return session

        def done(session):
            nonlocal token
            token = session
            status.configure(text="Signed in. Settings backed up.")
            run(lambda: cloud_settings.list_backups(session), loaded)
        run(work, done)

    def loaded(items):
        show_backups(items)
        status.configure(text="Settings backed up. Select a backup to restore.")

    def save():
        def work():
            cloud_settings.save_backup(token, load_config())
            return cloud_settings.list_backups(token)
        run(work, loaded)

    def restore():
        file_id = backups.get(chooser.get())
        if not file_id or not messagebox.askyesno("VASR", "Restore these settings on this PC?", parent=dialog):
            return
        file_id = backups[selected]["id"]

        def done(settings):
            if "appearance" in settings:
                settings["appearance"] = {**load_config().get("appearance", {}), **settings["appearance"]}
            save_config(settings)
            status.configure(text="Settings restored. Reopen VASR to apply and run CHECK RES.")
        run(lambda: cloud_settings.load_backup(token, file_id), done)

    def logout():
        nonlocal token
        token = None
        show_backups([])
        status.configure(text="Signed out of VASR.")
        update_controls()

    for label, command in (("Sign in with Google", login), ("Back up now", save),
                           ("Restore selected", restore), ("Sign out", logout)):
        button = ctk.CTkButton(dialog, text=f"[ {label.upper()} ]", command=command,
                               corner_radius=0, font=font, height=30, fg_color="#000000",
                               hover_color="#18181b", text_color="#00f0ff",
                               text_color_disabled="#71717a", border_width=1, border_color="#3f3f46")
        button.pack(fill="x", padx=16, pady=4)
        buttons.append(button)
    dialog.protocol("WM_DELETE_WINDOW", close)
    update_controls()

    apply_saved_theme(dialog)
    apply_title_bar(dialog, root.vasr_theme["mode"])
