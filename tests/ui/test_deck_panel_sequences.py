"""Exact native helpers separate current controller/view, input and display phases."""

import ast
from types import SimpleNamespace

import pytest

from tests.ui.test_qt_deck import ADMIN_SCROLL_CHILD, PANEL_CHILD


def actual(source, name, namespace):
    matches = [node for node in ast.walk(ast.parse(source)) if isinstance(node, ast.FunctionDef) and node.name == name]
    assert len(matches) == 1
    function = matches[0]
    assert isinstance(function, ast.FunctionDef)
    exec(compile(ast.Module(body=[function], type_ignores=[]), "actual modal/scroll fixture helper", "exec"), namespace)
    return namespace[name]


class Receipt:
    def __init__(self):
        self.callbacks = []
        self.stale = False
        self.disconnect_result = None

    def connect(self, callback):
        self.callbacks.append(callback)
        if self.stale:
            callback()

    def disconnect(self, callback):
        self.callbacks.remove(callback)
        return self.disconnect_result

    def emit(self):
        for callback in tuple(self.callbacks):
            callback()


# Exact Qt public method/property names are used by the extracted fixture.
# noinspection PyPep8Naming
class Item:
    def __init__(self, *, visible=True, **properties):
        self.visible, self.properties, self.named = visible, properties, {}
        self.contentYChanged = Receipt()

    def property(self, name):
        return self.visible if name == "visible" else self.properties.get(name)

    def setProperty(self, name, value):
        old = self.properties.get(name)
        self.properties[name] = value
        if name == "contentY" and old != value:
            self.contentYChanged.emit()

    def findChild(self, _kind, name):
        return self.named.get(name)

    def isVisible(self):
        return self.visible

    def height(self):
        return self.properties.get("height", 100)


def admin_context():
    controller = object()
    workspace = Item(manageVisible=True)
    flick = Item(contentY=0, contentHeight=500, height=100, moving=False, dragging=False, flicking=False)
    panel, scroll, hint, bar, close = Item(admin=controller), Item(contentItem=flick), Item(), Item(), Item()
    workspace.named = dict(
        managePyTrainPanel=panel,
        managePyTrainScroll=scroll,
        managePyTrainScrollHint=hint,
        managePyTrainScrollBar=bar,
        managePyTrainCloseButton=close,
    )
    pane = SimpleNamespace(workspace=workspace, input_state={"manageScroll": True})
    namespace = dict(QObject=object, window=object())
    for name in ("admin_graph", "admin_layout_items", "position_admin", "observe_admin_drag"):
        actual(ADMIN_SCROLL_CHILD, name, namespace)
    return SimpleNamespace(
        namespace=namespace,
        pane=pane,
        workspace=workspace,
        controller=controller,
        flick=flick,
        panel=panel,
        hint=hint,
        bar=bar,
    )


@pytest.mark.parametrize("case", ["current", "wrong-workspace", "closed", "unpublished", "controller", "missing"])
def test_actual_admin_graph_requires_own_published_controller_view(case):
    c = admin_context()
    if case == "wrong-workspace":
        c.pane.workspace = Item()
    elif case == "closed":
        c.workspace.properties["manageVisible"] = False
    elif case == "unpublished":
        c.pane.input_state["manageScroll"] = False
    elif case == "controller":
        c.panel.properties["admin"] = object()
    elif case == "missing":
        c.workspace.named.pop("managePyTrainScroll")
    graph = c.namespace["admin_graph"](c.pane, c.workspace, c.controller)
    assert (graph is not None) == (case == "current")


def test_hidden_optional_scrollbar_is_not_waited_into_visibility():
    c = admin_context()
    c.hint.visible = c.bar.visible = False
    measured = c.namespace["admin_layout_items"](c.pane, c.workspace, c.controller)
    assert c.flick in measured and c.hint not in measured and c.bar not in measured


@pytest.mark.parametrize("mode", ["current", "held-motion", "no-movement", "stale", "replacement", "cleanup-false"])
def test_actual_drag_requires_new_movement_then_idle_then_display(mode):
    c = admin_context()
    ledger = []
    if mode == "stale":
        c.flick.contentYChanged.stale = True
    if mode == "cleanup-false":
        c.flick.contentYChanged.disconnect_result = False

    def gesture():
        ledger.append("original-drag")
        if mode not in {"no-movement", "stale"}:
            c.flick.setProperty("contentY", 1)  # Bad desired displacement is still a complete movement.
        c.flick.properties["moving"] = mode == "held-motion"

    def wait(predicate, message):
        ledger.append("idle-receipt")
        if mode == "held-motion":
            assert not predicate()
            ledger.append("motion-ended")
            c.flick.properties["moving"] = False
        assert predicate(), message

    def display(window, resolver):
        assert window is c.namespace["window"]
        ledger.append("display")
        assert c.flick in resolver()
        if mode == "replacement":
            c.workspace.named["managePyTrainScroll"].properties["contentItem"] = Item()
        return tuple(resolver())

    c.namespace.update(wait_until=wait, observe_admin_layout=display)

    def invoke():
        return c.namespace["observe_admin_drag"](c.pane, c.workspace, c.controller, c.flick, gesture)

    if mode in {"no-movement", "stale", "replacement", "cleanup-false"}:
        with pytest.raises(AssertionError):
            invoke()
    else:
        invoke()
        assert ledger[-1] == "display"
        assertion = next(
            node
            for node in ast.walk(ast.parse(ADMIN_SCROLL_CHILD))
            if isinstance(node, ast.Assert) and ast.unparse(node.test) == "flick.property('contentY') > 20"
        )
        with pytest.raises(AssertionError):
            exec(
                compile(ast.Module(body=[assertion], type_ignores=[]), "original drag displacement", "exec"),
                dict(flick=c.flick, target="left", use_touch=False, start_on_button=True),
            )
    assert not c.flick.contentYChanged.callbacks


@pytest.mark.parametrize("value", [0, 30])
def test_actual_programmatic_scroll_admits_current_value_or_its_actual_change(value):
    c = admin_context()
    ledger = []
    c.namespace["wait_until"] = lambda predicate, _message: ledger.append(bool(predicate()))
    c.namespace["observe_admin_layout"] = lambda window, resolver: ledger.append(tuple(resolver()))
    c.namespace["position_admin"](c.pane, c.workspace, c.controller, c.flick, value)
    assert ledger[0] is True
    assert c.flick.property("contentY") == value
    assert not c.flick.contentYChanged.callbacks


def test_drag_cancellation_remains_primary_even_if_disconnect_fails():
    c = admin_context()
    primary = KeyboardInterrupt("original native cancellation")
    c.flick.contentYChanged.disconnect_result = False

    def gesture():
        raise primary

    with pytest.raises(KeyboardInterrupt) as caught:
        c.namespace["observe_admin_drag"](c.pane, c.workspace, c.controller, c.flick, gesture)
    assert caught.value is primary
    assert primary.__notes__ == ["Admin drag cleanup failed: AssertionError"]
    assert not c.flick.contentYChanged.callbacks


def routed_context(mode: str, side: str):
    from functools import partial
    from contextlib import nullcontext
    from unittest.mock import Mock
    from pytrain_ui.controls.steam_deck_input import ControlProfile
    from pytrain_ui.qt.deck import QtDeckPane, QtDeckInputRouter
    from pytrain_ui.qt.cab_commands import QueuedCabCommands

    ledger, panes, admissions = [], {}, {}
    for name in ("left", "right"):
        state = {
            "scope": "ROUTE" if mode in {"routePicker", "routeBuilder"} else "ENGINE",
            "catalog": False,
            "blocked": True,
            "chooser": mode == "chooser",
            "lcs": mode == "lcs",
            "routePicker": mode == "routePicker",
            "routeBuilder": mode == "routeBuilder",
        }
        admitted = Mock()
        cab = SimpleNamespace(
            _state_port=None,
            _target_generation=1,
            _controller_throttle_generation=0,
            request_sender=admitted,
            _command_port=QueuedCabCommands(SimpleNamespace(), admitted),
            setControllerTargetSpeed=Mock(),
            previewRelativeControllerThrottle=Mock(),
            previewControllerThrottle=Mock(),
            cancelControllerThrottle=Mock(),
            _controller_throttle_engaged=False,
            relativePointerThrottleActive=False,
        )
        pane = QtDeckPane({"cabController": cab})

        def display(owner, method, *arguments):
            ledger.append((owner, method, arguments))
            return method != "accessoryBack"

        pane._input = SimpleNamespace(
            state=state, workspace=object(), operation=nullcontext, call=partial(display, name)
        )
        panes[name], admissions[name] = pane, admitted
    profile = ControlProfile.load()
    router = QtDeckInputRouter(
        profile,
        left=lambda: panes["left"],
        right=lambda: panes["right"],
        focused=lambda: panes[side],
        global_actions={},
    )
    return SimpleNamespace(ledger=ledger, panes=panes, admissions=admissions, router=router, profile=profile)


@pytest.mark.parametrize("side", ["left", "right"])
@pytest.mark.parametrize(
    "mode,commands,expected",
    [
        (
            "chooser",
            [("dpad_down", None), ("sequence_control", 0), ("dpad_left", None)],
            [("moveChooser", (1,)), ("selectChooser", ()), ("cancelChooser", ())],
        ),
        (
            "lcs",
            [("dpad_down", None), ("dpad_right", None), ("dpad_left", None), ("sequence_control", 0), ("bell", 1)],
            [
                ("moveLcs", (1,)),
                ("markLcs", ()),
                ("revertLcs", ()),
                ("advanceLcs", ()),
                ("accessoryBack", ()),
                ("backLcs", ()),
            ],
        ),
        (
            "routePicker",
            [("dpad_down", None), ("sequence_control", 0), ("bell", 1), ("dpad_left", None)],
            [
                ("moveRoutePicker", (1,)),
                ("addRoutePicker", ()),
                ("accessoryBack", ()),
                ("cancelRoutePicker", ()),
                ("cancelRoutePicker", ()),
            ],
        ),
    ],
)
def test_real_router_and_pane_name_exact_originating_modal_display_calls(side, mode, commands, expected):
    from pytrain_ui.controls.steam_deck_input import DeckAction

    c = routed_context(mode, side)
    for name, button in commands:
        for down in (True, False):
            c.router.handle(DeckAction(name, side, float(down), "pressed" if down else "released", button=button))
    assert c.ledger == [(side, name, arguments) for name, arguments in expected]
    for name in ("left", "right"):
        c.admissions[name].assert_not_called()
        c.panes[name].cab.setControllerTargetSpeed.assert_not_called()


@pytest.mark.parametrize("side", ["left", "right"])
def test_engine_scope_modal_lcs_scrolls_display_without_retained_engine_admission(side):
    from pytrain_ui.controls.steam_deck_input import DeckAction, CONFIG_SCROLL_RATE

    c = routed_context("lcs", side)
    retained = c.panes[side].cab._command_port
    c.router.handle(DeckAction("throttle", side, 1.0, "changed"))
    c.router.tick(1.0)
    c.router.tick(1.2)
    c.router.handle(DeckAction("throttle", side, 0.0, "changed"))
    c.router.tick(1.3)
    assert c.ledger == [(side, "scrollLcs", (-round(CONFIG_SCROLL_RATE * 0.2),))]
    assert c.panes[side].input_state["scope"] == "ENGINE"
    assert c.panes[side].cab._command_port is retained
    for name in ("left", "right"):
        c.admissions[name].assert_not_called()
        c.panes[name].cab.setControllerTargetSpeed.assert_not_called()


def panel_context(mode):
    from pytrain.protocol.constants import CommandScope

    live = object()
    model = {"identity": [{"key": "type"}]}
    controller = SimpleNamespace(_scope=CommandScope.ENGINE, _id=1, _record_state=live, model=model)
    workspace = Item(stateInfoVisible=mode == "info", activeScope="ENGINE" if mode == "info" else "ACCESSORY")
    info = Item(controller=controller)
    editor = Item(visible=True, opened=True, field={"key": "type"}, contentItem=Item())
    info.named["stateInfoFieldEditor"] = editor
    lcs_controller, choice = object(), Item()
    popup = Item(
        visible=mode == "lcs",
        opened=True,
        controller=lcs_controller,
        contentItem=Item(),
        controllerActive=True,
        controllerHighlight=choice,
    )
    popup.properties["page"] = 0
    popup.named["lcsDeviceSelection"] = Item()
    popup.named["lcsControllerHighlight"] = Item()
    scope = Item(geometryActive=True)
    namespace = dict(
        QObject=object,
        QJSValue=type("UnusedJsValue", (), {}),
        CommandScope=CommandScope,
        store=SimpleNamespace(get_state=lambda *_: live),
        panel_graph=[],
        popup_scope=lambda *_: scope,
    )
    expressions = {
        "window.controllerInfo": info,
        "window.controllerInfo.record": model,
        "window.controllerLcs": popup,
        "window.controllerLcs.controllerChoices()": [choice],
    }
    pane = SimpleNamespace(
        workspace=workspace,
        controllers={"stateInfoController": controller, "lcsConfigController": lcs_controller},
        evaluate=expressions.get,
        input_state={"chooser": True, "lcs": True},
    )
    for name in ("current_info", "current_panel_items"):
        actual(PANEL_CHILD, name, namespace)
    return SimpleNamespace(
        namespace=namespace,
        pane=pane,
        workspace=workspace,
        info=info,
        editor=editor,
        scope=scope,
        popup=popup,
        choice=choice,
        expressions=expressions,
        controller=controller,
        model=model,
    )


@pytest.mark.parametrize("mode", ["info", "lcs"])
@pytest.mark.parametrize("phase", ["current", "wrong-workspace", "held-open", "held-capture", "wrong-context"])
def test_actual_panel_resolver_requires_specific_current_display_phase(mode, phase):
    c = panel_context(mode)
    resolver = c.namespace["current_panel_items"]
    if phase == "wrong-workspace":
        c.pane.workspace = Item()
    elif phase == "held-open":
        (c.editor if mode == "info" else c.popup).properties["opened"] = False
    elif phase == "held-capture":
        c.scope.properties["geometryActive"] = False
    elif phase == "wrong-context":
        c.pane.input_state["chooser" if mode == "info" else "lcs"] = False
    result = resolver(c.pane, c.workspace)
    assert (result is not None) == (phase == "current")
    if phase in {"held-open", "held-capture"}:
        c.editor.properties["opened"] = c.popup.properties["opened"] = True
        c.scope.properties["geometryActive"] = True
        assert resolver(c.pane, c.workspace) is not None


@pytest.mark.parametrize("defect", ["scope", "id", "record", "model", "owner", "field"])
def test_actual_info_view_cannot_acknowledge_stale_record_or_other_editor(defect):
    from pytrain.protocol.constants import CommandScope

    c = panel_context("info")
    if defect == "scope":
        c.controller._scope = CommandScope.ACC
    elif defect == "id":
        c.controller._id = 2
    elif defect == "record":
        c.controller._record_state = object()
    elif defect == "model":
        c.expressions["window.controllerInfo.record"] = {"identity": []}
    elif defect == "owner":
        c.info.properties["controller"] = object()
    else:
        c.editor.properties["field"] = {"key": "name"}
    assert c.namespace["current_panel_items"](c.pane, c.workspace) is None


def test_actual_lcs_view_requires_current_choice_and_bound_highlight():
    c = panel_context("lcs")
    resolver = c.namespace["current_panel_items"]
    c.popup.properties["controllerHighlight"] = Item()
    assert resolver(c.pane, c.workspace) is None
    c.popup.properties["controllerHighlight"] = c.choice
    border = c.popup.named.pop("lcsControllerHighlight")
    assert resolver(c.pane, c.workspace) is None
    c.popup.named["lcsControllerHighlight"] = border
    assert resolver(c.pane, c.workspace)[-1] is border
    c.expressions["window.controllerLcs.controllerChoices()"] = []
    assert resolver(c.pane, c.workspace) is None


@pytest.mark.parametrize("mode", ["info", "lcs"])
def test_actual_panel_observation_orders_display_before_independent_layout(mode):
    c = panel_context(mode)
    events = []
    c.namespace.update(window=object(), valid_panel_item=lambda _: True)

    def display(_window, resolve):
        events.append("layout.begin")
        c.scope.properties["geometryActive"] = False
        assert resolve() is None
        events.append("capture.release")
        c.scope.properties["geometryActive"] = True
        result = resolve()
        assert result is not None
        events.append("fresh.paint")
        return tuple(result)

    c.namespace["observe_panel_layout"] = display
    observe = actual(PANEL_CHILD, "observe_panel", c.namespace)
    assert observe(c.pane)
    assert events == ["layout.begin", "capture.release", "fresh.paint"]


def qml_braced(source, anchor):
    begin = source.index("{", source.index(anchor))
    depth = 1
    index = begin + 1
    while depth:
        if source[index] == "{":
            depth += 1
        elif source[index] == "}":
            depth -= 1
        index += 1
    return source[begin + 1 : index - 1]


@pytest.mark.parametrize("state", ["held", "canceled", "disabled", "hidden", "released", "not-deferred"])
def test_actual_admin_hold_gate_never_admits_canceled_or_ineligible_command(state):
    import json
    from pathlib import Path
    from PySide6.QtCore import QCoreApplication, QEvent
    from PySide6.QtQml import QJSEngine
    from shiboken6 import isValid
    from tests.ui.test_haptic_display_sequences import qml_function

    application = QCoreApplication.instance() or QCoreApplication([])
    engine = QJSEngine(application)
    directory = Path(__file__).resolve().parents[2] / "src/pytrain_ui/qt/qml"
    button = (directory / "FunctionButton.qml").read_text()
    manage = (directory / "ManagePanel.qml").read_text()
    trigger = qml_braced(button[button.index("id: holdTimer") :], "onTriggered:")
    held = next(line.split("onHeld:", 1)[1].strip() for line in manage.splitlines() if "onHeld:" in line)
    script = """
var events=[], root={destroying:false, interactionCanceled:false, enabled:true, visible:true,
 pressed:true, deferForHold:true, commandPressed:false, keyboardPressed:false, allNodes:true,
 admin:{run:function(command,all){events.push(['run',command,all]);}}};
var command='RESTART';
var buttonFeedback={cancel:function(){events.push('feedback.cancel');},
 commit:function(){events.push('feedback.commit');}};
var holdTimer={stop:function(){events.push('hold.stop');}};
var doubleTapTimer={stop:function(){events.push('double.stop');}};
var pressGuard={cancel:function(){events.push('guard.cancel');}};
"""
    script += (
        "root.cancelInteraction=(function(){with(root){return ("
        + qml_function(button, "cancelInteraction")
        + ");}})();"
    )
    script += "root.held=function(){" + held + "};function trigger(){" + trigger + "}"
    setup = {
        "held": "",
        "canceled": "root.cancelInteraction();",
        "disabled": "root.enabled=false;",
        "hidden": "root.visible=false;",
        "released": "root.pressed=false;",
        "not-deferred": "root.deferForHold=false;",
    }[state]
    try:
        result = engine.evaluate(script + setup + "trigger();JSON.stringify(events)")
        assert not result.isError(), result.toString()
        events = json.loads(result.toString())
        assert (["run", "RESTART", True] in events) == (state == "held")
        if state == "held":
            assert events == ["feedback.commit", ["run", "RESTART", True]]
        elif state == "canceled":
            assert events == ["feedback.cancel", "hold.stop", "double.stop", "guard.cancel"]
        else:
            assert events == []
    finally:
        engine.deleteLater()
        QCoreApplication.sendPostedEvents(engine, QEvent.Type.DeferredDelete)
        assert not isValid(engine)


@pytest.mark.parametrize("side", ["left", "right"])
def test_closed_route_picker_still_routes_back_in_blocked_builder(side):
    from pytrain_ui.controls.steam_deck_input import DeckAction

    c = routed_context("routeBuilder", side)
    for down in (True, False):
        c.router.handle(DeckAction("dpad_left", side, float(down), "pressed" if down else "released"))
    assert c.ledger == [(side, "editRoute", ("select", -1))]
    c.admissions[side].assert_not_called()


def test_actual_lcs_review_has_no_choices_and_is_not_a_missing_view():
    c = panel_context("lcs")
    c.popup.properties.update(page=3, controllerHighlight=None)
    c.popup.named["lcsDeviceReviewScroll"] = Item()
    c.expressions["window.controllerLcs.controllerChoices()"] = []
    resolver = c.namespace["current_panel_items"]
    assert resolver(c.pane, c.workspace)[-1] is c.popup.named["lcsDeviceReviewScroll"]
    c.popup.named["lcsDeviceReviewScroll"].visible = False
    assert resolver(c.pane, c.workspace) is None


@pytest.mark.parametrize("failure", [None, "no-input", "stale", "wrong-method", "held-display", "cancel"])
def test_actual_named_invocation_and_current_display_are_separate_receipts(failure):
    from contextlib import ExitStack
    from unittest.mock import Mock, patch
    from pytrain_ui.controls.steam_deck_input import DeckAction
    from pytrain_ui.qt.cab_commands import QueuedCabCommands

    c = routed_context("chooser", "left")
    deck = SimpleNamespace(_router=c.router, left=c.panes["left"], right=c.panes["right"])
    display = Mock()
    namespace = dict(
        deck=deck,
        DeckAction=DeckAction,
        ExitStack=ExitStack,
        patch=patch,
        Mock=Mock,
        QueuedCabCommands=QueuedCabCommands,
        observe_panel=display,
    )
    actual(PANEL_CHILD, "expected_panel_call", namespace)
    command = actual(PANEL_CHILD, "command", namespace)
    origin = c.panes["left"]
    original_call = origin._input.call
    if failure in {"no-input", "stale"}:
        if failure == "stale":
            original_call("moveChooser", 1)
        c.router.handle = Mock()
    elif failure == "wrong-method":
        c.router.handle = lambda action: origin._input.call("cancelChooser")
    elif failure == "held-display":
        display.side_effect = AssertionError("Current display is still held")
    elif failure == "cancel":
        display.side_effect = KeyboardInterrupt("cancel")
    if failure is None:
        command("dpad_down", "left")
        assert c.ledger == [("left", "moveChooser", (1,))]
        display.assert_called_once_with(origin)
    else:
        expected = KeyboardInterrupt if failure == "cancel" else AssertionError
        with pytest.raises(expected):
            command("dpad_down", "left")
        if failure in {"no-input", "stale", "wrong-method"}:
            display.assert_not_called()
    assert origin._input.call is original_call
    assert not any(name == "right" for name, _method, _arguments in c.ledger)
    for admission in c.admissions.values():
        admission.assert_not_called()
