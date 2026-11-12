# Stretch Res Automatically

[Tiếng Việt](#tiếng-việt) · [English](#english)

## Tiếng Việt

VASR tự đổi độ phân giải khi bạn vào lobby, vào trận hoặc thoát VALORANT. Chọn ba preset **Native Desktop**, **Lobby Stretch** và **Match Stretch**, rồi bật **Log Watcher**.

**F9** mặc định đổi nhanh giữa res trận và desktop. Console trong game có đổi preset thủ công và điều khiển nhạc.

Tải **VASR_Driver.exe** từ [Releases](https://github.com/trnkwan/Stretch-Res-Automatically/releases/latest) và chạy với quyền quản trị.

## English

VASR automatically switches resolution when you enter the lobby, join a match, or exit VALORANT. Set **Native Desktop**, **Lobby Stretch**, and **Match Stretch**, then enable **Log Watcher**.

**F9** toggles match and desktop resolution by default. The in-game console offers manual preset switching and music controls.

Download **VASR_Driver.exe** from [Releases](https://github.com/trnkwan/Stretch-Res-Automatically/releases/latest) and run it as administrator.

## Build / Biên dịch

Windows, Python and .NET 10 SDK.

```powershell
python -m pip install -r requirements.txt -r requirements-dev.txt
.\build.ps1 -RebuildMusic
```
