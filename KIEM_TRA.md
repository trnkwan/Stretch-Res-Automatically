# Kiểm tra VASR#1 - 2026-10-27

## Đã thực hiện từ folder mới

- 100 Python unit tests: PASS (gồm 8 test cho kết quả power plan và kiểm tra menu tray gọi music trên main thread).
- GUI smoke toàn app: PASS. CLI, TUNING, COLOR, INSTALOCK, chọn agent/picker, delay, foreground overlay, singleton/restore, tray, OSD 5 giây, thoát và giữ trạng thái khi phục hồi màu thất bại. Các thao tác display/driver/client trong smoke được giả lập.
- Music helper self-test: PASS (hotkey parse/save representation/conflict, tương tác, timeline, seek boundaries, source volume và render).
- 39 Spotify checks: PASS. HTTP giả lập, OAuth loopback và DPAPI; không dùng tài khoản Spotify thật.
- Music GUI smoke: PASS ở native và stretched width 360px; kiểm tra bounds, overlap, caption và style click-through/interactive.
- PyInstaller build từ D:\VASR#1: PASS. VASR_Driver.exe ở root.
- Đọc archive EXE: PASS. Có đủ 29 ảnh agent, icon và các file music helper/runtime cần thiết.
- Các thay đổi trong VASR#1 gồm xác nhận kết quả power plan và gom menu nhạc vào tray VASR; helper nhúng được ẩn icon riêng.
- Tất cả test dùng LOCALAPPDATA tạm riêng; cấu hình/tokens thật không được di chuyển vào bản bàn giao.

- Tray ownership smoke: PASS cho cả standalone (icon riêng) và embedded parent PID (không icon riêng).
- Đọc lại EXE sau build: helper DLL khớp bản mới; menu MUSIC SETTINGS và MUSIC ON / OFF có trong module được đóng gói.

## Sửa lỗi khi gom bản

MAX CLOCK trước đây có thể báo thành công dù powercfg trả lỗi. Bản này kiểm tra return code, timeout và active GUID đọc lại; giữ nguyên chiến lược Ultimate / High Performance / Balanced.

## Cách chạy lại test

Đóng VASR đang chạy trước GUI smoke để kiểm tra singleton. Dùng LOCALAPPDATA tạm để tách cấu hình test khỏi cấu hình thật.

```powershell
python -m unittest discover -s tests -v
python tests/smoke_ui.py
.\music-overlay\publish-vasr\MusicOverlay.exe --self-test
.\music-overlay\publish-vasr\MusicOverlay.exe --preview --smoke --design-preview
```

## Chưa kiểm chứng

EXE mới chưa được mở qua hộp UAC trong phiên này. Build và nội dung EXE đã kiểm tra; chạy source/GUI được kiểm tra độc lập từ folder mới.
Chưa thay res, power plan, priority/affinity hay màu GPU thật; chưa đo FPS/input latency; chưa chọn agent trong trận hay thử chống gian lận.
Chưa xác thực OAuth/playback Spotify thật và tương tác overlay bên trong VALORANT cho bản này.
Music helper cần .NET Desktop Runtime 10 (có trên máy hiện tại). Nguồn media/API/hardware không hỗ trợ chức năng tương ứng có thể từ chối thao tác.

## File đã lọc

Bản bàn giao chỉ giữ source cần thiết, 29 card agent, helper runtime, EXE, test và tài liệu build.
Các EXE phiên bản cũ, cache build, log/preview test, backups và ảnh artwork gốc không dùng để chạy đã không được đưa vào.
core/watcher.py cũ không có caller đã được bỏ; watcher đang chạy vẫn là cơ chế trong ui/console_panel.py, được test theo phiên game.
Folder D:\VASR gốc được giữ để đối chiếu/khôi phục.

## Source main.py - 2026-10-29

Đã sửa Ruff I001, BLE001 và S110 trong main.py: organize imports, chỉ bắt AttributeError/OSError, log lỗi relaunch và exit code 1 khi phát sinh lỗi. Ruff kiểm tra các rule trong ảnh đã pass; 4 startup tests mới pass với Windows API giả lập. Bản cập nhật này chỉ sửa source; EXE vẫn là build trước đó.
