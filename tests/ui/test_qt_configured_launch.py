#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Registry presentation metadata selects the existing Qt Launch Pad behavior."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication

from pytrain.accessories.accessory_registry import AccessoryRegistry, OperationSpec, PortBehavior
from pytrain.accessories.accessory_type import AccessoryType
from pytrain.accessories.configured_accessory import ConfiguredAccessory
from pytrain.protocol.constants import CommandScope
from pytrain.protocol.tmcc1.tmcc1_constants import TMCC1EngineCommandEnum as Engine
from pytrain_ui.qt import accessory_controller as module
from pytrain_ui.qt.accessory_controller import AccessoryCatalogController
from tests.ui.native_view_timing import VIEW_SETUP


def configure_launch_contract(monkeypatch):
    """Exercise new metadata against both released and source PyTrain packages."""
    registry = AccessoryRegistry.get()
    registry.bootstrap()
    if registry.is_registered("launch_pad"):
        return registry, "launch"
    original = registry.get_spec
    base = original(AccessoryType.GAS_STATION)
    operations = (
        OperationSpec(
            "power",
            "Power",
            PortBehavior.COMMAND,
            command_on=Engine.START_UP_IMMEDIATE,
            command_off=Engine.SHUTDOWN_IMMEDIATE,
        ),
    )
    spec = SimpleNamespace(
        **dict(vars(base), operations=operations, presentation="launch_pad", address_scope=CommandScope.ENGINE)
    )
    monkeypatch.setattr(
        registry, "get_spec", lambda kind: spec if kind == AccessoryType.GAS_STATION else original(kind)
    )
    return registry, "gas"


def create_catalog(monkeypatch):
    application = QCoreApplication.instance() or QCoreApplication([])
    registry, gui_key = configure_launch_contract(monkeypatch)
    entries = [
        ConfiguredAccessory(
            {"gui": gui_key, "tmcc_id": address, "instance_id": name, "display_name": name, "track_id": track}, registry
        )
        for address, name, track in ((39, "East", 4), (40, "West", 5))
    ]
    monkeypatch.setattr(
        module.ConfiguredAccessorySet, "from_file", lambda: SimpleNamespace(configured_all=lambda: entries)
    )
    monkeypatch.setattr(module.ComponentStateStore, "get", lambda: SimpleNamespace(get_all=lambda _scope: []))
    monkeypatch.setattr(
        module.ComponentStateStore,
        "get_state",
        lambda scope, _address, **_kwargs: (
            SimpleNamespace(is_deleted=False, is_aux2=False) if scope == CommandScope.ENGINE else None
        ),
    )
    monkeypatch.setitem(vars(module), "occupants", lambda **_kwargs: [])
    monkeypatch.setitem(vars(module), "occupants_of", lambda *_args, **_kwargs: [])
    dispatcher = Mock()
    monkeypatch.setattr(module.CommandDispatcher, "get", lambda: dispatcher)
    sender = Mock()
    controller = AccessoryCatalogController(command_sender=sender)
    return (controller, sender, dispatcher, entries), application


@pytest.fixture
def catalog(monkeypatch):
    values, application = create_catalog(monkeypatch)
    yield values
    values[0].close()
    application.processEvents()


def test_registry_launch_presentation_owns_distinct_named_controllers(catalog):
    controller, _, dispatcher, _ = catalog
    east = controller.launchPad("configured:East")
    west = controller.launchPad("configured:West")
    assert east is controller.launchPad("configured:East")
    assert east is not west
    assert east.parent() is controller and west.parent() is controller
    assert (east.model["title"], west.model["title"]) == ("East", "West")
    assert (east.tmccId, west.tmccId) == (39, 40)
    panel = controller.operatingView("configured:East")
    assert (panel["presentation"], panel["targetScope"], panel["trackId"]) == ("launch_pad", "ENGINE", 4)
    assert not panel["operations"][0]["lcsLabels"]
    assert any(call.args[1:] == (CommandScope.ENGINE, 39) for call in dispatcher.subscribe.call_args_list)


def test_configured_launch_routes_track_power_and_cab_commands_by_scope(catalog):
    controller, sender, _, _ = catalog
    launch = controller.launchPad("configured:East")
    launch.togglePower()
    calls = sender.submit.call_args_list
    assert [(call.args[0].scope, call.args[0].address) for call in calls] == [
        (CommandScope.ACC, 4),
        (CommandScope.ENGINE, 39),
    ]
    assert calls[1].kwargs == {"delay": 0.5}
    controller.tmccCommand("configured:East", 39, "NUMERIC", 6)
    packet = sender.submit.call_args.args[0]
    assert (packet.command, packet.address, packet.data) == (Engine.NUMERIC, 39, 6)
    controller.tmccCommand("configured:East", 39, "AUX1_OPT_ONE", 0)
    assert sender.submit.call_args.args[0].command is Engine.AUX1_OPTION_ONE


def test_configured_launch_retires_removed_controller_and_continues_cleanup(catalog, monkeypatch):
    controller, sender, _, entries = catalog
    east = controller.launchPad("configured:East")
    west = controller.launchPad("configured:West")
    entries.pop()
    controller.reload()
    assert controller.launchPad("configured:West") is None
    assert not west.model["running"]
    failure = Mock(side_effect=RuntimeError("test cleanup failure"))
    monkeypatch.setattr(east, "close", failure)
    controller.close()
    sender.close.assert_called()
    controller.close()
    assert failure.call_count == 2


# QML identifiers retain their framework spelling.
# noinspection SpellCheckingInspection
LAUNCH_PAGE_CHILD = (
    VIEW_SETUP
    + r"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path("src").resolve()))
from PySide6.QtCore import QEvent, QPointF, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest
from pytest import MonkeyPatch
from pytrain.protocol.command_req import CommandReq
from tests.ui.test_qt_configured_launch import create_catalog

QQuickStyle.setStyle("Basic")
app = QGuiApplication([])
patch = MonkeyPatch()
values, _ = create_catalog(patch)
controller, sender, dispatcher, entries = values
sequences = []
patch.setattr(CommandReq, "as_action", lambda packet, **kwargs: lambda: sequences.append((packet, kwargs)))
engine = QQmlEngine()
engine.rootContext().setContextProperty("catalog", controller)
component = QQmlComponent(engine)
component.setData(b'''
import QtQuick
import QtQuick.Controls
ApplicationWindow {
    width: 620; height: 740; visible: true
    AccessoryOperatingView {
        objectName: "page"; anchors.fill: parent
        controller: catalog
        accessory: catalog.operatingView("configured:East")
    }
}
''', QUrl.fromLocalFile(str(Path("src/pytrain_ui/qt/qml/LaunchAccessoryProbe.qml").resolve())))
window = component.create()
assert window is not None, component.errors()
observe_scene(window)
def descendants(parent):
    yield parent
    for child in parent.childItems():
        yield from descendants(child)
def item(name):
    found = next((entry for entry in descendants(window.contentItem()) if entry.objectName() == name), None)
    assert found is not None, name
    return found
def click(name):
    key = item(name)
    assert key.isVisible() and key.isEnabled(), name
    assert key.width() >= 40 and key.height() >= 40, (name, key.width(), key.height())
    point = key.mapToScene(QPointF(key.width() / 2, key.height() / 2)).toPoint()
    QTest.mouseClick(window, Qt.LeftButton, Qt.NoModifier, point)
    assert 0 <= point.y() < window.height(), (name, point, window.height())
    observe_scene(window)
for name in ("operatingControlsTab", "operatingAccTab", "operatingInfoTab"):
    assert item(name).isVisible(), name
click("layoutLaunchPower")
launch = controller.launchPad("configured:East")
assert launch.model["powered"]
click("layoutLaunchButton")
assert launch.model["running"] and sequences
assert sequences[0][1] == {"duration": 3.25}
click("layoutAbortButton")
assert not launch.model["running"]
click("operatingAccTab")
assert not item("layoutLaunchButton").isVisible()
click("accessoryCabKey_6")
assert sender.submit.call_args.args[0].scope.name == "ENGINE"
click("operatingInfoTab")
assert not item("layoutLaunchButton").isVisible()
entries[0].raw["tmcc_id"] = 99
controller.reload()
item("page").setProperty("accessory", controller.operatingView("configured:East"))
click("operatingAccTab")
click("accessoryCabKey_6")
assert sender.submit.call_args.args[0].address == 99
click("operatingControlsTab")
assert controller.launchPad("configured:East").tmccId == 99
window.close()
window.deleteLater()
app.sendPostedEvents(None, QEvent.DeferredDelete)
controller.close()
patch.undo()
"""
)


@pytest.mark.qt_gui
def test_native_launch_accessory_controls_acc_and_info_page():
    from tests.ui.native_deck_support import run_native_program

    result = run_native_program(LAUNCH_PAGE_CHILD, timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr
    for diagnostic in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert diagnostic not in result.stderr, result.stderr
