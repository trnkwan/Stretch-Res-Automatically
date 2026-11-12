import ctypes
from ctypes import wintypes


class SingleInstance:
    def __init__(self):
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        self.kernel.CreateMutexW.restype = wintypes.HANDLE
        self.kernel.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
        self.kernel.CreateEventW.restype = wintypes.HANDLE
        self.kernel.SetEvent.argtypes = [wintypes.HANDLE]
        self.kernel.SetEvent.restype = wintypes.BOOL
        self.kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self.kernel.WaitForSingleObject.restype = wintypes.DWORD
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel.CloseHandle.restype = wintypes.BOOL
        self.event = self.kernel.CreateEventW(None, False, False, "Local\\VASR.Restore")
        if not self.event:
            raise ctypes.WinError(ctypes.get_last_error())
        self.mutex = self.kernel.CreateMutexW(None, False, "Local\\VASR.Instance")
        error = ctypes.get_last_error()
        if not self.mutex:
            self.kernel.CloseHandle(self.event)
            raise ctypes.WinError(error)
        self.is_primary = error != 183  # ERROR_ALREADY_EXISTS
        if not self.is_primary:
            if not self.kernel.SetEvent(self.event):
                error = ctypes.get_last_error()
                self.close()
                raise ctypes.WinError(error)

    def restore_requested(self):
        return self.kernel.WaitForSingleObject(self.event, 0) == 0

    def close(self):
        for name in ("mutex", "event"):
            handle = getattr(self, name, None)
            if handle:
                self.kernel.CloseHandle(handle)
                setattr(self, name, None)
