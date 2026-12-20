"""Command receipt updates cannot replace newer voice interactions."""

import pytest

from tests.ui.native_deck_support import run_native_program


# Native Qt names and embedded scenario strings retain API spelling.
# noinspection SpellCheckingInspection
STATUS_CHECK = r"""
from PySide6.QtCore import QCoreApplication, QObject
from PySide6.QtGui import QGuiApplication
from pytrain_ui.qt.local_voice import LocalVoiceController

app = QGuiApplication([])
workers = []
class Worker:
    def __init__(self, _config, _runtime, _monitor, publish):
        self.publish = publish
        self.command_generation = 1
        workers.append(self)
    def start(self):
        self.publish(dict(kind="state", ready=True, message="Hold to talk"))
    def begin(self):
        return "new capture"
    def cancel(self):
        pass
    def close(self):
        pass
class Capture(QObject):
    def __init__(self, _buffer):
        super().__init__()
    def stop(self):
        pass
voice = LocalVoiceController("test", worker_factory=Worker, capture_factory=Capture)
QCoreApplication.processEvents()
def event(**data):
    workers[-1].publish(data)
    QCoreApplication.processEvents()
def status(receipt, message, initial=False):
    event(kind="command_status", receipt_id=receipt, message=message, initial=initial)
status("first", "Pending", initial=True)
assert voice.message == "Pending"
event(kind="state", ready=True, message="Hold to talk")
status("first", "Confirmed")
assert voice.message == "Confirmed", "Ready must preserve the active receipt"
status("wrong", "Must not replace")
assert voice.message == "Confirmed"
status("second", "Confirmed immediately", initial=True)
status("first", "Late old echo")
assert voice.message == "Confirmed immediately"
scenario = "__SCENARIO__"
if scenario == "generation":
    event(kind="command_status", receipt_id="active", initial=True,
          message="Current result", command_generation=1)
    workers[-1].command_generation = 2
    event(kind="command_status", receipt_id="obsolete", initial=True,
          message="Stale initial", command_generation=1)
    assert voice.message == "Current result"
    event(kind="command_status", receipt_id="active", initial=False,
          message="Stale confirmed", command_generation=1)
    assert voice.message == "Current result"
    event(kind="command_status", receipt_id="new", initial=True,
          message="New pending", command_generation=2)
    event(kind="state", ready=True, message="Hold to talk")
    event(kind="command_status", receipt_id="new", initial=False,
          message="New confirmed", command_generation=2)
    assert voice.message == "New confirmed"
    # A queued old initial is checked against worker state at delivery time.
    workers[-1].publish(dict(kind="command_status", receipt_id="queued-old", initial=True,
                            message="Already queued", command_generation=2))
    workers[-1].command_generation = 3
    QCoreApplication.processEvents()
    assert voice.message == "New confirmed"
    expected = voice.message
elif scenario == "press":
    voice.press()
    assert voice.recording
    expected = voice.message
elif scenario == "transcript":
    event(kind="transcript", message="A new request")
    expected = voice.message
elif scenario == "message":
    event(kind="message", message="New result")
    expected = "New result"
elif scenario == "error":
    event(kind="error", message="New error")
    expected = "New error"
elif scenario == "cancel":
    voice.cancel()
    expected = voice.message
elif scenario == "close":
    voice.close()
    expected = voice.message
else:
    raise AssertionError(scenario)
status("second", "Late echo must be ignored")
assert voice.message == expected
voice.close()
print("VOICE_COMMAND_STATUS_OK")
"""


@pytest.mark.parametrize("scenario", ["press", "transcript", "message", "error", "cancel", "close", "generation"])
def test_receipt_updates_ignore_old_ids_and_newer_interactions(scenario):
    result = run_native_program(STATUS_CHECK.replace("__SCENARIO__", scenario))
    assert result.returncode == 0, result.stdout + result.stderr
    assert "VOICE_COMMAND_STATUS_OK" in result.stdout
