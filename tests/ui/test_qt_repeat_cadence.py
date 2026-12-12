"""A delayed frame must not cause a burst of held-key repeat commands."""

from pathlib import Path

import pytest

from tests.ui.native_deck_support import run_native_program


# Framework names retain Qt's public API spelling in the isolated child.
# noinspection SpellCheckingInspection
CHILD = r"""
from pathlib import Path
from threading import Event
from time import monotonic, thread_time
import json
import sys
from PySide6.QtCore import QCoreApplication, QEvent, QTimer, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from tests.ui.native_deck_support import wait_for_native_target

QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
engine = QQmlEngine()
component = QQmlComponent(engine)
component.setData(
    b'import QtQuick\nimport QtQuick.Controls\nimport "."\n'
    b'ApplicationWindow { width:300; height:180; visible:true\n'
    b' FunctionButton { objectName:"key"; width:180; height:90; text:"Reset"\n'
    b'  repeatWhileHeld:true; repeatInterval:100 } }',
    QUrl.fromLocalFile(str(Path(sys.argv[1]) / "repeat_cadence.qml")),
)
assert component.status() == QQmlComponent.Status.Ready, [error.toString() for error in component.errors()]
window = component.create()
key, point = wait_for_native_target(window, lambda: window.findChild(QQuickItem, "key"))
clicks, blocked, returned = [], [], []
key.clicked.connect(lambda: clicks.append(monotonic()))

def stall():
    blocked.append((monotonic(), thread_time()))
    # Deliberately block Qt across a repeat deadline. This is fault injection,
    # not a startup/readiness pause; the normal cadence benchmark stays unstalled.
    Event().wait(.095)
    returned.append((monotonic(), thread_time()))

QTest.mousePress(window, Qt.LeftButton, pos=point, delay=0)
assert len(clicks) == 1, "The first command remains immediate"
QTimer.singleShot(60, stall)
QTest.qWait(500)
assert len(blocked) == len(returned) == 1
mode = sys.argv[2]
if mode == "hide":
    key.setVisible(False)
elif mode == "disable":
    key.setEnabled(False)
QTest.mouseRelease(window, Qt.LeftButton, pos=point, delay=0)
count = len(clicks)
QTest.qWait(150)
assert len(clicks) == count, "Release, hiding, or disabling must stop every repeat"
following = [at for at in clicks if at >= returned[0][0]]
assert len(following) >= 3, "Observe recovery over multiple actual timer callbacks"
intervals = [later-earlier for earlier,later in zip(following,following[1:])]
diagnostic = {
    "mode": mode,
    "blocked_wall_ms": (returned[0][0]-blocked[0][0])*1000,
    "blocked_cpu_ms": (returned[0][1]-blocked[0][1])*1000,
    "post_stall_intervals_ms": [interval*1000 for interval in intervals],
}
print("REPEAT_RECOVERY " + json.dumps(diagnostic), flush=True)
assert all(.07 <= interval <= .16 for interval in intervals), diagnostic
window.close()
window.deleteLater()
engine.deleteLater()
QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
app.processEvents()
"""


@pytest.mark.qt_gui
@pytest.mark.qt_performance
@pytest.mark.parametrize("mode", ["release", "hide", "disable"])
def test_held_key_recovers_from_a_late_frame_without_a_catch_up_burst(mode):
    qml = Path(__file__).resolve().parents[2] / "src/pytrain_ui/qt/qml"
    result = run_native_program(CHILD, arguments=(str(qml), mode), timeout=12)
    print(result.stdout, end="")
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
