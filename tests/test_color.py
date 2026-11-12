import unittest
from core.color import ColorEngine
class Backend:
    available=True
    def __init__(self): self.value=140; self.fail=False
    def get_vibrance_pct(self): return self.value
    def set_vibrance_pct(self,v):
        if self.fail: return False,'rejected'
        self.value=v; return True,'verified'
class ColorTests(unittest.TestCase):
    def engine(self):
        e=ColorEngine.__new__(ColorEngine);e.nvidia=Backend();e.amd=Backend();e.amd.available=False
        e.auto_boost_active=True;e.boost_target=175;e.is_boosted=False;e._original=None;e._desktop=None;e._auto_failed=False
        return e
    def test_unsupported_does_not_change_color(self):
        e=self.engine();e.nvidia.available=False
        self.assertIsNone(e.get_vibrance());self.assertFalse(e.set_vibrance(150)[0]);self.assertEqual(e.nvidia.value,140)
    def test_manual_setting_survives_exit(self):
        e=self.engine();e.set_vibrance(175);self.assertTrue(e.reset_color()[0]);self.assertEqual(e.nvidia.value,175)
    def test_auto_failure_is_not_success_or_spam(self):
        e=self.engine();e.nvidia.fail=True
        self.assertIn('[-]',e.trigger_auto_boost(True));self.assertFalse(e.is_boosted);self.assertIsNone(e.trigger_auto_boost(True))
    def test_auto_restores_desktop(self):
        e=self.engine();e.trigger_auto_boost(True);e.trigger_auto_boost(False);self.assertEqual(e.nvidia.value,140)
    def test_disable_restores_desktop(self):
        e=self.engine();e.trigger_auto_boost(True);e.disable_auto_boost();self.assertEqual(e.nvidia.value,140)
    def test_external_panel_change_is_not_undone(self):
        e=self.engine();e.trigger_auto_boost(True);e.nvidia.value=170
        e.trigger_auto_boost(False);self.assertEqual(e.nvidia.value,170)
    def test_auto_exit_restores_previous(self):
        e=self.engine();e.trigger_auto_boost(True);e.reset_color();self.assertEqual(e.nvidia.value,140)
    def test_reset_turns_auto_off_until_explicitly_enabled(self):
        e=self.engine();e.trigger_auto_boost(True);e.reset_color()
        self.assertFalse(e.auto_boost_active)
        self.assertIsNone(e.trigger_auto_boost(True))
        self.assertEqual(e.nvidia.value,140)
    def test_exit_restores_despite_driver_rounding(self):
        e=self.engine();e.trigger_auto_boost(True);e.nvidia.value=176
        self.assertTrue(e.reset_color()[0]);self.assertEqual(e.nvidia.value,140)
    def test_unreadable_color_preserves_restore_state(self):
        e=self.engine();e.trigger_auto_boost(True)
        e.nvidia.get_vibrance_pct=lambda:None
        self.assertFalse(e.reset_color()[0]);self.assertEqual(e._original,140)
    def test_extended_setter_uses_struct_and_correct_nvcp_scale(self):
        import ctypes
        from core.color import NvidiaColorBackend, NV_DISPLAY_DVC_INFO_EX
        b=NvidiaColorBackend.__new__(NvidiaColorBackend)
        b.available=True;b.min_val=0;b.max_val=100;b.default_val=50;b.display_handle=None
        values=[]
        def setter(handle,output,ptr):
            value=ctypes.cast(ptr,ctypes.POINTER(NV_DISPLAY_DVC_INFO_EX)).contents
            self.assertEqual(value.version,ctypes.sizeof(value)|65536)
            values.append(value.currentLevel);return 0
        b._set_dvc_fn=setter
        b.get_raw_info=lambda:(values[-1],0,100,50)
        ok,msg=b.set_vibrance_pct(170)
        self.assertTrue(ok);self.assertEqual(values,[85]);self.assertIn('85%',msg)
