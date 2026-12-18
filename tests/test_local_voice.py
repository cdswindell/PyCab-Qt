#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Optional local voice capture and approvals without microphones or model calls."""

from tests.ui.native_deck_support import run_native_program


# Qt public API names and embedded Python must retain their original spelling.
# noinspection SpellCheckingInspection
CONTROLLER_CHECK = r"""
import io
import wave
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from PySide6.QtCore import QCoreApplication, QEvent, QObject, Qt
from PySide6.QtGui import QGuiApplication, QKeyEvent
from pytrain_ui.qt.local_voice import AudioBuffer, LocalVoiceController

app = QGuiApplication([])
workers = []
class Monitor:
    callback = None
    unsubscribed = 0
    def subscribe(self, callback):
        self.callback = callback
        def stop():
            self.unsubscribed += 1
        return stop
class Worker:
    def __init__(self, _config, _runtime, _monitor, publish):
        self.publish = publish
        self.submitted = []
        self.approvals = []
        self.cancelled = 0
        self.closed = 0
        workers.append(self)
    def start(self):
        self.publish(dict(kind="state", ready=True, message="Hold to talk"))
    def begin(self):
        return "ticket"
    def submit(self, ticket, audio):
        self.submitted.append((ticket, audio))
    def cancel(self):
        self.cancelled += 1
    def approve(self, request_id, accepted):
        self.approvals.append((request_id, accepted))
    def close(self):
        self.closed += 1
class Capture(QObject):
    def stop(self):
        pass
def capture(buffer):
    assert buffer.writeData(b"\x01\x00" * 1600) == 3200
    return Capture()

disabled = LocalVoiceController(worker_factory=Worker)
assert not disabled.enabled and not workers
with tempfile.TemporaryDirectory() as folder:
    config = Path(folder) / "voice.json"
    config.write_text('{"enabled":false}')
    assert not LocalVoiceController(str(config)).enabled
monitor = Monitor()
voice = LocalVoiceController("config.json", object(), monitor, worker_factory=Worker,
                             capture_factory=capture)
QCoreApplication.processEvents()
assert voice.ready
worker = workers[0]
press = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_F8, Qt.KeyboardModifier.NoModifier)
release = QKeyEvent(QEvent.Type.KeyRelease, Qt.Key.Key_F8, Qt.KeyboardModifier.NoModifier)
assert voice.eventFilter(app, press) and voice.recording
assert voice.eventFilter(app, release) and not voice.recording
assert len(worker.submitted) == 1
with wave.open(io.BytesIO(worker.submitted[0][1])) as audio:
    assert audio.getframerate() == 16000 and audio.getnchannels() == 1
    assert audio.getnframes() == 1600
worker.publish(dict(kind="state", ready=True, message="Hold to talk"))
QCoreApplication.processEvents()
voice.press()
assert voice.recording
monitor.callback(None)
assert not voice.recording and len(worker.submitted) == 1
worker.publish(dict(kind="approval", request_id=7, arguments=dict(scope="engine", tmcc_id=88, speed=10)))
QCoreApplication.processEvents()
assert voice.approvalPending
voice.decide(True)
assert worker.approvals == [(7, True)] and not voice.approvalPending
worker.publish(dict(kind="approval", request_id=8, arguments=dict(scope="engine", tmcc_id=88, speed=20)))
worker.publish(dict(kind="state", ready=True, message="Hold to talk"))
QCoreApplication.processEvents()
assert not voice.approvalPending
before = len(worker.submitted)
voice.pressGrip()
voice.release()
voice.eventFilter(app, release)
assert voice.recording
voice.releaseGrip()
assert not voice.recording and len(worker.submitted) == before + 1
buffer = AudioBuffer()
assert buffer.writeData(b"x" * 640001) == -1
assert buffer.take() == b""
# Permission dialogs must never start recording after the initiating key is released.
worker.publish(dict(kind="state", ready=True, message="Hold to talk"))
QCoreApplication.processEvents()
permission = [Qt.PermissionStatus.Undetermined]
callbacks = []
permission_app = SimpleNamespace(
    checkPermission=lambda _: permission[0],
    requestPermission=lambda _permission, _context, callback: callbacks.append(callback),
)
# Inject only the microphone boundary; all actual captures above use the fake source.
# noinspection PyProtectedMember
voice._capture_factory = None
with patch("pytrain_ui.qt.local_voice.sys", SimpleNamespace(platform="darwin")), \
     patch("pytrain_ui.qt.local_voice.QCoreApplication", SimpleNamespace(instance=lambda: permission_app)):
    before = len(worker.submitted)
    voice.press()
    assert not voice.recording and not voice.ready and len(callbacks) == 1
    voice.release()
    callbacks[0](SimpleNamespace(status=lambda: Qt.PermissionStatus.Granted))
    assert voice.ready and not voice.recording and len(worker.submitted) == before
    permission[0] = Qt.PermissionStatus.Denied
    voice.press()
    assert not voice.recording and len(callbacks) == 1
    assert "System Settings" in voice.status
voice.close()
voice.close()
assert worker.closed == 2 and monitor.unsubscribed == 1
assert not voice.ready
print("LOCAL_VOICE_CONTROLLER_OK")
"""


def test_local_voice_capture_cancel_and_approval_boundaries():
    result = run_native_program(CONTROLLER_CHECK)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "LOCAL_VOICE_CONTROLLER_OK" in result.stdout
