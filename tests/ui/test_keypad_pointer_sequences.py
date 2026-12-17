#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Sequential keypad checks still reject deferred work before pointer release."""

from pathlib import Path

import pytest

from tests.ui.native_deck_support import run_native_program
from tests.ui.test_qt_keypad_pointer import POINTER_CHILD


@pytest.mark.qt_gui
@pytest.mark.parametrize(
    "fault,message",
    [
        ("close", "Keypad closed before the click was released"),
        ("selection", "Selection changed while Enter was still held"),
    ],
)
def test_keypad_pre_release_dispatch_rejects_deferred_premature_work(fault, message):
    anchor = '\npointer_event(surface, QPointF(position), "press")\nassert button.property("pressed")'
    assert POINTER_CHILD.count(anchor) == 1
    # Inject a real posted callback from the actual control's pressed notification.
    action = "keypad.close()" if fault == "close" else 'window.setProperty("selectedId", 3233)'
    # The injected source must spell the actual Qt timer API exactly.
    # noinspection SpellCheckingInspection
    injection = (
        "\nfrom PySide6.QtCore import QTimer\n"
        "def premature_work():\n"
        '    print("PREMATURE_KEYPAD_WORK", flush=True)\n'
        f"    {action}\n"
        "def schedule_premature_work():\n"
        '    if button.property("pressed"):\n'
        "        QTimer.singleShot(0, premature_work)\n"
        "button.pressedChanged.connect(schedule_premature_work)\n"
    )
    source = POINTER_CHILD.replace(anchor, injection + anchor)
    qml = Path(__file__).resolve().parents[2] / "src" / "pytrain_ui" / "qt" / "qml"
    result = run_native_program(source, arguments=(str(qml), "submit"), timeout=15)
    assert result.returncode == 1, result.stdout + result.stderr
    assert "PREMATURE_KEYPAD_WORK" in result.stdout
    assert message in result.stderr, result.stdout + result.stderr
    assert "KEYPAD_POINTER_OK" not in result.stdout
