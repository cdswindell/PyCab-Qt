#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Scrolling in the guide starts after the current section's deferred reset applies."""

import pytest

from tests.ui.native_deck_support import DECK_RUN, DECK_SETUP, run_native_program


# Framework and QML identifiers retain their exact spelling in the native program.
# noinspection SpellCheckingInspection
CHILD = (
    DECK_SETUP
    + r"""
from PySide6.QtQml import QQmlEngine, QQmlExpression
from tests.ui.native_deck_support import when_native_ready

def unexpected_callback(kind, _error, _traceback):
    print("Unexpected Qt callback:", kind.__name__, file=sys.stderr)
    failures.append(kind.__name__)
sys.excepthook = unexpected_callback

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            window = next(w for w in app.allWindows() if w.property("leftPane") is not None)
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            if sys.argv[1] == "callback-error":
                def fail_callback():
                    raise ValueError("intentional asynchronous callback failure")
                QTimer.singleShot(0, fail_callback)
                app.processEvents()
            deck.showControls()
            guide = window.findChild(QObject, "deckControlsHelp")
            wait_until(lambda: guide.property("scrollResetRevision") > 0 and
                       not guide.property("scrollResetPending"))
            scroll = window.findChild(QObject, "deckControlsScroll")
            assert scroll.property("contentHeight") > scroll.height() + 100

            def evaluate(source):
                expression = QQmlExpression(QQmlEngine.contextForObject(guide), guide, source)
                expression.evaluate()
                assert not expression.hasError(), expression.error().toString()

            applied = []
            getattr(guide, "appliedScrollResetRevisionChanged").connect(
                lambda: applied.append(guide.property("appliedScrollResetRevision")))
            original_revision = guide.property("scrollResetRevision")
            evaluate("selectSection(1); selectSection(0)")
            revision = guide.property("scrollResetRevision")
            assert revision == original_revision + 2
            assert guide.property("scrollResetPending"), "Queued resets are not completed resets"
            assert guide.property("appliedScrollResetRevision") == original_revision
            assert not applied
            wait_until(lambda: not guide.property("scrollResetPending"))
            assert applied == [revision], "Only the current reset may acknowledge completion"
            assert guide.property("sectionId") == "engine"
            assert scroll.property("contentY") == 0
            maximum = scroll.property("contentHeight") - scroll.height()
            scroll.setProperty("contentY", maximum / 2)
            # Return through Qt after completion: no superseded reset may overwrite
            # an input position accepted for the current section.
            app.processEvents()
            assert scroll.property("contentY") == maximum / 2
            assert not guide.property("scrollResetPending")
            deck.closeControls()
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    when_native_ready(
        app, checks,
        window_query=lambda: next((w for w in app.allWindows() if w.property("leftPane") is not None), None),
        on_failure=failures.append)
    return app
"""
    + DECK_RUN
)


@pytest.mark.qt_gui
@pytest.mark.parametrize("mode", ["ready", "callback-error"])
def test_guide_acknowledges_only_the_current_deferred_scroll_reset(mode):
    result = run_native_program(CHILD, arguments=(mode,), timeout=30)
    assert result.returncode == (1 if mode == "callback-error" else 0), result.stdout + result.stderr
    if mode == "callback-error":
        assert "Unexpected Qt callback: ValueError" in result.stderr
        assert result.stderr.count("Unexpected Qt callback:") == 1
        assert "Traceback (most recent call last)" not in result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
