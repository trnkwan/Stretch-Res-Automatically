namespace MusicOverlay;

sealed partial class Controller
{
    const string SpotifySource = "SPOTIFY // API";
    readonly SpotifyApi spotify = new();
    readonly CancellationTokenSource spotifyLifetime = new();
    SpotifyPlayback? spotifyState;
    long nextSpotifyPoll, spotifyReadAt;
    string spotifyError = "";
    bool spotifySourceActive;
    Form? connectionWindow;

    async Task UpdateSpotifyState()
    {
        if (!spotify.Connected || (selectedApp != null && selectedApp != SpotifySource)) { spotifyState = null; return; }
        if (Environment.TickCount64 < nextSpotifyPoll) return;
        nextSpotifyPoll = Environment.TickCount64 + 4000;
        try
        {
            spotifyState = await spotify.Playback(spotifyLifetime.Token);
            spotifyReadAt = Environment.TickCount64;
            spotifyError = "";
        }
        catch (Exception ex)
        {
            spotifyState = null;
            spotifyError = ex is OperationCanceledException ? "Spotify request cancelled or timed out." : ex.Message;
            nextSpotifyPoll = Environment.TickCount64 + 10000;
            if (!overlay.IsDisposed) overlay.Result.Text = spotifyError;
        }
    }
    async Task RenderSpotify()
    {
        var state = spotifyState;
        if (state == null)
        {
            overlay.Heading.Text = "SPOTIFY // NO ACTIVE TRACK";
            overlay.Artist.Text = "Open Spotify and play once on your chosen device";
            overlay.Result.Text = spotifyError != "" ? spotifyError : "[*] API CONNECTED // WAITING FOR PLAYBACK";
            overlay.PlaybackTime.Text = "--:-- / --:--";
            overlay.Progress.Value = 0;
            overlay.SetArtwork(null); artKey = "";
            overlay.Previous.Enabled = overlay.Play.Enabled = overlay.Next.Enabled = false;
            return;
        }
        overlay.Heading.Text = state.Title;
        overlay.Result.Text = "[*] SPOTIFY API // " + state.Device;
        overlay.Artist.Text = $"{state.Artist} • {(state.Playing ? "PLAYING" : "PAUSED")} • {state.Device}";
        overlay.Previous.Text = "<<"; overlay.Next.Text = ">>";
        overlay.Previous.Enabled = overlay.Play.Enabled = overlay.Next.Enabled = !state.Restricted;
        double position = state.Position + (state.Playing ? Environment.TickCount64 - spotifyReadAt : 0);
        overlay.PlaybackTime.Text = state.Duration <= 0 ? "--:-- / --:--" : MediaClock.Stamp(TimeSpan.FromMilliseconds(Math.Clamp(position, 0, state.Duration))) + " / " + MediaClock.Stamp(TimeSpan.FromMilliseconds(state.Duration));
        overlay.Progress.Value = state.Duration <= 0 ? 0 : (int)Math.Clamp(position / state.Duration * 1000, 0, 1000);
        string key = "spotify-api:" + state.ImageUrl;
        if (artKey == key && (overlay.Art.Image != null || Environment.TickCount64 < nextArtRetry)) return;
        overlay.SetArtwork(null);
        nextArtRetry = Environment.TickCount64 + 10000;
        artKey = key;
        try
        {
            var image = await SpotifyApi.Artwork(state.ImageUrl, spotifyLifetime.Token);
            if (overlay.IsDisposed) image?.Dispose(); else overlay.SetArtwork(image);
        }
        catch (Exception ex) { if (!overlay.IsDisposed) overlay.Result.Text = "Artwork unavailable: " + ex.Message; }
    }
    void ShowSpotifyConnection()
    {
        if (connectionWindow is { IsDisposed: false }) { connectionWindow.Activate(); return; }
        var window = new Form { Text = "[SR] MUSIC SETTINGS // SPOTIFY API", ClientSize = new Size(640, 524), StartPosition = FormStartPosition.CenterScreen };
        connectionWindow = window;
        var label = new Label { Text = "SPOTIFY CLIENT ID (not Client Secret)", Left = 16, Top = 16, Width = 548, Height = 22 };
        var clientId = new TextBox { Left = 16, Top = 44, Width = 548, Text = settings.SpotifyClientId != "" ? settings.SpotifyClientId : spotify.ClientId };
        var redirectLabel = new Label { Text = "REGISTER THIS REDIRECT URI IN YOUR SPOTIFY APP", Left = 16, Top = 84, Width = 548, Height = 22 };
        var redirect = new TextBox { Left = 16, Top = 112, Width = 548, ReadOnly = true, Text = SpotifyAuth.Redirect };
        var connect = new Button { Text = "[ CONNECT ]", Left = 16, Top = 156, Width = 140, Height = 32 };
        var disconnect = new Button { Text = "[ DISCONNECT ]", Left = 168, Top = 156, Width = 160, Height = 32 };
        var dashboard = new Button { Text = "[ DASHBOARD ]", Left = 340, Top = 156, Width = 160, Height = 32 };
        var status = new Label { Left = 16, Top = 204, Width = 548, Height = 100,
            Text = spotify.LoadError != "" ? spotify.LoadError : spotify.Connected ? "[*] CONNECTED\nUse [LIST] to browse your Spotify library." : "Premium required. Add your account in app Users & Access.\nLogin opens in your browser; no Client Secret needed." };
        var cancellation = CancellationTokenSource.CreateLinkedTokenSource(spotifyLifetime.Token);
        window.FormClosed += (_, _) => { cancellation.Cancel(); cancellation.Dispose(); };
        connect.Click += async (_, _) =>
        {
            string id = clientId.Text.Trim();
            if (!SpotifyAuth.ValidClientId(id)) { status.Text = "Enter a 32-character Spotify Client ID."; return; }
            connect.Enabled = disconnect.Enabled = dashboard.Enabled = clientId.Enabled = false;
            status.Text = "Complete Spotify login in your browser.\nClose this window to cancel. Login expires after 2 minutes.";
            try
            {
                await spotify.Connect(id, cancellation.Token);
                if (window.IsDisposed) return;
                settings.SpotifyClientId = id; Save();
                selectedApp = SpotifySource; nextSpotifyPoll = 0;
                status.Text = "[*] CONNECTED\nUse [LIST] for playlists, tracks and playback device.";
                await Poll();
            }
            catch (Exception ex) { if (!window.IsDisposed) status.Text = ex is OperationCanceledException ? "Login cancelled or timed out. Try Connect again." : ex.Message; }
            finally { if (!window.IsDisposed) connect.Enabled = disconnect.Enabled = dashboard.Enabled = clientId.Enabled = true; }
        };
        disconnect.Click += async (_, _) =>
        {
            disconnect.Enabled = connect.Enabled = false;
            try
            {
                await spotify.Disconnect();
                spotifyState = null; nextSpotifyPoll = 0;
                if (selectedApp == SpotifySource) selectedApp = null;
                if (!window.IsDisposed) status.Text = "Disconnected. Saved Spotify tokens removed from this computer.";
                await Poll();
            }
            catch (Exception ex) { if (!window.IsDisposed) status.Text = ex.Message; }
            finally { if (!window.IsDisposed) disconnect.Enabled = connect.Enabled = true; }
        };
        dashboard.Click += (_, _) =>
        {
            try { System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo("https://developer.spotify.com/dashboard") { UseShellExecute = true }); }
            catch (Exception ex) { status.Text = "Cannot open dashboard: " + ex.Message; }
        };
        window.Controls.AddRange([label, clientId, redirectLabel, redirect, connect, disconnect, dashboard, status]);
        label.SetBounds(16, 204, 608, 22);
        clientId.SetBounds(16, 230, 608, 26);
        redirectLabel.SetBounds(16, 268, 608, 22);
        redirect.SetBounds(16, 294, 608, 26);
        connect.SetBounds(16, 338, 144, 30);
        disconnect.SetBounds(168, 338, 160, 30);
        dashboard.SetBounds(336, 338, 160, 30);
        status.SetBounds(16, 390, 608, 106);
        var interactionTitle = new Label { Text = "[ INTERACTION ]", Left = 16, Top = 52, Width = 608, Height = 22 };
        var spotifyTitle = new Label { Text = "[ SPOTIFY CONNECTION ]", Left = 16, Top = 172, Width = 608, Height = 22 };
        var keyLabel = new Label { Text = "OVERLAY KEY", Left = 16, Top = 84, Width = 132, Height = 22 };
        var hotkey = new TextBox { Text = settings.OverlayHotkey, Left = 156, Top = 82, Width = 300, Height = 26, MaxLength = 48 };
        var saveKey = new Button { Text = "[ SAVE ]", Left = 472, Top = 80, Width = 152, Height = 30 };
        var keyHelp = new Label { Text = "Example: tab+n / ctrl+shift+m / f8\nPress once: pin; again / ESC: close", Left = 16, Top = 116, Width = 608, Height = 42 };
        void ApplyKey()
        {
            try
            {
                var next = MusicHotkey.Parse(hotkey.Text);
                if (next.Conflicts(reservedHotkeys)) throw new InvalidDataException("Key is already used by VASR / INSTALOCK.");
                string previous = settings.OverlayHotkey;
                settings.OverlayHotkey = next.Text;
                if (!Save()) { settings.OverlayHotkey = previous; return; }
                binding = next; overlay.UpdateHotkey(next.Text); hotkey.Text = next.Text;
                keyHelp.Text = "SAVED: " + next.Text.ToUpperInvariant() + "\nPress once: pin; again / ESC: close";
            }
            catch (InvalidDataException ex) { keyHelp.Text = ex.Message; }
        }
        saveKey.Click += (_, _) => ApplyKey();
        hotkey.KeyDown += (_, e) => { if (e.KeyCode == Keys.Enter) { e.SuppressKeyPress = true; ApplyKey(); } };
        window.Controls.AddRange([interactionTitle, spotifyTitle, keyLabel, hotkey, saveKey, keyHelp]);
        VasrTheme.Apply(window);
        VasrTheme.Header(window, "MUSIC SETTINGS");
        status.ForeColor = keyHelp.ForeColor = VasrTheme.Green;
        keyLabel.ForeColor = redirectLabel.ForeColor = VasrTheme.Muted;
        status.BackColor = VasrTheme.Surface; status.Padding = new Padding(10);
        window.Shown += (_, _) => { int dark = 1; Native.DwmSetWindowAttribute(window.Handle, 20, ref dark, sizeof(int)); };
        window.Show();
    }
    void ShowSpotifyLibrary(bool designPreview = false)
    {
        if (!spotify.Connected && !designPreview) { ShowSpotifyConnection(); return; }
        playlistWindow?.Close();
        var window = new Form { Text = "[SR] SPOTIFY // LIBRARY", ClientSize = new Size(760, 510), StartPosition = FormStartPosition.CenterScreen, TopMost = true };
        playlistWindow = window;
        var devices = new TerminalCombo { Left = 16, Top = 76, Width = 476, DropDownStyle = ComboBoxStyle.DropDownList };
        var refresh = new Button { Text = "[ REFRESH ]", Left = 512, Top = 74, Width = 232, Height = 30 };
        var playlists = new ListBox { Left = 16, Top = 142, Width = 280, Height = 234, DisplayMember = "Name" };
        var tracks = new ListBox { Left = 312, Top = 142, Width = 432, Height = 234, DisplayMember = "Name" };
        var morePlaylists = new Button { Text = "[ MORE LISTS ]", Left = 16, Top = 390, Width = 136, Height = 30 };
        var playList = new Button { Text = "[ PLAY LIST ]", Left = 160, Top = 390, Width = 136, Height = 30 };
        var moreTracks = new Button { Text = "[ MORE TRACKS ]", Left = 312, Top = 390, Width = 170, Height = 30 };
        var playTrack = new Button { Text = "[ PLAY TRACK ]", Left = 494, Top = 390, Width = 170, Height = 30 };
        var status = new Label { Text = "[*] LOADING SPOTIFY LIBRARY", Left = 16, Top = 444, Width = 728, Height = 54 };
        var cancellation = CancellationTokenSource.CreateLinkedTokenSource(spotifyLifetime.Token);
        window.FormClosed += (_, _) => { cancellation.Cancel(); cancellation.Dispose(); };
        bool busy = false, filling = false;
        string? nextLists = null, nextTracks = null;
        string? tracksFor = null;
        int selectionGeneration = 0;
        async Task Run(Func<Task> action)
        {
            if (busy || window.IsDisposed) return;
            busy = true;
            refresh.Enabled = morePlaylists.Enabled = moreTracks.Enabled = playList.Enabled = playTrack.Enabled = false;
            playlists.Enabled = tracks.Enabled = devices.Enabled = false;
            try { await action(); }
            catch (Exception ex) { if (!window.IsDisposed) status.Text = ex is OperationCanceledException ? "Request cancelled." : ex.Message; }
            finally
            {
                busy = false;
                if (!window.IsDisposed) { refresh.Enabled = playlists.Enabled = tracks.Enabled = devices.Enabled = true; morePlaylists.Enabled = nextLists != null; moreTracks.Enabled = nextTracks != null; playList.Enabled = playlists.SelectedItem != null; playTrack.Enabled = tracks.SelectedItem != null; }
            }
        }
        async Task LoadPlaylists(bool reset)
        {
            var page = await spotify.Page(reset ? "me/playlists?limit=50" : nextLists!, false, cancellation.Token);
            if (window.IsDisposed) return;
            filling = true;
            if (reset) { playlists.Items.Clear(); tracks.Items.Clear(); tracksFor = null; nextTracks = null; }
            foreach (var entry in page.Entries) playlists.Items.Add(entry);
            if (reset) playlists.ClearSelected();
            filling = false;
            nextLists = page.Next;
            status.Text = $"[*] {playlists.Items.Count} PLAYLISTS LOADED // SELECT ONE TO VIEW TRACKS";
        }
        async Task LoadTracks(SpotifyEntry playlist, bool reset, int generation)
        {
            var page = await spotify.Page(reset ? $"playlists/{Uri.EscapeDataString(playlist.Id)}/items?limit=50" : nextTracks!, true, cancellation.Token);
            if (window.IsDisposed || generation != selectionGeneration) return;
            if (reset) tracks.Items.Clear();
            foreach (var entry in page.Entries) tracks.Items.Add(entry);
            nextTracks = page.Next; tracksFor = playlist.Id;
            status.Text = $"[*] {tracks.Items.Count} TRACKS LOADED // {playlist.Name}";
        }
        async Task Refresh()
        {
            var available = await spotify.Devices(cancellation.Token);
            if (window.IsDisposed) return;
            filling = true;
            devices.Items.Clear(); devices.Items.Add(new SpotifyEntry("", "ACTIVE SPOTIFY DEVICE", ""));
            foreach (var entry in available) devices.Items.Add(entry);
            devices.SelectedIndex = Enumerable.Range(0, devices.Items.Count).FirstOrDefault(i => ((SpotifyEntry)devices.Items[i]!).Id == settings.SpotifyDeviceId);
            if (devices.SelectedIndex == 0 && settings.SpotifyDeviceId != "") { settings.SpotifyDeviceId = ""; Save(); }
            filling = false;
            await LoadPlaylists(true);
        }
        devices.SelectedIndexChanged += (_, _) =>
        { if (!filling && devices.SelectedItem is SpotifyEntry device) { settings.SpotifyDeviceId = device.Id; Save(); } };
        playlists.SelectedIndexChanged += async (_, _) =>
        {
            if (filling || playlists.SelectedItem is not SpotifyEntry playlist) return;
            selectionGeneration++;
            tracks.Items.Clear(); tracksFor = null; nextTracks = null;
            int generation = selectionGeneration;
            // Disable selection during the request so a new choice cannot be silently discarded.
            playlists.Enabled = false;
            await Run(() => LoadTracks(playlist, true, generation));
            if (!window.IsDisposed) playlists.Enabled = true;
        };
        tracks.SelectedIndexChanged += (_, _) => { if (!busy) playTrack.Enabled = tracks.SelectedItem != null; };
        refresh.Click += async (_, _) => await Run(Refresh);
        morePlaylists.Click += async (_, _) => { if (nextLists != null) await Run(() => LoadPlaylists(false)); };
        moreTracks.Click += async (_, _) => { if (nextTracks != null && playlists.SelectedItem is SpotifyEntry p && tracksFor == p.Id) await Run(() => LoadTracks(p, false, selectionGeneration)); };
        async Task Play(string uri)
        {
            await spotify.Control("play", settings.SpotifyDeviceId, uri, cancellation.Token);
            nextSpotifyPoll = 0; selectedApp = SpotifySource;
            if (!window.IsDisposed) status.Text = "[*] PLAY REQUEST ACCEPTED // CHECKING PLAYBACK";
            await Poll();
        }
        playList.Click += async (_, _) => { if (playlists.SelectedItem is SpotifyEntry p) await Run(() => Play(p.Uri)); };
        playTrack.Click += async (_, _) => { if (tracks.SelectedItem is SpotifyEntry t) await Run(() => Play(t.Uri)); };
        window.Controls.Add(new Label { Text = "PLAYBACK DEVICE", Left = 16, Top = 50, Width = 476, Height = 22 });
        window.Controls.Add(new Label { Text = "[ PLAYLISTS ]", Left = 16, Top = 116, Width = 280, Height = 22 });
        window.Controls.Add(new Label { Text = "[ TRACKS ]", Left = 312, Top = 116, Width = 432, Height = 22 });
        window.Controls.AddRange([devices, refresh, playlists, tracks, morePlaylists, playList, moreTracks, playTrack, status]);
        VasrTheme.Apply(window);
        VasrTheme.Header(window, "SPOTIFY // LIBRARY");
        status.ForeColor = VasrTheme.Green;
        status.BackColor = VasrTheme.Surface; status.Padding = new Padding(6);
        window.Shown += async (_, _) =>
        {
            int dark = 1; Native.DwmSetWindowAttribute(window.Handle, 20, ref dark, sizeof(int));
            if (designPreview)
            {
                filling = true;
                devices.Items.Add(new SpotifyEntry("", "THIS COMPUTER // DEMO", "")); devices.SelectedIndex = 0;
                playlists.Items.Add(new SpotifyEntry("demo", "NIGHT DRIVE", "spotify:playlist:demo"));
                playlists.Items.Add(new SpotifyEntry("demo2", "FOCUS SESSION", "spotify:playlist:demo2"));
                tracks.Items.Add(new SpotifyEntry("one", "Midnight Drive — Demo Artist", "spotify:track:one"));
                tracks.Items.Add(new SpotifyEntry("two", "City Lights — Demo Artist", "spotify:track:two"));
                status.Text = "[*] DESIGN PREVIEW // DEMO DATA\nSelect a playlist, choose a track, select playback device.";
                filling = false;
            }
            else await Run(Refresh);
        };
        window.Show();
    }
}
