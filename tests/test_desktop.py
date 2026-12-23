"""Runs the window's backend against a simulated bike: connect, shift, ERG, settings, quit."""
import asyncio, os, sys, tempfile, time, types, unittest
os.environ["HOME"] = tempfile.mkdtemp()
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ridegears as r
import desktop as d

writes, state = [], {}
class Char:
    def __init__(s, u, p): s.uuid, s.properties = u, p
class Svc:
    def __init__(s, u, c): s.uuid, s.characteristics = u, c
KICKR = [Svc(r.u16(0x1818), [Char(r.POWER, ["notify"]), Char(r.E005, ["write", "indicate"])]),
         Svc(r.u16(0x1826), [Char(r.FTMS_CP, ["write", "indicate"])])]
RIDE = [Svc("x", [Char(r.ZWIFT_ASYNC, ["notify"]), Char(r.ZWIFT_RX, ["write-without-response"]), Char(r.ZWIFT_TX, ["indicate"])])]
class Scanner:
    @staticmethod
    async def find_device_by_filter(match, timeout):
        await asyncio.sleep(.02)
        if state.get("fail"): raise RuntimeError(state["fail"])
        for n in ("KICKR CORE 1", "Zwift Ride"):
            dev = types.SimpleNamespace(name=n, address=n)
            if match(dev, types.SimpleNamespace(local_name=n)): return dev
class Client:
    def __init__(s, dev, disconnected_callback): s.dev = dev; s.services = KICKR if "KICKR" in dev.name else RIDE; s.cb = {}
    async def __aenter__(s): state[s.dev.name] = s; return s
    async def __aexit__(s, *a): pass
    async def start_notify(s, c, cb): s.cb[c.uuid] = cb
    async def write_gatt_char(s, c, data, response):
        if s.services is KICKR: writes.append(bytes(data))
sys.modules["bleak"] = types.SimpleNamespace(BleakScanner=Scanner, BleakClient=Client)

def until(f, t=6):
    end = time.time() + t
    while time.time() < end:
        if f(): return True
        time.sleep(.02)
    return False

class Desktop(unittest.TestCase):
    def setUp(s): writes.clear(); state.clear()
    def test_ride(s):
        b = d.Backend(d.load_settings()); b.start(); api = d.Api(b)
        s.assertTrue(until(lambda: api.state()["trainer"] and api.state()["ride"] and len(writes) >= 4))
        import json; json.dumps(api.state())
        api.shift(1); s.assertTrue(until(lambda: api.state()["gear"] == 13 and writes[-1][0] == 0x48))
        b.loop.call_soon_threadsafe(lambda: b.app.spawn(b.app.write(r.FTMS_CP, b"\x05\x7e\x00")))
        s.assertTrue(until(lambda: api.state()["mode"] == "erg")); s.assertEqual(api.state()["target"], 126)
        n = len(writes); api.shift(-1); s.assertTrue(until(lambda: api.state()["gear"] == 12)); s.assertEqual(len(writes), n)
        b.loop.call_soon_threadsafe(lambda: b.app.spawn(b.app.write(r.FTMS_CP, bytes.fromhex("1100003200283c"))))
        s.assertTrue(until(lambda: writes[-1][0] == 0x48)); before = writes[-1]
        s.assertEqual(api.save({"chainring": "50", "cog": 14, "method": "wheel"})["chainring"], 50)
        s.assertTrue(until(lambda: writes[-1] != before)); s.assertEqual(d.load_settings()["chainring"], 50)
        t = time.time(); b.stop(); s.assertLess(time.time() - t, 3)
        s.assertFalse(b.thread.is_alive()); s.assertEqual(writes[-1], b"\x48\xdc\x50")   # 2070.0 mm
        s.assertEqual(api.state(), {"crashed": True}); b.stop()                          # second stop is harmless
    def test_blocked_bluetooth(s):
        state["fail"] = "BLE is not authorized"; b = d.Backend(dict(d.DEFAULTS)); b.start()
        s.assertTrue(until(lambda: d.Api(b).state()["problem"] == "denied")); b.stop(); s.assertFalse(b.thread.is_alive())
    def test_bad_settings(s):
        for bad in (None, [], {"cog": 0, "chainring": "x", "method": "?"}): s.assertEqual(d.clean(bad), d.DEFAULTS)
if __name__ == "__main__":
    unittest.main()
