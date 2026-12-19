"""Mac voice controls preserve emergency access and capture ownership."""

# pytest is declared in tests/requirements.txt, outside runtime dependencies.
# noinspection PyPackageRequirements
import pytest

from tests.ui.native_deck_support import run_native_program


# Public Qt names and the embedded native program retain their API spelling.
# noinspection SpellCheckingInspection
MAC_CHECK = r"""
import sys
import traceback
from types import SimpleNamespace
from unittest.mock import Mock, patch
from PySide6.QtCore import QObject, QPointF, Qt, QCoreApplication, QMetaObject, Q_ARG
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlEngine
from PySide6.QtTest import QTest
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt.app import run_cab
from pytrain_ui.qt.local_voice import LocalVoiceController
from tests.ui.native_deck_support import (
    native_window, populate_deck_store, visual_named, when_native_ready, wait_for_native_layout
)
scale = float(sys.argv[1])
populate_deck_store()
failures, completed, workers = [], [], []
class Worker:
    def __init__(self, _config, _runtime, _monitor, publish):
        self.publish = publish
        self.submitted = []
        self.approvals = []
        workers.append(self)
    def start(self):
        self.publish(dict(kind="state", ready=True, message="Hold to talk"))
    def begin(self):
        return "ticket"
    def submit(self, ticket, audio):
        self.submitted.append((ticket, audio))
    def approve(self, request_id, accepted):
        self.approvals.append((request_id, accepted))
    def cancel(self):
        pass
    def close(self):
        pass
class Capture(QObject):
    def stop(self):
        pass
def capture(buffer):
    buffer.append(b"\x01\x00" * 1600)
    return Capture()
class Controller(LocalVoiceController):
    def __init__(self, config, runtime, monitor, parent=None):
        super().__init__(config, runtime, monitor, parent,
                         worker_factory=Worker, capture_factory=capture)
def create_application(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            window = native_window(app, "cab")
            voice = QQmlEngine.contextForObject(window).contextProperty("localVoiceController")
            bar = visual_named(window.contentItem(), "localVoiceBar")
            button = visual_named(window.contentItem(), "localVoicePushToTalk")
            assert voice.ready and bar.isVisible() and bar.height() == 56
            assert button.isEnabled() and button.height() >= 44
            workspace = window.property("workspace")

            def check_voice_pointer_access(capture=True):
                wait_for_native_layout(window, lambda: [bar, button])
                previews = [item for item in window.findChildren(QObject, "devicePreviewBar")
                            if item.isVisible()]
                for preview in previews:
                    bottom = preview.mapToScene(QPointF(0, preview.height())).y()
                    top = bar.mapToScene(QPointF(0, 0)).y()
                    assert bottom <= top, ("Preview controls cover voice bar", bottom, top)
                if not capture:
                    return
                count = len(workers[0].submitted)
                point = button.mapToScene(button.boundingRect().center()).toPoint()
                QTest.mousePress(window, Qt.LeftButton, Qt.NoModifier, point)
                assert voice.recording, "The visible voice button must receive pointer input"
                QTest.mouseRelease(window, Qt.LeftButton, Qt.NoModifier, point)
                assert not voice.recording and len(workers[0].submitted) == count + 1
                workers[0].publish(dict(kind="state", ready=True, message="Hold to talk"))
                QCoreApplication.processEvents()

            # Device preview is Mac-only; the common capture checks run on all hosts.
            profiles = [("", 720, 1280)]
            if workspace.property("previewControlsAvailable"):
                profiles += [("pi", 720, 1280), ("pycab", 800, 1280), ("deck", 639, 800)]
            for profile, width, height in profiles:
                if profile:
                    assert QMetaObject.invokeMethod(
                        workspace, "selectDevicePreview", Qt.DirectConnection,
                        Q_ARG("QVariant", profile), Q_ARG("QVariant", width), Q_ARG("QVariant", height)
                    )
                check_voice_pointer_access()
            before = len(workers[0].submitted)
            QTest.keyPress(window, Qt.Key_F8)
            assert voice.recording
            voice.release()  # A touch release cannot end a keyboard capture.
            assert voice.recording
            QTest.keyRelease(window, Qt.Key_F8)
            assert not voice.recording and len(workers[0].submitted) == before + 1
            workers[0].publish(dict(kind="approval", request_id=9,
                arguments=dict(scope="engine", tmcc_id=1, speed=12)))
            QCoreApplication.processEvents()
            wait_for_native_layout(window, lambda: [bar, button])
            assert voice.approvalPending and bar.height() == 108
            assert workspace.height() + bar.height() + 2 <= window.height() / scale
            check_voice_pointer_access(capture=False)
            # Inactive panels also own hidden emergency keys; check every visible key.
            stops = [key for key in window.findChildren(QObject, "allStopButton") if key.isVisible()]
            assert stops and all(key.isEnabled() for key in stops)
            voice.decide(False)
            assert workers[0].approvals == [(9, False)]
            completed.append(True)
        except Exception:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    when_native_ready(app, checks, window_query=lambda: native_window(app, "cab"),
                      on_failure=failures.append)
    return app
with patch("PySide6.QtGui.QGuiApplication", side_effect=create_application), \
     patch("pytrain.utils.host_info.is_steam_deck", return_value=False), \
     patch("pytrain_ui.qt.app.sys", SimpleNamespace(platform="darwin", argv=sys.argv)), \
     patch("pytrain_ui.qt.local_voice.LocalVoiceController", Controller), \
     patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()), \
     patch("pytrain.protocol.command_req.CommandReq.send"), \
     patch("pytrain.protocol.sequence.ramp_speed_req.RampSpeedReq.send"), \
     patch("pytrain.pdi.pdi_req.PdiReq.send"):
    assert run_cab(CommandScope.ENGINE, 1, [], width=720, height=1280,
                   full_screen=False, voice_config="test.json", scale_by=scale) == 0
assert not failures and completed == [True]
print("MAC_VOICE_CAB_OK")
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("scale", [1.0, 1.25])
def test_mac_cab_voice_capture_and_approval_leave_emergency_controls_enabled(scale):
    result = run_native_program(MAC_CHECK, arguments=(str(scale),), timeout=45)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "MAC_VOICE_CAB_OK" in result.stdout
