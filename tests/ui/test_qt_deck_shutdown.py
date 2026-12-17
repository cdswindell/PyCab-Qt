#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Retire Help before QML destruction while completing best-effort shutdown."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")

from pytrain_ui.controls.steam_deck_input import DEFAULT_PROFILE
from pytrain_ui.qt.deck import QtDeckController
from tests.ui.native_deck_support import run_native_program
from tests.ui.test_qt_deck_bindings import PROFILE_CHILD


def shutdown_target(calls: list[str], failed: str | None = None, error: BaseException | None = None):
    def operation(name):
        def run():
            calls.append(name)
            if name == failed:
                assert error is not None
                raise error

        return Mock(side_effect=run)

    return SimpleNamespace(
        _timer=SimpleNamespace(stop=operation("polling")),
        closeControls=operation("help"),
        release=operation("held input"),
        _provider=SimpleNamespace(stop=operation("provider")),
    )


def close_without_graphics(target):
    # The cleanup method uses only these four collaborators. Exercise their
    # ordering without creating a native display or an artificial QObject graph.
    # noinspection PyTypeChecker
    QtDeckController.close(target)


def test_shutdown_closes_help_before_releasing_input_and_stopping_provider():
    calls = []
    close_without_graphics(shutdown_target(calls))
    assert calls == ["polling", "help", "held input", "provider"]


@pytest.mark.parametrize("failed", ["polling", "help", "held input", "provider"])
def test_ordinary_cleanup_failure_does_not_skip_remaining_shutdown(failed, caplog):
    calls = []
    close_without_graphics(shutdown_target(calls, failed, RuntimeError("controlled cleanup failure")))
    assert calls == ["polling", "help", "held input", "provider"]
    assert "continuing shutdown: controlled cleanup failure" in caplog.text


@pytest.mark.parametrize("error", [KeyboardInterrupt(), SystemExit(7)])
def test_shutdown_preserves_real_cancellation(error, caplog):
    calls = []
    with pytest.raises(type(error)) as raised:
        close_without_graphics(shutdown_target(calls, "help", error))
    assert raised.value is error
    assert calls == ["polling", "help"]
    assert not caplog.records


# Qt object names and the actual input-router API retain their public spelling.
# noinspection SpellCheckingInspection
SHUTDOWN_ANCHOR = (
    '                    assert guide.property("stickScroll") == -1 and scroll_timer.property("running"), side\n'
)
# This boundary preserves the actual prior Help/popup history that reproduced
# engine teardown failure. The original complete PROFILE_CHILD stays unchanged.
# noinspection SpellCheckingInspection
SHUTDOWN_CHECK = r"""
                    for label, target in (("window", window), ("help", guide), ("scroll timer", scroll_timer)):
                        target.destroyed.connect(
                            lambda *_args, label=label: shutdown_events.append((label, get_ident())),
                            Qt.ConnectionType.DirectConnection)
                    guide.closed.connect(lambda: shutdown_events.append(("help closed", get_ident())),
                                         Qt.ConnectionType.DirectConnection)
                    if shutdown_mode == "centered":
                        deck._router.handle(DeckAction("throttle", side, 0, "changed"))
                        assert guide.property("stickScroll") == 0 and not scroll_timer.property("running")
                    assert deck.controlsVisible and guide.property("visible")
                    shutdown_events.append(("quit requested", get_ident()))
                    return
"""
# Destruction receipts contain primitive names and thread IDs, never retired QObjects.
# noinspection SpellCheckingInspection
SHUTDOWN_RESULT = r"""
assert result == 0
assert not failures, "The shutdown admission must pass every preceding native assertion"
names = [name for name, _thread in shutdown_events]
assert names[:2] == ["quit requested", "help closed"], shutdown_events
assert sorted(names[2:]) == ["help", "scroll timer", "window"], shutdown_events
assert all(thread == shutdown_owner for _name, thread in shutdown_events), shutdown_events
print("HELP_SHUTDOWN_OK", shutdown_mode, shutdown_events, flush=True)
"""


def shutdown_source(profile_path, mode):
    assert PROFILE_CHILD.count(SHUTDOWN_ANCHOR) == 1
    scenario = PROFILE_CHILD.replace(SHUTDOWN_ANCHOR, SHUTDOWN_ANCHOR + SHUTDOWN_CHECK, 1)
    scenario = scenario.replace("assert result == 0\n", SHUTDOWN_RESULT, 1)
    scenario = scenario.replace("full_screen=False)", f"full_screen=False, controller_profile={str(profile_path)!r})")
    preamble = (
        f"from threading import get_ident\nshutdown_owner=get_ident()\nshutdown_events=[]\nshutdown_mode={mode!r}\n"
    )
    return preamble + scenario


@pytest.mark.qt_gui
@pytest.mark.parametrize("mode", ["active", "centered"])
def test_ordinary_quit_with_open_help_retires_popup_and_window_on_gui_thread(tmp_path, mode):
    data = json.loads(DEFAULT_PROFILE.read_text())
    data["ui"] = {"popup": {"close": ["button:16"]}, "catalog": {"select": ["button:3"]}}
    profile_path = tmp_path / "shutdown-profile.json"
    profile_path.write_text(json.dumps(data))
    result = run_native_program(shutdown_source(profile_path, mode), timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "HELP_SHUTDOWN_OK" in result.stdout
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
