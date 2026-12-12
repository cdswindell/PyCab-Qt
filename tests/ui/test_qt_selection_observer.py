"""Committed QML targets feed polling and callbacks without event-loop sleeps."""

import pytest

from tests.ui.native_deck_support import run_native_program


# The embedded program contains valid Qt API names and a Python byte literal.
# noinspection SpellCheckingInspection
OBSERVER_CHECK = r"""
from unittest.mock import Mock
from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from pytrain.protocol.constants import CommandScope
from pytrain_ui import cab_selection
from pytrain_ui.qt.startup_observer import StartupSelectionObserver

app = QGuiApplication([])
engine = QQmlEngine()
component = QQmlComponent(engine)
component.setData(b'import QtQml; QtObject { property var activeTarget: ({scope: "ENGINE", tmccId: 37}) }', QUrl())
assert component.isReady(), component.errors()
window = component.create()
assert window is not None
legacy = Mock()
seen = []
stop = cab_selection.subscribe(seen.append)
observer = StartupSelectionObserver(window, legacy)
observer.publish()
assert (cab_selection.current.scope, cab_selection.current.tmcc_id) == (CommandScope.ENGINE, 37)
legacy.report_selection.assert_called_once_with("ENGINE", 37)
window.setProperty("activeTarget", {"scope": "TRAIN", "tmccId": 502})
assert (cab_selection.current.scope, cab_selection.current.tmcc_id) == (CommandScope.TRAIN, 502)
assert len(seen) == 2
stop()
window.setProperty("activeTarget", {"scope": "SWITCH", "tmccId": 4})
assert len(seen) == 2
assert (cab_selection.scope, cab_selection.tmcc_id) == (CommandScope.SWITCH, 4)
observer.close()
assert cab_selection.current.scope is None
window.setProperty("activeTarget", {"scope": "ENGINE", "tmccId": 38})
assert cab_selection.current.scope is None
"""


@pytest.mark.qt_gui
def test_qml_selection_observer_publishes_initial_and_subsequent_targets():
    result = run_native_program(OBSERVER_CHECK)
    assert result.returncode == 0, result.stdout + result.stderr
