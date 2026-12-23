import asyncio, os, struct, sys, types, unittest, uuid
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ridegears as r

def args(**k):
    d = dict(chainring=42, cog=14, gear=12, method="wheel", weight=75, trainer="KICKR", name="X", port=0)
    d.update(k); return types.SimpleNamespace(**d)

class Char:
    def __init__(s, u, p): s.uuid, s.properties = u, p
class Svc:
    def __init__(s, u, c): s.uuid, s.characteristics = u, c
class FakeKickr:
    def __init__(s):
        s.writes, s.cb = [], {}
        s.services = [Svc(r.u16(0x1818), [Char(r.POWER, ["notify"]), Char(r.u16(0x2A65), ["read"]),
                                          Char(r.E005, ["write", "indicate"])]),
                      Svc("a026ee01-0a7d-4ab3-97fa-f1500f9feb8b", [Char("a026e002-0a7d-4ab3-97fa-f1500f9feb8b", ["write"])])]
    async def read_gatt_char(s, c): return bytearray(b"\x08\0\0\0")
    async def start_notify(s, c, cb): s.cb[c.uuid] = cb
    async def write_gatt_char(s, c, d, response):
        s.writes.append(bytes(d)); s.cb[r.E005](c, bytearray([1, d[0], 1]))

class Client:
    async def open(s, port): s.r, s.w = await asyncio.open_connection("127.0.0.1", port); s.seq = 0; s.notes = []
    async def recv(s):
        v, op, seq, rc, n = struct.unpack(">BBBBH", await s.r.readexactly(6)); return op, seq, rc, await s.r.readexactly(n)
    async def req(s, op, body=b""):
        s.seq += 1; s.w.write(r.Dircon.pack(op, s.seq, 0, body))
        while True:
            o, q, rc, b = await asyncio.wait_for(s.recv(), 2)
            if o == 6: s.notes.append(b); continue
            assert (o, q) == (op, s.seq); return rc, b
    async def drain(s):
        try:
            while True: s.notes.append((await asyncio.wait_for(s.recv(), .1))[3])
        except asyncio.TimeoutError: pass
        n, s.notes = s.notes, []; return n

B = lambda u: uuid.UUID(u).bytes
def frame(mask): 
    v, out = (~mask) & 0xFFFFFFFF, b""
    while v > 127: out += bytes([v & 127 | 128]); v >>= 7
    return b"\x23\x08" + out + bytes([v])

class Logic(unittest.TestCase):
    def power(s, w, c, a, g, v): return (c*w*9.81 + g/100*w*9.81 + .5*a*v*v)*v
    def test_sim_equals_real_gear(s):
        b = r.Gearbox(3.0, 12, "sim"); b.grade = 2.0
        for gear in (3, 12, 20):
            b.gear = gear; (_, x), (_, y) = b.render(b.k)
            w, c, a = struct.unpack("<HHH", x[1:]); g = (struct.unpack("<H", y[1:])[0]/65535*2-1)*100
            v = 6.0
            got, want = s.power(w/100, c/1000, a/1000, g, v), s.power(75, .004, .4, 2.0, v*b.k)
            s.assertAlmostEqual(got/want, 1, delta=.06)
    def test_wheel_monotonic_and_neutral(s):
        b = r.Gearbox(3.03)
        v = []
        for g in range(1, 25): b.gear = g; v.append(struct.unpack("<H", b.wheel(b.k)[1][1:])[0])
        s.assertEqual(v, sorted(set(v))); s.assertAlmostEqual(v[14], 20700, delta=1)
    def test_limits(s):
        b = r.Gearbox(3, 24); s.assertEqual(b.shift(1), []); b.gear = 1; s.assertEqual(b.shift(-1), [])
    def test_ftms(s):
        b = r.Gearbox(3.0, 20, "sim"); d = b"\x11" + struct.pack("<hhBB", 0, 100, 40, 51)
        w, _ = b.app_write(r.FTMS_CP, d); s.assertEqual(len(w), 1)
        s.assertEqual(struct.unpack("<hhBB", w[0][1][1:])[1], round(100*4.24/3))
        b.app_write(r.FTMS_CP, b"\x05\xc8\0"); s.assertEqual(b.shift(1), [])
    def test_buttons(s):
        s.assertEqual(r.ride_buttons(frame(0)), 0)
        for m in (0x100, 0x200, 0x1000, 0x2000): s.assertEqual(r.ride_buttons(frame(m)), m)
        for bad in (b"", b"\x15", b"\x23", b"\x23\x08\xff"): s.assertIsNone(r.ride_buttons(bad))

class EndToEnd(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(s):
        s.app = r.App(args()); s.k = FakeKickr(); await s.app.trainer_ready(s.k, "KICKR CORE 1")
        s.init = s.k.writes[:]; s.k.writes.clear()
        s.srv = await asyncio.start_server(s.app.server.handle, "127.0.0.1", 0)
        s.c = Client(); await s.c.open(s.srv.sockets[0].getsockname()[1])
    async def asyncTearDown(s): s.c.w.close(); s.srv.close()
    async def wr(s, d): 
        rc, _ = await s.c.req(4, B(r.E005) + d); s.assertEqual(rc, 0)
    async def press(s, m): s.app.on_ride("L", frame(m)); s.app.on_ride("L", frame(0)); await asyncio.sleep(.02)
    async def test_session(s):
        s.assertEqual([w[0] for w in s.init], [0x20, 0x43, 0x46, 0x48])
        rc, b = await s.c.req(1); s.assertEqual(b, B(r.u16(0x1818)))   # firmware service hidden
        rc, b = await s.c.req(2, B(r.u16(0x1818))); s.assertEqual(len(b), 16 + 3*17)
        s.assertEqual((await s.c.req(3, B(r.u16(0x2A65))))[1][16:], b"\x08\0\0\0")
        s.assertEqual((await s.c.req(3, B(r.u16(0x9999))))[0], 4)
        for u in (r.POWER, r.E005): s.assertEqual((await s.c.req(5, B(u) + b"\1"))[0], 0)
        s.k.cb[r.POWER](None, bytearray(struct.pack("<HhHH", 32, 210, 10, 1024)))
        s.k.cb[r.POWER](None, bytearray(struct.pack("<HhHH", 32, 210, 11, 1024+683)))
        s.assertEqual(len(await s.c.drain()), 2); s.assertEqual((s.app.watts, s.app.cadence), (210, 90))
        await s.wr(b"\x41\x02"); s.assertEqual([w[0] for w in s.k.writes], [0x41, 0x48])
        s.assertEqual(await s.c.drain(), [B(r.E005) + b"\1\x41\1"])
        await s.press(0x1000); s.assertEqual(s.app.box.gear, 13); s.assertEqual(s.k.writes[-1][0], 0x48)
        s.assertEqual(await s.c.drain(), [])                           # gear reply hidden from app
        await s.press(0x100); s.assertEqual(s.app.box.gear, 12)
        await s.wr(b"\x42\xc8\0"); n = len(s.k.writes); await s.press(0x1000)
        s.assertEqual(len(s.k.writes), n); s.assertEqual(s.app.box.gear, 13)   # ERG untouched
        await s.wr(b"\x41\x00"); s.assertEqual([w[0] for w in s.k.writes[n:]], [0x41, 0x48])
        await s.c.drain(); await s.app.run_box(s.app.box.toggle_method)
        s.k.writes.clear(); await s.wr(b"\x41\x03")
        s.assertEqual([w[0] for w in s.k.writes], [0x43, 0x46]); s.assertEqual(await s.c.drain(), [B(r.E005) + b"\1\x41\1"])
    async def test_two_halves_one_press(s):
        s.app.on_ride("L", frame(0x1000)); s.app.on_ride("R", frame(0x1000)); await asyncio.sleep(.02)
        s.assertEqual(s.app.box.gear, 13)
    async def test_late_echo_and_fast_presses(s):
        def tap(a): s.app.on_ride(a, frame(0x1000)); s.app.on_ride(a, frame(0))
        tap("L"); await asyncio.sleep(.2); tap("R"); await asyncio.sleep(.02); s.assertEqual(s.app.box.gear, 13)
        for a in "LLRR": tap(a)
        await asyncio.sleep(.02); s.assertEqual(s.app.box.gear, 15)
    async def test_trainer_lost(s):
        s.app.trainer = None; rc, _ = await s.c.req(4, B(r.E005) + b"\x41\1"); s.assertEqual(rc, 6)

class Ble(unittest.IsolatedAsyncioTestCase):
    async def test_bluetooth_side(s):
        from unittest.mock import MagicMock
        app = r.App(args()); k = FakeKickr(); await app.trainer_ready(k, "K"); k.writes.clear()
        app.svc[r.u16(0x180A)] = {r.u16(0x2A29): 1}
        b = app.ble = r.BlePeripheral(app, "KICKR GEARS"); b.CB, b.manager = MagicMock(), MagicMock()
        b.CB.CBUUID.UUIDWithString_ = lambda u: u
        b.on_state(5); s.assertEqual(b.manager.addService_.call_count, 1)      # 180A left out
        b.on_service(None); b.manager.startAdvertising_.assert_called_once(); b.on_advertising(None)
        s.assertEqual(b.state, "on")
        s.assertEqual(b.uid(r.POWER), "2A63"); s.assertEqual(b.uid(r.E005), r.E005.upper())
        send = b.manager.updateValue_forCharacteristic_onSubscribedCentrals_
        send.return_value = True
        app.on_trainer(r.POWER, b"\0\0\x64\0"); send.assert_not_called()
        for u in (r.POWER, r.E005): b.on_subscribe("ipad", u, True)
        s.assertTrue(b.connected()); await asyncio.sleep(.02)
        send.return_value = False; app.on_trainer(r.POWER, b"\0\0\x64\0"); s.assertEqual(len(b.queue), 1)
        send.return_value = True; b.flush(); s.assertEqual(b.queue, [])
        send.reset_mock(); b.on_writes([(r.E005, b"\x41\1")]); await asyncio.sleep(.02)
        s.assertEqual([w[0] for w in k.writes], [0x41, 0x48])
        s.assertEqual([c[0][0] for c in send.call_args_list], [b"\1\x41\1"])
        s.assertEqual(app.mode_text(), "Level 1"); app.box.mode = "erg"; s.assertIn("inactive", app.mode_text()); app.box.mode = "level"
        send.reset_mock(); app.on_ride("L", frame(0x1000)); await asyncio.sleep(.02)
        s.assertEqual(k.writes[-1][0], 0x48); send.assert_not_called()
        q = MagicMock(); q.offset.return_value = 0; b.on_read(q, r.u16(0x2A65)); await asyncio.sleep(.02)
        q.setValue_.assert_called_with(b"\x08\0\0\0"); b.manager.respondToRequest_withResult_.assert_called_with(q, 0)
    def test_uuid(s):
        for a, z in (("2A63", r.POWER), (r.E005.upper(), r.E005)):
            s.assertEqual(r.BlePeripheral.full(types.SimpleNamespace(UUIDString=lambda a=a: a)), z)

if __name__ == "__main__":
    unittest.main()
