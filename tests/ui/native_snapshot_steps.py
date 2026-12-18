#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Return snapshot scenario steps to Qt; observe calls without nested event pumps."""

from collections.abc import Callable, Iterator

from PySide6.QtCore import QObject, QTimer, Qt, Signal, Slot
from PySide6.QtQuick import QQuickItem

# PySide6 supplies and pins this matching binding dependency.
# noinspection PyPackageRequirements
from shiboken6 import getCppPointer, isValid


def _note(primary, message):
    # Diagnostic reporting must preserve the selected failure or cancellation.
    # noinspection PyBroadException
    try:
        primary.add_note(message)
    except BaseException:
        pass


class SnapshotScenario:
    def __init__(self, steps: Iterator):
        self.steps = steps


class SnapshotStep:
    def __init__(self, probe: Callable[[], bool], signals: tuple, *, request=None, notice=None, detail=None):
        self.probe = probe
        self.signals = signals
        self.request = request if request is not None else lambda: None
        self.notice = notice if notice is not None else lambda: None
        self.detail = detail if detail is not None else lambda: None


# Observe the existing loader's completion and scheduling boundaries only.
# noinspection PyProtectedMember
def snapshot_idle(loaders, *, request=lambda: None):
    return SnapshotStep(
        lambda: all(not loader._pending and not loader._timer.isActive() and not loader._dirty for loader in loaders),
        tuple(signal for loader in loaders for signal in (loader._completed, loader.ready, loader._timer.timeout)),
        request=request,
        detail=lambda: [
            (loader._pending, loader._dirty, loader._timer.isActive(), loader._closed.is_set()) for loader in loaders
        ],
    )


class NativeTargetStep(SnapshotStep):
    def __init__(self, window, resolve):
        self.result = None
        self.frames = 0
        self.sampled = -1
        self.previous = None
        self.stable = 0
        self.window = window
        self.resolve = resolve
        super().__init__(self.sample, (window.frameSwapped,), notice=self.painted)

    def painted(self):
        self.frames += 1

    def sample(self):
        window, item = self.window, self.resolve()
        usable = (
            window.isVisible()
            and window.isExposed()
            and window.isSceneGraphInitialized()
            and item is not None
            and isValid(item)
            and item.isVisible()
            and item.isEnabled()
            and item.isComponentComplete()
            and item.width() > 0
            and item.height() > 0
            and item.window() is not None
            and getCppPointer(item.window())[0] == getCppPointer(window)[0]
        )
        if usable and item is not None:
            point = item.mapToScene(item.boundingRect().center())
            pointer = item.property("pointerTarget")
            pointer = pointer if isinstance(pointer, QQuickItem) else item
            usable = pointer.isVisible() and pointer.isEnabled() and pointer.width() > 0 and pointer.height() > 0
            usable = usable and pointer.contains(pointer.mapFromScene(point))
            ancestor = item
            while usable and ancestor is not None:
                if ancestor.clip() and not ancestor.contains(ancestor.mapFromScene(point)):
                    usable = False
                ancestor = ancestor.parentItem()
            usable = usable and window.contentItem().contains(point)
            geometry = (getCppPointer(item)[0], point.x(), point.y(), item.width(), item.height())
            if usable and self.frames > 0 and self.frames != self.sampled:
                self.sampled = self.frames
                self.stable = self.stable + 1 if geometry == self.previous else 1
                self.previous = geometry
                if self.stable >= 2:
                    self.result = item, point.toPoint()
                    return True
        if not usable:
            self.stable, self.previous = 0, None
        window.update()
        return False


class NativeSnapshotSteps(QObject):
    woken = Signal(object)

    def __init__(self, app, steps, completed, failed):
        super().__init__(app)
        self._steps = steps
        self._completed = completed
        self._failed = failed
        self._current = None
        self._connections = []
        self._closed = False
        self._advance_timer = QTimer(self)
        self._advance_timer.setSingleShot(True)
        self._advance_timer.timeout.connect(self._advance)
        self._deadline = QTimer(self)
        self._deadline.setSingleShot(True)
        self._deadline.setInterval(3000)
        self._deadline.timeout.connect(self._expired)
        self.woken.connect(self._wake, Qt.ConnectionType.QueuedConnection)
        self._advance_timer.start(0)

    def _disconnect(self):
        connections, self._connections = self._connections, []
        errors = []
        for connection in connections:
            try:
                assert QObject.disconnect(connection) is not False, "Snapshot step observation must disconnect"
            except BaseException as error:
                errors.append(error)
        if errors:
            primary = next((error for error in errors if not isinstance(error, Exception)), errors[0])
            for secondary in errors:
                if secondary is not primary:
                    _note(primary, "Snapshot observation cleanup also failed: " + type(secondary).__name__)
            raise primary

    def _check(self):
        if self._current.probe():
            self._deadline.stop()
            self._disconnect()
            self._current = None
            self._advance_timer.start(0)

    @Slot(object)
    def _wake(self, step):
        if self._closed or self._current is not step:
            return
        try:
            step.notice()
            self._check()
        except Exception as error:
            self._report(error)
        except BaseException as primary:
            self._close_after_primary(primary)
            raise

    @Slot()
    def _advance(self):
        if self._closed:
            return
        try:
            try:
                step = next(self._steps)
            except StopIteration:
                completed = self._completed
                self.close()
                completed()
                return
            assert isinstance(step, SnapshotStep), "Snapshot checks yielded an unsupported receipt"
            self._current = step

            def observed(*_arguments):
                self.woken.emit(step)

            for signal in step.signals:
                self._connections.append(signal.connect(observed))
            self._deadline.start()
            step.request()
            self._check()
        except Exception as error:
            self._report(error)
        except BaseException as primary:
            self._close_after_primary(primary)
            raise

    @Slot()
    def _expired(self):
        if not self._closed:
            self._report(
                AssertionError(
                    "The selected snapshot sequence receipt did not complete: " + repr(self._current.detail())
                )
            )

    def _close_after_primary(self, primary):
        try:
            self.close()
        except BaseException as cleanup:
            if isinstance(primary, Exception) and not isinstance(cleanup, Exception):
                raise cleanup from primary
            _note(primary, "Snapshot sequence cleanup failed: " + type(cleanup).__name__)

    def _report(self, error):
        failed = self._failed
        self._close_after_primary(error)
        if failed is None:
            raise error
        failed(error)

    def close(self):
        if self._closed:
            return
        self._closed = True
        steps, self._steps = self._steps, None
        self._current = None
        self._completed = self._failed = None
        errors = []
        for action in (self._advance_timer.stop, self._deadline.stop, self._disconnect, steps.close, self.deleteLater):
            try:
                action()
            except BaseException as error:
                errors.append(error)
        if errors:
            primary = next((error for error in errors if not isinstance(error, Exception)), errors[0])
            for secondary in errors:
                if secondary is not primary:
                    _note(primary, "Snapshot sequence cleanup also failed: " + type(secondary).__name__)
            raise primary
