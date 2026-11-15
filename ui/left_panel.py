import ctypes
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk
import customtkinter as ctk
from ui.appearance import apply_saved_theme
import psutil
from ui.osd import OSDOverlay
from core.display import check_presets, get_current_resolution, get_primary_display_adapter, get_supported_resolutions, set_windows_resolution
from core.optimizer import set_ultimate_power_plan, apply_process_tuning
from core.config import load_config, save_config

user32 = ctypes.windll.user32

class LeftPanel(ctk.CTkFrame):
    def __init__(self, parent, log_callback=None, resolution_callback=None):
        super().__init__(parent, fg_color="#000000", width=440, corner_radius=0, border_width=1, border_color="#27272a")
        self.pack_propagate(False)
        self.log = log_callback or (lambda text: print(text))
        self.resolution_callback = resolution_callback

        # Load cấu hình đã lưu từ file JSON
        self.config_data = self.load_config()
        self.profiles = {}
        self.temporary_match = None
        self.res_trial = False

        # ------------------ 1. ASCII LOGO ------------------
        title_box = ctk.CTkFrame(self, fg_color="transparent")
        title_box.pack(fill="x", padx=16, pady=(16, 24))
        ascii_banner = (
            r"__   __ _   ___ ___ " + "\n"
            r"\ \ / //_\ / __| _ \ " + "\n"
            r" \ V // _ \\__ \   / " + "\n"
            r"  \_//_/ \_\___/_|_\ "
        )
        banner = ctk.CTkLabel(
            title_box, text=ascii_banner, justify="left",
            font=ctk.CTkFont(family="Consolas", size=16, weight="bold"),
            text_color="#ffffff"
        )
        banner.pack(anchor="w")

        # ------------------ 2. RESOLUTION PROFILES ------------------
        sec_res = ctk.CTkFrame(self, fg_color="transparent")
        sec_res.pack(fill="x", padx=16, pady=4)
        ctk.CTkLabel(
            sec_res, text="[ RESOLUTION PROFILES ]",
            font=ctk.CTkFont(family="Consolas", size=16, weight="bold"),
            text_color="#ffffff"
        ).pack(anchor="w", pady=(0, 6))

        try:
            hardware_modes = get_supported_resolutions()
        except Exception:
            hardware_modes = []
            
        if not hardware_modes:
            hardware_modes = ["1920x1080", "1568x1080", "1440x1080", "1280x960", "1080x1080"]

        # Lấy giá trị đã lưu trong file config (nếu chưa có thì ưu tiên 1080x1080, 1568x1080, 1920x1080)
        saved_match = self.config_data.get("MATCH_RES", "1080x1080")
        saved_lobby = self.config_data.get("LOBBY_RES", "1568x1080")
        saved_native = self.config_data.get("NATIVE_DESKTOP", "1920x1080")

        self.create_res_carousel(sec_res, "MATCH STRETCH", hardware_modes, "MATCH_RES", saved_match)
        self.create_res_carousel(sec_res, "LOBBY STRETCH", hardware_modes, "LOBBY_RES", saved_lobby)
        self.create_res_carousel(sec_res, "NATIVE DESKTOP", hardware_modes, "NATIVE_DESKTOP", saved_native)

        # ------------------ 3. INSTANT ACTIONS ------------------
        sec_act = ctk.CTkFrame(self, fg_color="transparent")
        sec_act.pack(fill="x", padx=16, pady=12)
        ctk.CTkLabel(
            sec_act, text="[ INSTANT ACTIONS ]",
            font=ctk.CTkFont(family="Consolas", size=16, weight="bold"),
            text_color="#ffffff"
        ).pack(anchor="w", pady=(0, 6))

        btn_row = ctk.CTkFrame(sec_act, fg_color="transparent")
        btn_row.pack(fill="x")
        # Bấm RETURN NATIVE sẽ đọc trực tiếp giá trị đang chọn ở thanh NATIVE_DESKTOP!
        self.create_action_btn(btn_row, "RETURN NATIVE", lambda: self.apply_profile_res("NATIVE_DESKTOP"))
        self.create_action_btn(btn_row, "TUNE GAME", self.action_tune)
        self.create_action_btn(btn_row, "MAX CLOCK", self.action_power)
        check_row = ctk.CTkFrame(sec_res, fg_color="transparent")
        check_row.pack(fill="x", pady=(4, 0))
        self.create_action_btn(check_row, "CHECK RES", self.open_res_check)
        self.res_check_label = ctk.CTkLabel(sec_res, text="", font=("Consolas", 11),
                                           text_color="#e4e4e7")
        self.res_check_label.pack(anchor="w")
        self.after_idle(self.refresh_res_check, True)

        music_row = ctk.CTkFrame(sec_act, fg_color="transparent")
        music_row.pack(fill="x", pady=(6, 0))
        self.create_action_btn(music_row, "MUSIC ON / OFF", lambda: self.winfo_toplevel().toggle_music_overlay())
        self.create_action_btn(music_row, "SETTINGS / SPOTIFY API", lambda: self.winfo_toplevel().open_music_settings())

        # ------------------ 4. TELEMETRY MONITOR HUD ------------------
        sec_hud = ctk.CTkFrame(self, fg_color="transparent")
        sec_hud.pack(fill="x", padx=16, pady=4)
        ctk.CTkLabel(
            sec_hud, text="[ TELEMETRY HUD ]",
            font=ctk.CTkFont(family="Consolas", size=16, weight="bold"),
            text_color="#ffffff"
        ).pack(anchor="w", pady=(0, 4))

        curr_w = user32.GetSystemMetrics(0)
        curr_h = user32.GetSystemMetrics(1)
        self.lbl_hud_res = self.create_telemetry_row(sec_hud, "DISPLAY RESOLUTION", f"{curr_w}x{curr_h}")
        self.lbl_hud_proc = self.create_telemetry_row(sec_hud, "VALORANT ENGINE", "SCANNING...")
        self.lbl_hud_aff = self.create_telemetry_row(sec_hud, "PROCESS AFFINITY", "STANDBY")
        self.lbl_hud_prio = self.create_telemetry_row(sec_hud, "PROCESS PRIORITY", "STANDBY")

        # ------------------ 5. HARDWARE TOPOLOGY ------------------
        sec_specs = ctk.CTkFrame(self, fg_color="transparent")
        sec_specs.pack(fill="both", expand=True, padx=16, pady=(10, 16))
        ctk.CTkLabel(
            sec_specs, text="[ HARDWARE TOPOLOGY ]",
            font=ctk.CTkFont(family="Consolas", size=16, weight="bold"),
            text_color="#ffffff"
        ).pack(anchor="w", pady=(0, 4))

        cpu_count = psutil.cpu_count(logical=True) or 12
        ram_gb = round(psutil.virtual_memory().total / (1024**3), 1)
        self.create_telemetry_row(sec_specs, "LOGICAL CORES", f"{cpu_count} THREADS")
        self.create_telemetry_row(sec_specs, "SYSTEM RAM", f"{ram_gb} GB DETECTED")
        self.create_telemetry_row(sec_specs, "CORE ISOLATION", "CORE_0 (SYS ONLY)")
        self.create_telemetry_row(sec_specs, "DRIVER STATUS", "RING-3 USERLAND")

        # Thread Telemetry
        self.hud_running = True
        self.telemetry_thread = threading.Thread(target=self.telemetry_loop, daemon=True)
        self.telemetry_thread.start()

    # --- Quản lý File Config JSON ---
    def load_config(self):
        try:
            return load_config()
        except (OSError, ValueError) as exc:
            self.log(f"[-] CONFIG load failed: {exc}")
            return {}

    def save_config(self):
        try:
            save_config(self.profiles)
            return True
        except (OSError, ValueError) as exc:
            self.log(f"[-] CONFIG save failed: {exc}")
            return False

    # --- UI Generators ---
    def create_res_carousel(self, parent, label, options, tag, default_val):
        # Tìm vị trí của res đã lưu trong danh sách, nếu chưa có thì tự động nhét vào đầu list
        if default_val not in options:
            options = [default_val] + list(options)
        init_idx = options.index(default_val)

        state = {"idx": init_idx, "options": options}
        self.profiles[tag] = options[init_idx]
        self.config_data[tag] = options[init_idx]

        row = ctk.CTkFrame(parent, fg_color="#000000", height=32, corner_radius=0)
        row.pack(fill="x", pady=2)
        row.pack_propagate(False)

        lbl_title = ctk.CTkLabel(
            row, text=label,
            font=ctk.CTkFont(family="Consolas", size=14, weight="bold"),
            text_color="#a1a1aa"
        )
        lbl_title.pack(side="left", padx=4)

        ctrl_box = ctk.CTkFrame(row, fg_color="transparent")
        ctrl_box.pack(side="right", padx=2)

        btn_prev = ctk.CTkButton(
            ctrl_box, text="<", width=18, height=24, fg_color="transparent", hover_color="#18181b",
            text_color="#ffffff", font=ctk.CTkFont(family="Consolas", size=16, weight="bold"),
            corner_radius=0
        )
        btn_prev.pack(side="left")

        val_btn = ctk.CTkButton(
            ctrl_box, text=options[state["idx"]], width=95, height=24,
            fg_color="transparent", hover_color="#18181b",
            text_color="#ffffff", font=ctk.CTkFont(family="Consolas", size=14, weight="bold"),
            corner_radius=0
        )
        val_btn.pack(side="left", padx=1)

        btn_next = ctk.CTkButton(
            ctrl_box, text=">", width=18, height=24, fg_color="transparent", hover_color="#18181b",
            text_color="#ffffff", font=ctk.CTkFont(family="Consolas", size=16, weight="bold"),
            corner_radius=0
        )
        btn_next.pack(side="left")

        lbl_dots = ctk.CTkLabel(
            row, text="............................................................",
            font=ctk.CTkFont(family="Consolas", size=12),
            text_color="#27272a"
        )
        lbl_dots.pack(side="left", fill="x", expand=True)

        # LƯU PROFILE VÀO FILE JSON KHI BẤM QUA LẠI (KHÔNG ĐỔI RES ĐỘT NGỘT)
        previous = None

        def save_profile():
            nonlocal previous
            chosen = state["options"][state["idx"]]
            current = self.profiles[tag]
            self.profiles[tag] = chosen
            if self.save_config():
                self.config_data[tag] = chosen
                if tag == "MATCH_RES" and chosen != current:
                    self.temporary_match = None
                self.refresh_res_check()
                if chosen != current:
                    previous = current
                self.log(f"[*] PROFILE_{tag}: Saved & mapped to {chosen}")
                return True
            self.profiles[tag] = current
            return False

        def cycle(step):
            state["idx"] = (state["idx"] + step) % len(state["options"])
            chosen = state["options"][state["idx"]]
            if save_profile():
                val_btn.configure(text=chosen)
            else:
                state["idx"] = state["options"].index(self.profiles[tag])

        def undo():
            nonlocal previous
            if previous is None:
                self.log("[!] No previous MATCH_RES preset in this VASR session.")
                return
            target = previous
            cycle(state["options"].index(target) - state["idx"])
            if self.profiles[tag] == target:
                self.apply_profile_res(tag)

        if tag == "MATCH_RES":
            self.undo_match_res = undo

        btn_prev.configure(command=lambda: cycle(-1))
        btn_next.configure(command=lambda: cycle(1))
        val_btn.configure(command=save_profile)

    def create_telemetry_row(self, parent, label, init_val):
        row = ctk.CTkFrame(parent, fg_color="transparent", height=24)
        row.pack(fill="x", pady=1)
        row.pack_propagate(False)

        lbl_title = ctk.CTkLabel(
            row, text=label,
            font=ctk.CTkFont(family="Consolas", size=14),
            text_color="#a1a1aa"
        )
        lbl_title.pack(side="left")

        val_lbl = ctk.CTkLabel(
            row, text=init_val,
            font=ctk.CTkFont(family="Consolas", size=14, weight="bold"),
            text_color="#ffffff"
        )
        val_lbl.pack(side="right")

        lbl_dots = ctk.CTkLabel(
            row, text="............................................................",
            font=ctk.CTkFont(family="Consolas", size=12),
            text_color="#18181b"
        )
        lbl_dots.pack(side="left", fill="x", expand=True, padx=4)

        return val_lbl

    def create_action_btn(self, parent, text, cmd):
        btn = ctk.CTkButton(
            parent, text=f"[ {text} ]", height=30, corner_radius=0,
            fg_color="#000000", hover_color="#18181b",
            text_color="#ffffff", border_width=1, border_color="#3f3f46",
            font=ctk.CTkFont(family="Consolas", size=14, weight="bold"),
            command=cmd
        )
        btn.pack(side="left", fill="x", expand=True, padx=3)

    # --- Callbacks ---
    @property
    def match_resolution(self):
        return self.temporary_match or self.profiles.get("MATCH_RES", "1920x1080")

    def refresh_res_check(self, notify=False):
        try:
            current = "x".join(map(str, get_current_resolution()))
            modes = get_supported_resolutions()
            if not modes:
                raise OSError("No display modes returned")
        except OSError as exc:
            self.res_check_label.configure(text="RES // Cannot read display modes")
            if notify:
                self.log(f"[-] CHECK RES: {exc}")
            return [], {}
        effective = {**self.profiles, "MATCH_RES": self.match_resolution}
        missing = check_presets(effective, modes)
        status = ", ".join(missing) + " unavailable" if missing else "Presets available"
        self.res_check_label.configure(text=f"RES // {status}")
        adapter = get_primary_display_adapter()
        driver_warning = bool(adapter and "basic display adapter" in adapter.casefold())
        warnings = [f"{tag}: {mode}" for tag, mode in missing.items()]
        if driver_warning:
            warnings.append("Windows is using Microsoft Basic Display Adapter. Check the GPU vendor driver.")
        if notify and warnings:
            messagebox.showwarning("VASR // CHECK RES", "\n".join(warnings), parent=self.winfo_toplevel())
        return modes, {"missing": missing, "current": current, "adapter": adapter,
                       "driver_warning": driver_warning}

    def open_res_check(self):
        modes, report = self.refresh_res_check()
        if not modes:
            return
        dialog = tk.Toplevel(self)
        dialog.title("VASR // CHECK RES")
        dialog.transient(self.winfo_toplevel())
        dialog.resizable(False, False)
        match = self.match_resolution.partition(" ")[0]
        summary = [f"Current: {report['current']}"]
        summary.append(f"Display adapter: {report['adapter'] or 'Unknown'}")
        if report["driver_warning"]:
            summary.append("Check the GPU vendor driver before trying custom modes.")
        for tag, value in self.profiles.items():
            mode = (self.match_resolution if tag == "MATCH_RES" else value).partition(" ")[0]
            summary.append(f"{tag}: {mode} ({'unavailable' if tag in report['missing'] else 'available'})")
        ttk.Label(dialog, text="\n".join(summary), padding=12).pack(anchor="w")
        selection = ttk.Combobox(dialog, values=modes, state="readonly")
        selection.set(match if match in modes else report["current"] if report["current"] in modes else modes[-1])
        selection.pack(fill="x", padx=12)
        ttk.Label(dialog, text="Alternate match mode lasts until VASR exits.", padding=8).pack()
        ttk.Button(dialog, text="Try resolution",
                   command=lambda: self.try_resolution(dialog, selection.get())).pack(pady=(0, 12))

    def try_resolution(self, parent, mode):
        if self.res_trial or mode not in get_supported_resolutions():
            return
        try:
            original = get_current_resolution()
        except OSError as exc:
            messagebox.showerror("VASR // CHECK RES", str(exc), parent=parent)
            return
        target = tuple(map(int, mode.split("x")))
        self.res_trial = True
        changed = keep = False
        try:
            changed, detail = set_windows_resolution(*target, temporary=True)
            if not changed or get_current_resolution() != target:
                raise OSError(detail if not changed else "Display readback differs from requested mode.")
            confirm = tk.Toplevel(parent)
            confirm.title("VASR // CONFIRM RESOLUTION")
            confirm.transient(parent)
            ttk.Label(confirm, text=f"Keep {mode}? Reverting in 10 seconds.", padding=12).pack()

            def accept():
                nonlocal keep
                keep = True
                confirm.destroy()

            ttk.Button(confirm, text="Keep", command=accept).pack(side="left", padx=8, pady=8)
            ttk.Button(confirm, text="Revert", command=confirm.destroy).pack(side="right", padx=8, pady=8)
            confirm.after(10000, confirm.destroy)
            confirm.grab_set()
            confirm.wait_window()
            if keep:
                self.temporary_match = mode if mode != self.profiles["MATCH_RES"].partition(" ")[0] else None
        except (OSError, tk.TclError) as exc:
            self.log(f"[-] CHECK RES: {exc}")
        finally:
            if changed and not keep:
                restored, detail = set_windows_resolution(*original, temporary=True)
                if not restored:
                    self.log(f"[-] CHECK RES rollback: {detail}")
            self.res_trial = False
        if parent.winfo_exists():
            parent.destroy()
        self.refresh_res_check()
        if self.resolution_callback:
            self.resolution_callback("MATCH_RES" if keep else "CURRENT")

    def apply_profile_res(self, tag):
        res_str = self.match_resolution if tag == "MATCH_RES" else self.profiles.get(tag, "1920x1080")
        try:
            clean_res = res_str.split(" ")[0]
            w, h = map(int, clean_res.split("x"))
            self.apply_res(w, h, tag)
        except Exception as e:
            self.log(f"[-] ERROR parsing resolution '{res_str}': {e}")

    def apply_res(self, w, h, tag):
        if getattr(self, "res_trial", False):
            self.after(250, self.apply_res, w, h, tag)
            return
        curr_w = user32.GetSystemMetrics(0)
        curr_h = user32.GetSystemMetrics(1)
        
        # Nếu màn hình đã ở sẵn độ phân giải này rồi (VD từ MENUS sang PREGAME cùng là 1568x1080) thì bỏ qua không nháy lại
        if (curr_w, curr_h) == (w, h):
            self.log(f"[*] PROFILE_{tag}: Already active at {w}x{h}")
            if self.resolution_callback:
                self.resolution_callback(tag)
            return

        if tag == "MATCH_RES" and getattr(self, "temporary_match", None):
            ok, msg = set_windows_resolution(w, h, temporary=True)
        else:
            ok, msg = set_windows_resolution(w, h)
        root_window = self.winfo_toplevel()
        
        # Đặt tên nhãn hiển thị trên OSD theo từng chế độ cho ngầu
        label_map = {
            "MATCH_RES": "MATCH STRETCH",
            "LOBBY_RES": "LOBBY STRETCH",
            "NATIVE_DESKTOP": "NATIVE DESKTOP"
        }
        osd_key = label_map.get(tag, "RESOLUTION")

        if ok:
            if self.resolution_callback:
                self.resolution_callback(tag)
            self.log(f"[✓] PROFILE_{tag}: {msg}")
            OSDOverlay(root_window, f"VASR // {tag}", osd_key, f"{w}x{h}", color="#00c950")
        else:
            self.log(f"[-] PROFILE_{tag}: {msg}")
            OSDOverlay(root_window, "VASR // ERROR", osd_key, "FAILED", color="#e11d48")

    def action_tune(self):
        ok, msg = apply_process_tuning(set_high_prio=True, skip_core_0=True)
        root_window = self.winfo_toplevel()
        if ok:
            self.log(f"[✓] PROC_HOOK: {msg}")
            OSDOverlay(root_window, "VASR // ENGINE", "PRIORITY", "HIGH (SKIP 0)", color="#00c950")
        else:
            self.log(f"[-] PROC_HOOK: {msg}")
            OSDOverlay(root_window, "VASR // ENGINE", "VALORANT", "OFFLINE", color="#e11d48")

    def action_power(self):
        ok, msg = set_ultimate_power_plan(True)
        root_window = self.winfo_toplevel()
        self.log(f"[*] TUNING: {msg}")
        OSDOverlay(root_window, "VASR // POWER", "SCHEME", "ULTIMATE", color="#00c950")

    # --- Luồng cập nhật Telemetry ---
    def telemetry_loop(self):
        while self.hud_running:
            try:
                w = user32.GetSystemMetrics(0)
                h = user32.GetSystemMetrics(1)
                res_str = f"{w}x{h}"

                target_proc = None
                for proc in psutil.process_iter(['name', 'pid']):
                    try:
                        if proc.info['name'] and proc.info['name'].lower() == "valorant-win64-shipping.exe":
                            target_proc = proc
                            break
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        continue

                proc_str = "OFFLINE"
                proc_color = "#71717a"
                affinity_str = "STANDBY"
                prio_str = "STANDBY"

                if target_proc:
                    pid = target_proc.info['pid']
                    proc_str = f"ONLINE ({pid})"
                    proc_color = "#ffffff"
                    try:
                        p = psutil.Process(pid)
                        aff = p.cpu_affinity()
                        prio = p.nice()
                        affinity_str = f"{len(aff)} Cores (Skip 0)" if 0 not in aff else f"{len(aff)} Cores"
                        prio_str = "HIGH" if prio == psutil.HIGH_PRIORITY_CLASS else "NORMAL"
                    except Exception:
                        pass

                self.after(0, self.update_hud_labels, res_str, proc_str, proc_color, affinity_str, prio_str)
            except Exception:
                pass
            time.sleep(1)

    def update_hud_labels(self, res, proc, proc_color, aff, prio):
        self.lbl_hud_res.configure(text=res)
        self.lbl_hud_proc.configure(text=proc, text_color=proc_color)
        apply_saved_theme(self.lbl_hud_proc)
        self.lbl_hud_aff.configure(text=aff)
        self.lbl_hud_prio.configure(text=prio)
