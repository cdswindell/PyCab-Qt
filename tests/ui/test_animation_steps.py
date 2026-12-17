#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Manual animation steps retain real targets, source policy, and cleanup behavior."""

from pathlib import Path

import pytest

from tests.ui.native_deck_support import run_native_program


# Literal Qt APIs are used by the hardware-free native child.
# noinspection SpellCheckingInspection
CHILD = r"""
from pathlib import Path
import sys
from unittest.mock import patch
import shiboken6
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickItem, QQuickWindow
from PySide6.QtQml import QQmlComponent, QQmlEngine
from tests.ui.animation_steps import animation_steps
from tests.ui.native_deck_support import wait_for_native_layout
app = QGuiApplication([])
engine = QQmlEngine()
component = QQmlComponent(engine)
qml, mode = Path(sys.argv[1]), sys.argv[2]
component.setData(
    b'import QtQuick\nimport "."\nMarqueeLabel { width:60; height:30; '
    b'text:"A very long railway title"; font.pixelSize:22 }',
    QUrl.fromLocalFile(str(qml / "animation-probe.qml")),
)
assert component.isReady(), [error.toString() for error in component.errors()]
label = component.create()
window = QQuickWindow()
window.resize(200, 100)
label.setParentItem(window.contentItem())
window.show()
wait_for_native_layout(window, lambda: [label, label.childItems()[0]])
animation = next(child for child in label.children()
                 if child.metaObject().className() == "QQuickSequentialAnimation")
assert animation.property("loops") == -1
try:
    if mode in ("stopped", "paused"):
        animation.setProperty("running" if mode == "stopped" else "paused", mode == "paused")
        try:
            with animation_steps(animation, message="The current source must remain active"):
                raise AssertionError("An inactive source was admitted")
        except AssertionError as error:
            assert str(error) == "The current source must remain active"
        assert animation.property("running") is (mode == "paused")
        assert animation.property("paused") is (mode == "paused")
    elif mode.startswith("cleanup"):
        original_delete = shiboken6.delete
        cancellation = KeyboardInterrupt() if mode.endswith("interrupt") else SystemExit(7)
        deleted = []
        def delete(value):
            original_delete(value)
            deleted.append(True)
            if len(deleted) == 1:
                raise cancellation
        with patch.object(shiboken6, "delete", delete):
            try:
                with animation_steps(animation, message="The current source must remain active") as advance:
                    advance(1050)
                    raise ValueError("Original observation failed")
            except type(cancellation) as error:
                assert error is cancellation and isinstance(error.__cause__, ValueError)
            else:
                raise AssertionError("Cleanup cancellation was swallowed")
        assert deleted == [True, True, True], "Every owned observer must be retired"
    else:
        if mode == "late":
            label.childItems()[0].setX(-120)
        primary = RuntimeError("Original observation failed") if mode == "primary" else None
        try:
            with animation_steps(animation, message="The current source must remain active") as advance:
                advance(0)
                start = label.childItems()[0].x()
                advance(899)
                assert label.childItems()[0].x() == start
                advance(1050)
                assert label.childItems()[0].x() < start
                if primary is not None:
                    raise primary
        except RuntimeError as error:
            assert error is primary
        else:
            assert primary is None
    if mode not in ("stopped", "paused"):
        assert animation.property("running") and not animation.property("paused")
        label.setProperty("visible", False)
        assert not animation.property("running"), "The original running binding must remain intact"
        label.setProperty("visible", True)
        assert animation.property("running")
finally:
    window.close()
print("ANIMATION_STEPS_OK")
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize(
    "mode", ["active", "late", "stopped", "paused", "primary", "cleanup-interrupt", "cleanup-exit"]
)
def test_animation_steps_use_real_policy_and_retire_owned_controls(mode):
    qml = Path(__file__).resolve().parents[2] / "src/pytrain_ui/qt/qml"
    result = run_native_program(CHILD, arguments=(str(qml), mode), timeout=12)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ANIMATION_STEPS_OK" in result.stdout
