"""Observe native pointer delivery without redirecting or consuming events."""

from __future__ import annotations

from threading import get_ident
from time import monotonic
from typing import Optional

from PySide6.QtCore import QEvent, QObject, QPointF
from PySide6.QtGui import QMouseEvent
from PySide6.QtQuick import QQuickItem, QQuickWindow
from shiboken6 import getCppPointer


class NativePointerTrace(QObject):
    """Keep failure evidence for moving controls and asynchronous actions."""

    def __init__(self, window: QQuickWindow, names: set[str]):
        super().__init__(window)
        self.window = window
        self.names = names
        self.phase = "setup"
        self.events: list[dict] = []
        self._connected: dict[int, str] = {}
        window.installEventFilter(self)
        self._watch_controls()

    def record(self, event: str, detail: object) -> None:
        self.events.append(
            {"time": monotonic(), "thread": get_ident(), "phase": self.phase, "event": event, "detail": detail}
        )

    def _controls(self) -> list[QQuickItem]:
        def descend(item):
            yield item
            for child in item.childItems():
                yield from descend(child)

        return [item for item in descend(self.window.contentItem()) if item.objectName() in self.names]

    @staticmethod
    def _identity(item: QQuickItem) -> int:
        return getCppPointer(item)[0]

    def _describe(self, item: QQuickItem, point: Optional[QPointF] = None) -> dict:
        top = item.mapToScene(QPointF(0, 0))
        result = {
            "id": self._identity(item),
            "name": item.objectName(),
            "text": item.property("text"),
            "rect": [top.x(), top.y(), item.width(), item.height()],
            "visible": item.isVisible(),
            "enabled": item.isEnabled(),
        }
        pointer_target = item.property("pointerTarget")
        if isinstance(pointer_target, QQuickItem):
            pointer_top = pointer_target.mapToScene(QPointF(0, 0))
            result["pointer_target"] = {
                "id": self._identity(pointer_target),
                "rect": [pointer_top.x(), pointer_top.y(), pointer_target.width(), pointer_target.height()],
                "parent_id": self._identity(pointer_target.parentItem()) if pointer_target.parentItem() else None,
            }
            if point is not None:
                result["pointer_target"]["contains"] = pointer_target.contains(pointer_target.mapFromScene(point))
        if point is not None:
            ancestry = []
            ancestor = item
            while ancestor is not None:
                local = ancestor.mapFromScene(point)
                ancestry.append(
                    {
                        "name": ancestor.objectName(),
                        "type": ancestor.metaObject().className(),
                        "visible": ancestor.isVisible(),
                        "clip": ancestor.clip(),
                        "contains": ancestor.contains(local),
                    }
                )
                ancestor = ancestor.parentItem()
            result["ancestry"] = ancestry
        return result

    def snapshot(self, point: Optional[QPointF] = None) -> list[dict]:
        return [self._describe(item, point) for item in self._controls()]

    def _activated(self, identity: int) -> None:
        item = next((item for item in self._controls() if self._identity(item) == identity), None)
        detail = (
            self._describe(item)
            if item is not None
            else {"id": identity, "name": self._connected[identity], "retired": True}
        )
        self.record("clicked", detail)

    def _watch_controls(self) -> None:
        # Scan on every event so lazily created keypad controls are observed too.
        # Keep C++ identities, rather than retaining additional Python item wrappers.
        for item in self._controls():
            identity = self._identity(item)
            if identity not in self._connected:
                self._connected[identity] = item.objectName()
                item.clicked.connect(lambda observed_id=identity: self._activated(observed_id))

    def programming(self, *args, **kwargs) -> None:
        requests = args[0] if args else ()
        self.record("programming", {"requests": [type(request).__name__ for request in requests], "kwargs": kwargs})

    # QObject requires this virtual method's exact name for native event delivery.
    # noinspection PyPep8Naming
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.window and isinstance(event, QMouseEvent):
            if event.type() in (
                QEvent.Type.MouseMove,
                QEvent.Type.MouseButtonPress,
                QEvent.Type.MouseButtonRelease,
                QEvent.Type.MouseButtonDblClick,
            ):
                self._watch_controls()
                point = event.position()
                self.record(
                    "native-pointer",
                    {
                        "type": event.type().name,
                        "timestamp": event.timestamp(),
                        "button": event.button().name,
                        "buttons": event.buttons().value,
                        "spontaneous": event.spontaneous(),
                        "point": [point.x(), point.y()],
                        "window": [self.window.width(), self.window.height(), self.window.devicePixelRatio()],
                        "controls": self.snapshot(point),
                    },
                )
        return False
