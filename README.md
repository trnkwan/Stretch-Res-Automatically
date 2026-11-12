# Stretch Res Automatically

[Tiếng Việt](#tiếng-việt) · [English](#english)

## Tiếng Việt

VASR là tiện ích Windows mình làm cho setup VALORANT của mình. App tự chuyển độ phân giải giữa desktop, lobby và trong trận, đồng thời có console trong game để thao tác nhanh.

### Tải và sử dụng

Tải **VASR_Driver.exe** từ [bản phát hành mới nhất](https://github.com/trnkwan/Stretch-Res-Automatically/releases/latest). Mở file và chấp nhận yêu cầu quyền quản trị của Windows. Chọn độ phân giải màn hình hỗ trợ cho **Native Desktop**, **Lobby Stretch** và **Match Stretch**.

### Điều khiển

- **F9** mặc định chuyển qua lại giữa độ phân giải trận và desktop. Xem phím tắt đã lưu trong **Tuning**.
- **Log Watcher** đọc log VALORANT để tự đổi độ phân giải. Dùng lệnh `match`, `lobby` hoặc `desktop` trong console để đổi thủ công.
- **`auto pause`** tạm dừng tự đổi độ phân giải trong phiên game hiện tại. **`auto resume`** bật lại. **`undo res`** khôi phục preset trận liền trước trong phiên VASR hiện tại.
- Hàng **Music** trong console hỗ trợ phát/tạm dừng, đổi bài và tua tùy nguồn phát. Nút **AUTO** chuyển lần lượt qua các nguồn.
- **Tuning → Customize** chỉnh Light/Dark, màu nền, màu nhấn, ảnh nền CLI và độ trong suốt.

### Build từ mã nguồn

Cài Python và .NET 10 SDK trên Windows, rồi chạy các lệnh sau ở thư mục gốc của repo.

```powershell
python -m pip install -r requirements.txt -r requirements-dev.txt
.\build.ps1 -RebuildMusic
```

File **VASR_Driver.exe** sẽ nằm ở thư mục gốc. Mã Python nằm trong `core/` và `ui/`, còn helper điều khiển nhạc nằm trong `music-overlay/`.

```powershell
python -m unittest discover -s tests
```

## English

VASR is a Windows utility I made for my VALORANT setup. It switches between desktop, lobby, and match resolutions and gives me an in-game console for quick changes.

### Download

Get **VASR_Driver.exe** from the [latest release](https://github.com/trnkwan/Stretch-Res-Automatically/releases/latest). Run it and approve the Windows administrator prompt. Set **Native Desktop**, **Lobby Stretch**, and **Match Stretch** to modes your display supports.

### Controls

- **F9** switches between the match preset and native desktop by default. Check **Tuning** for your saved hotkeys.
- **Log Watcher** switches presets from VALORANT log events. The console commands `match`, `lobby`, and `desktop` apply presets manually.
- **`auto pause`** holds automatic switching for the current game session. **`auto resume`** clears the pause. **`undo res`** restores the previous match preset from this VASR session.
- **Music** in the in-game console offers play/pause, track switching, and seeking when the selected media source supports them. **AUTO** cycles through sources.
- **Tuning → Customize** has Light/Dark, accent and background colors, CLI wallpaper, and opacity controls.

### Build from source

Install Python and the .NET 10 SDK on Windows, then run these commands from the repo root:

```powershell
python -m pip install -r requirements.txt -r requirements-dev.txt
.\build.ps1 -RebuildMusic
```

The build writes **VASR_Driver.exe** to the repo root. Python code lives in `core/` and `ui/`. The Windows media helper lives in `music-overlay/`.

```powershell
python -m unittest discover -s tests
```
