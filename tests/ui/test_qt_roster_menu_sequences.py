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
    toggle = qml_block(workspace, "function controllerToggleRosterOptions()")
    restore = qml_block(workspace, "function controllerRestoreAccessoryPanel()")
    option_open = qml_block(options, "function openOptions()")
    option_close = qml_block(options, "function closeOptions()")
    closed = qml_block(options, "onClosed:").removeprefix("onClosed:")
    return {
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


# Exact public Qt/QML names stay inside the isolated physical-input scenario.
# noinspection SpellCheckingInspection
MENU_CHILD = (
    DECK_SETUP
    + r"""
def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            from PySide6.QtQml import QQmlEngine
            window = native_window(app, 'deck')
            deck = QQmlEngine.contextForObject(window).contextProperty('deckController')
            deck._timer.stop()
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
                            wait_until(lambda: panel.property('opened') and popup_scope.property('geometryActive'),
                                       'The current physical Menu action must display its scoped Options')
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
    for side in ("left", "right"):
        for scope in ("ROUTE", "ACCESSORY", "SWITCH"):
            assert f"PHYSICAL_MENU_SEQUENCE_OK {side} {scope}" in result.stdout
