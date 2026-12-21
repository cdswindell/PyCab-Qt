#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""The optional Deck voice bar preserves both workspaces and emergency stops."""

# pytest is declared in tests/requirements.txt rather than runtime dependencies.
# noinspection PyPackageRequirements
import pytest

from tests.ui.native_deck_support import run_native_program


# Qt API and embedded program names are intentionally spelled as required by their libraries.
# noinspection SpellCheckingInspection
DECK_CHECK = r"""
from pathlib import Path
from tempfile import gettempdir
from unittest.mock import patch
from PySide6.QtCore import QObject
from PySide6.QtQml import QQmlEngine
from pytrain_ui.controls.steam_deck_input import DeckAction
from pytrain_ui.qt.app import run_deck
from pytrain_ui.qt.local_voice import LocalVoiceController
from tests.ui.native_deck_support import populate_deck_store, run_deck_checks, visual_named

populate_deck_store()
class Worker:
    def __init__(self, _config, _runtime, _monitor, publish):
        self.publish = publish
    def start(self):
        self.publish(dict(kind="state", ready=True, message="Hold to talk"))
    def begin(self):
        return "ticket"
    def submit(self, _ticket, _audio):
        pass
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
        super().__init__(config, runtime, monitor, parent, worker_factory=Worker, capture_factory=capture)

def checks(_app, window, deck):
    bar = visual_named(window.contentItem(), "localVoiceBar")
    assert bar.isVisible() and bar.height() == 28, (bar.isVisible(), bar.height(), bar.property("voice"))
    assert not visual_named(window.contentItem(), "localVoicePushToTalk").isVisible()
    assert not visual_named(window.contentItem(), "localVoiceCancel").isVisible()
    assert bar.property("talkPrompt") == "Hold L4 / R4 to talk"
    for side in ("leftPane", "rightPane"):
        pane = window.property(side)
        assert pane.height() > 600
    def emergency_keys(item):
        found = [item] if item.objectName() == "allStopButton" and item.isVisible() else []
        for child in item.childItems():
            found.extend(emergency_keys(child))
        return found
    # Emergency keys are deliberately reparented into the window overlay.
    stops = emergency_keys(window.contentItem())
    assert len(stops) == 2
    assert all(stop.isEnabled() for stop in stops)
    voice = QQmlEngine.contextForObject(window).contextProperty("localVoiceController")
    for button in (16, 17):
        assert deck.handleVoiceAction(DeckAction("voice_push_to_talk", "global", 1, "pressed", button))
    assert voice.recording
    deck.handleVoiceAction(DeckAction("voice_push_to_talk", "global", 0, "released", 16))
    assert voice.recording
    deck.handleVoiceAction(DeckAction("voice_push_to_talk", "global", 0, "released", 17))
    assert not voice.recording
    previous = deck.focusedPane
    voice.eventReceived.emit(dict(kind="focus", pane="toggle", message="Changed active pane."))
    from PySide6.QtCore import QCoreApplication
    QCoreApplication.processEvents()
    assert deck.focusedPane != previous
    assert window.grabWindow().save(str(Path(gettempdir()) / "pycab-local-voice-pilot.png"))
    print("LOCAL_VOICE_DECK_OK")
with patch("pytrain_ui.qt.local_voice.LocalVoiceController", Controller), patch(
    "pytrain_ui.qt.app.run_deck", side_effect=lambda *a, **k: run_deck(*a, **k, voice_config="test.json")
):
    run_deck_checks(checks)
"""


@pytest.mark.qt_gui
def test_optional_voice_bar_keeps_emergency_controls_accessible():
    result = run_native_program(DECK_CHECK)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "LOCAL_VOICE_DECK_OK" in result.stdout
