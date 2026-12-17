#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Help rendering follows current reset completion, never expected geometry."""

from __future__ import annotations

import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from tests.ui.test_qt_deck_bindings import PROFILE_CHILD


def actual(name, namespace):
    matches = [
        node for node in ast.walk(ast.parse(PROFILE_CHILD)) if isinstance(node, ast.FunctionDef) and node.name == name
    ]
    assert len(matches) == 1
    exec(compile(ast.Module(body=matches, type_ignores=[]), "<actual Help display phase>", "exec"), namespace)
    return namespace[name]


# The extracted native helpers intentionally query these exact Qt method names.
# noinspection PyPep8Naming
class Item:
    def __init__(self, **properties):
        self.properties, self.named, self.children = properties, {}, []
        self.contentYChanged = Signal()

    def property(self, name):
        return self.properties.get(name)

    def findChild(self, _kind, name):
        return self.named.get(name)

    def findChildren(self, _kind, name=None):
        return [self.named[name]] if name in self.named else self.children

    def metaObject(self):
        return SimpleNamespace(className=lambda: self.properties.get("metaClass", "Item"))

    @staticmethod
    def isVisible():
        return True


class Signal:
    def __init__(self):
        self.callbacks = []
        self.disconnect_result = None

    def connect(self, callback):
        self.callbacks.append(callback)

    def disconnect(self, callback):
        self.callbacks.remove(callback)
        return self.disconnect_result

    def emit(self):
        for callback in tuple(self.callbacks):
            callback()


def context():
    window, content, scope = Item(), Item(), Item(metaClass="PanePopupScopeMock", geometryActive=True, engaged=True)
    workspaces, stops = [Item(), Item()], [Item(), Item()]
    for workspace, stop in zip(workspaces, stops):
        workspace.named["allStopButton"] = stop
    deck = SimpleNamespace(
        controlsVisible=True,
        controlsGuide=[{"id": "engine"}],
        left=SimpleNamespace(workspace=workspaces[0]),
        right=SimpleNamespace(workspace=workspaces[1]),
    )
    guide = Item(
        controller=deck,
        opened=True,
        visible=True,
        sections=list(deck.controlsGuide),
        scrollResetRevision=3,
        appliedScrollResetRevision=3,
        scrollResetPending=False,
        contentItem=content,
    )
    guide.children = [scope]
    window.named["deckControlsHelp"] = guide
    namespace = dict(
        window=window,
        deck=deck,
        QObject=object,
        plain_help=lambda value: value,
        visual_named=lambda owner, child_name: owner.named.get(child_name),
        help_graph=[],
    )
    for name in ("current_help_items", "observe_help", "help_action", "close_help", "finish_help_drag"):
        actual(name, namespace)
    return SimpleNamespace(
        namespace=namespace,
        window=window,
        deck=deck,
        guide=guide,
        scope=scope,
        content=content,
        stops=stops,
        current=namespace["current_help_items"],
    )


@pytest.mark.parametrize(
    "defect",
    [
        None,
        "controller",
        "closed",
        "not-opened",
        "model",
        "capture",
        "old-reset",
        "pending-reset",
        "unapplied-reset",
        "missing-item",
    ],
)
def test_actual_help_items_require_current_model_owned_scope_and_matching_completed_reset(defect: object):
    c = context()
    if defect == "controller":
        c.guide.properties["controller"] = object()
    elif defect == "closed":
        c.deck.controlsVisible = False
    elif defect == "not-opened":
        c.guide.properties["opened"] = False
    elif defect == "model":
        c.guide.properties["sections"] = [{"id": "prior"}]
    elif defect == "capture":
        c.scope.properties["geometryActive"] = False
    elif defect == "old-reset":
        c.guide.properties["scrollResetRevision"] = 2
    elif defect == "pending-reset":
        c.guide.properties["scrollResetPending"] = True
    elif defect == "unapplied-reset":
        c.guide.properties["appliedScrollResetRevision"] = 2
    elif defect == "missing-item":
        c.guide.properties["contentItem"] = None
    result = c.current(2)
    assert result == ([c.content, *c.stops] if defect is None else None)


@pytest.mark.parametrize("mode", ["current", "no-op", "old-callback", "replaced-after-paint"])
def test_actual_help_action_orders_one_issue_current_reset_then_mocked_display(mode: str):
    c, ledger = context(), []

    def issue():
        ledger.append("original-action")
        if mode != "no-op":
            c.guide.properties.update(scrollResetRevision=4, scrollResetPending=True)

    def display(owner, resolve):
        assert owner is c.window
        ledger.append("display.begin")
        assert resolve() is None, "The prior applied reset cannot acknowledge the new action"
        if mode == "no-op":
            raise AssertionError("No new reset issued")
        ledger.append("deferred-reset")
        c.guide.properties.update(
            appliedScrollResetRevision=3 if mode == "old-callback" else 4, scrollResetPending=mode == "old-callback"
        )
        result = resolve()
        assert result is not None, "A stale deferred reset cannot acknowledge current completion"
        ledger.append("fresh-paint")
        if mode == "replaced-after-paint":
            c.guide.properties["controller"] = object()
        return tuple(result)

    c.namespace["observe_help_layout"] = display
    invoke = c.namespace["help_action"]
    if mode == "current":
        assert invoke(issue) == (c.content, *c.stops)
        assert ledger == ["original-action", "display.begin", "deferred-reset", "fresh-paint"]
    else:
        with pytest.raises(AssertionError):
            invoke(issue)
    assert ledger.count("original-action") == 1


@pytest.mark.parametrize("mode", ["closed", "held-close", "replacement", "no-op"])
def test_actual_close_observes_the_owned_scope_ending_before_another_open(mode: str):
    c, ledger = context(), []

    def close():
        ledger.append("close-once")
        if mode != "no-op":
            c.deck.controlsVisible = False
            c.guide.properties["visible"] = False
            c.scope.properties["engaged"] = mode == "held-close"

    def wait(predicate, message):
        ledger.append("close-receipt")
        if mode == "held-close":
            assert not predicate()
            c.scope.properties["engaged"] = False
        assert predicate(), message
        if mode == "replacement":
            c.window.named["deckControlsHelp"] = Item()

    c.deck.closeControls = close
    c.namespace["wait_until"] = wait
    if mode in {"replacement", "no-op"}:
        with pytest.raises(AssertionError):
            c.namespace["close_help"]()
    else:
        c.namespace["close_help"]()
    assert ledger == ["close-once", "close-receipt"]


@pytest.mark.parametrize("mode", ["current", "held-motion", "no-admission", "replacement", "cleanup-false", "cancel"])
def test_actual_drag_keeps_admission_motion_and_display_separate(mode: str):
    c, ledger = context(), []
    scroll = Item(moving=False, dragging=False, flicking=False, contentY=1)
    c.window.named["deckControlsScroll"] = scroll
    primary = KeyboardInterrupt("original drag cancellation")
    if mode == "cleanup-false":
        scroll.contentYChanged.disconnect_result = False

    def gesture():
        ledger.append("native-gesture")
        if mode == "cancel":
            raise primary
        if mode != "no-admission":
            scroll.contentYChanged.emit()
        scroll.properties["moving"] = mode == "held-motion"

    def wait(predicate, message):
        ledger.append("motion-receipt")
        if mode == "held-motion":
            assert not predicate()
            scroll.properties["moving"] = False
        assert predicate(), message

    def display():
        ledger.append("layout-paint")
        if mode == "replacement":
            c.window.named["deckControlsScroll"] = Item()

    c.namespace.update(wait_until=wait, observe_help=display)
    if mode in {"no-admission", "replacement", "cleanup-false"}:
        with pytest.raises(AssertionError):
            c.namespace["finish_help_drag"](gesture)
    elif mode == "cancel":
        with pytest.raises(KeyboardInterrupt) as caught:
            c.namespace["finish_help_drag"](gesture)
        assert caught.value is primary
    else:
        c.namespace["finish_help_drag"](gesture)
        assert ledger == ["native-gesture", "motion-receipt", "layout-paint"]
        # Complete movement with wrong displacement remains an outcome failure.
        assert scroll.property("contentY") == 1
    assert not scroll.contentYChanged.callbacks


def test_real_reset_function_ignores_old_deferred_callback_and_applies_only_current_revision():
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtQml import QJSEngine
    from shiboken6 import isValid
    from tests.ui.test_qt_roster_menu_sequences import qml_block

    application = QCoreApplication.instance() or QCoreApplication([])
    engine = QJSEngine(application)
    source = (Path(__file__).resolve().parents[2] / "src/pytrain_ui/qt/qml/DeckControlsHelp.qml").read_text()
    reset = qml_block(source, "function resetScroll()")
    program = """
var pending=[], events=[], Qt={callLater:function(callback){pending.push(callback);}};
var helpScroll={contentY:200,cancelFlick:function(){events.push('cancel-flick');}};
var root={scrollResetRevision:0,appliedScrollResetRevision:0,lastScrollY:20,scrollDirection:-1};
"""
    program += "root.resetScroll=(function(){with(root){return (" + reset + ");}})();"
    program += """
root.resetScroll();root.resetScroll();
pending[0]();
if(root.appliedScrollResetRevision!==0)throw Error('old callback acknowledged newer reset');
helpScroll.contentY=91;pending[1]();
if(root.appliedScrollResetRevision!==2 || helpScroll.contentY!==0)throw Error('current callback not applied');
pending[0]();
if(root.appliedScrollResetRevision!==2)throw Error('late old callback rewound current revision');
events.length;
"""
    try:
        result = engine.evaluate(program)
        assert not result.isError(), result.toString()
        assert result.toInt() == 2
    finally:
        engine.deleteLater()
        QCoreApplication.sendPostedEvents(engine, QEvent.Type.DeferredDelete)
        assert not isValid(engine)


@pytest.mark.parametrize("phase", ["current", "scope", "controller", "open", "capture"])
def test_actual_keypad_items_require_current_engine_owner_open_and_scope(phase: str):
    c, controller, workspace = context(), object(), Item()
    scope = Item(metaClass="PanePopupScopeMock", geometryActive=phase != "capture")
    popup = Item(opened=phase != "open", contentItem=Item())
    popup.children = [scope]
    owner = Item(catalog=object() if phase == "controller" else controller)
    owner.named["engineTmccKeypad"] = popup
    pane = SimpleNamespace(
        workspace=workspace,
        input_state={"scope": "TRAIN" if phase == "scope" else "ENGINE", "catalog": True},
        controllers={"engineCatalogController": controller},
        evaluate=lambda _source: owner,
    )
    c.namespace["pane"] = pane
    resolve = actual("current_keypad_items", c.namespace)
    assert resolve() == ([workspace, popup.property("contentItem")] if phase == "current" else None)


@pytest.mark.parametrize("phase", ["current", "hidden", "unpublished", "controller", "no-entry"])
def test_actual_admin_entry_requires_its_originating_available_view(phase: str):
    c, controller, entry = context(), object(), Item()
    workspace = c.deck.right.workspace
    workspace.properties["manageVisible"] = phase != "hidden"
    panel = Item(admin=object() if phase == "controller" else controller)
    workspace.named.update(managePyTrainPanel=panel, managePyTrainControlsGuide=None if phase == "no-entry" else entry)
    c.deck.right.input_state = {"manageScroll": phase != "unpublished"}
    c.deck.right.controllers = {"managePyTrainController": controller}
    resolve = actual("current_admin_entry", c.namespace)
    assert resolve() is (entry if phase == "current" else None)


@pytest.mark.parametrize("phase", ["current", "scope", "controller", "stale-row", "missing-row"])
def test_actual_switch_route_requires_current_row_from_its_published_model(phase: str):
    c, controller = context(), object()
    workspace = Item(activeScope="SWITCH")
    row = {"scope": "SWITCH", "tmccId": 7}
    owner = Item(controller=object() if phase == "controller" else controller, rosterRows=[row])
    pane = SimpleNamespace(
        workspace=workspace,
        input_state={
            "scope": "ENGINE" if phase == "scope" else "SWITCH",
            "row": None if phase == "missing-row" else dict(row, tmccId=8) if phase == "stale-row" else row,
        },
        controllers={"switchOpsController": controller},
        evaluate=lambda _source: owner,
    )
    resolve = actual("current_switch_items", c.namespace)
    assert resolve(pane) == ([workspace, owner] if phase == "current" else None)


def test_completed_help_with_bad_gap_reaches_the_original_independent_eight_pixel_assertion():
    c = context()
    assert c.current() == [c.content, *c.stops]
    matches = [
        node
        for node in ast.walk(ast.parse(PROFILE_CHILD))
        if isinstance(node, ast.Assert) and ast.unparse(node.test) == "content_top >= stop_bottom + 8"
    ]
    assert len(matches) == 1
    with pytest.raises(AssertionError):
        exec(
            compile(ast.Module(body=matches, type_ignores=[]), "<original Help gap>", "exec"),
            {"content_top": 95, "stop_bottom": 88},
        )


def test_original_help_gap_is_checked_before_optional_image_capture_can_render():
    tree = ast.parse(PROFILE_CHILD)
    gap = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Assert) and ast.unparse(node.test) == "content_top >= stop_bottom + 8"
    )
    captures = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "grabWindow"
    ]
    assert len(captures) == 1
    assert gap.lineno < captures[0].lineno
