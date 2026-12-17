#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Display-free ordering controls execute the actual full-app keypad sequence."""

import ast
from types import SimpleNamespace
from typing import Any, Callable

import pytest

from tests.ui.test_qt_deck import SCOPE_NAVIGATION_CHILD


class Signal:
    def __init__(self, owner, name):
        self.owner = owner
        self.name = name
        self.callbacks = []
        self.result: object = None
        self.connect_error = False
        self.disconnect_error = None

    def connect(self, callback):
        self.owner.ledger.append(("connect", self.name))
        if self.connect_error:
            raise RuntimeError("connect failed")
        self.callbacks.append(callback)

    def disconnect(self, callback):
        self.owner.ledger.append(("disconnect", self.name))
        if self.disconnect_error is not None:
            raise self.disconnect_error
        # Qt versions may return None; only literal False reports disconnect failure.
        # noinspection PySimplifyBooleanCheck
        if self.result is not False:
            self.callbacks.remove(callback)
        return self.result

    def emit(self, *arguments):
        self.owner.ledger.append(("signal", self.name, *arguments))
        if self.name == "intent" and arguments == ("ENGINE", True):
            self.owner.schedule_open()
        for callback in tuple(self.callbacks):
            callback(*arguments)


class Node:
    scopePressed: Signal
    opened: Signal
    closed: Signal
    findChild: Callable[..., Any]
    height: Callable[[], float]

    def __init__(self, **properties):
        self.values = properties
        self.items = []

    def property(self, name):
        return self.values.get(name)

    def children(self):
        return self.items


class Display:
    def __init__(self, mode="delayed", deck=True):
        self.mode = mode
        self.ledger = []
        self.pending = []
        self.body = Node()
        self.cab, self.catalog, self.selection = object(), object(), object()
        self.owner = Node(scope="ENGINE", cab=self.cab, catalog=self.catalog, selection=self.selection)
        self.current_owner = self.owner
        self.popup = Node(
            popupOwner=self.owner, contentItem=self.body, powerGeneration=10, visible=False, opened=False, errorText=""
        )
        self.scope = Node(popup=self.popup, owner=self.owner, geometryActive=False)
        self.popup.items = [self.scope]
        self.bar = Node()
        self.bar.scopePressed = Signal(self, "intent")
        self.popup.opened = Signal(self, "opened")
        self.popup.closed = Signal(self, "closed")
        self.workspace = Node(
            activeScope="ENGINE",
            steamDeckLayout=deck,
            cabController=self.cab,
            engineCatalogController=self.catalog,
            selectedEngineController=self.selection,
        )
        self.workspace.findChild = lambda _kind, name: {
            "cabScopeBar": self.bar,
            "engineTmccKeypad": self.popup,
        }.get(name)
        self.pane = SimpleNamespace(workspace=self.workspace, evaluate=self.evaluate)
        self.window = object()
        tree = ast.parse(SCOPE_NAVIGATION_CHILD)
        functions = [
            node
            for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name in ("scope_keypad_sequence", "close_scope_keypad", "scope_profile_items")
        ]
        assert len(functions) == 3
        namespace: dict[str, Any] = {
            "QObject": object,
            "wait_until": self.wait,
            "wait_for_native_layout": self.layout,
        }
        exec(compile(ast.Module(body=functions, type_ignores=[]), "<actual keypad sequence>", "exec"), namespace)
        self.profile_items = namespace["scope_profile_items"]
        self.open = namespace["scope_keypad_sequence"]
        self.close = namespace["close_scope_keypad"]
        self.action_count = 0

    def evaluate(self, source):
        if source == "window.controllerRoster":
            return self.current_owner
        assert source == "engineCatalog.cancelTransientPanels()"
        self.ledger.append(("display", "close"))

        def close():
            self.popup.values.update(visible=False, opened=False, powerGeneration=12)
            self.scope.values["geometryActive"] = False
            if self.mode != "missing-closed":
                self.popup.closed.emit()

        self.pending.append(close)
        return None

    def schedule_open(self):
        self.ledger.append(("display", "queue-open"))
        if self.mode in ("noop", "held-publication"):
            return
        if self.mode == "immediate":
            self.publish()
        else:
            self.pending.append(self.publish)

    def publish(self):
        self.ledger.append(("display", "publish"))
        if self.mode == "wrong-pane":
            return
        self.popup.values.update(visible=True, opened=True)
        if self.mode != "stale-generation":
            self.popup.values["powerGeneration"] = 12 if self.mode == "wrong-generation" else 11
        if self.mode == "wrong-owner":
            self.current_owner = Node()
        if self.mode == "wrong-model":
            self.owner.values["catalog"] = object()
        if self.mode != "missing-opened":
            self.popup.opened.emit()
        if self.mode == "duplicate-opened":
            self.popup.opened.emit()

    def wait(self, predicate, message):
        self.ledger.append(("wait", message))
        for _ in range(4):
            if predicate():
                return
            if not self.pending:
                break
            self.pending.pop(0)()
        assert predicate(), message

    def layout(self, window, resolve):
        assert window is self.window
        self.ledger.append(("layout", "begin"))
        if self.workspace.property("steamDeckLayout"):
            assert resolve() is None, "Opening alone must not acknowledge the pane's deferred capture"
            if self.mode == "held-capture":
                raise AssertionError("Pane capture is still held")
            self.scope.values["geometryActive"] = True
        else:
            assert resolve() == (self.bar, self.body)
            assert not self.scope.property("geometryActive")
        assert resolve() == (self.bar, self.body)
        self.ledger.append(("layout", "painted"))
        if self.mode == "after-paint-owner":
            self.current_owner = Node()
        if self.mode == "after-paint-body":
            self.popup.values["contentItem"] = Node()
        return self.bar, self.body

    def activate(self, hold=False):
        self.action_count += 1
        self.ledger.append(("input", "hold" if hold else "component-intents"))
        if not hold:
            self.bar.scopePressed.emit("ENGINE", False)
        self.bar.scopePressed.emit("ENGINE", True)

    def run(self, hold=False):
        expected = (("ENGINE", True),) if hold else (("ENGINE", False), ("ENGINE", True))
        return self.open(self.window, self.pane, self.bar, lambda: self.activate(hold), expected)


@pytest.mark.parametrize("mode", ["delayed", "immediate"])
@pytest.mark.parametrize("hold", [False, True])
def test_current_keypad_intent_publication_capture_and_paint_are_distinct(mode, hold):
    display = Display(mode)
    assert display.run(hold) is display.popup
    assert display.action_count == 1
    ledger = display.ledger
    assert ledger[:2] == [("connect", "intent"), ("connect", "opened")]
    assert ledger.index(("display", "publish")) < ledger.index(("layout", "begin"))
    assert ledger[-2:] == [("disconnect", "opened"), ("disconnect", "intent")]
    assert not display.popup.opened.callbacks and not display.bar.scopePressed.callbacks


@pytest.mark.parametrize(
    "mode",
    [
        "noop",
        "held-publication",
        "wrong-pane",
        "wrong-owner",
        "wrong-model",
        "stale-generation",
        "wrong-generation",
        "missing-opened",
        "duplicate-opened",
    ],
)
def test_missing_or_noncurrent_publication_cannot_acknowledge_an_input(mode):
    display = Display(mode)
    with pytest.raises(AssertionError, match="new originating keypad intent"):
        display.run()
    assert display.action_count == 1
    assert ("layout", "begin") not in display.ledger
    assert not display.popup.opened.callbacks and not display.bar.scopePressed.callbacks


@pytest.mark.parametrize("mode", ["held-capture", "after-paint-owner", "after-paint-body"])
def test_opened_receipt_cannot_replace_capture_or_current_owner_after_paint(mode):
    display = Display(mode)
    with pytest.raises(AssertionError):
        display.run()
    assert display.action_count == 1
    assert not display.popup.opened.callbacks and not display.bar.scopePressed.callbacks


def test_cached_opened_state_is_rejected_before_any_input():
    display = Display()
    display.popup.values.update(visible=True, opened=True)
    with pytest.raises(AssertionError, match="previous acknowledged keypad opening"):
        display.run()
    assert display.action_count == 0


def test_stale_opened_signal_without_new_open_for_generation_does_not_complete():
    display = Display("stale-generation")
    with pytest.raises(AssertionError, match="new originating keypad intent"):
        display.run()
    assert display.popup.property("opened") is True
    assert display.popup.property("powerGeneration") == 10


def test_publication_without_originating_component_intent_is_rejected():
    display = Display()
    with pytest.raises(AssertionError, match="new originating keypad intent"):
        display.open(display.window, display.pane, display.bar, display.publish, (("ENGINE", False), ("ENGINE", True)))


@pytest.mark.parametrize("primary", [AssertionError("original action"), KeyboardInterrupt("cancel")])
def test_cleanup_attempts_both_receipts_and_preserves_original_failure(primary):
    display = Display()
    display.popup.opened.result = False

    def fail():
        raise primary

    with pytest.raises(type(primary)) as caught:
        display.open(display.window, display.pane, display.bar, fail, (("ENGINE", True),))
    assert caught.value is primary
    assert display.ledger[-2:] == [("disconnect", "opened"), ("disconnect", "intent")]
    assert "cleanup failed" in primary.__notes__[0]


def test_disconnect_false_fails_even_after_a_healthy_sequence():
    display = Display()
    display.popup.opened.result = False
    with pytest.raises(AssertionError, match="failed to disconnect"):
        display.run()


def test_partial_connection_failure_cannot_issue_an_action_or_leave_prior_subscription():
    display = Display()
    display.popup.opened.connect_error = True
    with pytest.raises(RuntimeError, match="connect failed"):
        display.run()
    assert display.action_count == 0 and not display.bar.scopePressed.callbacks


@pytest.mark.parametrize("mode", ["delayed", "missing-closed"])
def test_close_requires_actual_closed_and_scope_release(mode):
    display = Display(mode)
    if mode == "missing-closed":
        display.mode = "delayed"
    popup = display.run()
    display.mode = mode
    if mode == "missing-closed":
        with pytest.raises(AssertionError, match="release its pane"):
            display.close(display.pane, popup)
    else:
        display.close(display.pane, popup)
    assert not display.popup.closed.callbacks


def test_non_deck_popup_does_not_require_deck_only_scope_capture():
    display = Display(deck=False)
    assert display.run() is display.popup
    assert not display.scope.property("geometryActive")
    assert ("layout", "painted") in display.ledger


@pytest.mark.parametrize("search,expected", [("12", "12"), ("road name", ""), ("", "")])
def test_actual_qml_intent_editor_queue_keypad_and_display_call_order(search, expected):
    """Mock display operations while running the actual three production functions."""
    import json
    from pathlib import Path
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtQml import QJSEngine
    from tests.ui.test_qt_roster_menu_sequences import qml_block

    application = QCoreApplication.instance() or QCoreApplication([])
    engine = QJSEngine(application)
    qml = Path(__file__).resolve().parents[2] / "src/pytrain_ui/qt/qml"
    workspace = (qml / "CabWorkspace.qml").read_text()
    catalog = (qml / "EngineCatalog.qml").read_text()
    keypad = (qml / "TmccKeypad.qml").read_text()
    scope_bar = qml_block(workspace, "ScopeBar {")
    handler = scope_bar.split("onScopePressed:", 1)[1].rsplit("}", 1)[0].strip()
    change_scope = qml_block(workspace, "function changeScope(scope, showKeypad)")
    open_keypad = qml_block(catalog, "function openTmccKeypad()")
    open_for = qml_block(keypad, "function openFor(value)")
    script = """
var events=[],editor=[],posted=[];
var window=this,activeScope='ENGINE',engineCatalogVisible=false;
var cabController={scope:'ENGINE',tmccId:1,restoreScope:function(){return true;}};
function requestEditorExit(callback){events.push('editor-request');editor.push(callback);}
function closeOpenPanels(){events.push('close-panels');}
var Qt={callLater:function(callback){events.push('queue-open');posted.push(callback);}};
var entry={text:'',forceActiveFocus:function(){events.push('focus');},
           selectAll:function(){events.push('select-all');}};
var keypad={pendingPower:null,powerGeneration:0,maximumId:98,tmccIdEntry:entry,
            tmccKeypadError:{text:''},opened:false,
            open:function(){events.push('popup-open');this.opened=true;}};
var engineCatalog={cab:cabController,searchText:'',tmccKeypad:keypad,
                   keypadPreviousScope:'',keypadPreviousId:0};
"""
    script += "keypad.openFor=(function(root){with(root){return (" + open_for + ");}})(keypad);\n"
    script += (
        "engineCatalog.openTmccKeypad=(function(root){with(root){return (" + open_keypad + ");}})(engineCatalog);\n"
    )
    script += change_scope + "\nvar originatingScopeHandler=(" + handler + ");\n"

    def evaluate(source):
        value = engine.evaluate(source)
        assert not value.isError(), value.toString()
        return value.toVariant()

    try:
        evaluate(script)
        evaluate("engineCatalog.searchText=" + json.dumps(search))
        evaluate("originatingScopeHandler('ENGINE',false)")
        assert evaluate("events") == ["editor-request"]
        assert evaluate("engineCatalogVisible") is False
        evaluate("editor.shift()()")
        assert evaluate("engineCatalogVisible") is True
        assert evaluate("posted.length") == 0
        evaluate("originatingScopeHandler('ENGINE',true)")
        assert evaluate("keypad.powerGeneration") == 0
        evaluate("editor.shift()()")
        assert evaluate("posted.length") == 1
        assert evaluate("keypad.opened") is False
        assert evaluate("keypad.powerGeneration") == 0
        evaluate("posted.shift()()")
        assert evaluate("keypad.powerGeneration") == 1
        assert evaluate("keypad.opened") is True
        assert evaluate("entry.text") == expected
        assert evaluate("[engineCatalog.keypadPreviousScope,engineCatalog.keypadPreviousId]") == ["ENGINE", 1]
        assert evaluate("events") == [
            "editor-request",
            "close-panels",
            "editor-request",
            "close-panels",
            "queue-open",
            "popup-open",
            "focus",
            "select-all",
        ]
    finally:
        engine.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


@pytest.mark.parametrize("mutation", ["current", "wrong-profile", "wrong-bar", "replaced-workspace"])
def test_profile_receipt_requires_requested_mode_and_current_originating_bar(mutation):
    display = Display()
    display.workspace.values["previewProfile"] = "pi"
    workspace = display.workspace
    if mutation == "wrong-profile":
        workspace.values["previewProfile"] = "deck"
    elif mutation == "wrong-bar":
        workspace.findChild = lambda *_args: Node()
    elif mutation == "replaced-workspace":
        display.pane.workspace = Node()
    result = display.profile_items(display.pane, workspace, display.bar, "pi")
    assert result == ((display.bar,) if mutation == "current" else None)


def test_profile_readiness_does_not_wait_for_the_expected_height():
    display = Display()
    display.workspace.values["previewProfile"] = "pi"
    display.bar.height = lambda: 1
    assert display.profile_items(display.pane, display.workspace, display.bar, "pi") == (display.bar,)
    # Execute the unchanged original outcome assertion after the observation seam.
    assertion = next(
        node
        for node in ast.walk(ast.parse(SCOPE_NAVIGATION_CHILD))
        if isinstance(node, ast.Assert) and ast.unparse(node.test).startswith("bar.height() ==")
    )
    with pytest.raises(AssertionError):
        exec(
            compile(ast.Module(body=[assertion], type_ignores=[]), "<original profile height>", "exec"),
            {"bar": display.bar, "profile": "pi"},
        )


@pytest.mark.parametrize("cancellation", [KeyboardInterrupt("cleanup cancel"), SystemExit(7)])
def test_later_cleanup_cancellation_outranks_an_earlier_ordinary_cleanup_failure(cancellation):
    display = Display()
    display.popup.opened.result = False
    display.bar.scopePressed.disconnect_error = cancellation
    with pytest.raises(type(cancellation)) as caught:
        display.run()
    assert caught.value is cancellation
    assert display.ledger[-2:] == [("disconnect", "opened"), ("disconnect", "intent")]
