import io
import threading
import unittest
from unittest.mock import Mock, patch
import urllib.error

from core.instalock import AGENTS, ClientError, InstalockEngine, NoRedirect, RiotClient


SELF = "00000000-0000-0000-0000-000000000001"
MATCH = "00000000-0000-0000-0000-000000000002"
OTHER_MATCH = "00000000-0000-0000-0000-000000000003"
AGENT = AGENTS["Jett"]


def match(state="", agent="", **extra):
    return {"ID": MATCH, "PregameState": "character_select_active", "AllyTeam": {
        "Players": [{"Subject": SELF, "CharacterID": agent, "CharacterSelectionState": state}]
    }, **extra}


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock(subject=SELF)
        self.client.subject = SELF
        self.client.session.return_value = {"subject": SELF, "loopState": "PREGAME", "loopStateMetadata": MATCH}
        self.client.match.side_effect = [match(), match("selected", AGENT), match("locked", AGENT)]
        self.client.owned_agents.return_value = {AGENT}
        self.engine = InstalockEngine(self.client)
        self.engine.stop_event.clear()
        self.engine.delay_seconds = 0

    def test_starts_off_without_network_or_thread(self):
        engine = InstalockEngine(self.client)
        self.assertTrue(engine.stop_event.is_set())
        self.assertFalse(engine.running)
        self.client.session.assert_not_called()

    def test_waits_outside_pregame(self):
        self.client.session.return_value["loopState"] = "MENUS"
        self.engine.tick(AGENT)
        self.client.match.assert_not_called()
        self.client.choose.assert_not_called()

    def test_delay_counts_down_before_any_selection_and_rechecks_session(self):
        self.engine.delay_seconds = 5
        frames = []
        def wait(seconds):
            self.client.choose.assert_not_called()
            self.client.match.assert_not_called()
            frames.append(self.engine.overlay)
            return False
        with patch.object(self.engine.stop_event, "wait", side_effect=wait) as countdown:
            self.engine.tick(AGENT)
        self.assertEqual(countdown.call_count, 5)
        self.assertEqual(self.client.session.call_count, 2)
        self.assertIn("Đã xác nhận", self.engine.status)
        self.assertEqual(frames, [(AGENT, f"CHỜ {n}s") for n in range(5, 0, -1)])
        self.assertIsNone(self.engine.overlay)

    def test_stop_during_delay_prevents_all_writes_and_retry(self):
        self.engine.delay_seconds = 5
        def stop(_):
            self.engine.stop()
            return True
        with patch.object(self.engine.stop_event, "wait", side_effect=stop):
            self.engine.tick(AGENT)
        self.client.choose.assert_not_called()
        self.client.match.assert_not_called()
        self.assertIsNone(self.engine.overlay)
        self.engine.stop_event.clear()
        self.engine.tick(AGENT)
        self.client.choose.assert_not_called()

    def test_changed_match_or_account_after_delay_does_not_write(self):
        for changed in ({"loopState": "INGAME"}, {"loopStateMetadata": OTHER_MATCH}, {"subject": "other"}):
            with self.subTest(changed=changed):
                self.engine.attempted.clear()
                self.engine.delay_seconds = 5
                initial = {"subject": SELF, "loopState": "PREGAME", "loopStateMetadata": MATCH}
                self.client.session.side_effect = [initial, {**initial, **changed}]
                with patch.object(self.engine.stop_event, "wait", return_value=False):
                    self.engine.tick(AGENT)
                self.client.choose.assert_not_called()
                self.client.match.assert_not_called()

    def test_ally_lock_during_delay_is_checked_on_fresh_match(self):
        self.engine.delay_seconds = 5
        data = match()
        data["AllyTeam"]["Players"].append({"Subject": "ally", "CharacterID": AGENT, "CharacterSelectionState": "locked"})
        self.client.match.side_effect = [data]
        with patch.object(self.engine.stop_event, "wait", return_value=False):
            self.engine.tick(AGENT)
        self.client.choose.assert_not_called()

    def test_invalid_delay_cannot_start_worker(self):
        for delay in (-1, 61, 2.5, True, "5"):
            with self.subTest(delay=delay), self.assertRaises(ValueError):
                self.engine.start(AGENT, delay)
        self.assertFalse(self.engine.running)

    def test_success_requires_readback_and_no_repeat_after_toggle(self):
        self.engine.tick(AGENT)
        self.assertIn("Đã xác nhận", self.engine.status)
        self.assertEqual([c.args[2] for c in self.client.choose.call_args_list], ["select", "lock"])
        self.engine.stop()
        self.engine.stop_event.clear()
        self.engine.tick(AGENT)
        self.assertEqual(self.client.choose.call_count, 2)

    def test_new_match_gets_new_attempt(self):
        self.engine.tick(AGENT)
        self.client.session.return_value["loopStateMetadata"] = OTHER_MATCH
        self.client.match.side_effect = [
            {**match(), "ID": OTHER_MATCH},
            {**match("selected", AGENT), "ID": OTHER_MATCH},
            {**match("locked", AGENT), "ID": OTHER_MATCH},
        ]
        self.engine.tick(AGENT)
        self.assertEqual(self.client.choose.call_count, 4)

    def test_not_owned_skips_match(self):
        self.client.owned_agents.return_value = set()
        self.engine.tick(AGENT)
        self.client.choose.assert_not_called()
        self.assertIn("quyền sở hữu", self.engine.status)

    def test_self_already_locked_is_preserved(self):
        self.client.match.side_effect = [match("locked", AGENTS["Sova"])]
        self.engine.tick(AGENT)
        self.client.choose.assert_not_called()

    def test_ally_locked_agent_is_preserved(self):
        data = match()
        data["AllyTeam"]["Players"].append({"Subject": "ally", "CharacterID": AGENT, "CharacterSelectionState": "locked"})
        self.client.match.side_effect = [data]
        self.engine.tick(AGENT)
        self.client.choose.assert_not_called()

    def test_select_http_success_with_wrong_readback_never_locks(self):
        self.client.match.side_effect = [match(), match("selected", AGENTS["Sova"])]
        self.engine.tick(AGENT)
        self.assertEqual(self.client.choose.call_count, 1)
        self.assertNotIn("Đã xác nhận", self.engine.status)

    def test_lock_http_success_with_unlocked_readback_is_not_success(self):
        self.client.match.side_effect = [match(), match("selected", AGENT), match("selected", AGENT)]
        self.engine.tick(AGENT)
        self.assertIn("Chưa xác nhận", self.engine.status)
        self.assertIsNone(self.engine.verified_lock)

    def test_verified_receipt_survives_loading_but_stop_clears_it(self):
        with patch("core.instalock.time.monotonic", return_value=100):
            self.engine.tick(AGENT)
        self.assertEqual(self.engine.verified_lock, (AGENT, 104))
        self.client.session.return_value["loopState"] = "INGAME"
        self.engine.tick(AGENT)
        self.assertEqual(self.engine.verified_lock, (AGENT, 104))
        self.engine.stop()
        self.assertIsNone(self.engine.verified_lock)

    def test_lock_timeout_reads_back_without_resending(self):
        self.client.choose.side_effect = [None, ClientError("timeout")]
        self.engine.tick(AGENT)
        self.assertIn("Đã xác nhận", self.engine.status)
        self.engine.tick(AGENT)
        self.assertEqual(self.client.choose.call_count, 2)

    def test_select_timeout_never_retries_same_match(self):
        self.client.choose.side_effect = ClientError("timeout")
        with self.assertRaises(ClientError):
            self.engine.tick(AGENT)
        self.engine.tick(AGENT)
        self.assertEqual(self.client.choose.call_count, 1)

    def test_stop_during_ownership_check_prevents_select(self):
        def owned():
            self.engine.stop()
            return {AGENT}
        self.client.owned_agents.side_effect = owned
        self.engine.tick(AGENT)
        self.client.choose.assert_not_called()

    def test_stop_during_select_prevents_lock(self):
        self.client.choose.side_effect = lambda *args: self.engine.stop()
        self.engine.tick(AGENT)
        self.assertEqual(self.client.choose.call_count, 1)

    def test_stop_during_select_readback_prevents_lock(self):
        reads = iter([match(), match("selected", AGENT)])
        def read(_):
            value = next(reads)
            if value["AllyTeam"]["Players"][0]["CharacterID"]:
                self.engine.stop()
            return value
        self.client.match.side_effect = read
        self.engine.tick(AGENT)
        self.assertEqual(self.client.choose.call_count, 1)

    def test_mismatched_account_cannot_write(self):
        self.client.session.return_value["subject"] = "other"
        with self.assertRaises(ClientError):
            self.engine.tick(AGENT)
        self.client.choose.assert_not_called()

    def test_auth_failure_is_reported_and_worker_can_stop(self):
        entered = threading.Event()
        def session():
            entered.set()
            raise ClientError("API HTTP 401")
        self.client.session.side_effect = session
        self.engine.start(AGENT)
        self.assertTrue(entered.wait(1))
        self.engine.stop()
        self.engine.thread.join(1)
        self.assertFalse(self.engine.running)
        self.assertEqual(self.client.headers, {})
        self.client.choose.assert_not_called()


class TransportTests(unittest.TestCase):
    def test_agent_catalog_has_unique_valid_ids(self):
        from uuid import UUID
        self.assertEqual(len(set(AGENTS.values())), len(AGENTS))
        for uid in AGENTS.values():
            self.assertEqual(str(UUID(uid)), uid)

    def test_honest_user_agent_is_sent_and_no_token_is_logged(self):
        client = RiotClient()
        response = Mock()
        response.__enter__ = Mock(return_value=io.BytesIO(b'{"ok":true}'))
        response.__exit__ = Mock(return_value=False)
        opener = Mock()
        opener.open.return_value = response
        self.assertEqual(client._request(opener, "https://example.test", {}), {"ok": True})
        request = opener.open.call_args.args[0]
        self.assertEqual(request.get_header("User-agent"), "VASR/1.1.0")
        self.assertEqual(opener.open.call_args.kwargs["timeout"], 4)

    def test_403_diagnostic_does_not_expose_url_or_token(self):
        client = RiotClient()
        client.connected_at = 10
        opener = Mock()
        opener.open.side_effect = urllib.error.HTTPError("https://secret.test/account", 403, "secret-token", {}, None)
        with self.assertRaises(ClientError) as error:
            client._request(opener, "https://secret.test/account", {})
        self.assertNotIn("secret", str(error.exception))
        self.assertIn("403", str(error.exception))
        self.assertEqual(client.connected_at, 0)

    def test_remote_redirect_cannot_forward_credentials(self):
        self.assertIsNone(NoRedirect().redirect_request(None, None, 302, "", {}, "https://other.test"))

    def test_owned_response_shape_matches_live_endpoint(self):
        client = RiotClient()
        client.subject = SELF
        client.pd = "https://pd.ap.a.pvp.net"
        with patch.object(client, "_request", return_value={"ItemTypeID": "01bb38e1-da47-4e6a-9b3d-945fe4655707", "Entitlements": [{"ItemID": AGENTS["Omen"]}]}):
            self.assertIn(AGENTS["Omen"], client.owned_agents())
            self.assertIn(AGENT, client.owned_agents())
        with patch.object(client, "_request", return_value={}):
            with self.assertRaises(ClientError):
                client.owned_agents()


if __name__ == "__main__":
    unittest.main()
