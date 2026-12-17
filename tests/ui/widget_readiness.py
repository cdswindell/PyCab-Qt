#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Observe QWidget layout completion without assuming one event pump is enough."""

from time import monotonic, sleep


def wait_for_widget_layout(widget, *, timeout=2):
    """Admit an exposed current widget tree after two unchanged paint epochs.

    Geometry is observed independently of the caller's expected sizes or bounds.
    Every paint is explicitly requested, and layout changes invalidate the prior
    snapshot. The deadline is a failure watchdog, never a success condition.
    """
    from PySide6.QtCore import QEvent, QObject
    from PySide6.QtWidgets import QApplication, QWidget
    from shiboken6 import getCppPointer

    application = QApplication.instance()
    assert application is not None
    window = widget.window()

    class Observer(QObject):
        def __init__(self):
            super().__init__()
            self.paints = 0
            self.layout_epoch = 0

        # Qt dispatch requires the framework's exact virtual method name.
        # noinspection PyPep8Naming
        def eventFilter(self, watched, event):
            if isinstance(watched, QWidget) and (watched is window or window.isAncestorOf(watched)):
                if watched is window and event.type() == QEvent.Type.Paint:
                    self.paints += 1
                elif event.type() in {
                    QEvent.Type.LayoutRequest,
                    QEvent.Type.Resize,
                    QEvent.Type.Move,
                    QEvent.Type.Show,
                    QEvent.Type.Hide,
                    QEvent.Type.ChildAdded,
                    QEvent.Type.ChildRemoved,
                    QEvent.Type.PolishRequest,
                }:
                    self.layout_epoch += 1
            return False

    observer = Observer()
    application.installEventFilter(observer)
    previous = None
    last_paint = 0
    deadline = monotonic() + timeout
    try:
        while monotonic() < deadline:
            window.update()
            application.processEvents()
            handle = window.windowHandle()
            if window.isVisible() and handle is not None and handle.isExposed() and observer.paints > last_paint:
                items = (window, *window.findChildren(QWidget))
                geometry = tuple(
                    (getCppPointer(item)[0], item.isVisible(), item.x(), item.y(), item.width(), item.height())
                    for item in items
                )
                current = (observer.layout_epoch, geometry)
                if previous == current:
                    return
                previous = current
                last_paint = observer.paints
            sleep(0.001)
        raise AssertionError(
            f"Current widget layout did not settle: visible={window.isVisible()}, "
            f"paints={observer.paints}, layout_epoch={observer.layout_epoch}, snapshot={previous}"
        )
    finally:
        application.removeEventFilter(observer)
