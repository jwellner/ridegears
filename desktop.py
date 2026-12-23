"""Ridegears for Mac: a window on top of ridegears.py.
SPDX-License-Identifier: GPL-3.0-only
"""
import asyncio
import json
import logging
import os
import subprocess
import sys
import threading
import types

import ridegears

log = ridegears.log
HOME = os.path.expanduser("~/Library")
SETTINGS = os.path.join(HOME, "Application Support", "Ridegears", "settings.json")
LOG = os.path.join(HOME, "Logs", "Ridegears", "ridegears.log")
DEFAULTS = {"chainring": 42, "cog": 14, "method": "wheel"}


def clean(raw):
    """Settings with anything missing or nonsensical replaced by the default."""
    out = dict(DEFAULTS)
    raw = raw if isinstance(raw, dict) else {}
    for key, low, high in (("chainring", 20, 70), ("cog", 9, 40)):
        try:
            value = int(raw[key])
        except (KeyError, TypeError, ValueError):
            continue
        if low <= value <= high:
            out[key] = value
    if raw.get("method") in ("wheel", "sim"):
        out["method"] = raw["method"]
    return out


def load_settings():
    try:
        with open(SETTINGS) as f:
            return clean(json.load(f))
    except (OSError, ValueError):
        return dict(DEFAULTS)


class Backend:
    """Runs the gear and Bluetooth code on its own thread, away from the window."""

    def __init__(self, settings):
        self.settings = settings
        self.app = self.loop = None
        self.ready = threading.Event()
        self.thread = threading.Thread(target=self.main, daemon=True)

    def start(self):
        self.thread.start()
        self.ready.wait(5)

    def main(self):
        async def go():
            self.loop = asyncio.get_running_loop()
            self.app = ridegears.App(types.SimpleNamespace(
                gear=12, weight=75, trainer="KICKR", name="KICKR GEARS", port=0, window=True, **self.settings))
            self.ready.set()
            await self.app.run()
        try:
            asyncio.run(go())
        except Exception:
            log.exception("backend stopped")
        finally:
            self.ready.set()

    def call(self, fn, *args):
        if self.loop and self.thread.is_alive():
            self.loop.call_soon_threadsafe(fn, *args)

    def stop(self):
        """Blocks until the trainer has its normal wheel size back."""
        if self.app:
            self.call(self.app.stop.set)
        self.thread.join(6)

    def apply(self, settings):
        self.settings = settings
        app = self.app

        def change():
            app.box.physical = settings["chainring"] / settings["cog"]
            if settings["method"] != app.box.method:
                return app.box.toggle_method()
            return app.box.apply()
        self.call(lambda: app.spawn(app.run_box(change)))


class Api:
    """What the page can call."""

    def __init__(self, backend):
        self._backend = backend  # underscore: keeps pywebview from exposing it to the page

    def state(self):
        b, a = self._backend, self._backend.app
        if a is None or not b.thread.is_alive():
            return {"crashed": True}
        ble = a.ble
        problem = a.bt_problem or {"not allowed": "denied", "off": "off", "failed": "broadcast",
                                   "unavailable": "broadcast"}.get(ble.state if ble else "", "")
        return {"trainer": bool(a.trainer), "ride": "ok" in a.rides.values(),
                "systm": bool(ble and ble.connected()), "problem": problem,
                "gear": a.box.gear, "ratios": ridegears.RATIOS, "watts": a.watts, "cadence": a.cadence,
                "mode": a.box.mode, "target": a.box.target, "version": ridegears.VERSION}

    def shift(self, step):
        self._backend.call(self._backend.app.shift, 1 if step > 0 else -1)

    def settings(self):
        return self._backend.settings

    def save(self, raw):
        new = clean(raw)
        try:
            os.makedirs(os.path.dirname(SETTINGS), exist_ok=True)
            with open(SETTINGS, "w") as f:
                json.dump(new, f)
        except OSError as e:
            log.warning("could not save settings: %r", e)
        self._backend.apply(new)
        return new

    def copy_log(self):
        return bool(self._backend.app.copy_log())


def main():
    import webview
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    ridegears.start_logging(LOG)
    here = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(here, "ui.html"), encoding="utf-8") as f:
        page = f.read()
    try:  # keep the screen on during a ride; ends by itself when this app does
        subprocess.Popen(["caffeinate", "-di", "-w", str(os.getpid())])
    except OSError:
        pass
    backend = Backend(load_settings())
    backend.start()
    window = webview.create_window("Ridegears", html=page, js_api=Api(backend), width=880, height=600,
                                   min_size=(520, 420), background_color="#16191B")
    window.events.closing += backend.stop  # also runs on Cmd+Q, before macOS ends the app
    webview.start()
    backend.stop()
    logging.shutdown()


if __name__ == "__main__":
    main()
