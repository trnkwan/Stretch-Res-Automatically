# Stretch Res Automatically

VASR is a Windows utility I made for my VALORANT setup. It switches between desktop, lobby, and match resolutions and gives me an in-game console for quick changes.

## Download

Get **VASR_Driver.exe** from the [latest release](https://github.com/trnkwan/Stretch-Res-Automatically/releases/latest). Run it and approve the Windows administrator prompt. Set **Native Desktop**, **Lobby Stretch**, and **Match Stretch** to modes your display supports.

## Controls

- **F9** switches between the match preset and native desktop by default. Check **Tuning** for your saved hotkeys.
- **Log Watcher** switches presets from VALORANT log events. The console commands `match`, `lobby`, and `desktop` apply presets manually.
- **`auto pause`** holds automatic switching for the current game session. **`auto resume`** clears the pause. **`undo res`** restores the previous match preset from this VASR session.
- **Music** in the in-game console offers play/pause, track switching, and seeking when the selected media source supports them. **AUTO** cycles through sources.
- **Tuning → Customize** has Light/Dark, accent and background colors, CLI wallpaper, and opacity controls.

## Build from source

Install Python and the .NET 10 SDK on Windows, then run these commands from the repo root:

```powershell
python -m pip install -r requirements.txt -r requirements-dev.txt
.\build.ps1 -RebuildMusic
```

The build writes **VASR_Driver.exe** to the repo root. Python code lives in `core/` and `ui/`. The Windows media helper lives in `music-overlay/`.

```powershell
python -m unittest discover -s tests
```
