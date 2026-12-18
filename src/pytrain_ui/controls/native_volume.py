#
# Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
# SPDX-License-Identifier: LGPL-3.0-only
#
"""Exclusive Deck volume keys, with all other input forwarded through uinput."""

from __future__ import annotations

import importlib
import logging
import queue
import select
import sys
import threading
import time
from pathlib import Path

log = logging.getLogger(__name__)

VOLUME_KEYS = {114: "volume_down", 115: "volume_up"}
VOLUME_REPEAT_INTERVAL = 0.2
VIRTUAL_KEYBOARD_NAME = "PyCab preserved Deck keys"


def is_deck_hardware() -> bool:
    """Identify the physical Deck rather than capturing a desktop media keyboard."""
    if sys.platform != "linux":
        return False
    try:
        dmi = Path("/sys/class/dmi/id")
        return (dmi / "sys_vendor").read_text().strip() == "Valve" and (dmi / "product_name").read_text().strip() in {
            "Jupiter",
            "Galileo",
        }
    except OSError:
        return False


class VolumeKeyReader:
    """Own the physical keyboard and its forwarding device on one daemon thread.

    The UI consumes bounded, timestamped volume impulses. Kernel repeat events
    supply held-key repetition; releases never leave a UI timer running. Closing
    the physical descriptor releases EVIOCGRAB, including on process exit.
    """

    def __init__(self, *, backend=None, clock=time.monotonic, ready=select.select) -> None:
        self._backend = backend
        self._clock = clock
        self._ready = ready
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._events: queue.Queue[tuple[int, float]] = queue.Queue(maxsize=32)
        self._cleanup: list = []
        self._last_error: str | None = None

    def start(self) -> None:
        if self._thread is not None or not is_deck_hardware():
            return
        self._thread = threading.Thread(target=self.run, name="deck-volume-keys", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        # The worker wakes within 100 ms. Never wait for device I/O on the UI thread.
        self._stop_event.set()
        if self._thread is not None and not self._thread.is_alive():
            self._close_pending()

    def drain(self) -> list[int]:
        keys = []
        while True:
            try:
                code, timestamp = self._events.get_nowait()
            except queue.Empty:
                return keys
            if not self._stop_event.is_set() and self._clock() - timestamp <= 0.5:
                keys.append(code)

    def _warn(self, message: str) -> None:
        if message != self._last_error:
            log.warning("Native Deck volume keys: %s", message)
            self._last_error = message

    def _close_pending(self) -> None:
        for resource in tuple(self._cleanup):
            try:
                resource.close()
            except Exception:
                log.warning("Native Deck volume-key cleanup failed; retained for retry", exc_info=True)
            else:
                self._cleanup.remove(resource)

    def _find_keyboard(self):
        # On Deck, these are i8042 keys, separate from the USB Steam controller.
        # Match physical bus and capabilities, never a fixed event number or a
        # virtual forwarding device. Detection and enumeration run off the UI thread.
        for path in self._backend.list_devices():
            device = self._backend.InputDevice(path)
            self._cleanup.append(device)
            keys = device.capabilities().get(self._backend.ecodes.EV_KEY, [])
            if device.info.bustype == 0x11 and VOLUME_KEYS.keys() <= set(keys):
                return device
            device.close()
            self._cleanup.remove(device)
        raise OSError("no readable Deck volume keyboard; check input-device permissions")

    def run(self) -> None:
        try:
            if self._backend is None:
                self._backend = importlib.import_module("evdev")
        except ImportError:
            self._warn("evdev is unavailable; install the Linux dependencies and restart PyCab")
            return
        while not self._stop_event.is_set():
            try:
                self.capture()
            except Exception as exc:
                self._warn(f"{exc}; normal Deck keys remain available when capture cannot start")
            finally:
                self._close_pending()
            if self._cleanup or self._stop_event.wait(1.0):
                return

    def capture(self) -> None:
        """Create the mirror before grabbing; any setup failure leaves native input alone."""
        device = self._find_keyboard()
        e = self._backend.ecodes
        # EV_REP is not cloned: the physical keyboard already supplies repeats.
        # Otherwise both keyboards could generate duplicate held-key events.
        mirror = self._backend.UInput.from_device(
            device,
            name=VIRTUAL_KEYBOARD_NAME,
            filtered_types=(e.EV_SYN, e.EV_FF, e.EV_REP),
        )
        self._cleanup.append(mirror)
        # Let udev and desktop consumers attach while the physical keys still work.
        if self._stop_event.wait(0.2):
            return
        # Avoid transferring a key already held by the desktop to a new device.
        while device.active_keys():
            if self._stop_event.wait(0.05):
                return
        if self._stop_event.is_set():
            return
        # Discard history from before capture. The physical keyboard was still
        # delivering it to the desktop; forwarding it again would duplicate it.
        try:
            for _event in device.read():
                pass
        except BlockingIOError:
            pass
        device.grab()
        self._last_error = None
        log.info("Native Deck volume keys captured from %s; other keys forwarded", device.path)
        forwarded = set()
        scans = []
        dropped = False
        last_volume = {}

        def reconcile() -> None:
            # Recover non-volume key state after SYN_DROPPED, and cover the
            # narrow key-down race between the initial snapshot and EVIOCGRAB.
            active = set(device.active_keys()) - VOLUME_KEYS.keys()
            for code in forwarded - active:
                mirror.write(e.EV_KEY, code, 0)
            for code in active - forwarded:
                mirror.write(e.EV_KEY, code, 1)
            forwarded.clear()
            forwarded.update(active)
            mirror.syn()

        try:
            reconcile()
            while not self._stop_event.is_set():
                readable, _, _ = self._ready([device], [], [], 0.1)
                if not readable:
                    continue
                try:
                    events = list(device.read())
                except BlockingIOError:
                    continue
                for event in events:
                    if event.type == e.EV_SYN and event.code == e.SYN_DROPPED:
                        scans.clear()
                        dropped = True
                        continue
                    if dropped:
                        if event.type == e.EV_SYN and event.code == e.SYN_REPORT:
                            reconcile()
                            last_volume.clear()
                            dropped = False
                        continue
                    if event.type == e.EV_MSC and event.code == e.MSC_SCAN:
                        scans.append(event)
                        continue
                    if event.type == e.EV_KEY and event.code in VOLUME_KEYS:
                        # Suppress both the volume key and its preceding scan
                        # code. Neither may reach Steam/KDE through the mirror.
                        scans.clear()
                        now = self._clock()
                        if event.value == 0:
                            last_volume.pop(event.code, None)
                        elif event.value == 1 or (
                            event.value == 2 and now - last_volume.get(event.code, now) >= VOLUME_REPEAT_INTERVAL
                        ):
                            last_volume[event.code] = now
                            try:
                                self._events.put_nowait((event.code, now))
                            except queue.Full:
                                pass
                        continue
                    for scan in scans:
                        mirror.write_event(scan)
                    scans.clear()
                    mirror.write_event(event)
                    if event.type == e.EV_KEY:
                        if event.value == 0:
                            forwarded.discard(event.code)
                        else:
                            forwarded.add(event.code)
        finally:
            # A forwarded modifier/power key must not remain down when the
            # mirror disappears. Always close the source even if this fails.
            try:
                for code in forwarded:
                    mirror.write(e.EV_KEY, code, 0)
                mirror.syn()
            except OSError:
                log.warning("Could not release forwarded Deck keys", exc_info=True)
            try:
                device.ungrab()
            except OSError:
                log.warning("Could not ungrab Deck keyboard; closing its descriptor", exc_info=True)
