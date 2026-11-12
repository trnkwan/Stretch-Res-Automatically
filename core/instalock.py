"""Opt-in agent selection through the unofficial VALORANT client API."""
import base64
import json
import os
from pathlib import Path
import re
import ssl
import threading
import time
import urllib.error
import urllib.request
from uuid import UUID


# shortcut: catalog snapshot, refresh these IDs when Riot adds playable agents.
AGENTS = {
    "Astra": "41fb69c1-4189-7b37-f117-bcaf1e96f1bf",
    "Breach": "5f8d3a7f-467b-97f3-062c-13acf203c006",
    "Brimstone": "9f0d8ba9-4140-b941-57d3-a7ad57c6b417",
    "Chamber": "22697a3d-45bf-8dd7-4fec-84a9e28c69d7",
    "Clove": "1dbf2edd-4729-0984-3115-daa5eed44993",
    "Cypher": "117ed9e3-49f3-6512-3ccf-0cada7e3823b",
    "Deadlock": "cc8b64c8-4b25-4ff9-6e7f-37b4da43d235",
    "Fade": "dade69b4-4f5a-8528-247b-219e5a1facd6",
    "Gekko": "e370fa57-4757-3604-3648-499e1f642d3f",
    "Harbor": "95b78ed7-4637-86d9-7e41-71ba8c293152",
    "Iso": "0e38b510-41a8-5780-5e8f-568b2a4f2d6c",
    "Jett": "add6443a-41bd-e414-f6ad-e58d267f4e95",
    "KAY/O": "601dbbe7-43ce-be57-2a40-4abd24953621",
    "Killjoy": "1e58de9c-4950-5125-93e9-a0aee9f98746",
    "Miks": "7c8a4701-4de6-9355-b254-e09bc2a34b72",
    "Neon": "bb2a4828-46eb-8cd1-e765-15848195d751",
    "Omen": "8e253930-4c05-31dd-1b6c-968525494517",
    "Phoenix": "eb93336a-449b-9c1b-0a54-a891f7921d69",
    "Raze": "f94c3b30-42be-e959-889c-5aa313dba261",
    "Reyna": "a3bfb853-43b2-7238-a4f1-ad90e9e46bcc",
    "Sage": "569fdd95-4d10-43ab-ca70-79becc718b46",
    "Skye": "6f2a04ca-43e0-be17-7f36-b3908627744d",
    "Sova": "320b2a48-4d9b-a075-30f1-1f93a9b638fa",
    "Tejo": "b444168c-4e35-8076-db47-ef9bf368f384",
    "Veto": "92eeef5d-43b5-1d4a-8d03-b3927a09034b",
    "Viper": "707eab51-4836-f488-046a-cda6bf494859",
    "Vyse": "efba5359-4016-a1e5-7626-b1ae76895940",
    "Waylay": "df1cb487-4902-002e-5c17-d28e83e78588",
    "Yoru": "7f94d92c-4234-0a36-9646-3a87eb8b5c89",
}
FREE_AGENTS = {AGENTS[name] for name in ("Brimstone", "Jett", "Phoenix", "Sage", "Sova")}
AGENT_ITEM_TYPE = "01bb38e1-da47-4e6a-9b3d-945fe4655707"
PLATFORM = base64.b64encode(json.dumps({
    "platformType": "PC", "platformOS": "Windows",
    "platformOSVersion": "10.0.19042.1.256.64bit", "platformChipset": "Unknown",
}).encode()).decode()


class ClientError(Exception):
    """A public, credential-free diagnostic."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class RiotClient:
    def __init__(self):
        self.root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData/Local"))
        # The self-signed certificate exception applies ONLY to loopback requests.
        self.local = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), NoRedirect(),
            urllib.request.HTTPSHandler(context=ssl._create_unverified_context()))
        self.remote = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        self.headers = {}
        self.subject = None
        self.glz = None
        self.pd = None
        self.connected_at = 0

    def _request(self, opener, url, headers, method="GET"):
        # urllib's default Python User-Agent was rejected with Cloudflare 1010.
        headers = {"User-Agent": "VASR/1.1.0", "Accept": "application/json", **headers}
        request = urllib.request.Request(url, headers=headers, method=method,
                                         data=b"" if method == "POST" else None)
        try:
            with opener.open(request, timeout=4) as response:
                result = json.load(response)
            if not isinstance(result, dict):
                raise ClientError("API trả dữ liệu không hợp lệ.")
            return result
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                self.connected_at = 0
            code = exc.code
            exc.close()
            raise ClientError(f"API HTTP {code}; kiểm tra phiên client/kết nối.") from None
        except (OSError, ValueError):
            raise ClientError("Không đọc được API hoặc hết thời gian chờ.") from None

    def connect(self):
        try:
            parts = (self.root / "Riot Games/Riot Client/Config/lockfile").read_text().strip().split(":")
            if len(parts) != 5 or parts[4] != "https" or not 0 < int(parts[2]) < 65536:
                raise ValueError()
            auth = {"Authorization": "Basic " + base64.b64encode(("riot:" + parts[3]).encode()).decode()}
            base = "https://127.0.0.1:" + parts[2]
            token = self._request(self.local, base + "/entitlements/v1/token", auth)
            sessions = self._request(self.local, base + "/product-session/v1/external-sessions", auth)
            if not any(s.get("productId") == "valorant" for s in sessions.values() if isinstance(s, dict)):
                raise ClientError("Đang chờ VALORANT chạy.")
            log = (self.root / "VALORANT/Saved/Logs/ShooterGame.log").read_text(encoding="utf-8", errors="replace")
            hosts = re.findall(r"https://(glz-(?:na|latam|br|eu|ap|kr)-1\.(na|pbe|eu|ap|kr)\.a\.pvp\.net)(?=[/:\s]|$)", log)
            versions = re.findall(r"CI server version:\s*(\S+)", log)
            if not hosts or not versions:
                raise ClientError("Chưa tìm thấy máy chủ/phiên bản trong log hiện tại.")
            subject = str(UUID(token["subject"]))
            if not all(isinstance(token[k], str) and token[k] for k in ("accessToken", "token")):
                raise ValueError()
            self.subject = subject
            self.glz = "https://" + hosts[-1][0]
            self.pd = "https://pd." + hosts[-1][1] + ".a.pvp.net"
            self.headers = {"Authorization": "Bearer " + token["accessToken"],
                            "X-Riot-Entitlements-JWT": token["token"],
                            "X-Riot-ClientVersion": versions[-1], "X-Riot-ClientPlatform": PLATFORM}
            self.connected_at = time.monotonic()
        except (OSError, ValueError, KeyError, TypeError):
            raise ClientError("Chưa đọc được phiên Riot. Mở Riot Client và VALORANT.") from None

    def session(self):
        if not self.connected_at or time.monotonic() - self.connected_at > 30:
            self.connect()
        return self._request(self.remote, self.glz + "/session/v1/sessions/" + self.subject, self.headers)

    def match(self, match_id):
        return self._request(self.remote, self.glz + "/pregame/v1/matches/" + str(UUID(match_id)), self.headers)

    def owned_agents(self):
        # shortcut: temporary subscription/event unlocks may be skipped; use verified per-match availability when its schema is established.
        data = self._request(self.remote, self.pd + "/store/v1/entitlements/" + self.subject + "/" + AGENT_ITEM_TYPE, self.headers)
        if data.get("ItemTypeID") != AGENT_ITEM_TYPE or not isinstance(data.get("Entitlements"), list):
            raise ClientError("Không xác minh được quyền sử dụng agent.")
        return FREE_AGENTS | {str(UUID(item["ItemID"])) for item in data["Entitlements"]}

    def choose(self, match_id, agent_id, action):
        if action not in ("select", "lock"):
            raise ValueError("Unknown selection action")
        return self._request(self.remote, self.glz + "/pregame/v1/matches/" + str(UUID(match_id))
                             + "/" + action + "/" + str(UUID(agent_id)), self.headers, "POST")


class InstalockEngine:
    def __init__(self, client=None):
        self.client = client if client is not None else RiotClient()
        self.stop_event = threading.Event()
        self.stop_event.set()
        self.thread = None
        self.status = "OFF — chọn agent rồi bật."
        self.attempted = set()
        self.delay_seconds = 5
        self.overlay = None
        self.verified_lock = None

    @property
    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self, agent_id, delay_seconds=5):
        if agent_id not in AGENTS.values():
            raise ValueError("Chọn một agent hợp lệ.")
        if type(delay_seconds) is not int or not 0 <= delay_seconds <= 60:
            raise ValueError("Thời gian chờ phải là số nguyên từ 0 đến 60 giây.")
        if self.running:
            raise ValueError("Đang dừng tác vụ trước; thử lại sau.")
        self.delay_seconds = delay_seconds
        self.overlay = None
        self.verified_lock = None
        self.stop_event.clear()
        self.status = "Đang kết nối Riot Client..."
        self.thread = threading.Thread(target=self._run, args=(agent_id,), daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        self.overlay = None
        self.verified_lock = None
        self.status = "Đang dừng yêu cầu hiện tại..." if self.running else "OFF"

    def _run(self, agent_id):
        try:
            while not self.stop_event.is_set():
                try:
                    self.tick(agent_id)
                    delay = 0.5
                except ClientError as exc:
                    self.overlay = None
                    self.status = str(exc)
                    delay = 3
                except (ValueError, KeyError, TypeError, AttributeError):
                    self.overlay = None
                    self.status = "Dữ liệu API không hợp lệ; chưa thể chọn/khóa."
                    delay = 3
                if self.stop_event.wait(delay):
                    break
        finally:
            self.overlay = None
            self.verified_lock = None
            self.client.headers = {}
            self.client.connected_at = 0
            self.status = "OFF"

    def tick(self, agent_id):
        session = self.client.session()
        if self.stop_event.is_set():
            return
        if session.get("subject") != self.client.subject:
            raise ClientError("Phiên tài khoản thay đổi; chờ kết nối lại.")
        if session.get("loopState") != "PREGAME":
            self.overlay = None
            self.status = "Đang chờ màn chọn agent..."
            return
        match_id = str(UUID(session["loopStateMetadata"]))
        key = (self.client.subject, match_id)
        if key in self.attempted:
            return
        self.verified_lock = None
        # Reserve the turn before waiting so toggling OFF/ON cannot retry it.
        self.attempted.add(key)
        for remaining in range(self.delay_seconds, 0, -1):
            self.status = f"Chờ {remaining} giây trước khi chọn agent..."
            self.overlay = (agent_id, f"CHỜ {remaining}s")
            if self.stop_event.wait(1):
                return
        self.overlay = None
        if self.delay_seconds:
            current = self.client.session()
            if self.stop_event.is_set():
                return
            if (self.client.subject != key[0] or current.get("subject") != key[0]
                    or current.get("loopState") != "PREGAME" or current.get("loopStateMetadata") != match_id):
                self.status = "Bỏ qua: tài khoản/lượt chọn đã đổi trong thời gian chờ."
                return
        match = self.client.match(match_id)
        if self.stop_event.is_set():
            return
        if match.get("ID") != match_id or match.get("PregameState") != "character_select_active":
            self.status = "Bỏ qua: lượt chọn đã kết thúc hoặc không hợp lệ."
            return
        players = (match.get("AllyTeam") or {}).get("Players", [])
        me = next((p for p in players if p.get("Subject") == self.client.subject), None)
        if not me:
            raise ClientError("Không tìm thấy người chơi trong lượt chọn; bỏ qua lượt này.")
        if me.get("CharacterSelectionState") == "locked":
            self.status = "Bỏ qua: mày đã khóa agent."
            return
        if any(p.get("Subject") != self.client.subject and p.get("CharacterID") == agent_id
               and p.get("CharacterSelectionState") == "locked" for p in players):
            self.status = "Bỏ qua: đồng đội đã khóa agent này."
            return
        if agent_id not in self.client.owned_agents():
            self.status = "Bỏ qua: chưa xác minh được quyền sở hữu agent này."
            return
        if self.stop_event.is_set():
            return
        self.status = "Đang chọn agent..."
        self.overlay = (agent_id, "ĐANG CHỌN AGENT")
        self.client.choose(match_id, agent_id, "select")
        if self.stop_event.is_set():
            return
        selected = self.client.match(match_id)
        current = next((p for p in (selected.get("AllyTeam") or {}).get("Players", [])
                        if p.get("Subject") == self.client.subject), {})
        if (selected.get("ID") != match_id or selected.get("PregameState") != "character_select_active"
                or current.get("CharacterID") != agent_id or current.get("CharacterSelectionState") != "selected"):
            self.status = "Bỏ qua: chưa xác nhận đúng agent được chọn."
            self.overlay = None
            return
        if self.stop_event.is_set():
            return
        self.status = "Đang khóa agent..."
        self.overlay = (agent_id, "ĐANG KHÓA AGENT")
        try:
            self.client.choose(match_id, agent_id, "lock")
        except ClientError:
            # Read back once even when the lock response times out; never resend it.
            self.status = "Chưa rõ kết quả khóa; đang đọc lại..."
        if self.stop_event.is_set():
            return
        verified = self.client.match(match_id)
        self.overlay = None
        current = next((p for p in (verified.get("AllyTeam") or {}).get("Players", [])
                        if p.get("Subject") == self.client.subject), {})
        if (verified.get("ID") == match_id and current.get("CharacterID") == agent_id
                and current.get("CharacterSelectionState") == "locked"):
            self.status = "Đã xác nhận khóa agent. Chờ lượt tiếp theo."
            self.verified_lock = (agent_id, time.monotonic() + 4)
        else:
            self.status = "Chưa xác nhận khóa thành công; bỏ qua lượt này."
