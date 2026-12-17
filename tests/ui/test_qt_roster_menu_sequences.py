#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Menu display calls follow current pane intent and explicit deferred boundaries."""

from pathlib import Path

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtQml import QJSEngine
from shiboken6 import isValid

from tests.ui.native_deck_support import DECK_SETUP, DECK_RUN, run_native_program

ROOT = Path(__file__).resolve().parents[2]


def qml_block(source, marker):
    start = source.index(marker)
    opening = source.index("{", start)
    depth = 0
    quote = None
    escape = False
    for pos in range(opening, len(source)):
        char = source[pos]
        if quote:
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == quote:
                quote = None
            continue
        if char in ('"', "'", "`"):
            quote = char
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return source[start : pos + 1]
    raise AssertionError(marker)


@pytest.fixture
def qml_scripts():
    workspace = (ROOT / "src/pytrain_ui/qt/qml/CabWorkspace.qml").read_text()
    options = (ROOT / "src/pytrain_ui/qt/qml/RosterOptionsTab.qml").read_text()
    operations = (ROOT / "src/pytrain_ui/qt/qml/OpsView.qml").read_text()
    accessory = (ROOT / "src/pytrain_ui/qt/qml/AccessoryCatalog.qml").read_text()
    ops_filters = qml_block(operations, "RosterFilterTabs {")
    ops_selected = qml_block(ops_filters, "onSelected: key =>").split(":", 1)[1]
    accessory_filters = qml_block(accessory, "RosterFilterTabs {")
    accessory_selected = next(
        line.split("onSelected:", 1)[1].strip() for line in accessory_filters.splitlines() if "onSelected:" in line
    )
    toggle = qml_block(workspace, "function controllerToggleRosterOptions()")
    restore = qml_block(workspace, "function controllerRestoreAccessoryPanel()")
    engine_functions = "\n".join(
        qml_block(workspace, "function " + name + "()")
        for name in ("controllerToggleRoster", "controllerShowRoster", "controllerHideRoster")
    )
    option_open = qml_block(options, "function openOptions()")
    option_close = qml_block(options, "function closeOptions()")
    closed = qml_block(options, "onClosed:").removeprefix("onClosed:")
    return {
        "ops_selected": ops_selected,
        "accessory_selected": accessory_selected,
        "workspace": """
var events=[], pending=[], exitPending=null;
var window=this;
var activeScope='ACCESSORY', steamDeckLayout=true, accessoryOperatingVisible=true;
var stateInfoVisible=false,stateInfoFromTab=false,controllerPanelAvailable=true;
var controllerInputState={blocked:false,chooser:false};
var accessoryLcsConfig={visible:false};
var activeAccessoryKey='acc:12', activeAccessory={tmccId:12,kind:'TMCC'};
var accessoryOperatingView={controllerTabIndex:2,deviceControlTabIndex:3};
var controllerAccessoryOptionsReturn=null;
var roster={optionsOpen:false,openOptions:function(){events.push('openOptions');this.optionsOpen=true;},
            closeOptions:function(){events.push('closeOptions');this.optionsOpen=false;}};
var controllerRoster=roster;
var accessoryCatalogController={descriptor:function(key){return {key:key};}};
function requestEditorExit(callback){events.push('requestEditorExit');exitPending=callback;}
function closeStateInfo(){events.push('closeStateInfo');stateInfoVisible=false;}
function openStateInfo(){events.push('openStateInfo');}
var Qt={callLater:function(callback){events.push('callLater');pending.push(callback);}};
"""
        + toggle
        + "\n"
        + restore,
        "engine": """
var events=[], exitPending=null, window=this;
var activeScope='ENGINE', engineScope=true, engineCatalogVisible=true;
var controllerCatalogVisible=true, controllerInputState={blocked:false};
var cabController={restoreScope:function(scope){events.push('restoreScope:'+scope);return true;}};
var cabMenu={close:function(){events.push('closeMenu');}};
function requestEditorExit(callback){events.push('requestEditorExit');exitPending=callback;}
function closeOpenPanels(){events.push('closePanels');}
"""
        + engine_functions,
        "options": """
var events=[],root={enabled:true,visible:true,previousFilterKey:'',
filterTabs:{selectedKey:'THRU',model:[{key:'ALL'},{key:'THRU'}],
selected:function(key){events.push('selected:'+key);this.selectedKey=key;}}};
var options={visible:false,open:function(){events.push('open');this.visible=true;},
close:function(){events.push('close');this.visible=false;closed();}};
"""
        + "\nvar openOptions=(function(){with(root){return ("
        + option_open
        + ");}})();"
        + "\nvar closeOptions=(function(){with(root){return ("
        + option_close
        + ");}})();"
        + "\nfunction closed()"
        + closed,
    }


@pytest.fixture
def script_engine():
    application = QCoreApplication.instance() or QCoreApplication([])
    engine = QJSEngine(application)
    try:
        yield engine
    finally:
        engine.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert not isValid(engine), "The graphics-free script engine must retire on its owning thread"


CASES = [
    (
        "held-editor-exit",
        "workspace",
        (
            "controllerToggleRosterOptions(); JSON.stringify({events:events,"
            "pending:pending.length,operating:accessoryOperatingVisible})"
        ),
        {"events": ["requestEditorExit"], "pending": 0, "operating": True},
    ),
    (
        "deferred-current-open",
        "workspace",
        (
            "controllerToggleRosterOptions();exitPending();var before=events.slice();var "
            "hidden=!accessoryOperatingVisible;pending.shift()();JSON.stringify({"
            "before:before,hidden:hidden,events:events,"
            "saved:controllerAccessoryOptionsReturn})"
        ),
        {
            "before": ["requestEditorExit", "callLater"],
            "hidden": True,
            "events": ["requestEditorExit", "callLater", "openOptions"],
            "saved": {"key": "acc:12", "tab": 2, "deviceTab": 3, "info": False},
        },
    ),
    (
        "blocked-does-not-open",
        "workspace",
        "controllerInputState.blocked=true;controllerToggleRosterOptions();JSON.stringify(events)",
        [],
    ),
    (
        "scope-changed-before-editor-return",
        "workspace",
        "controllerToggleRosterOptions();activeScope='ROUTE';exitPending();JSON.stringify(events)",
        ["requestEditorExit"],
    ),
    (
        "roster-replaced-before-display",
        "workspace",
        (
            "controllerToggleRosterOptions();exitPending();controllerRoster={};pending.shift("
            ")();JSON.stringify({events:events,saved:controllerAccessoryOptionsReturn})"
        ),
        {"events": ["requestEditorExit", "callLater"], "saved": None},
    ),
    (
        "blocked-before-display",
        "workspace",
        (
            "controllerToggleRosterOptions();exitPending();controllerInputState.blocked=true;"
            "pending.shift()();JSON.stringify({events:events,"
            "saved:controllerAccessoryOptionsReturn})"
        ),
        {"events": ["requestEditorExit", "callLater"], "saved": None},
    ),
    (
        "already-open-closes-without-editor-work",
        "workspace",
        "roster.optionsOpen=true;controllerToggleRosterOptions();JSON.stringify(events)",
        ["closeOptions"],
    ),
    (
        "info-close-precedes-deferred-open",
        "workspace",
        (
            "stateInfoVisible=true;stateInfoFromTab=true;controllerInputState.blocked=true;"
            "controllerToggleRosterOptions();exitPending();var before=events.slice();"
            "controllerInputState.blocked=false;pending.shift()();JSON.stringify({"
            "before:before,events:events})"
        ),
        {
            "before": ["requestEditorExit", "closeStateInfo", "callLater"],
            "events": ["requestEditorExit", "closeStateInfo", "callLater", "openOptions"],
        },
    ),
    (
        "wrong-scope-never-displays-options",
        "workspace",
        "activeScope='ENGINE';controllerToggleRosterOptions();JSON.stringify(events)",
        [],
    ),
    (
        "restore-retains-exact-accessory-context",
        "workspace",
        (
            "controllerToggleRosterOptions();exitPending();pending.shift()();"
            "accessoryOperatingView.controllerTabIndex=0;"
            "accessoryOperatingView.deviceControlTabIndex=0;controllerRestoreAccessoryPanel()"
            ";JSON.stringify({events:events,operating:accessoryOperatingVisible,"
            "tab:accessoryOperatingView.controllerTabIndex,"
            "device:accessoryOperatingView.deviceControlTabIndex,"
            "saved:controllerAccessoryOptionsReturn})"
        ),
        {
            "events": ["requestEditorExit", "callLater", "openOptions"],
            "operating": True,
            "tab": 2,
            "device": 3,
            "saved": None,
        },
    ),
    (
        "wrong-key-cannot-restore-previous-panel",
        "workspace",
        (
            "controllerToggleRosterOptions();exitPending();pending.shift()();"
            "activeAccessoryKey='acc:13';controllerRestoreAccessoryPanel();JSON.stringify({"
            "operating:accessoryOperatingVisible,saved:controllerAccessoryOptionsReturn})"
        ),
        {"operating": False, "saved": None},
    ),
    (
        "save-before-open-and-restore-valid-filter",
        "options",
        (
            "openOptions();root.filterTabs.selectedKey='ALL';closeOptions();JSON.stringify({"
            "events:events,previous:root.previousFilterKey,"
            "current:root.filterTabs.selectedKey})"
        ),
        {"events": ["open", "close", "selected:THRU"], "previous": "THRU", "current": "THRU"},
    ),
    (
        "removed-filter-restores-all",
        "options",
        "openOptions();root.filterTabs.model=[{key:'ALL'}];closeOptions();JSON.stringify(events)",
        ["open", "close", "selected:ALL"],
    ),
    (
        "disabled-options-never-displays",
        "options",
        "root.enabled=false;openOptions();JSON.stringify(events)",
        [],
    ),
]


@pytest.mark.parametrize("name,source,exercise,expected", CASES, ids=[case[0] for case in CASES])
def test_actual_menu_functions_order_mocked_display_calls(script_engine, qml_scripts, name, source, exercise, expected):
    import json

    result = script_engine.evaluate(qml_scripts[source] + "\n" + exercise)
    assert not result.isError(), (name, result.toString(), result.property("stack").toString())
    assert json.loads(result.toString()) == expected


def current_filter_result(engine, scripts, side, scope, prior, choice):
    """Execute the actual close callback and actual selected handler with display mocked."""
    import json

    initial = prior if choice == "prior" else choice
    field = {"ROUTE": "routeStateFilter", "SWITCH": "switchStateFilter", "ACCESSORY": "typeFilter"}[scope]
    handler = scripts["accessory_selected" if scope == "ACCESSORY" else "ops_selected"]
    binding = (
        f"var rosterRoot={{}},rosterController={{scope:{json.dumps(scope)}}},filterProperty={json.dumps(field)};"
        f"rosterRoot[filterProperty]={json.dumps(initial)};"
        "var applySelected=(function(){with({root:rosterRoot,controller:rosterController}){return ("
        + handler
        + ");}})();"
        "Object.defineProperty(root.filterTabs,'selectedKey',{get:function(){return rosterRoot[filterProperty];},"
        "set:function(key){rosterRoot[filterProperty]=key;}});"
        "root.filterTabs.selected=function(key){events.push('selected:'+key);applySelected(key);};"
    )
    program = (
        scripts["options"]
        + "\n"
        + binding
        + (
            f"var pane={json.dumps(side)},scope={json.dumps(scope)};"
            f"root.filterTabs.model=[{{key:'ALL'}},{{key:{json.dumps(prior)}}}];"
            "openOptions();var before=events.slice();root.filterTabs.selectedKey='ALL';closeOptions();"
            "JSON.stringify({pane:pane,scope:scope,before:before,events:events,previous:root.previousFilterKey,"
            "selected:root.filterTabs.selectedKey,field:rosterRoot[filterProperty],open:options.visible})"
        )
    )
    result = engine.evaluate(program)
    assert not result.isError(), result.toString()
    return json.loads(result.toString())


def assert_filter_result(result, side, scope, prior, choice):
    initial = prior if choice == "prior" else choice
    expected = prior if choice == "prior" else "ALL"
    assert result == {
        "pane": side,
        "scope": scope,
        "before": ["open"],
        "events": ["open", "close", "selected:" + expected],
        "previous": initial,
        "selected": expected,
        "field": expected,
        "open": False,
    }


@pytest.mark.parametrize("scope,prior", [("ROUTE", "Aligned"), ("ACCESSORY", "TMCC"), ("SWITCH", "THRU")])
@pytest.mark.parametrize("fault", ["no-op", "wrong-field"])
def test_actual_filter_field_contract_rejects_ineffective_or_wrong_handler(
    script_engine, qml_scripts, scope, prior, fault
):
    scripts = dict(qml_scripts)
    scripts["accessory_selected" if scope == "ACCESSORY" else "ops_selected"] = (
        "key => {}" if fault == "no-op" else "key => root.wrongField = key"
    )
    result = current_filter_result(script_engine, scripts, "right", scope, prior, "prior")
    assert result["field"] == "ALL", "Only the correct actual roster field can restore the previous filter"
    with pytest.raises(AssertionError):
        assert_filter_result(result, "right", scope, prior, "prior")


@pytest.mark.parametrize("side", ["left", "right"])
@pytest.mark.parametrize("scope,prior", [("ROUTE", "Aligned"), ("ACCESSORY", "TMCC"), ("SWITCH", "THRU")])
@pytest.mark.parametrize("choice", ["prior", "", "REMOVED"])
def test_each_originating_filter_restores_after_actual_options_close(
    script_engine, qml_scripts, side, scope, prior, choice
):
    result = current_filter_result(script_engine, qml_scripts, side, scope, prior, choice)
    assert_filter_result(result, side, scope, prior, choice)


def test_actual_engine_toggle_closes_current_catalog_without_options(script_engine, qml_scripts):
    import json

    result = script_engine.evaluate(
        qml_scripts["engine"]
        + "\ncontrollerToggleRoster();JSON.stringify({events:events,visible:engineCatalogVisible})"
    )
    assert not result.isError(), result.toString()
    assert json.loads(result.toString()) == {"events": ["restoreScope:ENGINE"], "visible": False}


def test_actual_engine_show_defers_display_until_editor_exit_and_closes_panels(script_engine, qml_scripts):
    import json

    result = script_engine.evaluate(
        qml_scripts["engine"] + "\ncontrollerCatalogVisible=false;engineCatalogVisible=false;controllerToggleRoster();"
        "var before=events.slice();var wasHidden=!engineCatalogVisible;exitPending();"
        "JSON.stringify({before:before,hidden:wasHidden,events:events,visible:engineCatalogVisible})"
    )
    assert not result.isError(), result.toString()
    assert json.loads(result.toString()) == {
        "before": ["requestEditorExit"],
        "hidden": True,
        "events": ["requestEditorExit", "closePanels", "closeMenu"],
        "visible": True,
    }


def test_actual_route_builder_blocked_state_never_queues_options(script_engine, qml_scripts):
    import json

    result = script_engine.evaluate(
        qml_scripts["workspace"]
        + "\nactiveScope='ROUTE';controllerInputState.blocked=true;controllerToggleRosterOptions();"
        "JSON.stringify({events:events,pending:pending.length,open:roster.optionsOpen})"
    )
    assert not result.isError(), result.toString()
    assert json.loads(result.toString()) == {"events": [], "pending": 0, "open": False}


@pytest.mark.parametrize("side", ["left", "right"])
@pytest.mark.parametrize("scope", ["ROUTE", "ACCESSORY", "SWITCH", "ENGINE"])
def test_original_physical_edges_reach_only_the_originating_named_display_call(side, scope):
    from types import SimpleNamespace
    from unittest.mock import Mock

    from pytrain_ui.controls.steam_deck_input import ControlProfile, DeckInputRouter, SteamDeckInputProvider
    from pytrain_ui.qt.deck import QtDeckPane

    from functools import partial

    ledger = []
    panes = {}

    # Display behavior is deliberately mocked: routing must name the right
    # origin/method, while the actual QML functions are tested separately.
    def display(pane_name, pane_state, method, *arguments):
        ledger.append((pane_name, method, arguments))
        if method == "toggleRosterOptions":
            pane_state["blocked"] = not pane_state["blocked"]
        elif method == "closePopup":
            pane_state["blocked"] = False
        elif method == "toggleRoster":
            pane_state["catalog"] = not pane_state["catalog"]

    for name in ("left", "right"):
        state = {"scope": scope, "catalog": True, "blocked": False}
        pane = QtDeckPane({"cabController": SimpleNamespace(_state_port=None)})
        # Only the display seam is replaced; the real pane/provider/router run.
        # noinspection PyProtectedMember
        pane._input = SimpleNamespace(state=state, call=partial(display, name, state))
        pane.on_engine_command = Mock()
        panes[name] = pane
    profile = ControlProfile.load()
    router = DeckInputRouter(
        profile,
        left=lambda: panes["left"],
        right=lambda: panes["right"],
        focused=lambda: panes[side],
        global_actions={},
    )
    provider = SteamDeckInputProvider(profile, pygame_module=SimpleNamespace())

    def press_release(index):
        for down in (True, False):
            # This is the exact physical edge API used by the replaced history.
            # noinspection PyProtectedMember
            for action in provider._button_actions(index, down):
                router.handle(action)

    press_release(7)
    if scope == "ENGINE":
        assert ledger == [(side, "toggleRoster", ())]
    else:
        press_release(7)
        press_release(7)
        press_release(2)
        assert ledger == [(side, "toggleRosterOptions", ())] * 3 + [(side, "closePopup", ())]
    for pane in panes.values():
        pane.on_engine_command.assert_not_called()


# Exact public Qt/QML names stay inside the isolated physical-input scenario.
# noinspection SpellCheckingInspection
MENU_CHILD = (
    DECK_SETUP
    + r"""
from PySide6.QtCore import QSettings, QTemporaryDir
from pytrain_ui.qt import haptics as haptics_module
original_feedback = haptics_module.HapticFeedback
class Output:
    available = True
    def __init__(self): self.calls = 0
    def set_availability_callback(self, callback): pass
    def press(self): self.calls += 1
    def close(self): pass
output = Output()
settings_directory = QTemporaryDir()
settings = QSettings(settings_directory.path() + '/feedback.ini', QSettings.Format.IniFormat)
def create_feedback(*args, **kwargs):
    kwargs.update(headless=False, output_factory=lambda: output)
    return original_feedback(settings, *args, **kwargs)
haptics_module.HapticFeedback = create_feedback

def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            from PySide6.QtQml import QQmlEngine
            window = native_window(app, 'deck')
            deck = QQmlEngine.contextForObject(window).contextProperty('deckController')
            deck._timer.stop()
            feedback_before = output.calls
            from tests.ui.paint_receipts import PaintReceipts
            def wait_popup_display(panel, popup_scope, current_owner):
                wait_until(lambda: current_owner() and panel.property('opened')
                           and popup_scope.property('geometryActive'),
                           'The current Options must open and capture its own pane scope')
                paints = PaintReceipts()
                window.afterSynchronizing.connect(paints.synchronized, Qt.ConnectionType.DirectConnection)
                window.frameSwapped.connect(paints.swapped, Qt.ConnectionType.DirectConnection)
                try:
                    generation = paints.commit()
                    window.update()
                    wait_until(lambda: paints.complete(generation),
                               'The current opened Options must synchronize and paint')
                    assert current_owner() and panel.property('opened') and popup_scope.property('geometryActive'), (
                        'The painted Options must still belong to the originating current roster')
                finally:
                    window.afterSynchronizing.disconnect(paints.synchronized)
                    window.frameSwapped.disconnect(paints.swapped)
            def edge(index, down):
                for action in deck._provider._button_actions(index, down):
                    deck._router.handle(action)
            for side in ('left', 'right'):
                deck.focusPane(side)
                pane = deck.left if side == 'left' else deck.right
                for scope in ('ROUTE', 'ACCESSORY', 'SWITCH'):
                    pane.evaluate('window.changeScope("' + scope + '",false)')
                    wait_until(lambda: pane.input_state.get('scope') == scope,
                               'The originating pane must acknowledge its selected scope')
                    roster = pane.evaluate('window.controllerRoster')
                    assert isinstance(roster, QObject), 'The current pane must expose its actual roster owner'
                    prefix = 'accessory' if scope == 'ACCESSORY' else 'operations'
                    panel = roster.findChild(QObject, prefix + 'OptionsPanel')
                    assert panel is not None and not panel.property('visible')
                    popup_scope = next(item for item in panel.findChildren(QObject)
                                       if item.metaObject().className().startswith('PanePopupScope'))
                    closed = []
                    def on_closed():
                        closed.append(True)
                    panel.closed.connect(on_closed)
                    try:
                        with patch.object(pane.cab, 'sendControllerCommand') as command:
                            edge(7, True)
                            edge(7, False)
                            wait_popup_display(panel, popup_scope,
                                               lambda: pane.evaluate('window.controllerRoster') is roster)
                            assert pane.evaluate('window.controllerRoster.optionsOpen')
                            assert pane.input_state.get('scope') == scope
                            edge(2, True)
                            edge(2, False)
                            wait_until(lambda: closed and not panel.property('visible')
                                       and not popup_scope.property('engaged'),
                                       'The current physical Close action must retire the same Options')
                            assert closed == [True]
                            assert not pane.evaluate('window.controllerRoster.optionsOpen')
                            command.assert_not_called()
                    finally:
                        panel.closed.disconnect(on_closed)
                    print('PHYSICAL_MENU_SEQUENCE_OK', side, scope, flush=True)
            # These distinctive transitions remain actual QML/native behavior,
            # without the old repetitive matrix or guessed per-edge delays.
            pane = deck.right
            deck.focusPane('right')
            pane.evaluate('window.changeScope("ACCESSORY",false);window.activeAccessoryKey="acc:12";'
                          'window.accessoryOperatingVisible=true')
            wait_until(lambda: pane.workspace.property('accessoryOperatingVisible') and
                       pane.input_state.get('accessory',{}).get('key') == 'acc:12',
                       'The current operating accessory must acknowledge its target')
            assert pane.workspace.property('accessoryOperatingVisible')
            operating_roster = pane.evaluate('window.controllerRoster')
            operating_panel = operating_roster.findChild(QObject, 'accessoryOptionsPanel')
            operating_scope = next(item for item in operating_panel.findChildren(QObject)
                                   if item.metaObject().className().startswith('PanePopupScope'))
            operating_closed = []
            def operating_panel_closed():
                operating_closed.append(True)
            operating_panel.closed.connect(operating_panel_closed)
            saved_tab = pane.evaluate('accessoryOperatingView.controllerTabIndex')
            saved_device_tab = pane.evaluate('accessoryOperatingView.deviceControlTabIndex')
            with patch.object(pane.cab, 'sendControllerCommand') as command:
                edge(7, True); edge(7, False)
                wait_popup_display(operating_panel, operating_scope,
                                   lambda: pane.evaluate('window.controllerRoster') is operating_roster)
                assert pane.evaluate('window.controllerRoster.optionsOpen')
                assert not pane.workspace.property('accessoryOperatingVisible')
                edge(2, True); edge(2, False)
                wait_until(lambda: operating_closed and not operating_scope.property('engaged')
                           and not pane.evaluate('window.controllerRoster.optionsOpen')
                           and pane.workspace.property('accessoryOperatingVisible'),
                           'Closing Options must restore the same operating accessory')
                assert operating_closed == [True]
                operating_panel.closed.disconnect(operating_panel_closed)
                assert pane.workspace.property('activeAccessoryKey') == 'acc:12'
                assert pane.evaluate('accessoryOperatingView.controllerTabIndex') == saved_tab
                assert pane.evaluate('accessoryOperatingView.deviceControlTabIndex') == saved_device_tab
                pane.evaluate('window.changeScope("ROUTE",false);routeOpsView.openAddRoute()')
                wait_until(lambda: pane.input_state.get('blocked') and
                           pane.evaluate('routeOpsView.activePanelTitle') == 'Route Builder',
                           'The actual current route editor must publish its blocked input state')
                edge(7, True); edge(7, False)
                assert not pane.evaluate('window.controllerRoster.optionsOpen')
                assert pane.input_state.get('blocked')
                pane.evaluate('routeOpsView.discardRouteBuilder()')
                wait_until(lambda: not pane.input_state.get('blocked'), 'Discard must retire the actual route editor')
                pane.evaluate('window.changeScope("ENGINE",false);window.engineCatalogVisible=true')
                assert pane.cab.selectAddress('ENGINE',1)
                pane.controllers['selectedEngineController'].selectEngine(1)
                assert pane.workspace.property('engineCatalogVisible')
                edge(7, True); edge(7, False)
                wait_until(lambda: not pane.workspace.property('engineCatalogVisible'),
                           'Menu must return from the current Engine roster')
                assert not pane.workspace.property('engineCatalogVisible')
                command.assert_not_called()
            assert output.calls == feedback_before, 'Physical Menu/Close must not generate pointer feedback'
            print('DISTINCT_MENU_TRANSITIONS_OK', flush=True)
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    when_native_ready(app, checks, window_query=lambda: native_window(app,'deck'), on_failure=failures.append)
    return app
"""
    + DECK_RUN
)


@pytest.mark.qt_gui
def test_physical_menu_and_close_reach_the_originating_roster_options():
    result = run_native_program(MENU_CHILD, timeout=30)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "DISTINCT_MENU_TRANSITIONS_OK" in result.stdout
    for side in ("left", "right"):
        for scope in ("ROUTE", "ACCESSORY", "SWITCH"):
            assert f"PHYSICAL_MENU_SEQUENCE_OK {side} {scope}" in result.stdout


@pytest.mark.parametrize("fault", [None, "owner-replaced", "scope-retired"])
def test_actual_native_popup_display_waits_for_scope_then_new_paint(fault):
    import ast
    from types import SimpleNamespace

    from tests.ui.paint_receipts import PaintReceipts

    node = next(
        node
        for node in ast.walk(ast.parse(MENU_CHILD))
        if isinstance(node, ast.FunctionDef) and node.name == "wait_popup_display"
    )
    ledger = []
    state = {"scope": False, "owner": True}

    class Signal:
        def __init__(self):
            self.callback = None

        def connect(self, callback, _kind):
            self.callback = callback

        def disconnect(self, callback):
            assert self.callback == callback
            self.callback = None
            ledger.append("disconnect")

    def update():
        ledger.append("update")
        window.afterSynchronizing.callback()
        window.frameSwapped.callback()
        if fault == "owner-replaced":
            state["owner"] = False
        elif fault == "scope-retired":
            state["scope"] = False

    window = SimpleNamespace(afterSynchronizing=Signal(), frameSwapped=Signal(), update=update)
    panel = SimpleNamespace(property=lambda name: name == "opened")
    scope = SimpleNamespace(property=lambda _name: state["scope"])

    def wait(predicate, _message):
        if not ledger:
            assert not predicate(), "Opened alone must not acknowledge uncaptured pane geometry"
            assert window.afterSynchronizing.callback is None, "No frame may be committed before scope capture"
            ledger.append("scope-captured")
            state["scope"] = True
        assert predicate()
        ledger.append("wait-completed")

    namespace = {
        "wait_until": wait,
        "PaintReceipts": PaintReceipts,
        "window": window,
        "Qt": SimpleNamespace(ConnectionType=SimpleNamespace(DirectConnection="direct")),
    }
    exec(
        compile(ast.fix_missing_locations(ast.Module(body=[node], type_ignores=[])), "actual-popup-wait", "exec"),
        namespace,
    )
    if fault:
        with pytest.raises(AssertionError, match="originating current roster"):
            namespace["wait_popup_display"](panel, scope, lambda: state["owner"])
    else:
        namespace["wait_popup_display"](panel, scope, lambda: state["owner"])
    assert ledger == ["scope-captured", "wait-completed", "update", "wait-completed", "disconnect", "disconnect"]
