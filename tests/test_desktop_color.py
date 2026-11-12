import ctypes
import unittest
from core.desktop_color import DesktopSaturation, Matrix, multiply, same, saturation_matrix

class API:
    def __init__(self):
        self.current = saturation_matrix(100)
        self.reject = False
        self.writes = 0
    def MagInitialize(self): return True
    def MagUninitialize(self): return True
    def MagGetFullscreenColorEffect(self, ptr):
        ctypes.memmove(ptr, ctypes.byref(self.current), ctypes.sizeof(Matrix))
        return True
    def MagSetFullscreenColorEffect(self, ptr):
        self.writes += 1
        if self.reject: return False
        ctypes.memmove(ctypes.byref(self.current), ptr, ctypes.sizeof(Matrix))
        return True

class DesktopColorTests(unittest.TestCase):
    def test_neutral_grays_remain_neutral_and_color_spreads(self):
        m = saturation_matrix(150)
        def apply(rgb): return [sum(rgb[r]*m[r][c] for r in range(3)) for c in range(3)]
        for v in apply([.4,.4,.4]): self.assertAlmostEqual(v,.4,places=6)
        output=apply([.6,.4,.4])
        self.assertGreater(output[0]-output[1],.2)
        self.assertTrue(same(saturation_matrix(100),multiply(saturation_matrix(100),saturation_matrix(100))))
    def test_apply_does_not_stack_and_restores_original(self):
        api=API();api.current[4][0]=.05
        original=Matrix.from_buffer_copy(api.current)
        e=DesktopSaturation(api)
        self.assertTrue(e.apply(125)[0]);self.assertTrue(e.apply(150)[0])
        self.assertTrue(same(api.current,multiply(original,saturation_matrix(150))))
        self.assertTrue(e.close()[0]);self.assertTrue(same(api.current,original))
    def test_off_never_initializes_or_writes(self):
        api=API();e=DesktopSaturation(api)
        self.assertTrue(e.restore()[0]);self.assertFalse(e.initialized);self.assertEqual(api.writes,0)
    def test_failed_write_not_reported_as_active(self):
        api=API();api.reject=True;e=DesktopSaturation(api)
        self.assertFalse(e.apply(150)[0]);self.assertEqual(e.percent,100)
    def test_other_app_is_not_overwritten(self):
        api=API();e=DesktopSaturation(api);e.apply(150)
        api.current=saturation_matrix(175);writes=api.writes
        self.assertFalse(e.apply(200)[0]);self.assertFalse(e.restore()[0])
        self.assertEqual(api.writes,writes);self.assertTrue(same(api.current,saturation_matrix(175)))

from core.desktop_color import FocusSaturation
class FocusTests(unittest.TestCase):
    def setup_controller(self):
        api=API();backend=DesktopSaturation(api);focus=[False]
        return api,backend,focus,FocusSaturation(backend,lambda:focus[0])
    def test_select_outside_game_waits_without_writing(self):
        api,b,f,c=self.setup_controller();c.select(150)
        self.assertEqual(api.writes,0);self.assertEqual(c.level,150)
        self.assertEqual(c.status,'WAITING FOR VALORANT')
    def test_focus_alt_tab_and_return(self):
        api,b,f,c=self.setup_controller();c.select(150);f[0]=True;c.tick()
        self.assertEqual(b.percent,150);writes=api.writes;c.tick();self.assertEqual(api.writes,writes)
        f[0]=False;c.tick();self.assertTrue(same(api.current,saturation_matrix(100)))
        self.assertEqual(c.level,150);f[0]=True;c.tick();self.assertEqual(b.percent,150)
    def test_off_in_game_stays_off(self):
        api,b,f,c=self.setup_controller();f[0]=True;c.select(150);c.select(100);c.tick()
        self.assertEqual(b.percent,100);self.assertEqual(c.status,'OFF')
    def test_failed_apply_does_not_retry_each_tick(self):
        api,b,f,c=self.setup_controller();api.reject=True;f[0]=True;c.select(150)
        writes=api.writes;c.tick();c.tick();self.assertEqual(api.writes,writes)
        api.reject=False;c.select(150);self.assertEqual(b.percent,150)
