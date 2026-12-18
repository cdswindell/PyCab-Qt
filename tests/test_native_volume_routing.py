"""Native volume keys target only the focused, unobstructed engine/train cab."""

from types import SimpleNamespace
from unittest.mock import Mock

# pytest is declared in tests/requirements.txt, outside the runtime dependencies.
# noinspection PyPackageRequirements
import pytest

from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum
from pytrain.protocol.tmcc2.tmcc2_constants import TMCC2EngineCommandEnum
from pytrain_ui.controls.steam_deck_input import ControlProfile, DeckAction
from pytrain_ui.qt.deck import QtDeckInputRouter, QtDeckPane


@pytest.fixture
def panes(monkeypatch):
    left = QtDeckPane({"cabController": Mock(tmccId=17)})
    right = QtDeckPane({"cabController": Mock(tmccId=41)})
    states: dict[QtDeckPane, dict[str, object]] = {left: {"scope": "ENGINE"}, right: {"scope": "TRAIN"}}
    monkeypatch.setattr(QtDeckPane, "input_state", property(lambda pane: states[pane]))
    return left, right, states


def test_native_keys_follow_focus_and_ignore_gamepad_remaps(panes):
    left, right, _ = panes
    left.on_engine_command = Mock()
    right.on_engine_command = Mock()
    focus = [left]
    router = QtDeckInputRouter(
        ControlProfile.load(),
        left=lambda: left,
        right=lambda: right,
        focused=lambda: focus[0],
        global_actions={},
    )
    router.handle(DeckAction("volume_up", "focused", 1.0, "pressed", native_key=115))
    focus[0] = right
    router.handle(DeckAction("volume_down", "focused", 1.0, "pressed", native_key=114))
    left.on_engine_command.assert_called_once_with("VOLUME_UP")
    right.on_engine_command.assert_called_once_with("VOLUME_DOWN")


@pytest.mark.parametrize("flag", ["blocked", "catalog", "manage", "routeBuilder"])
def test_native_volume_is_suppressed_behind_modal_views(panes, flag):
    left, _, states = panes
    states[left][flag] = True
    left.on_engine_command = Mock()
    left.on_native_volume("VOLUME_UP")
    left.on_engine_command.assert_not_called()


@pytest.mark.parametrize("scope", ["SWITCH", "ROUTE", "ACCESSORY"])
def test_native_volume_never_operates_an_accessory_or_a_stale_engine(panes, scope):
    left, _, states = panes
    states[left]["scope"] = scope
    left.on_engine_command = Mock()
    left.on_native_volume("VOLUME_DOWN")
    left.on_engine_command.assert_not_called()


def test_help_and_an_unselected_cab_suppress_native_volume(panes):
    left, _, _ = panes
    left.on_engine_command = Mock()
    left.host = SimpleNamespace(controlsVisible=True)
    left.on_native_volume("VOLUME_UP")
    left.host = None
    left.cab.tmccId = 0
    left.on_native_volume("VOLUME_UP")
    left.on_engine_command.assert_not_called()


# The real adapter stores its protocol port privately; inject it to verify actual request construction.
# noinspection PyProtectedMember
@pytest.mark.parametrize("scope", [CommandScope.ENGINE, CommandScope.TRAIN])
@pytest.mark.parametrize("commands", [TMCC1EngineCommandEnum, TMCC2EngineCommandEnum])
@pytest.mark.parametrize("command", ["VOLUME_UP", "VOLUME_DOWN"])
def test_native_volume_uses_the_existing_protocol_and_selected_address(panes, scope, commands, command):
    left, _, states = panes
    states[left]["scope"] = scope.name
    # The adapter's protocol selector is the existing engine-command boundary.
    adapter = Mock()
    adapter.state.scope = scope
    adapter._command_enum_for.return_value = commands
    left.cab._command_port = adapter
    left.on_native_volume(command)
    request = left.cab.sendControllerCommand.call_args.args[0]
    assert request.command == commands.by_name(command)
    assert request.address == 17
    assert request.scope == scope
