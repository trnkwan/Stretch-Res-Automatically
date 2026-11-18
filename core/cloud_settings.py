"""Google Drive app-data backups. OAuth tokens stay in memory."""
import base64
import hashlib
import json
import re
import secrets
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import Request, urlopen

DRIVE = "https://www.googleapis.com/drive/v3/files"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"


def portable_settings(config):
    settings = {}
    for key in ("MATCH_RES", "LOBBY_RES", "NATIVE_DESKTOP"):
        value = config.get(key)
        if isinstance(value, str) and re.fullmatch(r"[1-9]\d{2,4}x[1-9]\d{2,4}(?: \(native\))?", value):
            settings[key] = value
    for key in ("hotkey", "console_hotkey"):
        value = config.get(key)
        if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9 +_\x60-]{1,48}", value):
            settings[key] = value
    theme = config.get("appearance")
    if isinstance(theme, dict):
        appearance = {}
        for key in ("background", "accent"):
            value = theme.get(key)
            if isinstance(value, str) and re.fullmatch(r"#[a-fA-F0-9]{6}", value):
                appearance[key] = value
        if theme.get("mode") in ("Light", "Dark"):
            appearance["mode"] = theme["mode"]
        for key, minimum in (("opacity", 75), ("panel_opacity", 0)):
            value = theme.get(key)
            if type(value) is int and minimum <= value <= 100:
                appearance[key] = value
        auto_clear = theme.get("cli_auto_clear")
        if type(auto_clear) is int and auto_clear in (0, 10, 15):
            appearance["cli_auto_clear"] = auto_clear
        if appearance:
            settings["appearance"] = appearance
    return settings


def request(url, *, token=None, data=None, content_type=None):
    headers = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if content_type:
        headers["Content-Type"] = content_type
    try:
        with urlopen(Request(url, data=data, headers=headers), timeout=15) as response:
            return json.loads(response.read(256 * 1024 + 1))
    except HTTPError as exc:
        raise OSError(f"Google returned HTTP {exc.code}.") from None


def sign_in(client):
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    result = {}

    class Callback(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path)
            query = parse_qs(path.query)
            valid = path.path == "/callback" and query.get("state") == [state]
            if valid:
                result.update(query)
            self.send_response(200 if valid else 400)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Return to VASR." if valid else b"Invalid callback.")

        def log_message(self, *_args):
            pass

    with HTTPServer(("127.0.0.1", 0), Callback) as server:
        server.timeout = 1
        redirect = f"http://127.0.0.1:{server.server_port}/callback"
        query = urlencode({
            "client_id": client["client_id"], "redirect_uri": redirect,
            "response_type": "code", "scope": "https://www.googleapis.com/auth/drive.appdata",
            "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
            "prompt": "select_account",
        })
        if not webbrowser.open("https://accounts.google.com/o/oauth2/v2/auth?" + query):
            raise OSError("Could not open the browser.")
        deadline = time.monotonic() + 120
        while not result and time.monotonic() < deadline:
            server.handle_request()
    if not result.get("code"):
        raise OSError("Google sign-in cancelled or timed out.")
    form = urlencode({
        "client_id": client["client_id"], "client_secret": client["client_secret"],
        "code": result["code"][0], "code_verifier": verifier,
        "grant_type": "authorization_code", "redirect_uri": redirect,
    }).encode()
    return request("https://oauth2.googleapis.com/token", data=form,
                   content_type="application/x-www-form-urlencoded")["access_token"]


def save_backup(token, config):
    boundary = secrets.token_hex(16)
    parts = [
        {"name": "vasr-settings.json", "parents": ["appDataFolder"]},
        {"version": 1, "settings": portable_settings(config)},
    ]
    body = "".join(f"--{boundary}\r\nContent-Type: application/json\r\n\r\n"
                   f"{json.dumps(part)}\r\n" for part in parts)
    return request(UPLOAD + "?uploadType=multipart&fields=id", token=token,
                   data=(body + f"--{boundary}--\r\n").encode(),
                   content_type=f"multipart/related; boundary={boundary}")["id"]


def list_backups(token):
    query = urlencode({"spaces": "appDataFolder", "q": "name = 'vasr-settings.json' and trashed = false",
                       "fields": "files(id,createdTime)", "orderBy": "createdTime desc", "pageSize": 100})
    return request(DRIVE + "?" + query, token=token)["files"]


def load_backup(token, file_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", file_id):
        raise ValueError("Invalid backup ID.")
    document = request(f"{DRIVE}/{file_id}?alt=media", token=token)
    if document.get("version") != 1 or not isinstance(document.get("settings"), dict):
        raise ValueError("Unsupported settings backup.")
    return portable_settings(document["settings"])
