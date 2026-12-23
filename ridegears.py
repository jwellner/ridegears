#!/usr/bin/env python3
"""ridegears: Zwift Ride virtual gears for Wahoo SYSTM.

Zwift Ride + KICKR --Bluetooth--> this script --Bluetooth--> SYSTM on iPad/iPhone/Android
                                             --local network (Direct Connect)--> SYSTM on Mac/Windows

Protocol details derived from qdomyos-zwift (https://github.com/cagnulein/qdomyos-zwift).
SPDX-License-Identifier: GPL-3.0-only
"""
import argparse
import asyncio
import collections
import logging
import os
import shutil
import signal
import struct
import subprocess
import sys
import threading
import time
import uuid as uuidlib

VERSION = "v1.0.0"
log = logging.getLogger("ridegears")


class Memory(logging.Handler):
    """Keeps this run's log, so L can copy it without looking for a file."""

    def __init__(self):
        super().__init__(logging.INFO)
        self.head, self.tail = [], collections.deque(maxlen=1500)

    def emit(self, record):
        line = self.format(record)
        if "ride buttons" not in line:
            (self.head if len(self.head) < 120 else self.tail).append(line)

    def text(self):
        return "\n".join(self.head + list(self.tail)) + "\n"


MEMORY = Memory()


def u16(short):
    return "0000%04x-0000-1000-8000-00805f9b34fb" % short


E005 = "a026e005-0a7d-4ab3-97fa-f1500f9feb8b"  # Wahoo trainer control
FTMS_CP = u16(0x2AD9)
POWER = u16(0x2A63)
# Only what a training app needs. Firmware-update services are deliberately not exposed.
MIRRORED = [u16(0x1818), u16(0x1826), u16(0x1816), u16(0x180A)]
ZWIFT_ASYNC = "00000002-19ca-4651-86e5-fa29dcdd09d1"
ZWIFT_RX = "00000003-19ca-4651-86e5-fa29dcdd09d1"
ZWIFT_TX = "00000004-19ca-4651-86e5-fa29dcdd09d1"

RATIOS = [0.75, 0.87, 0.99, 1.11, 1.23, 1.38, 1.53, 1.68, 1.86, 2.04, 2.22, 2.40,
          2.61, 2.82, 3.03, 3.24, 3.49, 3.74, 3.99, 4.24, 4.54, 4.84, 5.14, 5.49]


def clamp(v, lo, hi):
    return max(lo, min(hi, v))


# ---------------------------------------------------------------- gear logic

class Gearbox:
    """Decides what to send to the trainer. Pure logic, no I/O.

    wheel: scale the wheel circumference the trainer uses (what QZ does on KICKRs).
    sim:   scale rolling, slope and wind terms so the pedals feel like the chosen ratio.
    """

    def __init__(self, physical, gear=12, method="wheel", weight=75.0):
        self.physical, self.gear, self.method = physical, gear, method
        self.weight = weight
        self.circ = 2070.0
        self.mode = "sim"
        self.sim = [weight, 0.004, 0.4]
        self.grade = 0.0
        self.level = 0
        self.resistance = 0.0
        self.ftms = None
        self.target = 0  # ERG watts

    @property
    def k(self):
        return RATIOS[self.gear - 1] / self.physical

    def wheel(self, k):
        return E005, b"\x48" + struct.pack("<H", int(clamp(self.circ * k * 10, 1000, 65535)))

    def render(self, k):
        """Commands that recreate the app's current request, felt through ratio k."""
        if self.mode == "ftms":
            d = self.ftms
            if d[0] == 0x11 and len(d) >= 7:
                wind, grade, crr, cw = struct.unpack("<hhBB", d[1:7])
                return [(FTMS_CP, b"\x11" + struct.pack(
                    "<hhBB", wind, int(clamp(round(grade * k), -4000, 4000)),
                    int(clamp(round(crr * k), 0, 255)), int(clamp(round(cw * k ** 3), 0, 255))))]
            if d[0] == 0x04 and len(d) == 2:
                return [(FTMS_CP, bytes([4, int(clamp(round(d[1] * k), 0, 255))]))]
            if d[0] == 0x04 and len(d) >= 3:
                v = struct.unpack("<h", d[1:3])[0]
                return [(FTMS_CP, b"\x04" + struct.pack("<h", int(clamp(round(v * k), 0, 1000))))]
            return [(FTMS_CP, d)]
        if self.mode == "resistance":
            r = clamp(self.resistance * k, 0, 1)
            return [(E005, b"\x40" + struct.pack("<H", int((1 - r) * 16383)))]
        if self.mode == "level" and k == 1:
            return [(E005, bytes([0x41, self.level]))]
        weight, crr, cw = self.sim
        grade = self.grade
        if self.mode == "level":  # approximation: Wahoo's own level curves are not public
            weight, crr, cw, grade = self.weight, 0.004, 0.4 * (1 + 0.35 * self.level), 0.0
        return [
            (E005, b"\x43" + struct.pack("<HHH", int(clamp(weight * 100, 0, 65535)),
                                         int(clamp(round(crr * k * 1000), 0, 65535)),
                                         int(clamp(round(cw * k ** 3 * 1000), 0, 65535)))),
            (E005, b"\x46" + struct.pack("<H", int((clamp(grade * k / 100, -1, 1) + 1) * 65535 / 2))),
        ]

    def apply(self):
        if self.mode == "erg":
            return []  # the trainer holds the watts; gears wait until ERG ends
        return [self.wheel(self.k)] if self.method == "wheel" else self.render(self.k)

    def shift(self, step):
        new = int(clamp(self.gear + step, 1, len(RATIOS)))
        if new == self.gear:
            return []
        self.gear = new
        return self.apply()

    def toggle_method(self):
        if self.method == "wheel":
            self.method = "sim"
            return [self.wheel(1)] + self.apply()
        self.method = "wheel"
        return ([] if self.mode == "erg" else self.render(1)) + self.apply()

    def reset(self):
        return [self.wheel(1)]

    def app_write(self, uuid, d):
        """App wrote d. Returns (writes, reply): writes are (uuid, data, is_internal);
        reply is a made-up trainer acknowledgement when the original isn't forwarded."""
        before = self.mode
        keep = [(uuid, d, False)]
        if not d:
            return keep, None
        op, geared = d[0], False
        if uuid == E005:
            if op == 0x42:
                self.mode = "erg"
                self.target = struct.unpack("<H", d[1:3])[0] if len(d) >= 3 else 0
            elif op == 0x48 and len(d) >= 3:
                self.circ = struct.unpack("<H", d[1:3])[0] / 10
                k = self.k if self.method == "wheel" else 1
                return [self.wheel(k) + (False,)], None
            elif op == 0x40 and len(d) >= 3:
                self.mode, geared = "resistance", True
                self.resistance = clamp(1 - struct.unpack("<H", d[1:3])[0] / 16383, 0, 1)
            elif op == 0x41 and len(d) >= 2:
                self.mode, self.level, geared = "level", d[1], True
            elif op == 0x43 and len(d) >= 7:
                w, c, a = struct.unpack("<HHH", d[1:7])
                self.mode, self.sim, geared = "sim", [w / 100, c / 1000, a / 1000], True
            elif op == 0x44 and len(d) >= 3:
                self.sim[1] = struct.unpack("<H", d[1:3])[0] / 1000
                geared = self.mode == "sim"
            elif op == 0x45 and len(d) >= 3:
                self.sim[2] = struct.unpack("<H", d[1:3])[0] / 1000
                geared = self.mode == "sim"
            elif op == 0x46 and len(d) >= 3:
                self.grade = (struct.unpack("<H", d[1:3])[0] / 65535 * 2 - 1) * 100
                geared = self.mode == "sim"
        elif uuid == FTMS_CP:
            if op == 0x05:
                self.mode = "erg"
                self.target = struct.unpack("<h", d[1:3])[0] if len(d) >= 3 else 0
            elif op == 0x12 and len(d) >= 3:
                self.circ = struct.unpack("<H", d[1:3])[0] / 10
                k = self.k if self.method == "wheel" else 1
                return [(uuid, b"\x12" + self.wheel(k)[1][1:], False)], None
            elif op in (0x04, 0x11):
                self.mode, self.ftms, geared = "ftms", d, True
        if not geared:
            return keep, None
        if self.method == "wheel":
            return keep + ([self.wheel(self.k) + (True,)] if self.mode != before or op in (0x41, 0x43) else []), None
        writes = self.render(self.k)
        if uuid == FTMS_CP:
            return [w + (False,) for w in writes], None
        return [w + (True,) for w in writes], bytes([1, op, 1])


# ------------------------------------------------------------- Zwift Ride buttons

def varint(b, i):
    v = s = 0
    while i < len(b) and s < 64:
        v |= (b[i] & 0x7F) << s
        s += 7
        i += 1
        if not b[i - 1] & 0x80:
            return v, i
    raise ValueError("bad varint")


def ride_buttons(frame):
    """Set of pressed button bits, or None if this isn't a Ride button frame."""
    if not frame or frame[0] != 0x23:
        return None
    i = 1
    try:
        while i < len(frame):
            tag, i = varint(frame, i)
            if tag & 7 == 0:
                v, i = varint(frame, i)
                if tag >> 3 == 1:
                    return ~v & 0xFFFFF
            elif tag & 7 == 2:
                n, i = varint(frame, i)
                i += n
            else:
                break
    except ValueError:
        pass
    return None


EASIER, HARDER = 0x0300, 0x3000  # left / right shift buttons (upper and lower)


# --------------------------------------------------------- Direct Connect server

class Dircon:
    def __init__(self, backend):
        self.backend = backend  # services(), read(), write(), subscribe()
        self.clients = {}

    @staticmethod
    def pack(op, seq, code=0, body=b""):
        return struct.pack(">BBBBH", 1, op, seq, code, len(body)) + body

    async def handle(self, reader, writer):
        log.info("app connected: %s", writer.get_extra_info("peername"))
        self.clients[writer] = set()
        try:
            while True:
                _, op, seq, code, n = struct.unpack(">BBBBH", await reader.readexactly(6))
                body = await reader.readexactly(n)
                after = []
                try:
                    rc, out = await self.request(writer, op, body, after)
                except Exception as e:
                    log.warning("request %d failed: %r", op, e)
                    rc, out = (6 if op == 4 else 2), b""
                log.debug("app op=%d body=%s -> rc=%d %s", op, body.hex(), rc, out.hex())
                writer.write(self.pack(op, seq, rc, out if rc == 0 else b""))
                for u, data in after:
                    self.notify(u, data)
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            log.info("app disconnected")
            self.clients.pop(writer, None)
            writer.close()

    async def request(self, writer, op, body, after):
        services = self.backend.services()
        if op == 1:
            return 0, b"".join(uuidlib.UUID(s).bytes for s in services)
        if op == 7:
            return 0, b""
        if op not in (2, 3, 4, 5):
            return 1, b""
        if len(body) < 16:
            return 2, b""
        raw, data = body[:16], body[16:]
        u = str(uuidlib.UUID(bytes=raw))
        if op == 2:
            if u not in services:
                return 3, b""
            return 0, raw + b"".join(uuidlib.UUID(c).bytes + bytes([f]) for c, f in services[u].items())
        flags = next((chars[u] for chars in services.values() if u in chars), None)
        if flags is None:
            return 4, b""
        if not flags & {3: 1, 4: 2, 5: 12}[op]:
            return 5, b""
        if op == 3:
            return 0, raw + await self.backend.read(u)
        if op == 4:
            reply = await self.backend.write(u, data)
            if reply:
                after.append((u, reply))
            return 0, raw
        if data[:1] == b"\x00":
            self.clients[writer].discard(u)
        else:
            await self.backend.subscribe(u)
            self.clients[writer].add(u)
        return 0, raw

    def notify(self, u, data):
        pkt = self.pack(6, 0, 0, uuidlib.UUID(u).bytes + data)
        for w, subs in list(self.clients.items()):
            if u in subs and not w.is_closing():
                w.write(pkt)


# ----------------------------------------------------- Bluetooth trainer (macOS)

class BlePeripheral:
    """Makes this Mac look like a Bluetooth trainer. Callbacks arrive on Apple's
    queue and are moved to the asyncio loop before touching anything."""

    def __init__(self, backend, name):
        self.backend, self.name = backend, name
        self.loop = asyncio.get_running_loop()
        self.chars, self.subs, self.queue = {}, {}, []
        self.pending = 0
        self.sent, self.blocked = {}, 0
        self.state = "starting"

    def start(self):
        import CoreBluetooth as CB
        from libdispatch import DISPATCH_QUEUE_SERIAL, dispatch_queue_create
        self.CB = CB
        self.delegate = make_delegate().alloc().init()
        self.delegate.owner = self
        self.manager = CB.CBPeripheralManager.alloc().initWithDelegate_queue_(
            self.delegate, dispatch_queue_create(b"ridegears.peripheral", DISPATCH_QUEUE_SERIAL))

    def post(self, fn, *args):
        self.loop.call_soon_threadsafe(fn, *args)

    def on_state(self, state):
        log.info("bluetooth peripheral state %s", state)
        if state != 5:  # 5 = powered on
            self.state = "off" if state == 4 else "not allowed" if state == 3 else "unavailable"
            return
        CB = self.CB
        self.manager.removeAllServices()
        self.chars, self.subs, self.queue = {}, {}, []
        # macOS reserves Device Information (180A) for itself
        services = {u: c for u, c in self.backend.services().items() if u != u16(0x180A)}
        self.pending = len(services)
        for su, chars in services.items():
            svc = CB.CBMutableService.alloc().initWithType_primary_(self.uid(su), True)
            out = []
            for cu, f in chars.items():
                real = self.backend.chars[cu].properties
                props = sum(bit for name, bit in (("read", 0x02), ("write-without-response", 0x04), ("write", 0x08),
                                                  ("notify", 0x10), ("indicate", 0x20)) if name in real)
                ch = CB.CBMutableCharacteristic.alloc().initWithType_properties_value_permissions_(
                    self.uid(cu), props, None, (1 if f & 1 else 0) | (2 if f & 2 else 0))
                self.chars.setdefault(cu, ch)
                out.append(ch)
            svc.setCharacteristics_(out)
            self.manager.addService_(svc)

    def on_service(self, error):
        if error:
            log.error("bluetooth service rejected: %s", error)
        self.pending -= 1
        if self.pending == 0:
            CB = self.CB
            ids = [self.uid(u) for u in self.backend.services() if u != u16(0x180A)]
            self.manager.startAdvertising_({CB.CBAdvertisementDataLocalNameKey: self.name,
                                            CB.CBAdvertisementDataServiceUUIDsKey: ids})

    def on_advertising(self, error):
        self.state = "failed" if error else "on"
        log.info("bluetooth advertising: %s", error or "on")

    def uid(self, u):
        """Short form for standard UUIDs: three long ones don't fit in one broadcast."""
        return self.CB.CBUUID.UUIDWithString_(u[4:8].upper() if u == u16(int(u[4:8], 16)) else u.upper())

    @staticmethod
    def full(cbuuid):
        s = str(cbuuid.UUIDString()).lower()
        return u16(int(s, 16)) if len(s) == 4 else s

    def on_subscribe(self, central, u, on):
        log.info("app %s %s over bluetooth", "subscribed to" if on else "left", u[4:8])
        s = self.subs.setdefault(u, set())
        if on:
            s.add(central)
            self.backend.spawn(self.backend.subscribe(u))
        else:
            s.discard(central)

    def on_read(self, request, u):
        self.backend.spawn(self.read(request, u))

    async def read(self, request, u):
        try:
            data = await self.backend.read(u)
            log.info("bluetooth read %s = %s", u[4:8], data.hex())
            request.setValue_(data[request.offset():])
            code = 0
        except Exception as e:
            log.warning("bluetooth read %s: %r", u[4:8], e)
            code = 0x0E
        self.manager.respondToRequest_withResult_(request, code)

    def on_writes(self, writes):
        self.backend.spawn(self.write(writes))

    async def write(self, writes):
        for u, data in writes:
            try:
                reply = await self.backend.write(u, data)
                if reply:
                    self.notify(u, reply)
            except Exception as e:
                log.warning("bluetooth write %s: %r", u[4:8], e)

    def notify(self, u, data):
        if self.subs.get(u):
            self.queue.append((u, data))
            del self.queue[:-40]
            self.flush()

    def flush(self):
        while self.queue:
            u, data = self.queue[0]
            try:
                ok = self.manager.updateValue_forCharacteristic_onSubscribedCentrals_(data, self.chars[u], None)
            except Exception as e:
                log.error("bluetooth send %s failed: %r", u[4:8], e)
                ok = True  # drop it rather than block everything behind it
            if not ok:
                self.blocked += 1
                return  # Apple calls back when there is room
            self.queue.pop(0)
            n = self.sent[u] = self.sent.get(u, 0) + 1
            if n <= 3 or n % 50 == 0:
                log.info("bluetooth sent %s #%d %s (blocked %d)", u[4:8], n, data.hex(), self.blocked)

    def connected(self):
        return any(self.subs.values())

    def close(self):
        self.manager.stopAdvertising()
        self.manager.removeAllServices()


_delegate_class = None


def make_delegate():
    global _delegate_class
    if _delegate_class:
        return _delegate_class
    import objc
    from Foundation import NSObject

    class RideGearsPeripheralDelegate(
            NSObject, protocols=[objc.protocolNamed("CBPeripheralManagerDelegate")]):
        def peripheralManagerDidUpdateState_(self, pm):
            self.owner.post(self.owner.on_state, int(pm.state()))

        def peripheralManager_didAddService_error_(self, pm, service, error):
            self.owner.post(self.owner.on_service, str(error) if error else None)

        def peripheralManagerDidStartAdvertising_error_(self, pm, error):
            self.owner.post(self.owner.on_advertising, str(error) if error else None)

        def peripheralManager_central_didSubscribeToCharacteristic_(self, pm, central, ch):
            self.owner.post(self.owner.on_subscribe, str(central.identifier()), self.owner.full(ch.UUID()), True)

        def peripheralManager_central_didUnsubscribeFromCharacteristic_(self, pm, central, ch):
            self.owner.post(self.owner.on_subscribe, str(central.identifier()), self.owner.full(ch.UUID()), False)

        def peripheralManager_didReceiveReadRequest_(self, pm, request):
            self.owner.post(self.owner.on_read, request, self.owner.full(request.characteristic().UUID()))

        def peripheralManager_didReceiveWriteRequests_(self, pm, requests):
            writes = [(self.owner.full(r.characteristic().UUID()), bytes(r.value() or b"")) for r in requests]
            # acknowledge first, so the trainer's own reply can't overtake it
            pm.respondToRequest_withResult_(requests[0], 0)
            self.owner.post(self.owner.on_writes, writes)

        def peripheralManagerIsReadyToUpdateSubscribers_(self, pm):
            self.owner.post(self.owner.flush)

    _delegate_class = RideGearsPeripheralDelegate
    return _delegate_class


# ---------------------------------------------------------------------- app

class App:
    def __init__(self, args):
        self.a = args
        self.box = Gearbox(args.chainring / args.cog, args.gear, args.method, args.weight)
        self.server = Dircon(self)
        self.ble = None
        self.trainer = None
        self.svc, self.chars = {}, {}
        self.subscribed = set()
        self.internal = []  # (uuid, opcode, time) replies the app must not see
        self.lock = asyncio.Lock()
        self.scan_lock = asyncio.Lock()
        self.rides = {}
        self.buttons = {}
        self.presses = []  # (half, step, time) not yet echoed by the other half
        self.watts, self.cadence, self.crank = 0, 0, None
        self.crank_time = 0.0
        self.stop = asyncio.Event()
        self.tasks = set()
        self.bt_problem = ""  # "denied" or "off" when macOS won't let us scan

    def spawn(self, coro):
        t = asyncio.ensure_future(coro)
        self.tasks.add(t)

        def done(t):
            self.tasks.discard(t)
            if not t.cancelled() and t.exception():
                log.error("task failed: %r", t.exception())
        t.add_done_callback(done)
        return t

    # backend for Dircon
    def services(self):
        return self.svc

    async def read(self, u):
        return bytes(await self.trainer.read_gatt_char(self.chars[u]))

    async def subscribe(self, u):
        if u in self.subscribed:
            return
        await self.trainer.start_notify(self.chars[u], lambda _c, d, u=u: self.on_trainer(u, bytes(d)))
        self.subscribed.add(u)

    async def write(self, u, data):
        async with self.lock:
            writes, reply = self.box.app_write(u, data)
            log.info("app -> %s %s [%s]", u[4:8], data.hex(), self.box.mode)
            await self.send(writes)
            return reply

    async def send(self, writes):
        for u, data, internal in writes:
            char = self.chars.get(u)
            if char is None or self.trainer is None:
                raise RuntimeError("trainer has no %s" % u[4:8])
            if internal:
                self.internal.append((u, data[0], time.monotonic()))
            log.info("  => trainer %s %s%s", u[4:8], data.hex(), " (gears)" if internal else "")
            await self.trainer.write_gatt_char(char, data, response="write" in char.properties)

    async def run_box(self, action):
        async with self.lock:
            writes = action()
            if self.trainer is None:
                return
            try:
                await self.send([w + (True,) for w in writes])
            except Exception as e:
                log.warning("gear command failed: %r", e)

    def on_trainer(self, u, d):
        if u == POWER:
            self.parse_power(d)
        elif u in (E005, FTMS_CP):
            log.info("  <= trainer %s %s", u[4:8], d.hex())
            now = time.monotonic()
            self.internal = [x for x in self.internal if now - x[2] < 1.5]
            for x in self.internal:
                if len(d) > 1 and x[0] == u and x[1] == d[1]:
                    self.internal.remove(x)
                    return
        self.server.notify(u, d)
        if self.ble:
            self.ble.notify(u, d)

    def parse_power(self, d):
        if len(d) < 4:
            return
        flags, self.watts = struct.unpack("<Hh", d[:4])
        i = 4 + (1 if flags & 1 else 0) + (2 if flags & 4 else 0) + (6 if flags & 16 else 0)
        now = time.monotonic()
        if flags & 32 and len(d) >= i + 4:
            revs, t = struct.unpack("<HH", d[i:i + 4])
            if self.crank and t != self.crank[1]:
                dt = ((t - self.crank[1]) & 0xFFFF) / 1024
                self.cadence = round(((revs - self.crank[0]) & 0xFFFF) * 60 / dt)
                self.crank_time = now
            self.crank = (revs, t)
        if now - self.crank_time > 3:
            self.cadence = 0

    # Bluetooth
    async def find(self, match):
        from bleak import BleakScanner
        async with self.scan_lock:
            try:
                dev = await BleakScanner.find_device_by_filter(match, timeout=8)
            except Exception as e:
                text = str(e).lower()
                self.bt_problem = ("denied" if "authoriz" in text or "denied" in text
                                   else "off" if "off" in text else "")
                raise
            self.bt_problem = ""
            return dev

    async def keep_trainer(self):
        from bleak import BleakClient
        want = self.a.trainer.lower()

        def match(dev, adv):
            name = adv.local_name or dev.name or ""
            return want in name.lower() and name != self.a.name
        while not self.stop.is_set():
            try:
                dev = await self.find(match)
                if dev is None:
                    continue
                gone = asyncio.Event()
                async with BleakClient(dev, disconnected_callback=lambda _c: gone.set()) as c:
                    await self.trainer_ready(c, dev.name)
                    await gone.wait()
            except Exception as e:
                log.warning("trainer: %r", e)
                await asyncio.sleep(2)
            finally:
                if self.trainer:
                    log.warning("trainer disconnected, reconnecting")
                self.trainer = None
                self.watts = self.cadence = 0

    async def trainer_ready(self, c, name):
        svc, chars = {}, {}
        for s in c.services:
            log.info("trainer service %s", s.uuid)
            if s.uuid.lower() not in MIRRORED:
                continue
            entry = svc.setdefault(s.uuid.lower(), {})
            for ch in s.characteristics:
                p = ch.properties
                f = (1 if "read" in p else 0) | (4 if "notify" in p else 0) | (12 if "indicate" in p else 0)
                f |= 2 if "write" in p or "write-without-response" in p else 0
                entry[ch.uuid.lower()] = f
                chars.setdefault(ch.uuid.lower(), ch)
                log.info("   char %s %s", ch.uuid, p)
        old, self.subscribed = self.subscribed, set()
        self.svc, self.chars, self.trainer = svc, chars, c
        for u in sorted(old | {POWER, E005}):
            if u in chars:
                try:
                    await self.subscribe(u)
                except Exception as e:
                    log.warning("subscribe %s: %r", u[4:8], e)
        if E005 not in chars:
            log.error("no Wahoo control characteristic: gears will not work on this trainer")
            return
        async with self.lock:
            await self.send([(E005, b"\x20\xee\xfc", True)])
            await asyncio.sleep(0.5)
            if self.box.mode != "erg":
                await self.send([w + (True,) for w in self.box.render(1)])
            await self.send([w + (True,) for w in self.box.apply()])
        log.info("trainer ready: %s", name)

    async def keep_rides(self):
        def match(dev, adv):
            name = (adv.local_name or dev.name or "").upper()
            return name.startswith(("ZWIFT RIDE", "ZWIFT SF2")) and dev.address not in self.rides
        while not self.stop.is_set():
            try:
                if len(self.rides) < 2:
                    dev = await self.find(match)
                    if dev:
                        self.rides[dev.address] = "connecting"
                        self.spawn(self.ride(dev))
            except Exception as e:
                log.warning("ride scan: %r", e)
            # the second handlebar half is optional, so look for it less often
            await asyncio.sleep(20 if self.rides else 1)

    async def ride(self, dev):
        from bleak import BleakClient
        gone = asyncio.Event()
        try:
            async with BleakClient(dev, disconnected_callback=lambda _c: gone.set()) as c:
                chars = {ch.uuid.lower(): ch for s in c.services for ch in s.characteristics}
                for u in (ZWIFT_ASYNC, ZWIFT_TX):
                    if u in chars:
                        await c.start_notify(chars[u], lambda _c, d: self.on_ride(dev.address, bytes(d)))
                await c.write_gatt_char(chars[ZWIFT_RX], b"RideOn", response=False)
                self.rides[dev.address] = "ok"
                log.info("Zwift Ride ready: %s", dev.name)
                await gone.wait()
        except Exception as e:
            log.warning("ride: %r", e)
        finally:
            log.info("Zwift Ride gone: %s", dev.name)
            self.rides.pop(dev.address, None)
            self.buttons.pop(dev.address, None)

    def on_ride(self, addr, frame):
        now_down = ride_buttons(frame)
        if now_down is None:
            return
        pressed = now_down & ~self.buttons.get(addr, 0)
        self.buttons[addr] = now_down
        if not pressed:
            return
        log.info("ride buttons 0x%05x frame %s", pressed, frame.hex())
        step = (1 if pressed & HARDER else 0) - (1 if pressed & EASIER else 0)
        if not step:
            return
        t = time.monotonic()
        # Both halves report the same press, up to ~0.2 s apart. Pair each echo with one press.
        self.presses = [x for x in self.presses if t - x[2] < 0.5]
        for x in self.presses:
            if x[0] != addr and x[1] == step:
                self.presses.remove(x)
                log.info("  same press from the other half, ignored")
                return
        self.presses.append((addr, step, t))
        self.shift(step)

    def shift(self, step):
        self.spawn(self.run_box(lambda: self.box.shift(step)))

    # terminal
    def key(self, data):
        if data in (b"\x1b[A", b"+", b"="):
            self.shift(1)
        elif data in (b"\x1b[B", b"-"):
            self.shift(-1)
        elif data in (b"m", b"M"):
            self.spawn(self.run_box(self.box.toggle_method))
        elif data in (b"l", b"L"):
            self.copy_log()
        elif data in (b"q", b"Q"):
            self.stop.set()

    def copy_log(self):
        try:
            subprocess.run(["pbcopy"], input=MEMORY.text().encode(), check=True, timeout=5)
            if sys.stdout:
                print("\nLog copied. Paste it with Cmd+V.")
            return True
        except (OSError, subprocess.SubprocessError) as e:
            log.warning("could not copy the log: %r", e)
            if sys.stdout:
                print("\nCould not copy the log: %r" % e)
            return False

    def mode_text(self):
        b = self.box
        return {"erg": "ERG: gears inactive", "level": "Level %d" % b.level,
                "resistance": "Resistance", "ftms": "Level/slope"}.get(b.mode, "Slope")

    async def status(self):
        while not self.stop.is_set():
            ok = lambda v: "OK" if v else "--"
            line = "KICKR %s | Ride %s | SYSTM %s | GEAR %2d/24 | %3dW %3drpm | %s, %s | BT %s" % (
                ok(self.trainer), ok("ok" in self.rides.values()), ok(self.server.clients or (self.ble and self.ble.connected())),
                self.box.gear, self.watts, self.cadence, self.mode_text(), self.box.method,
                self.ble.state if self.ble else "--")
            sys.stdout.write("\r\x1b[2K" + line)
            sys.stdout.flush()
            await asyncio.sleep(0.25)

    async def run(self):
        loop = asyncio.get_running_loop()
        terminal = not getattr(self.a, "window", False)
        if threading.current_thread() is threading.main_thread():
            for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                loop.add_signal_handler(s, self.stop.set)
        old = srv = None
        if terminal and sys.stdin.isatty():
            import termios
            import tty
            fd = sys.stdin.fileno()
            old = termios.tcgetattr(fd)
            tty.setcbreak(fd)
            loop.add_reader(fd, lambda: self.key(os.read(fd, 8)))
        if terminal:  # the window version is Bluetooth only, so macOS asks for no network access
            srv = await asyncio.start_server(self.server.handle, "0.0.0.0", self.a.port)
        adv = None
        workers = [self.spawn(self.keep_trainer()), self.spawn(self.keep_rides())]
        if terminal:
            workers.append(self.spawn(self.status()))
        try:
            while not self.trainer and not self.stop.is_set():
                await asyncio.sleep(0.2)
            if not self.stop.is_set():
                if terminal:
                    adv = await self.advertise()
                self.start_ble()
            await self.stop.wait()
        finally:
            if adv and adv.returncode is None:
                adv.terminate()
            if srv:
                srv.close()
            if self.ble:
                self.ble.close()
            if terminal:
                print("\nRestoring trainer...")
            try:
                await asyncio.wait_for(self.run_box(self.box.reset), 3)
            except asyncio.TimeoutError:
                log.warning("could not restore wheel size")
            for w in workers + list(self.tasks):
                w.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
            if old:
                termios.tcsetattr(fd, termios.TCSADRAIN, old)

    def start_ble(self):
        if sys.platform != "darwin":
            return
        try:
            ble = BlePeripheral(self, self.a.name)
            ble.start()
            self.ble = ble
        except Exception as e:
            log.exception("bluetooth trainer failed: %r", e)

    async def advertise(self):
        if not shutil.which("dns-sd"):
            log.error("dns-sd not found (it ships with macOS); the app cannot discover this trainer")
            return None
        return await asyncio.create_subprocess_exec(
            "dns-sd", "-R", self.a.name, "_wahoo-fitness-tnp._tcp", "local", str(self.a.port),
            "ble-service-uuids=" + ",".join(self.svc), "mac-address=02-00-00-00-47-01",
            "serial-number=RIDEGEARS1",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)


def start_logging(path):
    logging.basicConfig(filename=path, filemode="w", level=logging.INFO,
                        format="%(asctime)s.%(msecs)03d %(message)s", datefmt="%H:%M:%S")
    log.setLevel(logging.DEBUG)
    MEMORY.setFormatter(logging.getLogger().handlers[0].formatter)
    logging.getLogger().addHandler(MEMORY)
    log.info("ridegears %s, python %s, log %s", VERSION, sys.version.split()[0], os.path.abspath(path))


def main():
    p = argparse.ArgumentParser(description="Zwift Ride virtual gears for Wahoo SYSTM")
    p.add_argument("--chainring", type=float, default=42, help="front teeth (default 42)")
    p.add_argument("--cog", type=float, default=14, help="rear cog teeth (default 14)")
    p.add_argument("--gear", type=int, default=12, choices=range(1, 25), metavar="1-24", help="starting gear")
    p.add_argument("--method", choices=["wheel", "sim"], default="wheel")
    p.add_argument("--weight", type=float, default=75, help="rider + bike, kg")
    p.add_argument("--trainer", default="KICKR", help="part of the trainer's Bluetooth name")
    p.add_argument("--name", default="KICKR GEARS", help="name shown in SYSTM")
    p.add_argument("--port", type=int, default=36866)
    p.add_argument("--log", default="ridegears.log")
    a = p.parse_args()
    start_logging(a.log)
    print("Zwift Ride gears " + VERSION + ". Up/Down arrows also shift, m = change method, "
          "L = copy log, q = quit.")
    print("Wake the trainer (pedal) and the Ride (press a button).\n")

    async def start():  # build App inside the loop: Python 3.9 ties locks to it
        await App(a).run()
    asyncio.run(start())


if __name__ == "__main__":
    main()
