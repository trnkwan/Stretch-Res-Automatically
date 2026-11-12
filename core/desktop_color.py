"""Optional desktop saturation using the documented Windows Magnification API.

Row-vector matrix convention: https://learn.microsoft.com/windows/win32/api/magnification/ns-magnification-magcoloreffect
No driver vibrance or gamma settings are changed by this module.
"""
import ctypes
import math

Matrix = (ctypes.c_float * 5) * 5


def saturation_matrix(percent):
    factor = max(1.0, min(2.0, float(percent) / 100))
    weights = (0.2126, 0.7152, 0.0722)
    result = Matrix()
    for row in range(5):
        result[row][row] = 1
    for row in range(3):
        for col in range(3):
            result[row][col] = (1 - factor) * weights[row] + (factor if row == col else 0)
    return result


def multiply(left, right):
    result = Matrix()
    for row in range(5):
        for col in range(5):
            result[row][col] = sum(left[row][k] * right[k][col] for k in range(5))
    return result


def same(left, right):
    return all(math.isclose(left[r][c], right[r][c], abs_tol=1e-4)
               for r in range(5) for c in range(5))


class DesktopSaturation:
    def __init__(self, api=None):
        self.api = api
        self.initialized = False
        self.original = None
        self.last = None
        self.percent = 100

    def initialize(self):
        if self.initialized:
            return
        if self.api is None:
            self.api = ctypes.WinDLL('Magnification.dll', use_last_error=True)
            for name in ('MagInitialize', 'MagUninitialize'):
                fn = getattr(self.api, name)
                fn.argtypes = []
                fn.restype = ctypes.c_int
            for name in ('MagGetFullscreenColorEffect', 'MagSetFullscreenColorEffect'):
                fn = getattr(self.api, name)
                fn.argtypes = [ctypes.POINTER(Matrix)]
                fn.restype = ctypes.c_int
        if not self.api.MagInitialize():
            raise OSError('Windows could not initialize desktop color effects')
        self.initialized = True

    def read(self):
        matrix = Matrix()
        if not self.api.MagGetFullscreenColorEffect(ctypes.byref(matrix)):
            raise OSError('Cannot read Windows desktop color effect')
        return matrix

    def apply(self, percent):
        percent = max(100, min(200, int(percent)))
        if percent == 100:
            return self.restore()
        try:
            self.initialize()
            current = self.read()
            if self.last is not None and not same(current, self.last):
                return False, 'Desktop color changed by another app. Turn this effect OFF before retrying.'
            if self.original is None:
                self.original = current
            target = multiply(self.original, saturation_matrix(percent))
            if not self.api.MagSetFullscreenColorEffect(ctypes.byref(target)):
                return False, 'Windows rejected desktop saturation (error %s)' % ctypes.get_last_error()
            # Keep ownership even when readback fails, so OFF/exit can try to restore.
            self.last = target
            if not same(self.read(), target):
                return False, 'Desktop saturation readback differs; another color app may be active'
            self.percent = percent
            return True, 'Extra desktop saturation: %s%% (NVIDIA/AMD level unchanged)' % percent
        except (OSError, AttributeError) as exc:
            return False, str(exc)

    def restore(self):
        if self.last is None:
            self.original = None
            self.percent = 100
            return True, 'Extra desktop saturation OFF'
        try:
            if not same(self.read(), self.last):
                # Do not overwrite an effect installed by another application.
                self.last = self.original = None
                self.percent = 100
                return False, 'Another app changed desktop color; its effect was left untouched'
            if not self.api.MagSetFullscreenColorEffect(ctypes.byref(self.original)):
                return False, 'Could not restore previous desktop color effect'
            if not same(self.read(), self.original):
                return False, 'Could not verify desktop color restoration'
            self.last = self.original = None
            self.percent = 100
            return True, 'Extra desktop saturation OFF; previous color restored'
        except OSError as exc:
            return False, str(exc)

    def close(self):
        ok, message = self.restore()
        if self.initialized and self.last is None:
            self.api.MagUninitialize()
            self.initialized = False
        return ok, message


def valorant_foreground_window():
    """Match the foreground process executable, never a window title."""
    import psutil
    try:
        user = ctypes.WinDLL('user32', use_last_error=True)
        user.GetForegroundWindow.argtypes = []
        user.GetForegroundWindow.restype = ctypes.c_void_p
        user.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        user.GetWindowThreadProcessId.restype = ctypes.c_uint32
        window = user.GetForegroundWindow()
        if not window:
            return False
        pid = ctypes.c_uint32()
        user.GetWindowThreadProcessId(window, ctypes.byref(pid))
        return window if pid.value and psutil.Process(pid.value).name().casefold() == 'valorant-win64-shipping.exe' else 0
    except (OSError, psutil.Error):
        return False


def valorant_is_foreground():
    return bool(valorant_foreground_window())


class FocusSaturation:
    """Gate a global desktop effect on Valorant foreground focus."""
    def __init__(self, backend, focused=valorant_is_foreground):
        self.backend = backend
        self.focused = focused
        self.level = 100
        self.failed = False
        self.status = 'OFF'
        self.last_error = None

    def select(self, level):
        self.level = max(100, min(200, int(level)))
        self.failed = False
        self.last_error = None
        return self.tick()

    def tick(self):
        should_apply = self.level > 100 and self.focused() and not self.failed
        if should_apply:
            if self.backend.percent == self.level:
                self.status = 'ACTIVE - VALORANT'
                return None
            ok, message = self.backend.apply(self.level)
            if ok:
                self.status = 'ACTIVE - VALORANT'
                return '[✓] COLOR: ' + message
            self.failed = True
        elif self.backend.last is not None:
            ok, message = self.backend.restore()
            if ok:
                self.status = 'WAITING FOR VALORANT' if self.level > 100 else 'OFF'
                return '[*] COLOR: ' + message
        else:
            self.status = 'ERROR - RESELECT TO RETRY' if self.failed else ('WAITING FOR VALORANT' if self.level > 100 else 'OFF')
            return None
        self.status = 'ERROR - RESELECT TO RETRY'
        if message != self.last_error:
            self.last_error = message
            return '[-] COLOR: ' + message
        return None
