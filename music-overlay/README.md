# VASR Music Overlay

Helper WinForms .NET 10 dùng Windows Media Control và Spotify Web API, chạy cùng VASR qua parent PID + atomic state JSON.

Source: Program.cs (overlay, settings, hotkey, timeline), SpotifyUi.cs (Spotify windows), SpotifyApi.cs (OAuth/API), AppVolume.cs (process audio sessions), SpotifyChecks.cs (fake HTTP checks).

`publish-vasr/` chỉ gồm các EXE/DLL/runtime JSON cần chạy; cấu hình cá nhân và token nằm ngoài folder tại LOCALAPPDATA.

Các lệnh kiểm tra:

```powershell
.\music-overlay\publish-vasr\MusicOverlay.exe --self-test
.\music-overlay\publish-vasr\MusicOverlay.exe --preview --smoke --design-preview
```

Self-test dùng HTTP giả lập, loopback callback và DPAPI; không đăng nhập Spotify thật.
Design smoke dùng dữ liệu minh họa, kiểm tra bounds/overlap/caption và Win32 input styles; không điều khiển game hay đổi volume thật.
Khi test, có thể đặt LOCALAPPDATA sang folder tạm để không đọc cấu hình cá nhân. Các lệnh test tạo report/preview trong folder publish.

Build lại helper: `dotnet publish music-overlay/MusicOverlay.csproj -c Release -o music-overlay/publish-vasr` từ root dự án.
Xem README.md ở root để biết cấu hình, yêu cầu runtime và giới hạn chức năng.
