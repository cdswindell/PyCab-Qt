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
            assert voice.ready and bar.isVisible() and bar.height() == 96
            talk = visual_named(window.contentItem(), "localVoicePushToTalk")
            assert talk is not None and talk.isVisible() and talk.isEnabled()
            assert visual_named(window.contentItem(), "localVoiceCancel").isVisible()
            center = talk.mapToScene(QPointF(talk.width() / 2, talk.height() / 2)).toPoint()
            before = len(workers[0].submitted)
            QTest.mousePress(window, Qt.LeftButton, pos=center)
            assert voice.recording, "The Mac talk button must start capture while held"
            QTest.mouseRelease(window, Qt.LeftButton, pos=center)
            assert not voice.recording and len(workers[0].submitted) == before + 1
            workers[0].publish(dict(kind="state", ready=True, message="Hold to talk"))
            QCoreApplication.processEvents()
            assert bar.property("talkPrompt") == "Hold F8 to talk"
            workers[0].publish(dict(kind="transcript", message="Show my example engine"))
            workers[0].publish(dict(kind="result", message="Showing the roster"))
            workers[0].publish(dict(kind="state", ready=True, message="Hold to talk"))
            QCoreApplication.processEvents()
            feedback = visual_named(window.contentItem(), "localVoiceTranscript").property("text")
            assert feedback.splitlines() == [
                "Hold to talk", "Heard: Show my example engine", "Showing the roster"
            ], feedback
            workspace = window.property("workspace")

            def check_voice_keyboard_access(capture=True):
                wait_for_native_layout(window, lambda: [bar])
                previews = [item for item in window.findChildren(QObject, "devicePreviewBar")
                            if item.isVisible()]
                for preview in previews:
                    bottom = preview.mapToScene(QPointF(0, preview.height())).y()
                    top = bar.mapToScene(QPointF(0, 0)).y()
                    assert bottom <= top, ("Preview controls cover voice bar", bottom, top)
                if not capture:
                    return
                count = len(workers[0].submitted)
                QTest.keyPress(window, Qt.Key_F8)
                assert voice.recording, "F8 must capture voice with the expanded banner"
                QTest.keyRelease(window, Qt.Key_F8)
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
                check_voice_keyboard_access()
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
            wait_for_native_layout(window, lambda: [bar])
            assert voice.approvalPending and bar.height() == 148
            assert workspace.height() + bar.height() + 2 <= window.height() / scale
            check_voice_keyboard_access(capture=False)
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


# Public Qt/MCP API names and the embedded program retain their original spelling.
# noinspection SpellCheckingInspection
SELECTION_CHECK = r"""
import sys
import traceback
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from PySide6.QtCore import QObject, Qt, QCoreApplication
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlEngine
from PySide6.QtTest import QTest
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt.app import run_cab
from pytrain_ui.qt.local_voice import LocalVoiceController
from pytrain_mcp.demo import DemoBackend
from pytrain_mcp.pycab_voice import LocalVoiceWorker
from pytrain_mcp.server import create_server
from tests.ui.native_deck_support import (
    native_window, populate_deck_store, visual_named, when_native_ready,
    wait_for_native_layout, wait_until,
)

phrase = sys.argv[1]
followup = sys.argv[2] if len(sys.argv) > 2 else "Start up"
recover_named = followup == "Shut down my Amtrak switcher"
clarify_coupler = followup in {"Front", "Rear", "Back"}
expected = {
    "Select my Amtrak switcher": 737, "Select my Amtrak engine": 737,
    "Show my Amtrak engine": 737, "Show my Amtrak engines": 737,
    "Show my Biden engine": 88, "- Select my Camelback.": 10,
}.get(phrase, 1)
store = populate_deck_store()
state = store.get_state(CommandScope.ENGINE, 737)
state.initialize(CommandScope.ENGINE, 737)
state.comp_data.road_name = "Amtrak SW1"
# Seed synchronized metadata for the real roster, without a live Base update.
# noinspection PyProtectedMember
state._road_name = "Amtrak SW1"
state.comp_data.control_type = 1
state.comp_data.engine_type = 0
biden = store.get_state(CommandScope.ENGINE, 88)
biden.initialize(CommandScope.ENGINE, 88)
biden.comp_data.road_name = "President Joseph R Biden SD70ACe"
# Seed synchronized metadata for the real roster, without a live Base update.
# noinspection PyProtectedMember
biden._road_name = "President Joseph R Biden SD70ACe"
biden.comp_data.control_type = 1
biden.comp_data.engine_type = 0
camelback = store.get_state(CommandScope.ENGINE, 10)
camelback.initialize(CommandScope.ENGINE, 10)
camelback.comp_data.road_name = "Atlantic City RR Camelback"
camelback.comp_data.control_type = 1
camelback.comp_data.engine_type = 0
for address, number in ((53, "0753"), (72, "0742")):
    engine = store.get_state(CommandScope.ENGINE, address)
    engine.initialize(CommandScope.ENGINE, address)
    engine.comp_data.control_type = 1
    engine.comp_data.engine_type = 0
    # Seed synchronized metadata for the real roster search, without a live client.
    # noinspection PyProtectedMember
    engine._road_name = "Union Pacific GP35"
    # noinspection PyProtectedMember
    engine._road_number = number
backend = DemoBackend()
backend._rows["engine"] = [
    dict(scope="engine", tmcc_id=88, road_name="President Joseph R Biden SD70ACe",
         control="legacy", speed=0, is_known=True),
    dict(scope="engine", tmcc_id=1, road_name="Deck engine 1", control="legacy", speed=0),
    dict(scope="engine", tmcc_id=737, road_name="Amtrak SW1", engine_type="diesel switcher",
         control="legacy", speed=0, is_known=True),
    dict(scope="engine", tmcc_id=10, road_name="Atlantic City RR Camelback",
         control="legacy", speed=0, is_known=True),
    dict(scope="engine", tmcc_id=53, road_name="Union Pacific GP35", road_number="0753",
         control="legacy", speed=0, is_known=True),
    dict(scope="engine", tmcc_id=72, road_name="Union Pacific GP35", road_number="0742",
         control="legacy", speed=0, is_known=True),
]
transcriber = SimpleNamespace(
    start=AsyncMock(), aclose=AsyncMock(),
    transcribe=AsyncMock(side_effect=[phrase, followup]),
)
failures, completed = [], []
class Capture(QObject):
    def stop(self):
        pass
def capture(buffer):
    buffer.append(b"\x01\x00" * 1600)
    return Capture()
class Controller(LocalVoiceController):
    def __init__(self, config, runtime, monitor, parent=None):
        def worker(_config, _runtime, _monitor, publish):
            return LocalVoiceWorker(
                None, None, monitor, publish, transcriber_factory=lambda: transcriber,
            )
        super().__init__(config, runtime, monitor, parent,
                         worker_factory=worker, capture_factory=capture)
def create_application(argv):
    app = QGuiApplication(argv)
    def checks():
        selected_id = expected
        try:
            window = native_window(app, "cab")
            voice = QQmlEngine.contextForObject(window).contextProperty("localVoiceController")
            wait_until(lambda: voice.ready, "Voice worker did not become ready")
            wait_for_native_layout(window, lambda: [visual_named(window.contentItem(), "localVoiceBar")])
            def speak():
                expected_transcript = phrase if transcriber.transcribe.await_count == 0 else followup
                QTest.keyPress(window, Qt.Key_F8)
                assert voice.recording
                QTest.keyRelease(window, Qt.Key_F8)
                wait_until(lambda: voice.ready and voice.transcript == expected_transcript,
                           "Voice request did not finish with the expected transcript")
            speak()
            target = window.property("activeTarget")
            if hasattr(target, "toVariant"):
                target = target.toVariant()
            assert target["scope"] == "ENGINE" and target["tmccId"] == selected_id
            assert not backend.events, "Selection must not send a physical control"
            assert voice.transcript == phrase
            if clarify_coupler:
                assert "Which coupler" in voice.message and "737" in voice.message
            elif selected_id != 1:
                assert voice.message == f"Selected engine {selected_id}."
                label = visual_named(window.contentItem(), "engineIdentity")
                assert str(selected_id) in label.property("text")
            elif phrase in {"Select my Union Pacific GP35", "Select my Union Pacific GP thirty-five",
                            "Select my Union Pacific Gp thirty five", "Show my Pacific engines",
                            "Show my Pacific engine", "Show my Pacific locomotive"}:
                if phrase.startswith("Select"):
                    assert "53" in voice.message and "72" in voice.message
                else:
                    assert "Showing the engine roster" in voice.message
                workspace = window.property("workspace")
                catalog = workspace.inspectInput("engineCatalog")
                if hasattr(catalog, "toQObject"):
                    catalog = catalog.toQObject()
                assert workspace.property("engineCatalogVisible")
                expected_search = "Union Pacific GP35" if phrase.startswith("Select") else "Pacific"
                assert catalog.property("searchText").casefold() == expected_search.casefold()
                rows = catalog.property("rosterRows")
                if hasattr(rows, "toVariant"):
                    rows = rows.toVariant()
                assert {row["tmccId"] for row in rows} == {53, 72}
                # Use the roster row's selection signal; pointer handling has its own test.
                if not recover_named:
                    catalog.engineRequested.emit(72)
                    wait_until(lambda: voice.ready and window.property("activeTarget").toVariant()["tmccId"] == 72)
                    selected_id = 72
            else:
                assert "Selection did not change" in voice.message
                workspace = window.property("workspace")
                catalog = workspace.inspectInput("engineCatalog")
                if hasattr(catalog, "toQObject"):
                    catalog = catalog.toQObject()
                assert workspace.property("engineCatalogVisible")
                expected_search = phrase.removeprefix("Select my ")
                assert catalog.property("searchText") == expected_search
            speak()
            if clarify_coupler:
                assert window.property("activeTarget").toVariant()["tmccId"] == 737
                action = "coupler_front_coupler" if followup == "Front" else "coupler_rear_coupler"
                assert [(event["tmcc_id"], event["action"]) for event in backend.events] == [(737, action)]
            elif recover_named:
                assert window.property("activeTarget").toVariant()["tmccId"] == 737
                assert [(event["tmcc_id"], event["action"]) for event in backend.events] == [
                    (737, "shutdown_delayed")
                ]
            elif selected_id != 1:
                assert backend.events[-1]["tmcc_id"] == selected_id
                assert backend.events[-1]["action"] == "startup_delayed"
            else:
                assert not backend.events, "Failed selection must not start the old engine"
                assert "previous selection failed" in voice.message
            assert "command" in voice.timing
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
     patch("pytrain_mcp.pycab_voice.create_attached_server",
           side_effect=lambda *_a, **_k: create_server(backend, write=True, demo=True)), \
     patch("pytrain.comm.command_listener.CommandDispatcher.get", return_value=Mock()), \
     patch("pytrain.protocol.command_req.CommandReq.send"), \
     patch("pytrain.protocol.sequence.ramp_speed_req.RampSpeedReq.send"), \
     patch("pytrain.pdi.pdi_req.PdiReq.send"):
    assert run_cab(CommandScope.ENGINE, 1, [], width=720, height=1280,
                   full_screen=False, voice_config="test.json") == 0
assert not failures and completed == [True]
print("MAC_VOICE_SELECTION_OK")
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize(
    "phrase",
    [
        "Select my Amtrak switcher",
        "Select my new track switcher",
        "Select my new Pacific GP35",
        "Show my Pacific engines",
        "Show my Pacific engine",
        "Show my Pacific locomotive",
        "Select my Amtrak engine",
        "Show my Amtrak engine",
        "Show my Amtrak engines",
        "Show my Biden engine",
        "- Select my Camelback.",
        "Select my Union Pacific GP35",
        "Select my Union Pacific GP thirty-five",
        "Select my Union Pacific Gp thirty five",
    ],
)
def test_mac_voice_selection_commits_display_before_followup_control(phrase):
    pytest.importorskip("pytrain_mcp", reason="The shared voice package is optional")
    result = run_native_program(SELECTION_CHECK, arguments=(phrase,), timeout=45)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "MAC_VOICE_SELECTION_OK" in result.stdout


@pytest.mark.qt_gui
def test_mac_voice_named_shutdown_recovers_while_ambiguous_roster_is_open():
    pytest.importorskip("pytrain_mcp", reason="The shared voice package is optional")
    result = run_native_program(
        SELECTION_CHECK,
        arguments=("Select my Union Pacific GP35", "Shut down my Amtrak switcher"),
        timeout=45,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "MAC_VOICE_SELECTION_OK" in result.stdout


@pytest.mark.qt_gui
@pytest.mark.parametrize("side", ["Front", "Rear", "Back"])
def test_mac_voice_coupler_clarification_preserves_explicit_target(side):
    pytest.importorskip("pytrain_mcp", reason="The shared voice package is optional")
    result = run_native_program(
        SELECTION_CHECK,
        arguments=("Open the coupler on engine 737", side),
        timeout=45,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "MAC_VOICE_SELECTION_OK" in result.stdout
