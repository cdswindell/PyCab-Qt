#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Native readiness starts at dispatcher admission, independent of construction cost."""

from types import SimpleNamespace
from unittest.mock import Mock

from PySide6 import QtCore
import pytest
import shiboken6

from tests.ui import native_deck_support as support
from tests.ui.manual_timer import ManualTimer


@pytest.fixture
def readiness(monkeypatch):
    clock = SimpleNamespace(now=0.0)
    application = Mock()
    executor = application.exec
    timer = ManualTimer(application, [])
    # The constructor double retains Qt's existing retirement method spelling.
    timer.deleteLater = Mock()
    window = Mock()
    window.isVisible.return_value = True
    window.isExposed.return_value = True
    window.isSceneGraphInitialized.return_value = True
    query = Mock(return_value=window)
    checks, failed = Mock(), Mock()
    # The timer constructor's exact Qt API name is the existing injection seam.
    # noinspection SpellCheckingInspection
    monkeypatch.setattr(QtCore, "QTimer", lambda _parent: timer)
    monkeypatch.setattr(shiboken6, "isValid", lambda _window: True)
    monkeypatch.setattr(support, "monotonic", lambda: clock.now)
    support.when_native_ready(application, checks, window_query=query, on_failure=failed, timeout=5)
    return SimpleNamespace(
        clock=clock,
        application=application,
        executor=executor,
        timer=timer,
        window=window,
        query=query,
        checks=checks,
        failed=failed,
    )


def test_synchronous_construction_cannot_consume_the_first_frame_budget(readiness):
    scene = readiness
    scene.clock.now = 50
    scene.timer.fire()
    scene.query.assert_not_called()
    scene.checks.assert_not_called()

    def dispatch():
        assert not scene.window.update.called and not scene.checks.called
        # Advance the injected clock while no dispatcher callback can run; no sleep
        # or graphics warmup makes the test depend on host scheduling.
        scene.clock.now = 100
        scene.timer.fire()
        scene.window.update.assert_called_once_with()
        scene.failed.assert_not_called()
        scene.application.exit.assert_not_called()
        scene.checks.assert_not_called()
        painted = scene.window.frameSwapped.connect.call_args.args[0]
        painted()
        scene.clock.now = 104.999
        scene.timer.fire()
        scene.checks.assert_called_once_with()
        scene.window.frameSwapped.disconnect.assert_called_once_with(painted)
        assert not scene.timer.active
        scene.timer.deleteLater.assert_called_once_with()

        return 0

    scene.executor.side_effect = dispatch
    assert scene.application.exec() == 0


@pytest.mark.parametrize("unready", ["isVisible", "isExposed", "isSceneGraphInitialized"])
def test_unready_window_still_has_the_same_bounded_dispatcher_budget(readiness, unready, capsys):
    scene = readiness

    def dispatch():
        getattr(scene.window, unready).return_value = False
        scene.clock.now = 100
        scene.timer.fire()
        scene.clock.now = 104.999
        scene.timer.fire()
        scene.failed.assert_not_called()
        scene.clock.now = 105
        scene.timer.fire()
        scene.failed.assert_called_once()
        message = scene.failed.call_args.args[0]
        assert "construction_elapsed_seconds=100.000" in message
        assert "readiness_elapsed_seconds=5.000" in message
        assert message in capsys.readouterr().err
        scene.application.exit.assert_called_once_with(1)
        scene.checks.assert_not_called()
        scene.window.show.assert_not_called()
        assert not scene.timer.active

        return 0

    scene.executor.side_effect = dispatch
    assert scene.application.exec() == 0


def test_replacing_the_candidate_cannot_extend_the_readiness_deadline(readiness):
    scene = readiness

    def dispatch():
        scene.clock.now = 100
        scene.timer.fire()
        original_painted = scene.window.frameSwapped.connect.call_args.args[0]
        replacement = Mock()
        replacement.isVisible.return_value = True
        replacement.isExposed.return_value = True
        replacement.isSceneGraphInitialized.return_value = True
        scene.query.return_value = replacement
        scene.clock.now = 104
        scene.timer.fire()
        scene.window.frameSwapped.disconnect.assert_called_once_with(original_painted)
        replacement.frameSwapped.connect.assert_called_once()
        scene.clock.now = 105
        scene.timer.fire()
        scene.failed.assert_called_once()
        assert "readiness_elapsed_seconds=5.000" in scene.failed.call_args.args[0]
        scene.application.exit.assert_called_once_with(1)
        scene.checks.assert_not_called()

        return 0

    scene.executor.side_effect = dispatch
    assert scene.application.exec() == 0


def test_lookup_failure_is_visible_and_cannot_become_a_successful_callback(readiness, capsys):
    scene = readiness

    def dispatch():
        scene.query.side_effect = ValueError("controlled lookup failure")
        scene.timer.fire()
        scene.failed.assert_called_once()
        assert "controlled lookup failure" in capsys.readouterr().err
        scene.application.exit.assert_called_once_with(1)
        scene.checks.assert_not_called()
        assert not scene.timer.active
        return 0

    scene.executor.side_effect = dispatch
    assert scene.application.exec() == 0
