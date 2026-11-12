import ctypes
from core.desktop_color import DesktopSaturation, FocusSaturation
from ctypes import c_int, c_uint32, c_void_p, POINTER, Structure, byref, WINFUNCTYPE

# -------------------------------------------------------------
# 1. AMD ADL (AMD Display Library)
# -------------------------------------------------------------
ADL_COLOR_SATURATION = 4

class AMDColorBackend:
    def __init__(self):
        self.available = False
        self.dll = None
        self.active_adapter = 0
        self.active_display = 0
        self.default_val = 100
        self.min_val = 0
        self.max_val = 200
        self._alloc_cb = None
        self.init()

    def init(self):
        if self.available:
            return True
        try:
            self.dll = ctypes.WinDLL("atiadlxx.dll")
        except OSError:
            try:
                self.dll = ctypes.WinDLL("atiadlxy.dll")
            except OSError:
                return False

        # Callback cấp phát bộ nhớ cho ADL
        CMPFUNC = WINFUNCTYPE(c_void_p, c_int)
        k32 = ctypes.windll.kernel32
        k32.GetProcessHeap.restype = c_void_p
        k32.HeapAlloc.argtypes = [c_void_p, c_uint32, ctypes.c_size_t]
        k32.HeapAlloc.restype = c_void_p
        hHeap = k32.GetProcessHeap()

        def my_alloc(size):
            return k32.HeapAlloc(hHeap, 0x00000008, size)

        self._alloc_cb = CMPFUNC(my_alloc)
        res = self.dll.ADL_Main_Control_Create(self._alloc_cb, 1)
        if res != 0:
            return False

        # Tìm adapter và display hợp lệ
        cur = c_int()
        def_v = c_int()
        c_min = c_int()
        c_max = c_int()
        c_step = c_int()

        found = False
        for a in range(8):
            for d in range(8):
                ret = self.dll.ADL_Display_Color_Get(
                    a, d, ADL_COLOR_SATURATION,
                    byref(cur), byref(def_v), byref(c_min), byref(c_max), byref(c_step)
                )
                if ret == 0 and c_max.value > 0:
                    self.active_adapter = a
                    self.active_display = d
                    self.default_val = def_v.value
                    self.min_val = c_min.value
                    self.max_val = c_max.value
                    self.available = True
                    found = True
                    break
            if found:
                break
        return self.available

    def get_saturation(self):
        if not self.available and not self.init():
            return None
        cur = c_int()
        def_v = c_int()
        c_min = c_int()
        c_max = c_int()
        c_step = c_int()
        ret = self.dll.ADL_Display_Color_Get(
            self.active_adapter, self.active_display, ADL_COLOR_SATURATION,
            byref(cur), byref(def_v), byref(c_min), byref(c_max), byref(c_step)
        )
        if ret == 0:
            return cur.value
        return None

    def set_saturation(self, val: int):
        if not self.available and not self.init():
            return False, "AMD ADL not available"
        target = max(self.min_val, min(self.max_val, int(val)))
        ret = self.dll.ADL_Display_Color_Set(
            self.active_adapter, self.active_display, ADL_COLOR_SATURATION, target
        )
        if ret == 0:
            if self.get_saturation() != target:
                return False, "AMD saturation write could not be verified by readback"
            return True, f"AMD Saturation set to {target}%"
        return False, f"ADL_Display_Color_Set failed with code {ret}"

    def cleanup(self):
        if self.dll and self.available:
            try:
                self.dll.ADL_Main_Control_Destroy()
            except Exception:
                pass


# -------------------------------------------------------------
# 2. NVIDIA NVAPI
# -------------------------------------------------------------
class NV_DISPLAY_DVC_INFO_EX(Structure):
    _fields_ = [
        ("version", c_uint32),
        ("currentLevel", c_int),
        ("minLevel", c_int),
        ("maxLevel", c_int),
        ("defaultLevel", c_int),
    ]

class NvidiaColorBackend:
    def __init__(self):
        self.available = False
        self.dll = None
        self.display_handle = None
        self.min_val = 0
        self.max_val = 63
        self.default_val = 0
        self._set_dvc_fn = None
        self._get_dvc_fn = None
        self.init()

    def init(self):
        if self.available:
            return True
        try:
            self.dll = ctypes.WinDLL("nvapi64")
        except OSError:
            try:
                self.dll = ctypes.WinDLL("nvapi")
            except OSError:
                return False

        qi = self.dll.nvapi_QueryInterface
        qi.restype = c_void_p
        qi.argtypes = [c_uint32]

        init_ptr = qi(0x0150E828)
        if not init_ptr:
            return False
        init_fn = ctypes.CFUNCTYPE(c_int)(init_ptr)
        if init_fn() != 0:
            return False

        enum_ptr = qi(0x9ABDD40D)
        if not enum_ptr:
            return False
        enum_fn = ctypes.CFUNCTYPE(c_int, c_uint32, POINTER(c_void_p))(enum_ptr)

        get_dvc_ptr = qi(0x0E45002D)
        set_dvc_ptr = qi(0x4A82C2B1)

        if not get_dvc_ptr or not set_dvc_ptr:
            return False

        self._get_dvc_fn = ctypes.CFUNCTYPE(c_int, c_void_p, c_uint32, POINTER(NV_DISPLAY_DVC_INFO_EX))(get_dvc_ptr)
        self._set_dvc_fn = ctypes.CFUNCTYPE(c_int, c_void_p, c_uint32, POINTER(NV_DISPLAY_DVC_INFO_EX))(set_dvc_ptr)

        # Quét qua các cổng xuất hình của card NVIDIA (0 đến 7)
        for idx in range(8):
            h = c_void_p()
            ret = enum_fn(idx, byref(h))
            if ret == 0 and h.value:
                info = NV_DISPLAY_DVC_INFO_EX()
                info.version = ctypes.sizeof(NV_DISPLAY_DVC_INFO_EX) | (1 << 16)
                r2 = self._get_dvc_fn(h, 0, byref(info))
                if r2 == 0:
                    self.display_handle = h
                    self.min_val = info.minLevel
                    self.max_val = info.maxLevel
                    self.default_val = info.defaultLevel
                    self.available = True
                    break

        return self.available

    def get_vibrance_pct(self):
        if not self.available and not self.init():
            return None
        info = NV_DISPLAY_DVC_INFO_EX()
        info.version = ctypes.sizeof(NV_DISPLAY_DVC_INFO_EX) | (1 << 16)
        r = self._get_dvc_fn(self.display_handle, 0, byref(info))
        if r == 0:
            # Map 0..63 (raw NVAPI DVC) sang 100%..200% (VASR scale)
            span = info.maxLevel - info.defaultLevel if info.currentLevel >= info.defaultLevel else info.defaultLevel - info.minLevel
            pct = max(0, min(200, round(100 + (info.currentLevel - info.defaultLevel) * 100 / max(1, span))))
            return pct
        return None

    def get_raw_info(self):
        if not self.available and not self.init():
            return None
        info = NV_DISPLAY_DVC_INFO_EX()
        info.version = ctypes.sizeof(NV_DISPLAY_DVC_INFO_EX) | (1 << 16)
        r = self._get_dvc_fn(self.display_handle, 0, byref(info))
        if r == 0:
            return info.currentLevel, info.minLevel, info.maxLevel, info.defaultLevel
        return None

    def set_vibrance_pct(self, pct: int):
        if not self.available and not self.init():
            return False, "NVIDIA NVAPI not available"
        # pct = 100 => raw 0 (default 50% trong NVCP); pct = 200 => raw 63 (100% max trong NVCP)
        pct_clamped = max(0, min(200, int(pct)))
        max_dvc = self.max_val if self.max_val > 0 else 63
        span = (max_dvc - self.default_val) if pct_clamped >= 100 else (self.default_val - self.min_val)
        raw_val = round(self.default_val + ((pct_clamped - 100) / 100.0) * span)
        target = NV_DISPLAY_DVC_INFO_EX()
        target.version = ctypes.sizeof(target) | (1 << 16)
        target.currentLevel = raw_val
        ret = self._set_dvc_fn(self.display_handle, 0, byref(target))
        if ret == 0:
            actual = self.get_raw_info()
            if actual is None or actual[0] != raw_val:
                return False, "NVAPI write could not be verified by readback"
            # Tính tương đương trong Nvidia Control Panel (0-63 maps to 50%-100%)
            nvcp_pct = round((raw_val - self.min_val) * 100 / max(1, max_dvc - self.min_val))
            return True, f"NVIDIA Vibrance set to {pct}% (NVCP equivalent: {nvcp_pct}%, Raw DVC: {raw_val}/{max_dvc})"
        return False, f"NvAPI_SetDVCLevel failed with code {ret}"


class ColorEngine:
    def __init__(self):
        self.desktop_saturation = DesktopSaturation()
        self.focus_saturation = FocusSaturation(self.desktop_saturation)
        self.amd = AMDColorBackend()
        self.nvidia = NvidiaColorBackend()
        self.auto_boost_active = False
        self.boost_target = 150
        self.is_boosted = False
        self._original = None
        self._desktop = None
        self._auto_failed = False

    @property
    def supported(self):
        return self.nvidia.available or self.amd.available

    def refresh(self):
        self.nvidia.init()
        self.amd.init()
        self._auto_failed = False

    @property
    def backend_name(self):
        if self.nvidia.available:
            return "NVIDIA DVC (EXPERIMENTAL)"
        if self.amd.available:
            return "AMD Radeon ADL"
        return "GPU unavailable"

    def get_vibrance(self):
        if self.nvidia.available:
            return self.nvidia.get_vibrance_pct()
        if self.amd.available:
            return self.amd.get_saturation()
        return None

    def get_detailed_info(self):
        value = self.get_vibrance()
        return dict(backend=self.backend_name, normalized_pct=value,
                    hardware_range="0 - 200%" if self.supported else "Unavailable",
                    nvcp_equivalent="See GPU driver", details=self.status_message)

    @property
    def status_message(self):
        if self.supported:
            return self.backend_name + ": hardware vibrance available"
        return "GDI khong ho tro vibrance. Chua tim thay man hinh ho tro NVIDIA DVC / AMD ADL."

    def set_vibrance(self, pct, transient=False):
        if not self.supported:
            return False, self.status_message
        current = self.get_vibrance()
        if current is None:
            return False, "Cannot read current hardware color settings"
        if transient and self._original is None:
            self._original = current
        pct = max(0, min(200, int(pct)))
        if self.nvidia.available:
            result = self.nvidia.set_vibrance_pct(pct)
        else:
            result = self.amd.set_saturation(pct)
        if result[0] and not transient:
            self._original = None
            self._desktop = pct
            self.is_boosted = False
        return result

    def reset_color(self):
        self.auto_boost_active = False
        self._auto_failed = False
        if hasattr(self, "focus_saturation"):
            self.focus_saturation.level = 100
        desktop = getattr(self, "desktop_saturation", None)
        extra_ok, extra_msg = desktop.close() if desktop else (True, "")
        hardware_ok, hardware_msg = self._reset_hardware_color()
        return extra_ok and hardware_ok, " | ".join(filter(None, (extra_msg, hardware_msg)))

    def _reset_hardware_color(self):
        if self._original is None:
            return True, "No color changes to restore"
        if self.is_boosted:
            current = self.get_vibrance()
            if current is None:
                return False, "Cannot read hardware color settings to restore"
            if abs(current - self.boost_target) > 1:
                self._original = None
                self.is_boosted = False
                return True, "Kept newer hardware color setting"
        ok, msg = self.set_vibrance(self._original)
        if ok:
            self._original = None
            self.is_boosted = False
        return ok, msg

    def _restore_auto_desktop(self):
        current = self.get_vibrance()
        if current is None:
            return False, "Cannot read color settings to restore Auto-Vibrance"
        if abs(current - self.boost_target) > 1:
            self._original = None
            self.is_boosted = False
            return True, "Kept newer hardware color setting"
        return self.set_vibrance(self._desktop)

    def disable_auto_boost(self):
        self.auto_boost_active = False
        self._auto_failed = False
        if self.is_boosted:
            ok, msg = self._restore_auto_desktop()
            if ok:
                self.is_boosted = False
            return ok, msg
        return True, "Auto-Vibrance disabled"

    def trigger_auto_boost(self, game_online):
        if not self.auto_boost_active:
            return None
        if not game_online:
            self._auto_failed = False
        if game_online and not self.is_boosted and not self._auto_failed:
            self._desktop = self.get_vibrance()
            ok, msg = self.set_vibrance(self.boost_target, transient=True)
            self.is_boosted = bool(ok)
            self._auto_failed = not ok
            return ("[✓] " if ok else "[-] ") + "AUTO-VIBRANCE: " + msg
        if not game_online and self.is_boosted:
            ok, msg = self._restore_auto_desktop()
            if ok:
                self.is_boosted = False
            else:
                self.auto_boost_active = False
            return ("[✓] " if ok else "[-] ") + "AUTO-VIBRANCE: " + msg
        return None

