import ctypes

user32 = ctypes.windll.user32

class DEVMODEW(ctypes.Structure):
    _fields_ = [
        ("dmDeviceName", ctypes.c_wchar * 32),
        ("dmSpecVersion", ctypes.c_ushort),
        ("dmDriverVersion", ctypes.c_ushort),
        ("dmSize", ctypes.c_ushort),
        ("dmDriverExtra", ctypes.c_ushort),
        ("dmFields", ctypes.c_ulong),
        ("dmOrientation", ctypes.c_short),
        ("dmPaperSize", ctypes.c_short),
        ("dmPaperLength", ctypes.c_short),
        ("dmPaperWidth", ctypes.c_short),
        ("dmScale", ctypes.c_short),
        ("dmCopies", ctypes.c_short),
        ("dmDefaultSource", ctypes.c_short),
        ("dmPrintQuality", ctypes.c_short),
        ("dmColor", ctypes.c_short),
        ("dmDuplex", ctypes.c_short),
        ("dmYResolution", ctypes.c_short),
        ("dmTTOption", ctypes.c_short),
        ("dmCollate", ctypes.c_short),
        ("dmFormName", ctypes.c_wchar * 32),
        ("dmLogPixels", ctypes.c_ushort),
        ("dmBitsPerPel", ctypes.c_ulong),
        ("dmPelsWidth", ctypes.c_ulong),
        ("dmPelsHeight", ctypes.c_ulong),
        ("dmDisplayFlags", ctypes.c_ulong),
        ("dmDisplayFrequency", ctypes.c_ulong),
        ("dmICMMethod", ctypes.c_ulong),
        ("dmICMIntent", ctypes.c_ulong),
        ("dmMediaType", ctypes.c_ulong),
        ("dmDitherType", ctypes.c_ulong),
        ("dmReserved1", ctypes.c_ulong),
        ("dmReserved2", ctypes.c_ulong),
        ("dmPanningWidth", ctypes.c_ulong),
        ("dmPanningHeight", ctypes.c_ulong),
    ]

DM_PELSWIDTH = 0x00080000
DM_PELSHEIGHT = 0x00100000
CDS_UPDATEREGISTRY = 0x00000001
DISP_CHANGE_SUCCESSFUL = 0


def get_current_resolution():
    devmode = DEVMODEW()
    devmode.dmSize = ctypes.sizeof(DEVMODEW)
    if not user32.EnumDisplaySettingsW(None, -1, ctypes.byref(devmode)):
        raise OSError("Failed to read current display resolution")
    return devmode.dmPelsWidth, devmode.dmPelsHeight

def set_windows_resolution(width: int, height: int, *, temporary=False):
    """Thay đổi độ phân giải màn hình Desktop qua ChangeDisplaySettingsExW."""
    devmode = DEVMODEW()
    devmode.dmSize = ctypes.sizeof(DEVMODEW)
    if not user32.EnumDisplaySettingsW(None, -1, ctypes.byref(devmode)):
        return False, "Failed to query current display settings."

    devmode.dmPelsWidth = width
    devmode.dmPelsHeight = height
    devmode.dmFields = DM_PELSWIDTH | DM_PELSHEIGHT

    ret = user32.ChangeDisplaySettingsExW(None, ctypes.byref(devmode), None, 0 if temporary else CDS_UPDATEREGISTRY, None)
    if ret == DISP_CHANGE_SUCCESSFUL:
        return True, f"Display resolution updated to {width}x{height}."
    return False, f"Display mode switch failed with code {ret}."

def get_supported_resolutions():
    """Quét toàn bộ độ phân giải hợp lệ mà màn hình và GPU hiện tại hỗ trợ."""
    modes = set()
    devmode = DEVMODEW()
    devmode.dmSize = ctypes.sizeof(DEVMODEW)
    
    i = 0
    while user32.EnumDisplaySettingsW(None, i, ctypes.byref(devmode)):
        # Chỉ lấy độ phân giải nếu có tần số quét từ 60Hz trở lên
        if devmode.dmPelsWidth >= 800 and devmode.dmPelsHeight >= 600:
            modes.add((devmode.dmPelsWidth, devmode.dmPelsHeight))
        i += 1
        
    # Sắp xếp từ bé đến lớn theo chiều rộng
    sorted_modes = sorted(list(modes), key=lambda x: (x[0], x[1]))
    return [f"{w}x{h}" for w, h in sorted_modes]



def check_presets(profiles, modes):
    supported = set(modes)
    missing = {}
    for tag, label in profiles.items():
        mode = label.partition(" ")[0]
        if mode not in supported:
            missing[tag] = mode
    return missing



class DISPLAY_DEVICEW(ctypes.Structure):
    _fields_ = [
        ("cb", ctypes.c_ulong),
        ("DeviceName", ctypes.c_wchar * 32),
        ("DeviceString", ctypes.c_wchar * 128),
        ("StateFlags", ctypes.c_ulong),
        ("DeviceID", ctypes.c_wchar * 128),
        ("DeviceKey", ctypes.c_wchar * 128),
    ]


def get_primary_display_adapter():
    device = DISPLAY_DEVICEW()
    index = 0
    while True:
        device.cb = ctypes.sizeof(device)
        if not user32.EnumDisplayDevicesW(None, index, ctypes.byref(device), 0):
            return None
        if device.StateFlags & 4:  # DISPLAY_DEVICE_PRIMARY_DEVICE
            return device.DeviceString or None
        index += 1
