using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Text.Json;
using Windows.Media.Control;
using Windows.Storage.Streams;

namespace MusicOverlay;

static class Program
{
    [STAThread]
    static void Main(string[] args)
    {
        ApplicationConfiguration.Initialize();
        if (args.Contains("--self-test")) { Checks.Run(); return; }
        if (args.Contains("--volume-probe"))
        {
            var lines = new List<string>();
            foreach (string source in new[] { "spotify", "chrome", "msedge" })
                try { lines.Add($"{source}: {AppVolume.Read(source)}% (read only)"); }
                catch (Exception ex) { lines.Add($"{source}: {ex.Message}"); }
            File.WriteAllLines(Path.Combine(AppContext.BaseDirectory, "volume-probe.txt"), lines);
            return;
        }
        if (args.Contains("--probe")) { Checks.Probe().GetAwaiter().GetResult(); return; }
        using var mutex = new Mutex(true, args.Contains("--smoke") ? "Local\\MusicOverlay.Smoke" : "Local\\MusicOverlay.Standalone", out bool first);
        if (!first) { MessageBox.Show("Music Overlay is already running in the system tray."); return; }
        string? Option(string name) { int index = Array.IndexOf(args, name); return index >= 0 && index + 1 < args.Length ? args[index + 1] : null; }
        int.TryParse(Option("--parent-pid"), out int parentPid);
        Application.Run(new Controller(args.Contains("--preview"), args.Contains("--smoke"), Option("--vasr-state"), parentPid, args.Contains("--design-preview"), args.Contains("--smoke-settings")));
    }
}

record Playlist(string Name, string Url);
sealed class Preferences
{
    public List<Playlist> Playlists { get; set; } = [];
    public int OffsetPercent { get; set; } = 72;
    public string SpotifyClientId { get; set; } = "";
    public string SpotifyDeviceId { get; set; } = "";
    public string OverlayHotkey { get; set; } = "tab+n";
    public static string FilePath => Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "MusicOverlay", "settings.json");
    public static Preferences Load()
    {
        if (!File.Exists(FilePath)) return new();
        var value = JsonSerializer.Deserialize<Preferences>(File.ReadAllText(FilePath)) ?? throw new InvalidDataException("Settings are empty.");
        if (value.Playlists == null || value.Playlists.Any(p => p == null || string.IsNullOrWhiteSpace(p.Name) || !ValidLink(p.Url))) throw new InvalidDataException("Invalid playlist settings.");
        value.OffsetPercent = Math.Clamp(value.OffsetPercent, 10, 90);
        value.OverlayHotkey = MusicHotkey.Parse(value.OverlayHotkey).Text;
        return value;
    }
    public void Save()
    {
        Directory.CreateDirectory(Path.GetDirectoryName(FilePath)!);
        string temp = FilePath + ".tmp";
        File.WriteAllText(temp, JsonSerializer.Serialize(this, new JsonSerializerOptions { WriteIndented = true }));
        File.Move(temp, FilePath, true);
    }
    public static bool ValidLink(string value)
    {
        if (!Uri.TryCreate(value, UriKind.Absolute, out var uri)) return false;
        return uri.Scheme == "https" && (uri.Host is "open.spotify.com" or "www.youtube.com" or "youtube.com" or "music.youtube.com" or "youtu.be");
    }
}

static class Native
{
    [DllImport("user32.dll")] public static extern short GetAsyncKeyState(int key);
    [DllImport("user32.dll")] public static extern nint GetForegroundWindow();
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(nint hwnd, out uint pid);
    [DllImport("user32.dll")] public static extern bool GetClientRect(nint hwnd, out Rect rect);
    [DllImport("user32.dll")] public static extern bool ClientToScreen(nint hwnd, ref Point point);
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(nint hwnd);
    [DllImport("user32.dll")] public static extern bool SetWindowPos(nint hwnd, nint after, int x, int y, int w, int h, uint flags);
    [DllImport("user32.dll", EntryPoint = "GetWindowLongW")] public static extern int GetStyle(nint hwnd, int index);
    [DllImport("user32.dll", EntryPoint = "SetWindowLongW")] public static extern int SetStyle(nint hwnd, int index, int style);
    [DllImport("dwmapi.dll")] public static extern int DwmSetWindowAttribute(nint hwnd, int attribute, ref int value, int size);
    [StructLayout(LayoutKind.Sequential)] public struct Rect { public int Left, Top, Right, Bottom; }
    public static bool Down(int key) => (GetAsyncKeyState(key) & 0x8000) != 0;
    public static bool IsGame(nint hwnd)
    {
        GetWindowThreadProcessId(hwnd, out uint pid);
        try { using var p = Process.GetProcessById((int)pid); return p.ProcessName.Equals("VALORANT-Win64-Shipping", StringComparison.OrdinalIgnoreCase); }
        catch (ArgumentException) { return false; }
        catch (System.ComponentModel.Win32Exception) { return false; }
    }
}

static class Visibility
{
    public static bool ShouldShow(bool preview, bool tab, bool game, bool own, bool blocked, bool pinned = false)
        => !blocked && (preview || ((tab || pinned) && (game || own)));
}

sealed record MusicHotkey(string Text, int[] Keys)
{
    public static MusicHotkey Parse(string? text)
    {
        var names = (text ?? "").ToLowerInvariant().Split('+', StringSplitOptions.TrimEntries);
        var codes = new List<int>();
        foreach (string name in names)
        {
            int code = name switch { "ctrl" => 0x11, "shift" => 0x10, "alt" => 0x12, "tab" => 9, "space" => 32,
                _ when name.Length == 1 && char.IsAsciiLetterOrDigit(name[0]) => char.ToUpperInvariant(name[0]),
                _ when name.StartsWith('f') && int.TryParse(name[1..], out int f) && f >= 1 && f <= 24 => 0x6F + f,
                _ => throw new InvalidDataException("Use keys like tab+n, ctrl+shift+m or f8.") };
            if (codes.Contains(code)) throw new InvalidDataException("Duplicate hotkey key.");
            codes.Add(code);
        }
        if (!codes.Any(k => k != 9 && k != 0x10 && k != 0x11 && k != 0x12) ||
            (codes.Contains(9) && codes.Contains(0x12))) throw new InvalidDataException("Choose a key/chord other than Tab alone or Alt+Tab.");
        return new(string.Join('+', names), codes.ToArray());
    }
    public bool Down(Func<int, bool> down) => Keys.All(down) && new[] { 0x10, 0x11, 0x12, 0x5B, 0x5C, 9 }.All(k => Keys.Contains(k) || !down(k));
    public bool Conflicts(IEnumerable<string> reserved) => reserved.Any(value =>
    { try { return Parse(value).Keys.Order().SequenceEqual(Keys.Order()); } catch (InvalidDataException) { return false; } });
}

sealed class MediaButton : Button
{
    protected override void OnPaint(PaintEventArgs e)
    {
        base.OnPaint(e);
        if (!Enabled)
        {
            using var background = new SolidBrush(BackColor);
            var inside = ClientRectangle; inside.Inflate(-2, -2);
            e.Graphics.FillRectangle(background, inside);
            TextRenderer.DrawText(e.Graphics, Text, Font, inside, Color.FromArgb(145, 145, 150), TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter);
        }
    }
}

static class MediaClock
{
    public static TimeSpan Position(TimeSpan position, TimeSpan start, TimeSpan end, DateTimeOffset updated, DateTimeOffset now, bool playing, double rate = 1)
    {
        double elapsed = playing ? Math.Max(0, (now - updated).TotalSeconds) : 0;
        if (!double.IsFinite(rate) || rate < 0) rate = 1;
        double value = Math.Clamp(position.TotalSeconds + elapsed * rate, start.TotalSeconds, Math.Max(start.TotalSeconds, end.TotalSeconds));
        return TimeSpan.FromSeconds(value);
    }
    public static string Stamp(TimeSpan time) => time.TotalHours >= 1 ? time.ToString(@"h\:mm\:ss") : time.ToString(@"m\:ss");
}

static class PlaybackSeek
{
    public static long Target(long position, long start, long end, int seconds) =>
        Math.Clamp(position + TimeSpan.FromSeconds(seconds).Ticks, start, Math.Max(start, end));
}

sealed class InteractionToggle
{
    bool previous;
    public bool Pinned { get; private set; }
    public bool Update(bool down, bool context, bool cancel, bool modifiers = false)
    {
        bool pressed = down && !previous;
        previous = down;
        if (!context || cancel) Pinned = false;
        else if (pressed && !modifiers) Pinned = !Pinned;
        return Pinned;
    }
}

sealed record VasrState(int OwnerPid, string Profile, int Width, int Height, int NativeWidth, int NativeHeight,
    bool Enabled = true, string SettingsRequest = "", string[]? ReservedHotkeys = null)
{
    public bool Valid(int parent) => OwnerPid == parent && new[] { Width, Height, NativeWidth, NativeHeight }.All(n => n >= 320 && n <= 16384);
}

static class PanelSizing
{
    public static Size Fit(Size viewport, Size native)
        => new(Math.Max(1, (int)Math.Round(640d * viewport.Width / native.Width)), Math.Max(1, (int)Math.Round(208d * viewport.Height / native.Height)));
}

static class VasrTheme
{
    public static readonly Color Border = Color.FromArgb(63, 63, 70);
    public static readonly Color Surface = Color.FromArgb(17, 17, 17);
    public static readonly Color Muted = Color.FromArgb(161, 161, 170);
    public static readonly Color Green = Color.FromArgb(0, 201, 80);
    public static readonly Color Red = Color.FromArgb(255, 42, 42);
    public static void Header(Form window, string title)
    {
        window.FormBorderStyle = FormBorderStyle.FixedSingle;
        window.MaximizeBox = false;
        window.AutoScaleMode = AutoScaleMode.None;
        var prompt = new Label { Text = "root@sr:~#", Left = 16, Top = 8, Width = 120, Height = 22 };
        var heading = new Label { Text = "[ " + title + " ]", Left = 148, Top = 8, Width = window.ClientSize.Width - 164, Height = 22 };
        window.Controls.AddRange([prompt, heading]);
        window.Paint += (_, e) =>
        {
            using var pen = new Pen(Border);
            e.Graphics.DrawLine(pen, 0, 36, window.ClientSize.Width, 36);
        };
        window.Shown += (_, _) => { int dark = 1; Native.DwmSetWindowAttribute(window.Handle, 20, ref dark, sizeof(int)); };
        prompt.ForeColor = Red; heading.ForeColor = Green;
    }
    public static void Apply(Form window)
    {
        window.BackColor = Color.Black;
        window.ForeColor = Color.White;
        window.Font = new Font("Consolas", 10);
        foreach (Control control in window.Controls)
        {
            control.BackColor = Color.Black;
            control.ForeColor = Color.White;
            if (control is Button button)
            {
                button.FlatStyle = FlatStyle.Flat;
                button.FlatAppearance.BorderColor = Border;
                button.FlatAppearance.BorderSize = 1;
                button.FlatAppearance.MouseOverBackColor = Color.White;
                button.FlatAppearance.MouseDownBackColor = Color.FromArgb(161, 161, 170);
                button.UseVisualStyleBackColor = false;
                button.MouseEnter += (_, _) => { if (button.Enabled) button.ForeColor = Color.Black; };
                button.MouseLeave += (_, _) => button.ForeColor = Color.White;
            }
            if (control is TextBox text) { text.BorderStyle = BorderStyle.FixedSingle; text.ForeColor = Green; }
            if (control is ListBox list) { list.BorderStyle = BorderStyle.FixedSingle; list.ForeColor = Green; }
            if (control is ComboBox combo)
            {
                combo.FlatStyle = FlatStyle.Flat;
                combo.DrawMode = DrawMode.OwnerDrawFixed;
                combo.DrawItem += (_, e) =>
                {
                    using var background = new SolidBrush((e.State & DrawItemState.Selected) != 0 ? Color.FromArgb(24, 24, 27) : Color.Black);
                    e.Graphics.FillRectangle(background, e.Bounds);
                    string renderedText = e.Index >= 0 ? combo.Items[e.Index]?.ToString() ?? "" : combo.Text;
                    TextRenderer.DrawText(e.Graphics, renderedText, combo.Font, e.Bounds, Color.White,
                        TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix);
                };
            }
        }
    }
}

sealed class TerminalCombo : ComboBox
{
    protected override void WndProc(ref Message message)
    {
        base.WndProc(ref message);
        if (message.Msg is not (0xF or 0x317 or 0x318) || (message.Msg != 0xF && message.WParam == 0)) return;
        using var graphics = message.Msg == 0xF ? CreateGraphics() : Graphics.FromHdc(message.WParam);
        using var background = new SolidBrush(BackColor);
        graphics.FillRectangle(background, ClientRectangle);
        int arrowWidth = SystemInformation.VerticalScrollBarWidth;
        using var arrowBackground = new SolidBrush(VasrTheme.Surface);
        graphics.FillRectangle(arrowBackground, Width - arrowWidth - 1, 1, arrowWidth, Height - 2);
        using var border = new Pen(VasrTheme.Border);
        graphics.DrawRectangle(border, 0, 0, Width - 1, Height - 1);
        TextRenderer.DrawText(graphics, Text, Font, new Rectangle(6, 1, Math.Max(1, Width - arrowWidth - 10), Height - 2),
            Enabled ? ForeColor : VasrTheme.Muted, TextFormatFlags.Left | TextFormatFlags.VerticalCenter | TextFormatFlags.EndEllipsis | TextFormatFlags.NoPrefix);
        int x = Width - arrowWidth / 2 - 1, y = Height / 2;
        using var arrow = new SolidBrush(Enabled ? ForeColor : VasrTheme.Muted);
        graphics.FillPolygon(arrow, [new Point(x - 3, y - 2), new Point(x + 3, y - 2), new Point(x, y + 2)]);
    }
}

sealed class MediaProgress : Control
{
    int value;
    [System.ComponentModel.DesignerSerializationVisibility(System.ComponentModel.DesignerSerializationVisibility.Hidden)]
    public int Value { get => value; set { int next = Math.Clamp(value, 0, 1000); if (this.value == next) return; this.value = next; Invalidate(); } }
    public MediaProgress() { DoubleBuffered = true; AccessibleName = "Playback progress"; }
    protected override void OnPaint(PaintEventArgs e)
    {
        base.OnPaint(e);
        e.Graphics.Clear(Color.FromArgb(31, 31, 35));
        using var fill = new SolidBrush(VasrTheme.Green);
        e.Graphics.FillRectangle(fill, 0, 0, Width * value / 1000, Height);
    }
}

static class ArtworkBackdrop
{
    public static Bitmap Create(Image image)
    {
        // Downsample once per artwork; enlarging this cache makes a soft backdrop without a per-frame blur.
        var result = new Bitmap(64, 21);
        try
        {
            using var graphics = Graphics.FromImage(result);
            graphics.InterpolationMode = System.Drawing.Drawing2D.InterpolationMode.HighQualityBilinear;
            float scale = Math.Max(result.Width / (float)image.Width, result.Height / (float)image.Height);
            float width = result.Width / scale, height = result.Height / scale;
            graphics.DrawImage(image, new RectangleF(0, 0, result.Width, result.Height),
                new RectangleF((image.Width - width) / 2, (image.Height - height) / 2, width, height), GraphicsUnit.Pixel);
            return result;
        }
        catch { result.Dispose(); throw; }
    }
}

sealed class Overlay : Form
{
    public readonly Label Heading = new() { Text = "No media session", AutoEllipsis = true };
    public readonly Label Artist = new() { Text = "Open Spotify or play a YouTube video", AutoEllipsis = true };
    public readonly Label Hint = new() { AutoEllipsis = true };
    public readonly Label Result = new() { Text = "[*] WAITING FOR MEDIA", AutoEllipsis = true };
    public readonly PictureBox Art = new() { SizeMode = PictureBoxSizeMode.Zoom };
    public readonly ComboBox Sources = new TerminalCombo() { DropDownStyle = ComboBoxStyle.DropDownList };
    public readonly MediaProgress Progress = new();
    public readonly Label PlaybackTime = new() { Text = "--:-- / --:--", TextAlign = ContentAlignment.MiddleRight };
    public readonly Button Previous = new MediaButton() { Text = "<<", AccessibleName = "Previous track" };
    public readonly Button Play = new() { Text = "> / ||", AccessibleName = "Play or pause" };
    public readonly Button Next = new MediaButton() { Text = ">>", AccessibleName = "Next track" };
    public readonly Button Lists = new() { Text = "[LIST]", AccessibleName = "Saved playlist links" };
    public readonly Button VolumeDown = new() { Text = "VOL -", AccessibleName = "Decrease music volume" };
    public readonly Button VolumeUp = new() { Text = "VOL +", AccessibleName = "Increase music volume" };
    public readonly Button Connect = new() { Text = "[SET]", AccessibleName = "Music hotkey settings and Spotify API" };
    public bool Interactive { get; private set; }
    readonly Dictionary<Control, (Rectangle Bounds, float FontSize)> layout = [];
    Size scaledSize;
    Bitmap? artworkBackdrop;
    string hotkeyText = "TAB+N";
    public void UpdateHotkey(string text) { hotkeyText = text.ToUpperInvariant(); RefreshHint(); }
    void RefreshHint() => Hint.Text = Interactive ? "[ ESC: CLOSE ]" : $"[ {hotkeyText}: CONTROL ]";
    protected override bool ShowWithoutActivation => true;
    protected override CreateParams CreateParams
    {
        get { var cp = base.CreateParams; cp.ExStyle |= 0x08000000 | 0x00000080 | 0x00080000 | 0x20; return cp; }
    }
    public Overlay()
    {
        Text = "[SR] MUSIC_OVERLAY";
        FormBorderStyle = FormBorderStyle.None;
        ShowInTaskbar = false;
        TopMost = true;
        Opacity = 0.99;
        AutoScaleMode = AutoScaleMode.None;
        ClientSize = new Size(640, 208);
        var prompt = new Label { Text = "root@sr:~#", TextAlign = ContentAlignment.MiddleLeft };
        var section = new Label { Text = "[ MUSIC PLAYER ]", TextAlign = ContentAlignment.MiddleLeft };
        Place(prompt, 16, 4, 120, 22);
        Place(section, 148, 4, 224, 22);
        Place(Hint, 384, 4, 240, 22);
        Place(Art, 16, 38, 64, 64);
        Place(Heading, 94, 34, 525, 26);
        Place(Artist, 94, 62, 355, 22);
        Place(PlaybackTime, 450, 62, 169, 22);
        Place(Progress, 94, 91, 525, 7);
        Place(Sources, 16, 112, 246, 28);
        Place(Previous, 272, 112, 94, 28);
        Place(Play, 372, 112, 147, 28);
        Place(Next, 525, 112, 94, 28);
        Place(Lists, 16, 148, 144, 28);
        Place(Connect, 168, 148, 144, 28);
        Place(VolumeDown, 320, 148, 144, 28);
        Place(VolumeUp, 472, 148, 147, 28);
        Place(Result, 94, 182, 525, 20);
        var brand = new Label { Text = "[SR]", TextAlign = ContentAlignment.MiddleLeft };
        Place(brand, 16, 182, 64, 20);
        VasrTheme.Apply(this);
        prompt.ForeColor = VasrTheme.Red;
        section.ForeColor = VasrTheme.Green;
        prompt.Font = section.Font = new Font("Consolas", 9, FontStyle.Bold);
        Art.BorderStyle = BorderStyle.FixedSingle;
        Art.BackColor = Color.FromArgb(13, 13, 13);
        Heading.Font = new Font("Consolas", 10, FontStyle.Bold);
        PlaybackTime.Font = new Font("Consolas", 8);
        Hint.Font = new Font("Consolas", 8);
        Result.Font = new Font("Consolas", 8);
        Artist.ForeColor = Result.ForeColor = VasrTheme.Muted;
        brand.ForeColor = VasrTheme.Red;
        Hint.ForeColor = VasrTheme.Green;
        foreach (Control control in Controls)
            if (control is Label) control.BackColor = Color.Transparent;
        DoubleBuffered = true;
        foreach (Control control in Controls) layout[control] = (control.Bounds, control.Font.Size);
    }
    public void FitTo(Size viewport, Size native)
    {
        var size = PanelSizing.Fit(viewport, native);
        if (scaledSize == size) return;
        scaledSize = size;
        float x = size.Width / 640f, y = size.Height / 208f;
        SuspendLayout();
        ClientSize = size;
        foreach (var (control, baseline) in layout)
        {
            var r = baseline.Bounds;
            control.SetBounds((int)Math.Round(r.X * x), (int)Math.Round(r.Y * y), Math.Max(1, (int)Math.Round(r.Width * x)), Math.Max(1, (int)Math.Round(r.Height * y)));
            // Width follows render resolution; preserve text height while GPU scaling stretches the output.
            var old = control.Font;
            control.Font = new Font(old.FontFamily, Math.Max(4, baseline.FontSize * y), old.Style);
            if (customFonts.Remove(control, out var previous)) previous.Dispose();
            customFonts[control] = control.Font;
        }
        RefreshHint();
        Invalidate();
        ResumeLayout();
    }
    readonly Dictionary<Control, Font> customFonts = [];
    public void SetArtwork(Bitmap? artwork)
    {
        Bitmap? next = null;
        try { if (artwork != null) next = ArtworkBackdrop.Create(artwork); }
        catch { artwork?.Dispose(); throw; }
        var old = Art.Image;
        Art.Image = artwork;
        old?.Dispose();
        artworkBackdrop?.Dispose();
        artworkBackdrop = next;
        Invalidate(true);
    }
    void Place(Control c, int x, int y, int w, int h) { c.SetBounds(x, y, w, h); Controls.Add(c); }
    public void SetInteractive(bool enabled)
    {
        if (Interactive == enabled) return;
        Interactive = enabled;
        int style = Native.GetStyle(Handle, -20);
        const int inputFlags = 0x20 | 0x08000000;
        Native.SetStyle(Handle, -20, enabled ? style & ~inputFlags : style | inputFlags);
        Native.SetWindowPos(Handle, new nint(-1), 0, 0, 0, 0, 0x01 | 0x02 | 0x10 | 0x20);
        RefreshHint();
        if (enabled) Native.SetForegroundWindow(Handle);
    }
    protected override void Dispose(bool disposing)
    { if (disposing) { Art.Image?.Dispose(); artworkBackdrop?.Dispose(); foreach (var font in customFonts.Values) font.Dispose(); } base.Dispose(disposing); }
    protected override void OnPaintBackground(PaintEventArgs e)
    {
        base.OnPaintBackground(e);
        if (artworkBackdrop != null)
        {
        e.Graphics.InterpolationMode = System.Drawing.Drawing2D.InterpolationMode.HighQualityBilinear;
        e.Graphics.DrawImage(artworkBackdrop, ClientRectangle);
        using var shade = new SolidBrush(Color.FromArgb(200, Color.Black));
        e.Graphics.FillRectangle(shade, ClientRectangle);
        }
        using var header = new SolidBrush(VasrTheme.Surface);
        using var footer = new SolidBrush(Color.Black);
        e.Graphics.FillRectangle(header, 0, 0, Width, 28 * Height / 208);
        e.Graphics.FillRectangle(footer, 0, 180 * Height / 208, Width, Height);
    }
    protected override void OnPaint(PaintEventArgs e)
    {
        base.OnPaint(e);
        using var pen = new Pen(VasrTheme.Border);
        e.Graphics.DrawRectangle(pen, 0, 0, ClientSize.Width - 1, ClientSize.Height - 1);
        e.Graphics.DrawLine(pen, 0, 28 * ClientSize.Height / 208, ClientSize.Width, 28 * ClientSize.Height / 208);
        e.Graphics.DrawLine(pen, 16 * ClientSize.Width / 640, 180 * ClientSize.Height / 208, 624 * ClientSize.Width / 640, 180 * ClientSize.Height / 208);
    }
}

sealed record Source(string Name)
{ public override string ToString() => Name; }

sealed partial class Controller : ApplicationContext
{
    readonly Overlay overlay = new();
    readonly NotifyIcon tray;
    readonly System.Windows.Forms.Timer keys = new() { Interval = 20 };
    readonly System.Windows.Forms.Timer media = new() { Interval = 1000 };
    Preferences settings;
    GlobalSystemMediaTransportControlsSessionManager? manager;
    GlobalSystemMediaTransportControlsSession? current;
    string? selectedApp;
    string artKey = "";
    long nextArtRetry;
    bool polling, commandBusy, updatingSources, preview, escapeLatch;
    bool lastInteractive;
    bool interactiveLatch;
    Form? playlistWindow;
    nint game;
    string startupError = "";
    nint checkedWindow;
    bool checkedIsGame;
    long nextGameCheck;
    readonly string? vasrStateFile;
    readonly int parentPid;
    readonly DateTime? parentStarted;
    Size nativeSize = new(1920, 1080);
    long nextVasrCheck;
    DateTime stateModified;
    readonly bool designMode;
    readonly InteractionToggle interaction = new();
    bool overlayEnabled = true;
    TimeSpan clockPosition, clockStart, clockEnd;
    DateTimeOffset clockUpdated;
    bool clockPlaying, clockValid;
    double clockRate = 1;
    MusicHotkey binding = MusicHotkey.Parse("tab+n");
    string[] reservedHotkeys = [];
    string lastSettingsRequest = "";
    public Controller(bool preview, bool smoke, string? stateFile = null, int parentPid = 0, bool designPreview = false, bool settingsSmoke = false)
    {
        this.preview = preview;
        designMode = designPreview;
        vasrStateFile = stateFile;
        this.parentPid = parentPid;
        if (parentPid > 0)
        {
            try { using var process = Process.GetProcessById(parentPid); parentStarted = process.StartTime.ToUniversalTime(); }
            catch (Exception ex) when (ex is ArgumentException or System.ComponentModel.Win32Exception) { throw new InvalidOperationException("VASR parent is unavailable", ex); }
        }
        try { settings = Preferences.Load(); }
        catch (Exception ex) when (ex is IOException or JsonException or UnauthorizedAccessException)
        { settings = new(); startupError = "Cannot load settings; existing file preserved: " + ex.Message; }
        binding = MusicHotkey.Parse(settings.OverlayHotkey);
        overlay.UpdateHotkey(binding.Text);
        var menu = new ContextMenuStrip();
        menu.Items.Add("Preview / hide", null, (_, _) => { this.preview = !this.preview; if (!this.preview) Hide(); });
        menu.Items.Add("Saved playlists", null, (_, _) => ShowPlaylists());
        menu.Items.Add("Music settings / Spotify API", null, (_, _) => ShowSpotifyConnection());
        menu.Items.Add("Spotify library", null, (_, _) => ShowSpotifyLibrary());
        menu.Items.Add("Move overlay up", null, (_, _) => Offset(-3));
        menu.Items.Add("Move overlay down", null, (_, _) => Offset(3));
        menu.Items.Add("Exit", null, (_, _) => ExitThread());
        tray = new NotifyIcon { Icon = SystemIcons.Application, Text = "Music Overlay — saved hotkey", Visible = parentPid == 0, ContextMenuStrip = menu };
        tray.DoubleClick += (_, _) => { this.preview = true; };
        overlay.Sources.SelectedIndexChanged += (_, _) =>
        { if (!updatingSources) { selectedApp = (overlay.Sources.SelectedItem as Source)?.Name; nextSpotifyPoll = 0; _ = Poll(); } };
        overlay.Previous.Click += async (_, _) => await Command(overlay.Previous.Text == "-10s" ? "seek-back" : "previous");
        overlay.Play.Click += async (_, _) => await Command("toggle");
        overlay.Next.Click += async (_, _) => await Command(overlay.Next.Text == "+10s" ? "seek-forward" : "next");
        overlay.VolumeDown.Click += async (_, _) => await ChangeVolume(-5);
        overlay.VolumeUp.Click += async (_, _) => await ChangeVolume(5);
        overlay.Lists.Click += (_, _) => { if (spotify.Connected) ShowSpotifyLibrary(); else ShowPlaylists(); };
        overlay.Connect.Click += (_, _) => ShowSpotifyConnection();
        keys.Tick += async (_, _) => await Tick();
        media.Tick += async (_, _) => await Poll();
        keys.Start();
        if (designPreview)
        {
            overlay.Heading.Text = "MIDNIGHT DRIVE";
            overlay.Artist.Text = "SPOTIFY // NOW PLAYING";
            overlay.Sources.Items.Add("AUTO // PLAYING"); overlay.Sources.SelectedIndex = 0;
            overlay.Progress.Value = 420;
            overlay.PlaybackTime.Text = "1:24 / 3:20";
            overlay.Result.Text = "[*] DESIGN PREVIEW // DEMO DATA";
            var sample = new Bitmap(320, 180);
            using (var graphics = Graphics.FromImage(sample))
            {
                using var gradient = new System.Drawing.Drawing2D.LinearGradientBrush(new Rectangle(0, 0, 320, 180), Color.FromArgb(20, 100, 200), Color.FromArgb(200, 55, 100), 20f);
                graphics.FillRectangle(gradient, 0, 0, 320, 180);
                using var sun = new SolidBrush(Color.FromArgb(255, 170, 75));
                graphics.FillEllipse(sun, 190, 30, 100, 100);
            }
            overlay.SetArtwork(sample);
        }
        else { media.Start(); _ = Initialize(); }
        if (smoke)
        {
            if (designPreview && !settingsSmoke) { ShowSpotifyLibrary(true); ShowSpotifyConnection(); }
            var timer = new System.Windows.Forms.Timer { Interval = 2500 };
            timer.Tick += (_, _) =>
            {
                timer.Stop(); timer.Dispose();
                if (tray.Visible != (parentPid == 0)) throw new InvalidOperationException("Embedded helper tray ownership is incorrect.");
                if (settingsSmoke && (overlayEnabled || connectionWindow is not { IsDisposed: false })) throw new InvalidOperationException("Settings request did not open independently of disabled overlay.");
                if (settingsSmoke && !connectionWindow!.Controls.OfType<Label>().Any(c => c.Text.Contains("OVERLAY KEY"))) throw new InvalidOperationException("Chord instructions missing.");
                void CheckLayout(Form window)
                {
                    var controls = window.Controls.Cast<Control>().ToArray();
                    foreach (var control in controls)
                    {
                        if (!window.ClientRectangle.Contains(control.Bounds)) throw new InvalidOperationException("Control clipped: " + control.Text);
                        if (control is Button && TextRenderer.MeasureText(control.Text, control.Font).Width > control.Width - 6)
                            throw new InvalidOperationException("Button caption clipped: " + control.Text);
                    }
                    for (int i = 0; i < controls.Length; i++)
                        for (int j = i + 1; j < controls.Length; j++)
                            if (controls[i].Bounds.IntersectsWith(controls[j].Bounds)) throw new InvalidOperationException("Controls overlap: " + controls[i].Text + " / " + controls[j].Text);
                }
                if (connectionWindow is { IsDisposed: false }) CheckLayout(connectionWindow);
                if (playlistWindow is { IsDisposed: false }) CheckLayout(playlistWindow);
                overlay.SetInteractive(false);
                int passiveStyle = Native.GetStyle(overlay.Handle, -20);
                if ((passiveStyle & (0x20 | 0x08000000)) != (0x20 | 0x08000000)) throw new InvalidOperationException("Passive input styles missing.");
                overlay.SetInteractive(true);
                if ((Native.GetStyle(overlay.Handle, -20) & (0x20 | 0x08000000)) != 0) throw new InvalidOperationException("Interactive input styles not cleared.");
                overlay.FitTo(new Size(1920, 1080), new Size(1920, 1080));
                CheckLayout(overlay);
                using (var nativeBitmap = new Bitmap(overlay.Width, overlay.Height))
                {
                    overlay.DrawToBitmap(nativeBitmap, overlay.ClientRectangle);
                    nativeBitmap.Save(Path.Combine(AppContext.BaseDirectory, "preview-native.png"));
                }
                overlay.FitTo(new Size(1080, 1080), new Size(1920, 1080));
                CheckLayout(overlay);
                using var bitmap = new Bitmap(overlay.Width, overlay.Height);
                overlay.DrawToBitmap(bitmap, overlay.ClientRectangle);
                bitmap.Save(Path.Combine(AppContext.BaseDirectory, "preview.png"));
                if (playlistWindow is { IsDisposed: false })
                {
                    using var playlistBitmap = new Bitmap(playlistWindow.Width, playlistWindow.Height);
                    playlistWindow.DrawToBitmap(playlistBitmap, new Rectangle(Point.Empty, playlistWindow.Size));
                    playlistBitmap.Save(Path.Combine(AppContext.BaseDirectory, "preview-playlists.png"));
                }
                if (connectionWindow is { IsDisposed: false })
                {
                    using var connectBitmap = new Bitmap(connectionWindow.Width, connectionWindow.Height);
                    connectionWindow.DrawToBitmap(connectBitmap, new Rectangle(Point.Empty, connectionWindow.Size));
                    connectBitmap.Save(Path.Combine(AppContext.BaseDirectory, "preview-connect.png"));
                }
                if (designPreview && !settingsSmoke)
                {
                    playlistWindow?.Close();
                    ShowPlaylists();
                    CheckLayout(playlistWindow!);
                    using var linksBitmap = new Bitmap(playlistWindow!.Width, playlistWindow.Height);
                    playlistWindow.DrawToBitmap(linksBitmap, new Rectangle(Point.Empty, playlistWindow.Size));
                    linksBitmap.Save(Path.Combine(AppContext.BaseDirectory, "preview-links.png"));
                }
                if (settingsSmoke)
                {
                    connectionWindow!.Close();
                    nextVasrCheck = 0; stateModified = DateTime.MinValue;
                    Tick();
                    if (connectionWindow is { IsDisposed: false }) throw new InvalidOperationException("Replayed settings request reopened the window.");
                }
                File.WriteAllText(Path.Combine(AppContext.BaseDirectory, "smoke.txt"), $"PASS: visible={overlay.Visible}; interactive={overlay.Interactive}; size={overlay.Size}; layout/input styles and tray ownership verified; settings IPC checked={settingsSmoke}\n");
                ExitThread();
            };
            timer.Start();
        }
    }
    async Task Initialize()
    {
        try { manager = await GlobalSystemMediaTransportControlsSessionManager.RequestAsync(); await Poll(); }
        catch (Exception ex) { overlay.Result.Text = "Windows media unavailable: " + ex.Message; }
        if (startupError != "") overlay.Result.Text = startupError;
    }
    void Offset(int delta)
    { settings.OffsetPercent = Math.Clamp(settings.OffsetPercent + delta, 10, 90); Save(); }
    bool Save()
    {
        if (startupError != "") { MessageBox.Show(startupError + "\nFix or back up the file before saving."); return false; }
        try { settings.Save(); return true; }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException) { MessageBox.Show("Settings were not saved: " + ex.Message); return false; }
    }
    void RenderClock()
    {
        if (!clockValid || spotifySourceActive || designMode) return;
        var position = MediaClock.Position(clockPosition, clockStart, clockEnd, clockUpdated, DateTimeOffset.UtcNow, clockPlaying, clockRate);
        var duration = clockEnd - clockStart;
        overlay.Progress.Value = duration.Ticks <= 0 ? 0 : (int)Math.Clamp((position - clockStart).TotalSeconds / duration.TotalSeconds * 1000, 0, 1000);
        overlay.PlaybackTime.Text = duration.Ticks <= 0 ? "--:-- / --:--" : MediaClock.Stamp(position - clockStart) + " / " + MediaClock.Stamp(duration);
    }
    async Task Tick()
    {
        RenderClock();
        if (Environment.TickCount64 >= nextVasrCheck)
        {
            nextVasrCheck = Environment.TickCount64 + 500;
            if (parentPid > 0)
            {
                try
                {
                    using var parent = Process.GetProcessById(parentPid);
                    if (parent.HasExited || parent.StartTime.ToUniversalTime() != parentStarted) { ExitThread(); return; }
                    if (vasrStateFile != null && File.Exists(vasrStateFile))
                    {
                        var modified = File.GetLastWriteTimeUtc(vasrStateFile);
                        if (modified != stateModified)
                        {
                            var state = JsonSerializer.Deserialize<VasrState>(File.ReadAllText(vasrStateFile));
                            if (state == null || !state.Valid(parentPid)) throw new InvalidDataException("Invalid VASR display snapshot");
                            nativeSize = new Size(state.NativeWidth, state.NativeHeight);
                            overlayEnabled = state.Enabled;
                            reservedHotkeys = state.ReservedHotkeys ?? [];
                            overlay.Result.Text = $"VASR {state.Profile}  •  display readback {state.Width} × {state.Height}";
                            stateModified = modified;
                            if (state.SettingsRequest != "" && state.SettingsRequest != lastSettingsRequest)
                            { lastSettingsRequest = state.SettingsRequest; ShowSpotifyConnection(); }
                        }
                    }
                    if (vasrStateFile != null && overlayEnabled)
                        await UpdateConsoleMusic();
                }
                catch (ArgumentException) { ExitThread(); return; }
                catch (Exception ex) when (ex is IOException or JsonException or UnauthorizedAccessException or System.ComponentModel.Win32Exception)
                { overlay.Result.Text = "VASR sync unavailable: " + ex.Message; }
            }
        }
        if (parentPid > 0 && !preview) return;
        nint foreground = Native.GetForegroundWindow();
        bool own = foreground == overlay.Handle || (playlistWindow is { IsDisposed: false } && foreground == playlistWindow.Handle);
        if (!own && (foreground != checkedWindow || Environment.TickCount64 >= nextGameCheck))
        { checkedWindow = foreground; checkedIsGame = Native.IsGame(foreground); nextGameCheck = Environment.TickCount64 + 500; }
        bool isGame = !own && checkedIsGame;
        if (isGame) game = foreground;
        bool tab = Native.Down(0x09), esc = Native.Down(0x1B);
        bool pinned = interaction.Update(binding.Down(Native.Down), overlayEnabled && (isGame || own), esc, binding.Conflicts(reservedHotkeys));
        if (Native.Down(0x12)) tab = false;
        if (!tab) escapeLatch = false;
        if (esc && overlay.Visible) { escapeLatch = true; preview = false; Hide(); return; }
        // shortcut: polling Tab cannot observe the game's scoreboard binding; add configurable keys when required.
        bool visible = (preview || overlayEnabled) && Visibility.ShouldShow(preview, tab, isGame, own, escapeLatch, pinned);
        if (!visible) { Hide(); return; }
        Rectangle area;
        if (!preview && Native.GetClientRect(game, out var r))
        { var p = new Point(); Native.ClientToScreen(game, ref p); area = new(p.X, p.Y, r.Right, r.Bottom); }
        else area = Screen.FromHandle(game).WorkingArea;
        overlay.FitTo(area.Size, nativeSize);
        overlay.Location = new Point(area.Left + Math.Max(0, (area.Width - overlay.Width) / 2), area.Top + Math.Clamp(area.Height * settings.OffsetPercent / 100, 0, Math.Max(0, area.Height - overlay.Height)));
        if (!overlay.Visible) overlay.Show();
        bool interactive = preview || pinned;
        // Only return focus if one of our windows still owns it.
        overlay.SetInteractive(interactive);
        if (lastInteractive && !interactive)
        {
            if (playlistWindow is { IsDisposed: false }) playlistWindow.Close();
            if (own && game != 0) Native.SetForegroundWindow(game);
        }
        lastInteractive = interactive;
        interactiveLatch = interactive;
    }
    void Hide()
    {
        var foreground = Native.GetForegroundWindow();
        bool ours = foreground == overlay.Handle || (playlistWindow is { IsDisposed: false } && foreground == playlistWindow.Handle);
        if (playlistWindow is { IsDisposed: false } && interactiveLatch) playlistWindow.Close();
        overlay.SetInteractive(false);
        overlay.Hide();
        if (ours && game != 0) Native.SetForegroundWindow(game);
        lastInteractive = interactiveLatch = false;
    }
    internal static T? SelectSession<T>(T? systemCurrent, IEnumerable<T> sessions, Func<T, bool> isPlaying) where T : class
    {
        if (systemCurrent != null && isPlaying(systemCurrent)) return systemCurrent;
        return sessions.FirstOrDefault(isPlaying) ?? systemCurrent;
    }
    async Task Poll()
    {
        if (designMode || polling || (manager == null && !spotify.Connected)) return;
        polling = true;
        try
        {
            var sessions = manager?.GetSessions().ToList() ?? [];
            await UpdateSpotifyState();
            if (overlay.IsDisposed) return;
            var systemCurrent = manager?.GetCurrentSession();
            current = selectedApp == null
                ? SelectSession(systemCurrent, sessions, s => s.GetPlaybackInfo().PlaybackStatus == GlobalSystemMediaTransportControlsSessionPlaybackStatus.Playing)
                : sessions.Where(s => s.SourceAppUserModelId == selectedApp).OrderByDescending(s => s.GetPlaybackInfo().PlaybackStatus == GlobalSystemMediaTransportControlsSessionPlaybackStatus.Playing).FirstOrDefault();
            updatingSources = true;
            var names = sessions.Select(s => s.SourceAppUserModelId).Distinct().ToList();
            if (spotify.Connected) names.Insert(0, SpotifySource);
            if (selectedApp != null && !names.Contains(selectedApp)) names.Add(selectedApp);
            var existing = overlay.Sources.Items.OfType<Source>().Select(s => s.Name).ToList();
            if (overlay.Sources.Items.Count == 0 || !names.SequenceEqual(existing))
            {
                overlay.Sources.Items.Clear();
                overlay.Sources.Items.Add("AUTO // PLAYING");
                foreach (var name in names) overlay.Sources.Items.Add(new Source(name));
                overlay.Sources.SelectedIndex = selectedApp == null ? 0 : Enumerable.Range(1, overlay.Sources.Items.Count - 1).FirstOrDefault(i => ((Source)overlay.Sources.Items[i]!).Name == selectedApp);
            }
            updatingSources = false;
            spotifySourceActive = selectedApp == SpotifySource || (selectedApp == null && spotifyState != null && (spotifyState.Playing || !sessions.Any(s => s.GetPlaybackInfo().PlaybackStatus == GlobalSystemMediaTransportControlsSessionPlaybackStatus.Playing)));
            if (spotifySourceActive) { current = null; await RenderSpotify(); return; }
            if (current == null)
            {
                overlay.Heading.Text = selectedApp == null ? "No media session" : "Selected source disconnected";
                overlay.Artist.Text = "Play music in Spotify or your browser";
                clockValid = false; overlay.PlaybackTime.Text = "--:-- / --:--";
                overlay.Progress.Value = 0;
                overlay.SetArtwork(null); artKey = "";
                overlay.Previous.Enabled = overlay.Play.Enabled = overlay.Next.Enabled = false;
                return;
            }
            var session = current;
            var info = session.GetPlaybackInfo();
            bool seek = info.Controls.IsPlaybackPositionEnabled;
            overlay.Previous.Text = info.Controls.IsPreviousEnabled ? "<<" : seek ? "-10s" : "<<";
            overlay.Next.Text = info.Controls.IsNextEnabled ? ">>" : seek ? "+10s" : ">>";
            overlay.Previous.Enabled = info.Controls.IsPreviousEnabled || seek;
            overlay.Next.Enabled = info.Controls.IsNextEnabled || seek;
            overlay.Play.Enabled = info.Controls.IsPlayPauseToggleEnabled;
            var props = await session.TryGetMediaPropertiesAsync();
            if (overlay.IsDisposed) return;
            overlay.Heading.Text = string.IsNullOrWhiteSpace(props.Title) ? "Untitled media" : props.Title;
            overlay.Artist.Text = $"{props.Artist}  •  {info.PlaybackStatus}  •  {session.SourceAppUserModelId}";
            var timeline = session.GetTimelineProperties();
            clockPosition = timeline.Position; clockStart = timeline.StartTime; clockEnd = timeline.EndTime;
            clockUpdated = timeline.LastUpdatedTime; clockPlaying = info.PlaybackStatus == GlobalSystemMediaTransportControlsSessionPlaybackStatus.Playing;
            clockRate = info.PlaybackRate ?? 1; clockValid = true;
            RenderClock();
            string key = string.Join('\0', session.SourceAppUserModelId, props.Title, props.Artist, props.AlbumTitle);
            if (artKey != key || (overlay.Art.Image == null && Environment.TickCount64 >= nextArtRetry))
            {
                overlay.SetArtwork(null);
                nextArtRetry = Environment.TickCount64 + 5000;
                try
                {
                    if (props.Thumbnail != null)
                    {
                        using var stream = await props.Thumbnail.OpenReadAsync();
                        if (stream.Size == 0 || stream.Size > 8 * 1024 * 1024) throw new InvalidDataException("Thumbnail is empty or too large");
                        using var reader = new DataReader(stream.GetInputStreamAt(0));
                        uint read = await reader.LoadAsync((uint)stream.Size);
                        if (read != stream.Size) throw new InvalidDataException("Incomplete thumbnail data");
                        var bytes = new byte[(int)stream.Size]; reader.ReadBytes(bytes);
                        using var ms = new MemoryStream(bytes);
                        using var img = Image.FromStream(ms);
                        if (img.Width > 8192 || img.Height > 8192) throw new InvalidDataException("Thumbnail dimensions are too large");
                        if (!overlay.IsDisposed) overlay.SetArtwork(new Bitmap(img));
                    }
                }
                catch (Exception ex) { if (!overlay.IsDisposed) overlay.Result.Text = "Artwork unavailable: " + ex.Message; }
                artKey = key;
            }
        }
        catch (Exception ex)
        {
            current = null;
            if (!overlay.IsDisposed)
            {
                overlay.Heading.Text = "Media unavailable";
                overlay.Artist.Text = "Waiting for the source to reconnect";
                clockValid = false; overlay.PlaybackTime.Text = "--:-- / --:--";
                overlay.Progress.Value = 0;
                overlay.SetArtwork(null); artKey = "";
                overlay.Previous.Enabled = overlay.Play.Enabled = overlay.Next.Enabled = false;
                overlay.Result.Text = "Media read failed: " + ex.Message;
            }
        }
        finally { updatingSources = false; polling = false; }
    }
    async Task ChangeVolume(int delta)
    {
        if (commandBusy) return;
        commandBusy = true;
        overlay.VolumeDown.Enabled = overlay.VolumeUp.Enabled = false;
        try
        {
            if (designMode) throw new InvalidOperationException("Volume disabled in design preview.");
            if (spotifySourceActive)
            {
                int value = await spotify.AdjustVolume(delta, spotifyLifetime.Token);
                overlay.Result.Text = $"[*] SPOTIFY VOLUME REQUESTED: {value}%";
                nextSpotifyPoll = 0;
            }
            else
            {
                if (current == null) throw new InvalidOperationException("Select a playing music source first.");
                int value = AppVolume.Adjust(current.SourceAppUserModelId, delta);
                overlay.Result.Text = $"[*] MUSIC APP VOLUME: {value}% // BROWSER: ALL TABS";
            }
        }
        catch (Exception ex) { if (!overlay.IsDisposed) overlay.Result.Text = "Volume: " + ex.Message; }
        finally { commandBusy = false; if (!overlay.IsDisposed) overlay.VolumeDown.Enabled = overlay.VolumeUp.Enabled = true; }
    }
    string consoleResult = "";

    async Task UpdateConsoleMusic()
    {
        if (commandBusy || polling) return;
        string path = Path.Combine(Path.GetDirectoryName(vasrStateFile!)!, $"music-console-{Environment.ProcessId}");
        var controls = current?.GetPlaybackInfo().Controls;
        bool canSeek = controls?.IsPlaybackPositionEnabled == true && clockValid && clockEnd > clockStart;
        bool spotifyControls = spotifySourceActive && spotifyState is { Restricted: false };
        var actions = new List<string>();
        if (overlay.Sources.Items.Count > 1) actions.Add("source");
        if (spotifyControls || controls?.IsPreviousEnabled == true) actions.Add("previous");
        if (spotifyControls || controls?.IsPlayPauseToggleEnabled == true) actions.Add("toggle");
        if (spotifyControls || controls?.IsNextEnabled == true) actions.Add("next");
        if (canSeek) actions.AddRange(["seek-back", "seek-forward"]);

        string commandPath = path + ".cmd";
        if (File.Exists(commandPath))
        {
            try
            {
                string action = File.ReadAllText(commandPath);
                if (action == "source" && actions.Contains(action))
                {
                    overlay.Sources.SelectedIndex = (overlay.Sources.SelectedIndex + 1) % overlay.Sources.Items.Count;
                    consoleResult = "";
                    return;
                }
                if (actions.Contains(action))
                {
                    await Command(action);
                    consoleResult = overlay.Result.Text;
                }
                else consoleResult = "Control unavailable";
            }
            finally { File.Delete(commandPath); }
        }

        string temporary = path + ".status-tmp";
        File.WriteAllText(temporary, JsonSerializer.Serialize(new
        {
            Text = $"{overlay.PlaybackTime.Text}  {overlay.Heading.Text}",
            Actions = actions,
            Result = consoleResult,
            Source = selectedApp == null ? "AUTO" : new Source(selectedApp).ToString()
        }));
        File.Move(temporary, path + ".json", true);
    }

    async Task Command(string action)
    {
        if (commandBusy || (current == null && !spotifySourceActive)) return;
        commandBusy = true;
        var session = current;
        try
        {
            bool seek = action is "seek-back" or "seek-forward";
            if (spotifySourceActive)
            {
                if (seek) throw new InvalidOperationException("Selected source changed; try again.");
                string command = action == "toggle" ? (await spotify.Playback())?.Playing == true ? "pause" : "play" : action;
                await spotify.Control(command, settings.SpotifyDeviceId);
                if (!overlay.IsDisposed) overlay.Result.Text = "[*] SPOTIFY COMMAND ACCEPTED // READING STATE";
                nextSpotifyPoll = 0;
                await Poll();
                return;
            }
            var info = session!.GetPlaybackInfo();
            if (seek)
            {
                if (!info.Controls.IsPlaybackPositionEnabled)
                    throw new InvalidOperationException("This source currently does not support seeking.");
                var timeline = session.GetTimelineProperties();
                if (timeline.EndTime <= timeline.StartTime)
                    throw new InvalidOperationException("This source has no valid seek range.");
                var position = MediaClock.Position(timeline.Position, timeline.StartTime, timeline.EndTime, timeline.LastUpdatedTime, DateTimeOffset.UtcNow, info.PlaybackStatus == GlobalSystemMediaTransportControlsSessionPlaybackStatus.Playing, info.PlaybackRate ?? 1);
                long target = PlaybackSeek.Target(position.Ticks, timeline.StartTime.Ticks, timeline.EndTime.Ticks, action == "seek-back" ? -10 : 10);
                bool changed = await session.TryChangePlaybackPositionAsync(target);
                overlay.Result.Text = changed ? "[*] SEEK ACCEPTED" : "Source rejected seeking";
                await Poll(); return;
            }
            bool accepted = action switch
            {
                "previous" => await session!.TrySkipPreviousAsync(),
                "next" => await session!.TrySkipNextAsync(),
                _ => await session!.TryTogglePlayPauseAsync()
            };
            if (!overlay.IsDisposed) overlay.Result.Text = accepted ? "Command accepted by source; checking playback…" : "Source rejected the command";
            await Poll();
        }
        catch (Exception ex) { if (!overlay.IsDisposed) overlay.Result.Text = "Control failed: " + ex.Message; }
        finally { commandBusy = false; }
    }
    void ShowPlaylists()
    {
        if (playlistWindow is { IsDisposed: false }) { playlistWindow.Activate(); return; }
        var window = new Form { Text = "[SR] MUSIC // PLAYLIST LINKS", ClientSize = new Size(640, 430), StartPosition = FormStartPosition.CenterScreen, TopMost = true };
        playlistWindow = window;
        var list = new ListBox { Left = 16, Top = 80, Width = 608, Height = 130, DisplayMember = "Name" };
        foreach (var p in settings.Playlists) list.Items.Add(p);
        var nameLabel = new Label { Text = "NAME", Left = 16, Top = 230, Width = 170, Height = 18 };
        var linkLabel = new Label { Text = "SPOTIFY / YOUTUBE LINK", Left = 202, Top = 230, Width = 422, Height = 18 };
        var name = new TextBox { Left = 16, Top = 254, Width = 170, PlaceholderText = "Playlist name" };
        var url = new TextBox { Left = 202, Top = 254, Width = 422, PlaceholderText = "https://..." };
        var add = new Button { Text = "[ SAVE ]", Left = 16, Top = 298, Width = 136, Height = 30 };
        var open = new Button { Text = "[ OPEN ]", Left = 164, Top = 298, Width = 136, Height = 30 };
        var remove = new Button { Text = "[ REMOVE ]", Left = 312, Top = 298, Width = 136, Height = 30 };
        var hint = new Label { Text = "[ LINK MODE ] Opens Spotify / YouTube in its app.\nPress ESC to return to the game.", Left = 16, Top = 354, Width = 608, Height = 52 };
        add.Click += (_, _) =>
        {
            if (string.IsNullOrWhiteSpace(name.Text) || !Preferences.ValidLink(url.Text.Trim())) { MessageBox.Show(window, "Enter a name and an HTTPS Spotify/YouTube link."); return; }
            var item = new Playlist(name.Text.Trim(), url.Text.Trim()); settings.Playlists.Add(item); list.Items.Add(item); Save(); name.Clear(); url.Clear();
        };
        open.Click += (_, _) =>
        {
            if (list.SelectedItem is not Playlist p) return;
            if (!Preferences.ValidLink(p.Url)) { MessageBox.Show(window, "Invalid saved link."); return; }
            try { Process.Start(new ProcessStartInfo(p.Url) { UseShellExecute = true }); }
            catch (Exception ex) { MessageBox.Show(window, "Cannot open playlist: " + ex.Message); }
        };
        remove.Click += (_, _) => { if (list.SelectedItem is Playlist p) { settings.Playlists.Remove(p); list.Items.Remove(p); Save(); } };
        window.Controls.Add(new Label { Text = "[ SAVED PLAYLIST LINKS ]", Left = 16, Top = 52, Width = 608, Height = 22 });
        window.Controls.AddRange([list, nameLabel, linkLabel, name, url, add, open, remove, hint]);
        VasrTheme.Apply(window);
        VasrTheme.Header(window, "MUSIC // PLAYLIST LINKS");
        hint.ForeColor = VasrTheme.Muted;
        window.Shown += (_, _) => { int dark = 1; Native.DwmSetWindowAttribute(window.Handle, 20, ref dark, sizeof(int)); };
        window.Show();
    }
    protected override void ExitThreadCore()
    {
        keys.Stop(); media.Stop(); keys.Dispose(); media.Dispose();
        playlistWindow?.Dispose();
        connectionWindow?.Dispose();
        spotifyLifetime.Cancel();
        spotify.Dispose();
        Hide(); overlay.Dispose(); tray.Visible = false; tray.Dispose();
        base.ExitThreadCore();
    }
}

static class Checks
{
    public static void Run()
    {
        void Assert(bool test, string message) { if (!test) throw new Exception(message); }
        Assert(Controller.SelectSession("current", ["old", "current"], _ => true) == "current", "Current playing session wins over earlier playing session");
        Assert(Controller.SelectSession("paused", ["playing"], s => s == "playing") == "playing", "Playing session wins over paused current");
        Assert(Controller.SelectSession("paused", ["old"], _ => false) == "paused", "Current session is the fallback");
        Assert(Preferences.ValidLink("https://open.spotify.com/playlist/test"), "Spotify link");
        Assert(Preferences.ValidLink("https://www.youtube.com/playlist?list=test"), "YouTube link");
        foreach (string value in new[] { "file:///C:/Windows", "javascript:alert(1)", "https://youtube.com.evil.test/", "http://youtube.com/", "https://youtube.com@evil.test/" }) Assert(!Preferences.ValidLink(value), "Unsafe URL accepted: " + value);
        var prefs = new Preferences { Playlists = [new("Test", "https://youtube.com/playlist?list=test")] };
        var restored = JsonSerializer.Deserialize<Preferences>(JsonSerializer.Serialize(prefs))!;
        Assert(restored.Playlists.Single() == prefs.Playlists.Single(), "Playlist round trip");
        Assert(Visibility.ShouldShow(false, true, true, false, false), "Tab over game");
        Assert(Visibility.ShouldShow(false, true, false, true, false), "Keep overlay during interaction");
        Assert(!Visibility.ShouldShow(false, false, true, false, false), "Release Tab hides");
        Assert(!Visibility.ShouldShow(false, true, false, false, false), "Alt-tab hides");
        Assert(!Visibility.ShouldShow(false, true, true, false, true), "Escape suppresses until release");
        Assert(Visibility.ShouldShow(true, false, false, false, false), "Desktop preview");
        Assert(!Visibility.ShouldShow(true, false, false, false, true), "Escape hides preview");
        Assert(MusicHotkey.Parse(" Tab + N ").Text == "tab+n", "Normalize saved chord");
        Assert(MusicHotkey.Parse("tab+n").Down(k => k is 9 or 78), "Tab N detects chord");
        Assert(!MusicHotkey.Parse("tab+n").Down(k => k is 9 or 78 or 0x12), "Alt Tab cannot trigger chord");
        Assert(MusicHotkey.Parse("ctrl+shift+m").Conflicts(["shift+ctrl+m"]), "Conflict ignores key order");
        foreach (string invalid in new[] { "", "tab", "alt+tab", "n+n", "banana", "esc" })
        { bool rejected = false; try { MusicHotkey.Parse(invalid); } catch (InvalidDataException) { rejected = true; } Assert(rejected, "Reject invalid hotkey " + invalid); }
        Assert(JsonSerializer.Deserialize<Preferences>(JsonSerializer.Serialize(new Preferences { OverlayHotkey = "ctrl+m" }))!.OverlayHotkey == "ctrl+m", "Hotkey persistence");
        var now = DateTimeOffset.UtcNow;
        Assert(MediaClock.Position(TimeSpan.FromSeconds(10), TimeSpan.Zero, TimeSpan.FromSeconds(100), now.AddSeconds(-5), now, true).TotalSeconds == 15, "Playing projects timestamp between browser updates");
        Assert(MediaClock.Position(TimeSpan.FromSeconds(10), TimeSpan.Zero, TimeSpan.FromSeconds(100), now.AddSeconds(-5), now, false).TotalSeconds == 10, "Paused stays fixed");
        Assert(MediaClock.Position(TimeSpan.FromSeconds(98), TimeSpan.Zero, TimeSpan.FromSeconds(100), now.AddSeconds(-5), now, true).TotalSeconds == 100, "Projection clamps at end");
        Assert(MediaClock.Position(TimeSpan.FromSeconds(10), TimeSpan.Zero, TimeSpan.FromSeconds(100), now.AddSeconds(5), now, true).TotalSeconds == 10, "Future timestamp cannot rewind");
        Assert(MediaClock.Stamp(TimeSpan.FromSeconds(169)) == "2:49", "Elapsed clock format");
        Assert(PlaybackSeek.Target(TimeSpan.FromSeconds(5).Ticks, 0, TimeSpan.FromSeconds(20).Ticks, -10) == 0, "Seek clamps at beginning");
        Assert(PlaybackSeek.Target(TimeSpan.FromSeconds(18).Ticks, 0, TimeSpan.FromSeconds(20).Ticks, 10) == TimeSpan.FromSeconds(20).Ticks, "Seek clamps at end");
        var interaction = new InteractionToggle();
        Assert(interaction.Update(true, true, false), "F8 pins");
        Assert(interaction.Update(true, true, false), "Held F8 does not repeat");
        Assert(interaction.Update(false, true, false), "Release keeps interaction");
        Assert(!interaction.Update(true, true, false), "Second F8 closes");
        interaction.Update(false, true, false);
        Assert(!interaction.Update(true, true, false, true), "Modified F8 ignored");
        interaction.Update(false, true, false);
        Assert(interaction.Update(true, true, false), "Plain F8 reopens");
        Assert(!interaction.Update(false, true, true), "Escape closes");
        Assert(!interaction.Update(true, false, false), "Other apps cannot activate");
        Assert(AppVolume.Target("Chrome") == "chrome" && AppVolume.Target("Spotify.exe") == "spotify", "Supported source mapping");
        Assert(AppVolume.Target("net.venipa.ytmdesktop") == "ytmdesktop" &&
            AppVolume.Target("com.squirrel.youtube_music_desktop_app.youtube-music-desktop-app") == "youtube-music-desktop-app",
            "YouTube Music desktop source mapping");
        Assert(AppVolume.Target("Floorp.exe") == "floorp" &&
            AppVolume.Target("22EB8429C9C8096C") == "floorp" &&
            AppVolume.Target("22EB8429C9C8096C;PrivateBrowsingAUMID") == "floorp",
            "Floorp source mapping");
        Assert(AppVolume.Target("VALORANT-Win64-Shipping") == null, "Game cannot be a volume target");
        Assert(AppVolume.Level(.98f, 5) == 1 && AppVolume.Level(.02f, -5) == 0, "Volume boundaries");
        Assert(Visibility.ShouldShow(false, false, true, false, false, true), "Latched overlay needs no held key");
        Assert(!Visibility.ShouldShow(false, false, false, false, false, true), "No overlay over unrelated app");
        Assert(PanelSizing.Fit(new Size(1920, 1080), new Size(1920, 1080)) == new Size(640, 208), "Native sizing");
        Assert(PanelSizing.Fit(new Size(1080, 1080), new Size(1920, 1080)) == new Size(360, 208), "Square stretch sizing");
        Assert(PanelSizing.Fit(new Size(1280, 960), new Size(1920, 1080)) == new Size(427, 185), "4:3 sizing");
        var state = new VasrState(123, "MATCH_RES", 1080, 1080, 1920, 1080);
        Assert(state.Valid(123) && !state.Valid(456), "VASR owner validation");
        Assert(!(state with { NativeWidth = 0 }).Valid(123), "Invalid native dimensions");
        using (var overlay = new Overlay())
        {
            overlay.FitTo(new Size(1080, 1080), new Size(1920, 1080));
            Assert(overlay.ClientSize == new Size(360, 208), "Control resize");
            overlay.FitTo(new Size(1920, 1080), new Size(1920, 1080));
            Assert(overlay.ClientSize == new Size(640, 208) && overlay.Heading.Bounds == new Rectangle(94, 34, 525, 26), "No resize drift");
            Bitmap SolidArtwork(Color color)
            {
                var image = new Bitmap(160, 90);
                using var graphics = Graphics.FromImage(image); graphics.Clear(color);
                return image;
            }
            using (var source = SolidArtwork(Color.White))
            using (var cache = ArtworkBackdrop.Create(source))
                Assert(cache.Size == new Size(64, 21), "Artwork cache stays bounded");
            using var rendered = new Bitmap(640, 208);
            overlay.SetArtwork(SolidArtwork(Color.White));
            overlay.DrawToBitmap(rendered, overlay.ClientRectangle);
            Assert(rendered.GetPixel(320, 8).ToArgb() == VasrTheme.Surface.ToArgb(), "Dropdown painting preserves terminal header");
            var dim = rendered.GetPixel(320, 104);
            Assert(dim.R > 40 && dim.R < 90, "Bright artwork is dimmed behind text");
            overlay.SetArtwork(SolidArtwork(Color.Blue));
            overlay.DrawToBitmap(rendered, overlay.ClientRectangle);
            var changed = rendered.GetPixel(320, 104);
            Assert(changed.B > changed.R && changed.B > 40, "Replacing artwork updates the backdrop");
            overlay.SetArtwork(null);
            overlay.DrawToBitmap(rendered, overlay.ClientRectangle);
            Assert(rendered.GetPixel(320, 104).ToArgb() == Color.Black.ToArgb() && overlay.Art.Image == null, "Missing artwork clears cover and backdrop");
        }
        File.WriteAllText(Path.Combine(AppContext.BaseDirectory, "self-test.txt"), "PASS: overlay checks: layout/media, configurable hotkey, latch/Escape/focus, seek boundaries and source volume checks\n");
        Task.Run(SpotifyChecks.Run).GetAwaiter().GetResult();
    }
    public static async Task Probe()
    {
        string output;
        try
        {
            var manager = await GlobalSystemMediaTransportControlsSessionManager.RequestAsync();
            var rows = new List<string>();
            foreach (var s in manager.GetSessions())
            { var p = await s.TryGetMediaPropertiesAsync(); rows.Add($"{s.SourceAppUserModelId}: {s.GetPlaybackInfo().PlaybackStatus}; prev={s.GetPlaybackInfo().Controls.IsPreviousEnabled}; next={s.GetPlaybackInfo().Controls.IsNextEnabled}; seek={s.GetPlaybackInfo().Controls.IsPlaybackPositionEnabled}; start={s.GetTimelineProperties().StartTime.TotalSeconds}; end={s.GetTimelineProperties().EndTime.TotalSeconds}; pos={s.GetTimelineProperties().Position.TotalSeconds}; updated={s.GetTimelineProperties().LastUpdatedTime:O}; title available={!string.IsNullOrEmpty(p.Title)}"); }
            output = "Media API reachable. Sessions: " + rows.Count + "\n" + string.Join("\n", rows);
        }
        catch (Exception ex) { output = "Media API failed: " + ex; }
        File.WriteAllText(Path.Combine(AppContext.BaseDirectory, "probe.txt"), output);
    }
}
