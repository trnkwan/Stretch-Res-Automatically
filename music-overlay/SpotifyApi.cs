using System.Diagnostics;
using System.Net;
using System.Net.Http.Headers;
using System.Net.Http.Json;
using System.Net.Sockets;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace MusicOverlay;

sealed record SpotifyTokens(string ClientId, string AccessToken, string RefreshToken, DateTimeOffset ExpiresAt);
sealed record SpotifyEntry(string Id, string Name, string Uri)
{ public override string ToString() => Name; }
sealed record SpotifyPlayback(string Title, string Artist, string ImageUrl, int Position, int Duration, bool Playing, string Device, bool Restricted);

static class SpotifyAuth
{
    public const string Redirect = "http://127.0.0.1:43821/callback";
    public const string Scopes = "user-read-playback-state user-modify-playback-state playlist-read-private playlist-read-collaborative";
    public static bool ValidClientId(string value) => Regex.IsMatch(value, "\\A[0-9a-fA-F]{32}\\z");
    public static string RandomText() => Convert.ToBase64String(RandomNumberGenerator.GetBytes(32)).TrimEnd('=').Replace('+', '-').Replace('/', '_');
    public static string Challenge(string verifier) => Convert.ToBase64String(SHA256.HashData(Encoding.ASCII.GetBytes(verifier))).TrimEnd('=').Replace('+', '-').Replace('/', '_');
    public static string Encode(IEnumerable<KeyValuePair<string, string>> values) => string.Join("&", values.Select(p => Uri.EscapeDataString(p.Key) + "=" + Uri.EscapeDataString(p.Value)));
    public static string AuthorizationUrl(string clientId, string state, string verifier)
        => "https://accounts.spotify.com/authorize?" + Encode(new Dictionary<string, string>
        { ["client_id"] = clientId, ["response_type"] = "code", ["redirect_uri"] = Redirect, ["scope"] = Scopes, ["state"] = state, ["code_challenge_method"] = "S256", ["code_challenge"] = Challenge(verifier) });
    public static string? CallbackCode(string target, string expectedState)
    {
        if (expectedState.Length < 32) return null;
        if (!target.StartsWith('/') || target.StartsWith("//") || !Uri.TryCreate(new Uri(Redirect), target, out var uri) || uri.AbsolutePath != "/callback") return null;
        var query = new Dictionary<string, string>();
        foreach (var part in uri.Query.TrimStart('?').Split('&', StringSplitOptions.RemoveEmptyEntries))
        {
            var pair = part.Split('=', 2);
            var key = Uri.UnescapeDataString(pair[0].Replace('+', ' '));
            var value = pair.Length == 2 ? Uri.UnescapeDataString(pair[1].Replace('+', ' ')) : "";
            if (!query.TryAdd(key, value)) return null;
        }
        if (!query.TryGetValue("state", out var state) || !CryptographicOperations.FixedTimeEquals(Encoding.UTF8.GetBytes(state), Encoding.UTF8.GetBytes(expectedState))) return null;
        if (query.ContainsKey("error")) throw new OperationCanceledException("Spotify authorization was declined. You can connect again.");
        return query.TryGetValue("code", out var code) && code.Length > 0 ? code : null;
    }
    public static async Task<string> ReceiveCode(TcpListener listener, string state, CancellationToken cancellation)
    {
        while (true)
        {
            using var client = await listener.AcceptTcpClientAsync(cancellation);
            using var deadline = CancellationTokenSource.CreateLinkedTokenSource(cancellation);
            deadline.CancelAfter(TimeSpan.FromSeconds(3));
            using var stream = client.GetStream();
            var header = new List<byte>();
            var chunk = new byte[1];
            try
            {
                while (header.Count < 8192 && await stream.ReadAsync(chunk, deadline.Token) == 1)
                {
                    header.Add(chunk[0]);
                    if (header.Count >= 4 && header[^4] == 13 && header[^3] == 10 && header[^2] == 13 && header[^1] == 10) break;
                }
                string request = Encoding.ASCII.GetString(header.ToArray());
                string[] first = request.Split("\r\n")[0].Split(' ');
                string? code = header.Count < 8192 && request.EndsWith("\r\n\r\n") && first.Length == 3 && first[0] == "GET" ? CallbackCode(first[1], state) : null;
                string body = code == null ? "Invalid callback. Return to Spotify login." : "Authorization received. Return to VASR to finish connecting.";
                byte[] response = Encoding.UTF8.GetBytes($"HTTP/1.1 {(code == null ? "400 Bad Request" : "200 OK")}\r\nContent-Type: text/plain; charset=utf-8\r\nCache-Control: no-store\r\nContent-Security-Policy: default-src 'none'\r\nConnection: close\r\nContent-Length: {Encoding.UTF8.GetByteCount(body)}\r\n\r\n{body}");
                await stream.WriteAsync(response, deadline.Token);
                if (code != null) return code;
            }
            catch (OperationCanceledException) when (!cancellation.IsCancellationRequested && deadline.IsCancellationRequested) { }
            catch (IOException) { }
        }
    }
}

static class SpotifyVault
{
    public static string FilePath => Path.Combine(Path.GetDirectoryName(Preferences.FilePath)!, "spotify-auth.bin");
    public static SpotifyTokens? Load(string path)
    {
        if (!File.Exists(path)) return null;
        byte[] clear = ProtectedData.Unprotect(File.ReadAllBytes(path), null, DataProtectionScope.CurrentUser);
        try
        {
            var tokens = JsonSerializer.Deserialize<SpotifyTokens>(clear);
            if (tokens == null || !SpotifyAuth.ValidClientId(tokens.ClientId) || string.IsNullOrEmpty(tokens.RefreshToken)) throw new InvalidDataException("Invalid Spotify authorization data");
            return tokens;
        }
        finally { CryptographicOperations.ZeroMemory(clear); }
    }
    public static void Save(string path, SpotifyTokens tokens)
    {
        byte[] clear = JsonSerializer.SerializeToUtf8Bytes(tokens);
        try
        {
            byte[] encrypted = ProtectedData.Protect(clear, null, DataProtectionScope.CurrentUser);
            Directory.CreateDirectory(Path.GetDirectoryName(path)!);
            string temp = path + ".tmp";
            File.WriteAllBytes(temp, encrypted);
            File.Move(temp, path, true);
        }
        finally { CryptographicOperations.ZeroMemory(clear); }
    }
}

sealed class SpotifyApi : IDisposable
{
    readonly HttpClient http;
    readonly string tokenFile;
    readonly SemaphoreSlim gate = new(1);
    readonly CancellationTokenSource lifetime = new();
    SpotifyTokens? tokens;
    bool reconnectRequired;
    DateTimeOffset limitedUntil;
    public string LoadError { get; private set; } = "";
    public bool Connected => tokens != null && !reconnectRequired;
    public string ClientId => tokens?.ClientId ?? "";
    public SpotifyApi(HttpClient? client = null, string? path = null)
    {
        http = client ?? new HttpClient(new HttpClientHandler { AllowAutoRedirect = false }) { Timeout = TimeSpan.FromSeconds(12) };
        tokenFile = path ?? SpotifyVault.FilePath;
        try { tokens = SpotifyVault.Load(tokenFile); }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException or CryptographicException or JsonException)
        { LoadError = "Saved Spotify authorization cannot be read. Connect again or disconnect to remove it."; }
    }
    public async Task Connect(string clientId, CancellationToken cancellation)
    {
        if (!SpotifyAuth.ValidClientId(clientId)) throw new ArgumentException("Client ID must contain 32 hexadecimal characters. Do not enter a Client Secret.");
        using var timeout = CancellationTokenSource.CreateLinkedTokenSource(cancellation, lifetime.Token);
        timeout.CancelAfter(TimeSpan.FromMinutes(2));
        string verifier = SpotifyAuth.RandomText(), state = SpotifyAuth.RandomText();
        var listener = new TcpListener(IPAddress.Loopback, 43821);
        try
        {
            try { listener.Start(); }
            catch (SocketException ex) { throw new InvalidOperationException("Cannot open Spotify login callback on port 43821. Close other login attempts and retry.", ex); }
            Process.Start(new ProcessStartInfo(SpotifyAuth.AuthorizationUrl(clientId, state, verifier)) { UseShellExecute = true });
            string code = await SpotifyAuth.ReceiveCode(listener, state, timeout.Token);
            await gate.WaitAsync(timeout.Token);
            try
            {
                var result = await Exchange(new Dictionary<string, string>
                { ["grant_type"] = "authorization_code", ["code"] = code, ["redirect_uri"] = SpotifyAuth.Redirect, ["client_id"] = clientId, ["code_verifier"] = verifier }, clientId, "", timeout.Token);
                timeout.Token.ThrowIfCancellationRequested();
                SpotifyVault.Save(tokenFile, result);
                tokens = result; reconnectRequired = false; LoadError = "";
            }
            finally { gate.Release(); }
        }
        finally { listener.Stop(); }
    }
    public async Task Disconnect()
    {
        await gate.WaitAsync(lifetime.Token);
        try { File.Delete(tokenFile); tokens = null; reconnectRequired = false; LoadError = ""; }
        finally { gate.Release(); }
    }
    async Task<SpotifyTokens> Exchange(Dictionary<string, string> data, string clientId, string oldRefresh, CancellationToken cancellation)
    {
        using var response = await http.PostAsync("https://accounts.spotify.com/api/token", new FormUrlEncodedContent(data), cancellation);
        CheckRateLimit(response);
        if (!response.IsSuccessStatusCode)
        {
            if ((int)response.StatusCode is 400 or 401) reconnectRequired = true;
            throw new InvalidOperationException($"Spotify authorization failed ({(int)response.StatusCode}). Check Client ID, redirect URI and reconnect.");
        }
        using var json = JsonDocument.Parse(await response.Content.ReadAsStringAsync(cancellation));
        var root = json.RootElement;
        string access = Text(root, "access_token"), refresh = Text(root, "refresh_token");
        if (string.IsNullOrEmpty(refresh)) refresh = oldRefresh;
        if (string.IsNullOrEmpty(access) || string.IsNullOrEmpty(refresh)) throw new InvalidDataException("Spotify returned incomplete authorization data. Reconnect.");
        int seconds = root.TryGetProperty("expires_in", out var expiry) && expiry.TryGetInt32(out int number) ? number : 3600;
        return new(clientId, access, refresh, DateTimeOffset.UtcNow.AddSeconds(Math.Max(60, seconds)));
    }
    async Task Renew(CancellationToken cancellation)
    {
        var previous = tokens ?? throw new InvalidOperationException("Connect Spotify first.");
        var updated = await Exchange(new Dictionary<string, string>
        { ["grant_type"] = "refresh_token", ["refresh_token"] = previous.RefreshToken, ["client_id"] = previous.ClientId }, previous.ClientId, previous.RefreshToken, cancellation);
        SpotifyVault.Save(tokenFile, updated);
        tokens = updated;
    }
    public static bool ValidApiUri(Uri uri) => uri.Scheme == "https" && uri.Host == "api.spotify.com" && uri.IsDefaultPort && uri.UserInfo == "" && uri.AbsolutePath.StartsWith("/v1/", StringComparison.Ordinal);
    void CheckRateLimit(HttpResponseMessage response)
    {
        if ((int)response.StatusCode != 429) return;
        var wait = response.Headers.RetryAfter?.Delta ?? (response.Headers.RetryAfter?.Date - DateTimeOffset.UtcNow) ?? TimeSpan.FromSeconds(30);
        limitedUntil = DateTimeOffset.UtcNow.AddSeconds(Math.Clamp(wait.TotalSeconds, 1, 86400));
        throw new InvalidOperationException($"Spotify rate limit: retry after {Math.Ceiling(wait.TotalSeconds)} seconds.");
    }
    async Task<JsonElement?> Send(HttpMethod method, string path, object? body = null, CancellationToken cancellation = default)
    {
        var uri = Uri.TryCreate(path, UriKind.Absolute, out var absolute) ? absolute : new Uri("https://api.spotify.com/v1/" + path);
        if (!ValidApiUri(uri)) throw new InvalidOperationException("Rejected unexpected Spotify API URL.");
        using var linked = CancellationTokenSource.CreateLinkedTokenSource(cancellation, lifetime.Token);
        var ct = linked.Token;
        await gate.WaitAsync(ct);
        try
        {
            if (!Connected) throw new InvalidOperationException("Connect Spotify to use its API.");
            if (DateTimeOffset.UtcNow < limitedUntil) throw new InvalidOperationException($"Spotify rate limit: wait {Math.Ceiling((limitedUntil - DateTimeOffset.UtcNow).TotalSeconds)} seconds.");
            if (tokens!.ExpiresAt <= DateTimeOffset.UtcNow.AddSeconds(30)) await Renew(ct);
            for (int attempt = 0; attempt < 2; attempt++)
            {
                using var request = new HttpRequestMessage(method, uri);
                request.Headers.Authorization = new AuthenticationHeaderValue("Bearer", tokens!.AccessToken);
                if (body != null) request.Content = JsonContent.Create(body);
                using var response = await http.SendAsync(request, ct);
                if (response.StatusCode == HttpStatusCode.Unauthorized && attempt == 0) { await Renew(ct); continue; }
                if (response.StatusCode == HttpStatusCode.Unauthorized) { reconnectRequired = true; throw new InvalidOperationException("Spotify authorization expired. Reconnect."); }
                CheckRateLimit(response);
                if (response.StatusCode == HttpStatusCode.Forbidden) throw new InvalidOperationException("Spotify denied access (403). Check Premium, app Users & Access, and reconnect to grant the required permissions.");
                if (response.StatusCode == HttpStatusCode.NotFound) throw new InvalidOperationException("Spotify resource/device unavailable (404). Open Spotify, play once and select an available device.");
                if (!response.IsSuccessStatusCode) throw new InvalidOperationException($"Spotify API failed ({(int)response.StatusCode}). Try again or reconnect.");
                if (response.StatusCode == HttpStatusCode.NoContent) return null;
                string content = await response.Content.ReadAsStringAsync(ct);
                if (string.IsNullOrWhiteSpace(content)) return null;
                using var json = JsonDocument.Parse(content);
                return json.RootElement.Clone();
            }
            throw new InvalidOperationException("Spotify session expired. Reconnect.");
        }
        finally { gate.Release(); }
    }
    public static string Text(JsonElement root, string name) => root.ValueKind == JsonValueKind.Object && root.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.String ? value.GetString() ?? "" : "";
    public static SpotifyPlayback? ParsePlayback(JsonElement? json)
    {
        if (json is not JsonElement root || !root.TryGetProperty("item", out var item) || item.ValueKind != JsonValueKind.Object) return null;
        string title = Text(item, "name"), artist = "", image = "", device = "";
        if (item.TryGetProperty("artists", out var artists) && artists.ValueKind == JsonValueKind.Array) artist = string.Join(", ", artists.EnumerateArray().Select(a => Text(a, "name")));
        JsonElement album = item.TryGetProperty("album", out var a) ? a : item;
        if (album.TryGetProperty("images", out var images) && images.ValueKind == JsonValueKind.Array) image = images.EnumerateArray().Select(i => Text(i, "url")).FirstOrDefault(u => !string.IsNullOrEmpty(u)) ?? "";
        bool restricted = false;
        if (root.TryGetProperty("device", out var d) && d.ValueKind == JsonValueKind.Object) { device = Text(d, "name"); restricted = d.TryGetProperty("is_restricted", out var r) && r.ValueKind == JsonValueKind.True; }
        int Number(JsonElement obj, string field) => obj.TryGetProperty(field, out var value) && value.ValueKind == JsonValueKind.Number && value.TryGetInt32(out int n) ? n : 0;
        return new(title, artist, image, Number(root, "progress_ms"), Number(item, "duration_ms"), root.TryGetProperty("is_playing", out var playing) && playing.ValueKind == JsonValueKind.True, device, restricted);
    }
    public async Task<SpotifyPlayback?> Playback(CancellationToken ct = default) => ParsePlayback(await Send(HttpMethod.Get, "me/player", cancellation: ct));
    public async Task<(List<SpotifyEntry> Entries, string? Next)> Page(string path, bool tracks, CancellationToken ct = default)
    {
        var json = await Send(HttpMethod.Get, path, cancellation: ct);
        var result = new List<SpotifyEntry>();
        if (json is not JsonElement root) return (result, null);
        if (!root.TryGetProperty("items", out var items) || items.ValueKind != JsonValueKind.Array)
            throw new InvalidDataException(tracks ? "Spotify did not expose playlist contents. Dev Mode permits tracks only for playlists you own or collaborate on." : "Spotify returned an incomplete playlist response.");
        if (items.ValueKind == JsonValueKind.Array)
            foreach (var wrapper in items.EnumerateArray())
            {
                if (wrapper.ValueKind != JsonValueKind.Object) continue;
                var item = wrapper;
                if (tracks)
                {
                    if (wrapper.TryGetProperty("item", out var current)) item = current;
                    else if (wrapper.TryGetProperty("track", out var legacy)) item = legacy;
                    else continue;
                }
                if (item.ValueKind != JsonValueKind.Object) continue;
                string uri = Text(item, "uri"), name = Text(item, "name"), id = Text(item, "id");
                if (tracks && !uri.StartsWith("spotify:track:", StringComparison.Ordinal)) continue;
                if (tracks && item.TryGetProperty("artists", out var artists) && artists.ValueKind == JsonValueKind.Array) name += " — " + string.Join(", ", artists.EnumerateArray().Select(a => Text(a, "name")));
                if (!string.IsNullOrEmpty(id) && !string.IsNullOrEmpty(uri)) result.Add(new(id, name, uri));
            }
        string next = Text(root, "next");
        if (next != "" && (!Uri.TryCreate(next, UriKind.Absolute, out var nextUri) || !ValidApiUri(nextUri))) throw new InvalidDataException("Rejected unexpected playlist pagination URL.");
        return (result, next == "" ? null : next);
    }
    public async Task<List<SpotifyEntry>> Devices(CancellationToken ct = default)
    {
        var json = await Send(HttpMethod.Get, "me/player/devices", cancellation: ct);
        var result = new List<SpotifyEntry>();
        if (json is JsonElement root && root.TryGetProperty("devices", out var devices))
            foreach (var device in devices.EnumerateArray())
            {
                string id = Text(device, "id");
                bool restricted = device.TryGetProperty("is_restricted", out var r) && r.ValueKind == JsonValueKind.True;
                if (id != "" && !restricted) result.Add(new(id, Text(device, "name"), ""));
            }
        return result;
    }
    public async Task<int> AdjustVolume(int delta, CancellationToken ct = default)
    {
        var json = await Send(HttpMethod.Get, "me/player", cancellation: ct);
        if (json is not JsonElement root || !root.TryGetProperty("device", out var device) ||
            !device.TryGetProperty("supports_volume", out var supported) || supported.ValueKind != JsonValueKind.True ||
            !device.TryGetProperty("volume_percent", out var level) || !level.TryGetInt32(out int current))
            throw new InvalidOperationException("Active Spotify device does not support volume control.");
        if (device.TryGetProperty("is_restricted", out var restricted) && restricted.ValueKind == JsonValueKind.True)
            throw new InvalidOperationException("Spotify device is restricted.");
        string id = Text(device, "id");
        if (id == "") throw new InvalidOperationException("No active Spotify device.");
        int target = Math.Clamp(current + delta, 0, 100);
        await Send(HttpMethod.Put, "me/player/volume?volume_percent=" + target + "&device_id=" + Uri.EscapeDataString(id), cancellation: ct);
        return target;
    }
    public async Task Control(string action, string deviceId, string? uri = null, CancellationToken ct = default)
    {
        if (action is not ("play" or "pause" or "next" or "previous")) throw new ArgumentException("Unknown Spotify command.");
        if (uri != null && !Regex.IsMatch(uri, "\\Aspotify:(track|playlist):[a-zA-Z0-9]+\\z")) throw new ArgumentException("Invalid Spotify playback URI.");
        string path = "me/player/" + action + (deviceId == "" ? "" : "?device_id=" + Uri.EscapeDataString(deviceId));
        object? body = uri == null ? null : uri.StartsWith("spotify:playlist:") ? new { context_uri = uri } : new { uris = new[] { uri } };
        await Send(action is "next" or "previous" ? HttpMethod.Post : HttpMethod.Put, path, body, ct);
    }
    public static async Task<Bitmap?> Artwork(string url, CancellationToken ct)
    {
        if (url == "") return null;
        if (!Uri.TryCreate(url, UriKind.Absolute, out var uri) || uri.Scheme != "https" || !uri.IsDefaultPort || !(uri.Host.EndsWith(".scdn.co", StringComparison.OrdinalIgnoreCase) || uri.Host.EndsWith(".spotifycdn.com", StringComparison.OrdinalIgnoreCase))) throw new InvalidDataException("Rejected unexpected artwork host.");
        using var client = new HttpClient(new HttpClientHandler { AllowAutoRedirect = false }) { Timeout = TimeSpan.FromSeconds(10) };
        using var response = await client.GetAsync(uri, HttpCompletionOption.ResponseHeadersRead, ct);
        response.EnsureSuccessStatusCode();
        if (response.Content.Headers.ContentLength > 8 * 1024 * 1024) throw new InvalidDataException("Artwork is too large.");
        using var source = await response.Content.ReadAsStreamAsync(ct);
        using var memory = new MemoryStream();
        byte[] buffer = new byte[16384];
        int count;
        while ((count = await source.ReadAsync(buffer, ct)) > 0)
        {
            if (memory.Length + count > 8 * 1024 * 1024) throw new InvalidDataException("Artwork is too large.");
            memory.Write(buffer, 0, count);
        }
        memory.Position = 0;
        using var image = Image.FromStream(memory);
        if (image.Width > 8192 || image.Height > 8192) throw new InvalidDataException("Artwork dimensions are too large.");
        return new Bitmap(image);
    }
    public void Dispose() { lifetime.Cancel(); http.Dispose(); lifetime.Dispose(); }
}
