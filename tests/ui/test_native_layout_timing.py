#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Actual Layout publication, timer, animation, and isolated-clock controls."""

import ast
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtCore import QCoreApplication, QUrl
from PySide6.QtGui import QColor
from PySide6.QtQml import QQmlComponent, QQmlEngine
from shiboken6 import delete, isValid
from tests.ui import native_layout_timing as module
from tests.ui.native_deck_support import wait_until
from tests.ui.test_qt_layout_native import LAYOUT_CHILD


@pytest.fixture
def application():
    return QCoreApplication.instance() or QCoreApplication([])


@pytest.fixture
def qml(application):
    assert application is QCoreApplication.instance()
    owners = []

    def build(source):
        engine = QQmlEngine()
        component = QQmlComponent(engine)
        component.setData(source.encode(), QUrl())
        assert component.status() == QQmlComponent.Status.Ready, [e.toString() for e in component.errors()]
        owner = component.create()
        assert owner is not None, [e.toString() for e in component.errors()]
        owners.append((owner, component, engine))
        return owner

    yield build
    for group in reversed(owners):
        for retained in group:
            if isValid(retained):
                delete(retained)


# Deliberately inspect the exact fields assigned by the production owners.
# noinspection PyProtectedMember
def test_layout_assignment_requires_current_full_result_identities():
    result = ([], {}, "Layout", {})
    owner = SimpleNamespace(
        _closed=False,
        _live_loader=object(),
        _live_power_rows=result[0],
        _live_power_states=result[1],
        _layout_name=result[2],
        _live_power_records=result[3],
    )
    assert module.applied_layout(owner, result)
    assert not module.applied_layout(owner, ([], *result[1:]))
    owner._live_power_states = {}
    assert not module.applied_layout(owner, result)
    owner._live_power_states = result[1]
    owner._closed = True
    assert not module.applied_layout(owner, result)


# The descriptor identity and complete row values are independent admission conditions.
# noinspection PyProtectedMember
def test_accessory_same_keys_but_stale_row_values_cannot_admit():
    result = ([], [{"key": "ACC:1", "on": True}], None, SimpleNamespace(captured_at=3))
    owner = SimpleNamespace(
        _closed=False,
        _descriptors=result[0],
        rows=[{"key": "ACC:1", "on": False}],
        _operating_snapshot=SimpleNamespace(captured_at=3),
    )
    assert not module.applied_layout(owner, result)
    owner.rows = result[1]
    assert module.applied_layout(owner, result)
    owner._operating_snapshot = SimpleNamespace(captured_at=2)
    assert not module.applied_layout(owner, result)


@pytest.mark.parametrize("kind", ["operations", "admin", "unknown"])
def test_other_source_specific_assignment_owners(kind: str):
    result = ("status", "base", False, False)
    owner = SimpleNamespace(_closed=False)
    if kind == "operations":
        owner._read_snapshot = result
    elif kind == "admin":
        owner._reading = result
    assert module.applied_layout(owner, result) is (kind != "unknown")
    assert not module.applied_layout(owner, ("different",))


@pytest.mark.parametrize("elapsed,expired", [(4.999, False), (5.0, True), (5.001, True)])
# Actual production expiry method; no copied deadline comparison.
# noinspection PyProtectedMember
def test_real_ops_expiry_boundary_keeps_process_clock_untouched(elapsed, expired):
    import time

    from pytrain_ui.qt.ops_controller import OpsController

    original = time.monotonic
    owner = SimpleNamespace(_pending_routes={7: 15.0}, _finish_pending_update=Mock())
    with module.frozen_ops_clock(10.0) as clock:
        clock.advance(elapsed)
        OpsController._expire_route_requests(owner)
        assert time.monotonic is original
    assert (7 not in owner._pending_routes) is expired
    assert owner._finish_pending_update.call_count == int(expired)


@pytest.mark.parametrize("failure", [AssertionError("ordinary"), KeyboardInterrupt(), SystemExit(7)])
def test_clock_restores_original_binding_and_primary_identity(failure):
    from pytrain_ui.qt import ops_controller

    original = ops_controller.monotonic
    with pytest.raises(type(failure)) as caught, module.frozen_ops_clock(10):
        Mock(side_effect=failure)()
    assert caught.value is failure
    assert ops_controller.monotonic is original


def production_block(filename, anchor):
    source = (Path(__file__).parents[2] / "src/pytrain_ui/qt/qml" / filename).read_text()
    start = source.index(anchor)
    opening = source.index("{", start)
    depth = 1
    end = opening + 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[start:end]


@pytest.mark.parametrize("initial", [True, False])
def test_active_beacon_selects_running_visual_not_stopped_input(qml, initial):
    actual = production_block("LayoutLaunchPad.qml", "Timer {")
    owner = qml(
        "import QtQml\nQtObject { id: artworkKey; property bool pressed: false; "
        "property bool flashing: true; property bool visible: true; property bool enabled: true; "
        "property bool flashOn: true; property var root: artworkKey; "
        "property Timer input: Timer { interval: 250; repeat: true } "
        "property Timer visual: " + actual + " }"
    )
    owner.setProperty("flashOn", initial)
    module.active_beacon_step(owner)
    assert owner.property("flashOn") is False
    assert sum(child.property("running") is False for child in owner.children()) == 1
    owner.setProperty("pressed", True)
    with pytest.raises(AssertionError):
        module.active_beacon_step(owner)


def original_color_assertion(owner, previous):
    tree = ast.parse(LAYOUT_CHILD)
    actual = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Assert)
        and isinstance(node.msg, ast.Constant)
        and node.msg.value == "Reloading must visibly flash during sync"
    )
    namespace = {"database_card": owner, "color": previous}
    exec(
        compile(
            ast.Module(body=[actual], type_ignores=[]),
            "<original color assertion>",
            "exec",
        ),
        namespace,
    )


def test_actual_animation_notification_pauses_and_resumes_without_desired_color_wait(
    qml,
):
    actual = production_block("ManagePanel.qml", "SequentialAnimation on color {")
    owner = qml(
        "import QtQuick\nRectangle { id: databaseStatusCard; "
        'property bool flashing: true; color: "#16376b"; ' + actual + " }"
    )
    previous = owner.property("color")
    assert isinstance(previous, QColor)
    with module.color_progress(owner, wait_until):
        original_color_assertion(owner, previous)
        animation = next(child for child in owner.children() if child.metaObject().indexOfProperty("paused") >= 0)
        assert animation.property("paused")
    assert not animation.property("paused")


def test_color_notification_is_not_an_oracle_for_changed_color(qml):
    owner = qml("""import QtQuick
Rectangle {
 property bool flashing: true
 color: "#16376b"
 SequentialAnimation on color {
  running: true; loops: Animation.Infinite
  PauseAnimation { duration: 1000 }
 }
}""")
    previous = owner.property("color")
    assert isinstance(previous, QColor)

    def unchanged_notification(predicate):
        owner.colorChanged.emit()
        assert predicate()

    with module.color_progress(owner, unchanged_notification):
        with pytest.raises(AssertionError, match="visibly flash"):
            original_color_assertion(owner, previous)


def test_held_color_producer_cannot_admit(qml):
    owner = qml("""import QtQuick
Rectangle {
 property bool flashing: true
 SequentialAnimation on color { running: true; loops: Animation.Infinite; PauseAnimation { duration: 1000 } }
}""")

    def held(predicate):
        assert not predicate()
        raise AssertionError("held producer")

    with pytest.raises(AssertionError, match="held producer"):
        with module.color_progress(owner, held):
            pytest.fail("A held producer must not enter the assertion body")


@pytest.mark.parametrize("failure", [AssertionError("ordinary"), KeyboardInterrupt(), SystemExit(7)])
def test_color_scope_restores_animation_and_preserves_primary(qml, failure):
    owner = qml("""import QtQuick
Rectangle {
 property bool flashing: true
 SequentialAnimation on color { running: true; loops: Animation.Infinite; PauseAnimation { duration: 1000 } }
}""")
    animation = next(child for child in owner.children() if child.metaObject().indexOfProperty("paused") >= 0)

    def progress(predicate):
        owner.colorChanged.emit()
        assert predicate()

    with pytest.raises(type(failure)) as caught:
        with module.color_progress(owner, progress):
            Mock(side_effect=failure)()
    assert caught.value is failure
    assert not animation.property("paused")


def test_color_noop_pause_cannot_acknowledge_progress(qml, monkeypatch):
    from PySide6.QtCore import QMetaObject

    owner = qml("""import QtQuick
Rectangle {
 property bool flashing: true
 SequentialAnimation on color { running: true; loops: Animation.Infinite; PauseAnimation { duration: 1000 } }
}""")
    original = QMetaObject.invokeMethod

    def noop_pause(target, method, connection):
        return True if method == "pause" else original(target, method, connection)

    monkeypatch.setattr(QMetaObject, "invokeMethod", noop_pause)

    def progress(predicate):
        owner.colorChanged.emit()
        assert predicate()

    with pytest.raises(AssertionError, match="acknowledge"):
        with module.color_progress(owner, progress):
            pytest.fail("A no-op pause must not admit the original assertion")


def test_color_retired_owner_rejects_without_dereferencing_destroyed_animation(qml):
    owner = qml("""import QtQuick
Rectangle {
 property bool flashing: true
 SequentialAnimation on color { running: true; loops: Animation.Infinite; PauseAnimation { duration: 1000 } }
}""")

    def retire(predicate):
        delete(owner)
        assert predicate()

    with pytest.raises(AssertionError, match="retired"):
        with module.color_progress(owner, retire):
            pytest.fail("A retired producer must not admit the assertion body")
