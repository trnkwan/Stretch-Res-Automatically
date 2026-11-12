import subprocess
import unittest
from unittest.mock import patch

from core.optimizer import set_ultimate_power_plan


class PowerPlanTests(unittest.TestCase):
    balanced = "381b4222-f694-41f0-9685-ff5bb560df2e"
    ultimate = "a1234567-1234-1234-1234-123456789012"
    high = "8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c"

    def result(self, stdout="", code=0, stderr=""):
        return subprocess.CompletedProcess([], code, stdout, stderr)

    def test_activation_failure_never_reports_success(self):
        with patch("core.optimizer.subprocess.run", return_value=self.result(code=1, stderr="denied")) as run:
            ok, message = set_ultimate_power_plan(False)
        self.assertFalse(ok)
        self.assertIn("denied", message)
        self.assertEqual(run.call_count, 1)

    def test_balanced_requires_matching_readback(self):
        for actual, expected in [(self.balanced, True), (self.high, False), ("", False)]:
            with self.subTest(actual=actual), patch("core.optimizer.subprocess.run", side_effect=[self.result(), self.result(actual)]):
                self.assertEqual(set_ultimate_power_plan(False)[0], expected)

    def test_existing_ultimate_is_not_duplicated(self):
        with patch("core.optimizer.subprocess.run", side_effect=[self.result(f"Power Scheme GUID: {self.ultimate} (Ultimate Performance)"), self.result(), self.result(self.ultimate)]) as run:
            self.assertTrue(set_ultimate_power_plan()[0])
        self.assertEqual([call.args[0][1] for call in run.call_args_list], ["/list", "/setactive", "/getactivescheme"])

    def test_duplicate_plan_then_verify(self):
        with patch("core.optimizer.subprocess.run", side_effect=[self.result(), self.result(self.ultimate), self.result(), self.result(self.ultimate)]):
            self.assertTrue(set_ultimate_power_plan()[0])

    def test_failed_duplicate_uses_checked_fallback(self):
        with patch("core.optimizer.subprocess.run", side_effect=[self.result(), self.result(code=1, stderr="not supported"), self.result(), self.result(self.high)]) as run:
            self.assertTrue(set_ultimate_power_plan()[0])
        self.assertEqual(run.call_args_list[2].args[0], ["powercfg", "/setactive", self.high])

    def test_list_failure_does_not_write(self):
        with patch("core.optimizer.subprocess.run", return_value=self.result(code=1)) as run:
            self.assertFalse(set_ultimate_power_plan()[0])
        self.assertEqual(run.call_count, 1)

    def test_readback_command_failure_is_not_success(self):
        with patch("core.optimizer.subprocess.run", side_effect=[self.result(), self.result(self.balanced, code=1)]):
            self.assertFalse(set_ultimate_power_plan(False)[0])

    def test_timeout_is_reported(self):
        with patch("core.optimizer.subprocess.run", side_effect=subprocess.TimeoutExpired("powercfg", 15)):
            self.assertFalse(set_ultimate_power_plan()[0])
