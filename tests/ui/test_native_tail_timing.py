#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Source-bound controls for real publication slots and complete PDI delivery."""

import ast
from textwrap import dedent
from threading import Thread, get_ident
from types import SimpleNamespace
from typing import Any

import pytest
from PySide6.QtCore import QCoreApplication, QObject, QThread, Signal, Slot, Qt

from pytrain.pdi.asc2_req import Asc2Req
from pytrain.pdi.constants import Asc2Action, PdiCommand
from tests.ui.delivery_support import DeliveryRecorder
from tests.ui.native_deck_support import wait_until
from tests.ui.test_qt_admin_scope_native import SCOPE_CHILD
from tests.ui.test_qt_layout_accessory_filters import ACCESSORY_CHECKS
from tests.ui.test_qt_relative_throttles import current_deliveries, finish_deliveries


# The exact Qt class name is required in the compiled source namespace.
# noinspection SpellCheckingInspection
def observed_type(original: Any, publications: list, thread_type: Any = QThread):
    tree = ast.parse(SCOPE_CHILD)
    actual = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "ObservedAdmin")
    namespace: dict[str, Any] = {
        "OriginalAdmin": original,
        "Slot": Slot,
        "QThread": thread_type,
        "status_publications": publications,
    }
    body: list[ast.stmt] = [actual]
    exec(compile(ast.Module(body=body, type_ignores=[]), "<actual observed Admin slot>", "exec"), namespace)
    return namespace["ObservedAdmin"]


class StatusOwner(QObject):
    def __init__(self):
        super().__init__()
        self._closed = False
        self._reading: Any = None
        self.applied: list[tuple[Any, int]] = []

    def _apply_status(self, reading):
        self._reading = reading
        self.applied.append((reading, get_ident()))


class StatusSource(QObject):
    ready = Signal(object)


# The exact protected production slot is the intentional source-bound test seam.
# noinspection PyProtectedMember
def test_registered_actual_slot_runs_only_after_queued_gui_delivery():
    application = QCoreApplication.instance() or QCoreApplication([])
    publications = []
    owner = observed_type(StatusOwner, publications)()
    source = StatusSource()
    source.ready.connect(owner._apply_status, Qt.ConnectionType.QueuedConnection)
    reading = ("version", "base", False, False)
    worker = Thread(target=lambda: source.ready.emit(reading))
    worker.start()
    worker.join(2)
    assert not worker.is_alive(), "The producer did not return"
    assert publications == [] and owner.applied == []
    wait_until(lambda: bool(publications))
    assert publications == [(id(owner), reading)]
    assert owner.applied == [(reading, get_ident())]
    assert application is QCoreApplication.instance()


# The exact protected production slot is the intentional source-bound test seam.
# noinspection PyProtectedMember
def test_wrong_thread_cannot_publish_before_original_application():
    publications = []
    owner = observed_type(StatusOwner, publications, SimpleNamespace(currentThread=lambda: object()))()
    with pytest.raises(AssertionError):
        owner._apply_status(("version", "base", False, False))
    assert owner.applied == [] and publications == []


# The exact protected production slot is the intentional source-bound test seam.
# noinspection PyProtectedMember
def test_noop_producer_application_does_not_acknowledge_publication():
    class NoopOwner(StatusOwner):
        def _apply_status(self, reading: Any):
            assert reading is not None

    publications = []
    owner = observed_type(NoopOwner, publications)()
    with pytest.raises(AssertionError):
        owner._apply_status(("version", "base", False, False))
    assert publications == []


def phase_function(recorder: DeliveryRecorder):
    source = ast.parse(dedent(ACCESSORY_CHECKS))
    actual = next(
        node for node in ast.walk(source) if isinstance(node, ast.FunctionDef) and node.name == "finish_phase"
    )

    def no_wait(predicate, message):
        assert predicate(), message

    namespace: dict[str, Any] = {
        "current_deliveries": current_deliveries,
        "finish_deliveries": finish_deliveries,
        "wait_until": lambda predicate: no_wait(predicate, "The selected source did not return"),
        "recorder": recorder,
        "Asc2Req": Asc2Req,
        "PdiCommand": PdiCommand,
        "address": 25,
    }
    body: list[ast.stmt] = [actual]
    exec(compile(ast.Module(body=body, type_ignores=[]), "<actual PDI phase completion>", "exec"), namespace)
    return namespace["finish_phase"]


@pytest.mark.parametrize("mode", ["held", "wrong-address", "wrong-command", "missing", "error", "complete"])
def test_selected_pdi_phase_requires_exact_owner_and_whole_callback_return(mode):
    queued = []
    recorder = DeliveryRecorder(lambda request, **kwargs: queued.append((request, kwargs["on_complete"])))
    if mode != "missing":
        address = 26 if mode == "wrong-address" else 25
        command = PdiCommand.ASC2_GET if mode == "wrong-command" else PdiCommand.ASC2_SET
        recorder.submit(Asc2Req(address, command, Asc2Action.CONTROL1, values=1))
        if mode != "held":
            queued[0][1](ValueError("delivery") if mode == "error" else None)
    phase = phase_function(recorder)
    if mode == "complete":
        phase(0)
        assert recorder.admitted[0].completion_count == 1
    else:
        with pytest.raises(AssertionError):
            phase(0)


@pytest.mark.parametrize(
    "pending,dirty,timer,expected",
    [
        (True, False, False, False),
        (False, True, False, False),
        (False, False, True, False),
        (False, False, False, True),
    ],
)
def test_actual_catalog_publication_drain_rejects_pending_or_queued_reads(pending, dirty, timer, expected):
    tree = ast.parse(dedent(ACCESSORY_CHECKS))
    actual = next(
        node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "current_catalog_idle"
    )
    namespace: dict[str, Any] = {
        "loader": SimpleNamespace(_pending=pending, _dirty=dirty, _timer=SimpleNamespace(isActive=lambda: timer))
    }
    body: list[ast.stmt] = [actual]
    exec(compile(ast.Module(body=body, type_ignores=[]), "<actual current catalog drain>", "exec"), namespace)
    assert namespace["current_catalog_idle"]() is expected


# This executes the exact ButtonHaptics QML and its public held-action connection.
# noinspection SpellCheckingInspection
def test_actual_haptic_hold_connection_is_absent_until_explicitly_enabled():
    from pathlib import Path
    from PySide6.QtCore import QUrl
    from PySide6.QtQml import QQmlComponent, QQmlEngine, QQmlExpression
    from shiboken6 import delete

    application = QCoreApplication.instance() or QCoreApplication([])

    class Feedback(QObject):
        def __init__(self):
            super().__init__()
            self.count = 0

        @Slot()
        def press(self):
            self.count += 1

    feedback = Feedback()
    engine = QQmlEngine()
    engine.rootContext().setContextProperty("hapticFeedback", feedback)
    component = QQmlComponent(engine)
    source = Path(__file__).parents[2] / "src/pytrain_ui/qt/qml"
    component.setData(
        b'import QtQuick\nimport "."\nItem { id: owner; signal pressAndHold(); '
        b"property ButtonHaptics feedback: ButtonHaptics { control: owner } }",
        QUrl.fromLocalFile(str(source / "controlled_haptic_hold.qml")),
    )
    assert component.status() == QQmlComponent.Status.Ready, [error.toString() for error in component.errors()]
    owner = component.create()
    assert owner is not None

    def evaluate(expression: str):
        query = QQmlExpression(QQmlEngine.contextForObject(owner), owner, expression)
        result = query.evaluate()
        assert not query.hasError(), query.error().toString()
        return result[0] if isinstance(result, tuple) else result

    try:
        assert evaluate("feedback.holdEnabled === false && feedback.heldAction.target === null") is True
        evaluate("feedback.begin()")
        owner.pressAndHold.emit()
        assert feedback.count == 0
        evaluate("feedback.holdEnabled = true; feedback.begin()")
        assert evaluate("feedback.heldAction.target === owner") is True
        owner.pressAndHold.emit()
        assert feedback.count == 1
    finally:
        delete(owner)
        delete(component)
        delete(engine)
        application.processEvents()


@pytest.mark.parametrize("received", [False, True])
def test_actual_catalog_admission_requires_originating_publication_as_well_as_idle(received):
    tree = ast.parse(dedent(ACCESSORY_CHECKS))
    actual = next(
        node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node.name == "publication_admitted"
    )
    namespace: dict[str, Any] = {
        "publication": SimpleNamespace(events=(True,) if received else ()),
        "current_catalog_idle": lambda: True,
    }
    body: list[ast.stmt] = [actual]
    exec(compile(ast.Module(body=body, type_ignores=[]), "<actual current catalog admission>", "exec"), namespace)
    assert namespace["publication_admitted"]() is received
