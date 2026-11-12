using System.Diagnostics;
using System.Runtime.InteropServices;

namespace MusicOverlay;

static class AppVolume
{
    public static string? Target(string source)
    {
        string value = source.ToLowerInvariant();
        if (value == "com.squirrel.youtube_music_desktop_app.youtube-music-desktop-app")
            return "youtube-music-desktop-app";
        if (value is "22eb8429c9c8096c" or "22eb8429c9c8096c;privatebrowsingaumid")
            return "floorp";
        if (value == "net.venipa.ytmdesktop")
            return "ytmdesktop";
        foreach (string name in new[] { "spotify", "chrome", "msedge", "firefox", "brave", "opera", "floorp", "youtube-music-desktop-app", "ytmdesktop" })
            if (value == name || value == name + ".exe" || (name == "spotify" && value.StartsWith("spotifyab.spotifymusic_"))) return name;
        return null;
    }
    public static float Level(float current, int delta) => Math.Clamp(current + delta / 100f, 0, 1);
    static void Check(int result) => Marshal.ThrowExceptionForHR(result);
    static void Release(object? value) { if (value != null && Marshal.IsComObject(value)) Marshal.ReleaseComObject(value); }
    public static int Adjust(string source, int delta) => Access(source, delta);
    public static int Read(string source) => Access(source, null);
    static int Access(string source, int? delta)
    {
        string name = Target(source) ?? throw new InvalidOperationException("Source volume unavailable; use the app volume control.");
        var enumerator = (IDeviceEnumerator)new DeviceEnumerator();
        IDeviceCollection? devices = null;
        int count = 0; float total = 0;
        try
        {
            Check(enumerator.EnumAudioEndpoints(0, 1, out devices));
            Check(devices.GetCount(out uint deviceCount));
            for (uint d = 0; d < deviceCount; d++)
            {
                IDevice? device = null; object? managerObject = null; ISessionEnumerator? sessions = null;
                try
                {
                    Check(devices.Item(d, out device));
                    Guid iid = typeof(ISessionManager).GUID;
                    Check(device.Activate(ref iid, 23, 0, out managerObject));
                    Check(((ISessionManager)managerObject).GetAudioSessionEnumerator(out sessions));
                    Check(sessions.GetCount(out int sessionCount));
                    for (int i = 0; i < sessionCount; i++)
                    {
                        ISessionControl? control = null;
                        try
                        {
                            Check(sessions.GetSession(i, out control));
                            Check(control.GetProcessId(out uint pid));
                            if (pid == 0) continue;
                            try { using var process = Process.GetProcessById((int)pid); if (!process.ProcessName.Equals(name, StringComparison.OrdinalIgnoreCase)) continue; }
                            catch (ArgumentException) { continue; }
                            var volume = (ISimpleVolume)control;
                            Check(volume.GetMasterVolume(out float current));
                            Guid context = Guid.Empty;
                            if (delta is int change) Check(volume.SetMasterVolume(Level(current, change), ref context));
                            Check(volume.GetMasterVolume(out float actual));
                            total += actual; count++;
                        }
                        finally { Release(control); }
                    }
                }
                finally { Release(sessions); Release(managerObject); Release(device); }
            }
        }
        finally { Release(devices); Release(enumerator); }
        if (count == 0) throw new InvalidOperationException("No audio session for the selected music app. Play audio first.");
        return (int)Math.Round(total / count * 100);
    }
    [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")] class DeviceEnumerator { }
    [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IDeviceEnumerator { [PreserveSig] int EnumAudioEndpoints(int flow, uint mask, out IDeviceCollection devices); }
    [ComImport, Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IDeviceCollection { [PreserveSig] int GetCount(out uint count); [PreserveSig] int Item(uint index, out IDevice device); }
    [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface IDevice { [PreserveSig] int Activate(ref Guid iid, uint context, nint parameters, [MarshalAs(UnmanagedType.IUnknown)] out object value); }
    [ComImport, Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ISessionManager
    {
        [PreserveSig] int GetAudioSessionControl(nint guid, uint flags, out nint control);
        [PreserveSig] int GetSimpleAudioVolume(nint guid, uint flags, out nint volume);
        [PreserveSig] int GetAudioSessionEnumerator(out ISessionEnumerator sessions);
    }
    [ComImport, Guid("E2F5BB11-0570-40CA-ACDD-3AA01277DEE8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ISessionEnumerator { [PreserveSig] int GetCount(out int count); [PreserveSig] int GetSession(int index, out ISessionControl control); }
    [ComImport, Guid("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ISessionControl
    {
        [PreserveSig] int GetState(out int state);
        [PreserveSig] int GetDisplayName(out nint name);
        [PreserveSig] int SetDisplayName(nint name, nint context);
        [PreserveSig] int GetIconPath(out nint path);
        [PreserveSig] int SetIconPath(nint path, nint context);
        [PreserveSig] int GetGroupingParam(out Guid guid);
        [PreserveSig] int SetGroupingParam(ref Guid guid, nint context);
        [PreserveSig] int RegisterAudioSessionNotification(nint value);
        [PreserveSig] int UnregisterAudioSessionNotification(nint value);
        [PreserveSig] int GetSessionIdentifier(out nint value);
        [PreserveSig] int GetSessionInstanceIdentifier(out nint value);
        [PreserveSig] int GetProcessId(out uint pid);
    }
    [ComImport, Guid("87CE5498-68D6-44E5-9215-6DA47EF883D8"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    interface ISimpleVolume
    {
        [PreserveSig] int SetMasterVolume(float level, ref Guid context);
        [PreserveSig] int GetMasterVolume(out float level);
    }
}

