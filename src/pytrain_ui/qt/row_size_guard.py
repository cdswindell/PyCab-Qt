#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Private admission guard for the shared QML roster row-size controls.

This is not a general callback-return service. Deferred-delete events explicitly
forced by arbitrary Python callbacks do not provide that guarantee. The supported
path is the application's QML controls and ordinary/nested Qt event processing.
"""

import logging
from dataclasses import dataclass, field
from functools import partial
from threading import Lock, get_ident
from weakref import ref

from PySide6.QtCore import QEvent, QObject, QTimer, Qt, Signal, Slot
from PySide6.QtQuick import QQuickWindow
from shiboken6 import delete, getCppPointer, isValid

log = logging.getLogger(__name__)


class _Frames:
    """Render-thread callbacks only touch these locked primitive values."""

    def __init__(self):
        self._lock = Lock()
        self._committed = self._synchronized = self._painted = 0

    def commit(self):
        with self._lock:
            self._committed += 1
            return self._committed

    def synchronized(self):
        with self._lock:
            self._synchronized = self._committed

    def swapped(self):
        with self._lock:
            self._painted = max(self._painted, self._synchronized)

    def complete(self, generation):
        with self._lock:
            return self._painted >= generation


@dataclass
class _Host:
    window: ref
    frames: _Frames = field(default_factory=_Frames)
    connections: list = field(default_factory=list)


def _retired(guard_ref, lifecycle, key, *_args):
    if not lifecycle["alive"]:
        return
    guard = guard_ref()
    if guard is not None and isValid(guard):
        guard._retire(key)


def _destroyed(guard_ref, key, *_args):
    guard = guard_ref()
    if guard is not None and isValid(guard):
        guard._remove_host(key)


def _guard_destroyed(lifecycle, hosts, *_args):
    lifecycle["alive"] = False
    for host in hosts.values():
        for connection in host.connections:
            try:
                QObject.disconnect(connection)
            except RuntimeError:
                log.exception("Unable to disconnect a retired row-size window observation")


class RowSizeGuard(QObject):
    """Stage row-size intent without publishing partially applied preferences."""

    stateChanged = Signal()
    _returnsChanged = Signal()
    TIMEOUT_MS = 3000
    MAX_RETURN_TOKENS = 1024

    def __init__(self, preferences, application):
        installed = vars(application).get("_pycab_row_size_guard")
        previous = installed() if installed is not None else None
        if previous is not None and isValid(previous) and not previous._closed:
            raise RuntimeError("The application already has a shared row-size guard")
        super().__init__(preferences)
        self._preferences = ref(preferences)
        self._application = ref(application)
        self._gui_thread = get_ident()
        self._hosts = {}
        self._lifecycle = {"alive": True}
        self.destroyed.connect(partial(_guard_destroyed, self._lifecycle, self._hosts))
        self._tokens = set()
        self._owned_tokens = {}
        self._saturated = False
        self._token_highwater = 0
        self._filter_installed = False
        self._sequence = 0
        self._advancing = False
        self._revision = 0
        self._observing = False
        self._ready = self._closed = False
        self._phase = ""
        self._size = ""
        self._owner = None
        self._quorum = {}
        self._participants = set()
        self._status = ""
        self._next = None
        self._deadline = QTimer(self)
        self._deadline.setSingleShot(True)
        self._deadline.timeout.connect(self._timeout)
        self._returnsChanged.connect(self._advance, Qt.ConnectionType.QueuedConnection)
        application._pycab_row_size_guard = ref(self)

    @property
    def pending(self):
        return bool(self._phase)

    @property
    def status(self):
        return self._status

    def _assert_gui(self):
        if get_ident() != self._gui_thread:
            raise RuntimeError("Row-size changes must run on the GUI thread")

    def eventFilter(self, receiver, event):
        # Qt restricts application event filters to GUI-thread delivery. Unlike a
        # Python notify override, this does not intercept the QML loader thread.
        if (
            self._closed
            or not self._ready
            or self._observing
            or receiver is self
            or receiver is self._deadline
            or event.type() in (QEvent.Type.DeferredDelete, QEvent.Type.ChildAdded, QEvent.Type.ChildRemoved)
        ):
            return False
        self._assert_gui()
        # Publishing our own setting produces many synchronous QML wrapper
        # metadata notifications. They are inside _apply_size, whose _advancing
        # fence forbids nested admission; the POST frame quorum is armed only
        # after that batch returns. Do not retain a QObject for each notification.
        # Outside this exact phase they remain observed like every GUI delivery.
        if self._advancing and self._phase == "after" and event.type() == QEvent.Type.DynamicPropertyChange:
            return False
        if self._saturated:
            return False
        if len(self._tokens) >= self.MAX_RETURN_TOKENS:
            self._saturated = True
            if self.pending:
                self._fail("the interface is busy")
            return False
        self._observing = True
        try:
            self._sequence += 1
            key = self._sequence
            token = QObject(self)
            self._tokens.add(key)
            self._owned_tokens[key] = token
            self._token_highwater = max(self._token_highwater, len(self._tokens))
            token.destroyed.connect(partial(_retired, ref(self), self._lifecycle, key))
            token.deleteLater()
        finally:
            self._observing = False
        return False

    def _retire(self, key):
        self._assert_gui()
        self._tokens.discard(key)
        self._owned_tokens.pop(key, None)
        if not self._tokens:
            self._saturated = False
        if not self._closed and self._phase == "before" and not self._tokens:
            self._returnsChanged.emit()

    def register(self, window):
        self._assert_gui()
        if self._closed or not isinstance(window, QQuickWindow) or not isValid(window):
            return
        key = getCppPointer(window)[0]
        if key in self._hosts:
            return
        host = _Host(ref(window))
        self._hosts[key] = host
        for signal, callback, connection in (
            (window.afterSynchronizing, host.frames.synchronized, Qt.ConnectionType.DirectConnection),
            (window.frameSwapped, host.frames.swapped, Qt.ConnectionType.DirectConnection),
            (window.frameSwapped, self._advance, Qt.ConnectionType.QueuedConnection),
            (window.visibleChanged, self._host_changed, Qt.ConnectionType.AutoConnection),
            (window.destroyed, partial(_destroyed, ref(self), key), Qt.ConnectionType.AutoConnection),
        ):
            host.connections.append(signal.connect(callback, connection))
        # Construction of a new host can itself be arranging shared views. Never
        # count an old quorum as confirmation of its newly introduced layout.
        if self.pending:
            self._fail("a new window opened")

    def start(self, windows):
        self._assert_gui()
        for window in windows:
            self.register(window)
        application = self._application()
        if self._closed or application is None or not isValid(application):
            return
        self._ready = True
        if not self._filter_installed:
            application.installEventFilter(self)
            self._filter_installed = True

    def request(self, size, owner=None, *, require_owner=False):
        self._assert_gui()
        if self._closed:
            return
        self._revision += 1
        revision = self._revision
        self._status = ""
        if self._saturated:
            self._status = "Row height unchanged: the interface is busy. Try again."
            self.stateChanged.emit()
            return
        if not self._ready:
            self._status = "Row height unchanged: the window is still starting. Try again."
            self.stateChanged.emit()
            return
        if owner is not None and isinstance(owner, QQuickWindow) and isValid(owner):
            self.register(owner)
            # Registration can cancel an older phase and synchronously notify
            # listeners. Never let this older call overwrite their newer intent
            # or resume after a listener closes the shared owner.
            if self._closed or not self._lifecycle["alive"] or revision != self._revision:
                return
            if not isValid(owner):
                self._status = "Row height unchanged: the window closed. Try again."
                self.stateChanged.emit()
                return
            self._status = ""
            owner_key = getCppPointer(owner)[0]
        else:
            owner_key = None
            if require_owner:
                self._status = "Row height unchanged: the window is unavailable. Try again."
                self.stateChanged.emit()
                return
        visible = self._visible_hosts()
        if not visible or (owner_key is not None and owner_key not in visible):
            self._status = "Row height unchanged: the window is not visible. Try again."
            self.stateChanged.emit()
            return
        if self._phase == "after":
            self._next = (size, owner_key)
            self.stateChanged.emit()
            return
        preferences = self._preferences()
        if preferences is None or not isValid(preferences):
            return
        if size == preferences.preferredSize:
            self._finish()
            return
        self._size = size
        self._owner = owner_key
        self._phase = "before"
        self._participants = set(visible)
        self._quorum = {}
        self._deadline.start(self.TIMEOUT_MS)
        self.stateChanged.emit()
        self._returnsChanged.emit()

    def _window(self, key, host):
        window = host.window()
        if window is not None and isValid(window):
            return window
        # QML can discard a borrowed Python wrapper while its native window is
        # still engine-owned. Resolve through the public window registry without
        # extending the lifetime of a Python-owned host.
        application = self._application()
        if application is None or not isValid(application):
            return None
        windows = getattr(application, "allWindows", None)
        if not callable(windows):
            return None
        for candidate in windows():
            if isValid(candidate) and getCppPointer(candidate)[0] == key:
                return candidate
        return None

    def _visible_hosts(self):
        return {
            key: host
            for key, host in self._hosts.items()
            if (window := self._window(key, host)) is not None
            and isValid(window)
            and window.isVisible()
            and window.isExposed()
        }

    @Slot()
    def _host_changed(self):
        self._assert_gui()
        if self.pending and any(key not in self._visible_hosts() for key in self._participants):
            self._fail("a window was hidden")

    def _remove_host(self, key):
        self._assert_gui()
        self._hosts.pop(key, None)
        if self.pending and (key == self._owner or key in self._participants):
            self._fail("a window closed")

    def _arm_frames(self):
        visible = self._visible_hosts()
        if not visible or set(visible) != self._participants:
            self._fail("a window is no longer visible")
            return
        self._quorum = {key: host.frames.commit() for key, host in visible.items()}
        for key, host in visible.items():
            window = self._window(key, host)
            if window is None:
                self._fail("a window closed")
                return
            window.update()

    @Slot()
    def _advance(self):
        self._assert_gui()
        if self._advancing:
            return
        self._advancing = True
        try:
            self._advance_once()
        finally:
            self._advancing = False

    def _advance_once(self):
        if self._closed or not self.pending:
            return
        if self._phase == "before" and self._tokens:
            return
        if not self._quorum:
            self._arm_frames()
            return
        visible = self._visible_hosts()
        if set(visible) != set(self._quorum):
            self._fail("the visible windows changed")
            return
        if not all(visible[key].frames.complete(generation) for key, generation in self._quorum.items()):
            return
        if self._phase == "before":
            preferences = self._preferences()
            if preferences is None or not isValid(preferences):
                self._finish()
                return
            # Establish the post-apply phase BEFORE emitting application signals:
            # a reentrant request is the next intent, not part of this commit.
            self._phase = "after"
            self._quorum = {}
            self._deadline.start(self.TIMEOUT_MS)
            preferences._apply_size(self._size)
            if self._phase == "after":
                self._arm_frames()
        else:
            self._finish()

    @Slot()
    def _timeout(self):
        self._assert_gui()
        if self.pending:
            self._fail("layout confirmation timed out")

    def _fail(self, reason):
        applied = self._phase == "after"
        self._next = None
        self._status = (
            f"Row height applied, but layout was not confirmed: {reason}."
            if applied
            else f"Row height unchanged: {reason}. Try again."
        )
        self._finish()

    def _finish(self):
        following = self._next
        revision = self._revision
        self._next = None
        self._deadline.stop()
        self._phase = ""
        self._quorum.clear()
        self._participants.clear()
        self._owner = None
        self.stateChanged.emit()
        if following is not None and revision == self._revision:
            size, owner_key = following
            host = self._hosts.get(owner_key)
            if owner_key is None or host is not None:
                self.request(size, self._window(owner_key, host) if host is not None else None)

    def close(self):
        self._assert_gui()
        self._closed = True
        self._ready = False
        self._next = None
        self._finish()
        application = self._application()
        if application is not None and isValid(application):
            try:
                if self._filter_installed:
                    application.removeEventFilter(self)
                    self._filter_installed = False
                installed = vars(application).get("_pycab_row_size_guard")
                if installed is not None and installed() is self:
                    del application._pycab_row_size_guard
            except RuntimeError:
                log.exception("Unable to remove the row-size event filter")
        for host in self._hosts.values():
            remaining = []
            for connection in host.connections:
                try:
                    QObject.disconnect(connection)
                except RuntimeError:
                    remaining.append(connection)
                    log.exception("Unable to disconnect a row-size window observation")
            host.connections = remaining
        self._hosts = {key: host for key, host in self._hosts.items() if host.connections}

        # These are plain guard-owned QObjects, never QML components. Once the
        # guard is closed they cannot admit any input, so retire them explicitly
        # on the GUI thread instead of retaining a delayed-event backlog.
        for token in list(self._owned_tokens.values()):
            try:
                if isValid(token):
                    delete(token)
            except RuntimeError:
                log.exception("Unable to retire a closed row-size return token")
