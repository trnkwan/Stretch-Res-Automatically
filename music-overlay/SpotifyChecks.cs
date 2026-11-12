using System.Net;
using System.Net.Http.Headers;
using System.Net.Sockets;
using System.Text;
using System.Text.Json;

namespace MusicOverlay;

static class SpotifyChecks
{
    sealed class FakeHttp(Func<HttpRequestMessage, Task<HttpResponseMessage>> handler) : HttpMessageHandler
    { protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken ct) => handler(request); }
    public static async Task Run()
    {
        int checks = 0;
        void Assert(bool value, string reason) { if (!value) throw new Exception(reason); checks++; }
        async Task Reject(Func<Task> action, string reason)
        { try { await action(); } catch (Exception ex) when (ex is InvalidOperationException or InvalidDataException or ArgumentException) { checks++; return; } throw new Exception(reason); }
        string clientId = new('a', 32);
        string state = new('s', 43);
        Assert(SpotifyAuth.Challenge("dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk") == "E9Melhoa2OwvFrEMTJguCHaoeK1t8URWbuGJSstw-cM", "RFC 7636 PKCE challenge");
        Assert(SpotifyAuth.RandomText().Length == 43 && SpotifyAuth.ValidClientId(clientId) && !SpotifyAuth.ValidClientId("secret"), "Verifier and Client ID validation");
        Assert(SpotifyAuth.CallbackCode($"/callback?state={state}&code=accepted", state) == "accepted", "Valid callback");
        foreach (string callbackPath in new[] { "/wrong?state=" + state + "&code=bad", "/callback?state=wrong&code=bad", "/callback?state=" + state + "&state=wrong&code=bad", "https://evil.test/callback?code=bad", "/callback?code=bad" }) Assert(SpotifyAuth.CallbackCode(callbackPath, state) == null, "Reject invalid OAuth callback");
        bool denied = false;
        try { SpotifyAuth.CallbackCode($"/callback?state={state}&error=access_denied", state); } catch (OperationCanceledException) { denied = true; }
        Assert(denied, "User denial cancels auth");
        Assert(SpotifyApi.ValidApiUri(new Uri("https://api.spotify.com/v1/me/player")), "Allow official API URL");
        foreach (string url in new[] { "http://api.spotify.com/v1/me", "https://api.spotify.com.evil.test/v1/me", "https://evil.test/v1/me", "https://api.spotify.com/other", "https://user@api.spotify.com/v1/me" }) Assert(!SpotifyApi.ValidApiUri(new Uri(url)), "Reject API URL outside trust boundary");
        var listener = new TcpListener(IPAddress.Loopback, 0);
        listener.Start();
        try
        {
            int port = ((IPEndPoint)listener.LocalEndpoint).Port;
            using var cancellation = new CancellationTokenSource(TimeSpan.FromSeconds(8));
            var receiving = SpotifyAuth.ReceiveCode(listener, state, cancellation.Token);
            async Task<string> Request(string target)
            {
                using var client = new TcpClient();
                await client.ConnectAsync(IPAddress.Loopback, port, cancellation.Token);
                using var stream = client.GetStream();
                await stream.WriteAsync(Encoding.ASCII.GetBytes($"GET {target} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\n\r\n"), cancellation.Token);
                byte[] buffer = new byte[2048];
                int n = await stream.ReadAsync(buffer, cancellation.Token);
                return Encoding.UTF8.GetString(buffer, 0, n);
            }
            Assert((await Request("/callback?state=wrong&code=bad")).StartsWith("HTTP/1.1 400"), "Loopback rejects invalid state");
            Assert((await Request($"/callback?state={state}&code=loopback-test")).StartsWith("HTTP/1.1 200"), "Loopback accepts valid state");
            Assert(await receiving == "loopback-test", "Loopback delivers the authorization code");
        }
        finally { listener.Stop(); }
        Assert(SpotifyApi.ParsePlayback(null) == null, "204/empty playback");
        using (var json = JsonDocument.Parse("""{"item":{"name":"Test","duration_ms":1000,"artists":[{"name":"Artist"}],"album":{"images":[{"url":"https://i.scdn.co/image/test"}]}},"progress_ms":null,"is_playing":false,"device":{"name":"This computer","is_restricted":false}}"""))
        {
            var playback = SpotifyApi.ParsePlayback(json.RootElement)!;
            Assert(playback.Title == "Test" && playback.Artist == "Artist" && playback.Position == 0 && playback.Duration == 1000 && !playback.Playing, "Playback handles null progress and parses metadata");
        }
        string directory = Path.Combine(AppContext.BaseDirectory, "spotify-check-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(directory);
        string path = Path.Combine(directory, "auth.bin");
        var tokens = new SpotifyTokens(clientId, "fake-access-token", "fake-refresh-token", DateTimeOffset.UtcNow.AddHours(1));
        HttpResponseMessage Json(string content, HttpStatusCode code = HttpStatusCode.OK) => new(code) { Content = new StringContent(content, Encoding.UTF8, "application/json") };
        try
        {
            SpotifyVault.Save(path, tokens);
            Assert(SpotifyVault.Load(path) == tokens, "DPAPI token round trip");
            Assert(!Encoding.UTF8.GetString(File.ReadAllBytes(path)).Contains("fake-refresh-token"), "Refresh token never stored as plaintext");
            int calls = 0;
            using (var api = new SpotifyApi(new HttpClient(new FakeHttp(request =>
            {
                calls++;
                Assert(request.Headers.Authorization?.Parameter == "fake-access-token", "API uses bearer auth");
                return Task.FromResult(Json("""{"items":[{"id":"one","name":"My playlist","uri":"spotify:playlist:one"}],"next":"https://api.spotify.com/v1/me/playlists?offset=50"}"""));
            })), path))
            {
                var page = await api.Page("me/playlists?limit=50", false);
                Assert(page.Entries.Single().Id == "one" && page.Next!.Contains("offset=50"), "Playlist pagination");
                await Reject(() => api.Page("https://evil.test/steal-token", false), "Do not send credentials outside Spotify");
                Assert(calls == 1, "Invalid pagination target never reaches HTTP");
            }
            using (var api = new SpotifyApi(new HttpClient(new FakeHttp(_ => Task.FromResult(Json("""{"items":[{"item":null},{"item":{"id":"track1","name":"Track","uri":"spotify:track:track1","artists":[]}}],"next":null}""")))), path))
                Assert((await api.Page("playlists/one/items?limit=50", true)).Entries.Single().Id == "track1", "2026 item field and unavailable tracks");
            int refreshes = 0, gets = 0;
            using (var api = new SpotifyApi(new HttpClient(new FakeHttp(async request =>
            {
                if (request.RequestUri!.Host == "accounts.spotify.com")
                {
                    refreshes++;
                    string body = await request.Content!.ReadAsStringAsync();
                    Assert(body.Contains("grant_type=refresh_token") && !body.Contains("client_secret"), "Refresh uses PKCE client without secret");
                    return Json("""{"access_token":"renewed","expires_in":3600}""");
                }
                gets++;
                return gets == 1 ? Json("{}", HttpStatusCode.Unauthorized) : new HttpResponseMessage(HttpStatusCode.NoContent);
            })), path))
            {
                Assert(await api.Playback() == null && refreshes == 1 && gets == 2, "401 refreshes once then retries");
                Assert(SpotifyVault.Load(path)!.RefreshToken == "fake-refresh-token", "Preserve refresh token when response omits it");
            }
            SpotifyVault.Save(path, tokens);
            int limitedCalls = 0;
            using (var api = new SpotifyApi(new HttpClient(new FakeHttp(_ =>
            {
                limitedCalls++;
                var response = new HttpResponseMessage((HttpStatusCode)429);
                response.Headers.RetryAfter = new RetryConditionHeaderValue(TimeSpan.FromSeconds(60));
                return Task.FromResult(response);
            })), path))
            {
                await Reject(() => api.Playback(), "429 must report backoff");
                await Reject(() => api.Playback(), "Backoff must suppress retries");
                Assert(limitedCalls == 1, "Honor Retry-After");
            }
            string sent = "";
            using (var api = new SpotifyApi(new HttpClient(new FakeHttp(async request =>
            { sent = request.Method + " " + request.RequestUri!.PathAndQuery + " " + (request.Content == null ? "" : await request.Content.ReadAsStringAsync()); return new(HttpStatusCode.NoContent); })), path))
            {
                await api.Control("play", "test-device", "spotify:track:track1");
                Assert(sent.Contains("PUT /v1/me/player/play?device_id=test-device") && sent.Contains("spotify:track:track1"), "Track play routes to selected device");
                await Reject(() => api.Control("play", "", "https://evil.test"), "Reject non-Spotify playback URI");
                await Reject(() => api.AdjustVolume(5), "Missing active device refuses volume mutation");
                await api.Disconnect();
                Assert(!api.Connected && !File.Exists(path), "Disconnect removes local credentials");
            }
            SpotifyVault.Save(path, tokens);
            using (var api = new SpotifyApi(new HttpClient(new FakeHttp(request =>
            {
                if (request.Method == HttpMethod.Get) return Task.FromResult(Json("{\"device\":{\"id\":\"active-device\",\"supports_volume\":true,\"volume_percent\":98}}"));
                sent = request.Method + " " + request.RequestUri!.PathAndQuery;
                return Task.FromResult(new HttpResponseMessage(HttpStatusCode.NoContent));
            })), path))
            {
                Assert(await api.AdjustVolume(5) == 100, "Spotify volume clamps to 100");
                Assert(sent.Contains("PUT /v1/me/player/volume?volume_percent=100&device_id=active-device"), "Volume targets playback device only");
            }
        }
        finally { Directory.Delete(directory, true); }
        File.WriteAllText(Path.Combine(AppContext.BaseDirectory, "spotify-test.txt"), $"PASS: {checks} Spotify checks; mock HTTP only, loopback callback and Windows DPAPI verified; no live Spotify account used\n");
    }
}
