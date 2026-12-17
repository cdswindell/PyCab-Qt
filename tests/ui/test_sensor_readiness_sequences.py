#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Current Sensor publication and selected delivery precede display assertions."""

import ast
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tests.ui.test_qt_accessory_commands import controller as controller
from tests.ui.test_qt_deck_sensor_tracks import (
    SENSOR_CHILD,
    SENSOR_KEY,
    admit_sensor_view,
    assert_sensor_bounds,
)


@pytest.mark.parametrize(
    "stage",
    [
        "withheld",
        "prior",
        "wrong-pane",
        "wrong-profile",
        "wrong-scope",
        "wrong-image",
        "loading",
        "wrong-delegate",
        "wrong-delegate-owner",
        "wrong-image-owner",
        "replaced-during-layout",
        "replaced-graph",
        "reacquired",
        "deck-hidden-loading",
        "current",
        "stable-wrong",
    ],
)
def test_sensor_current_binding_precedes_measured_layout_and_original_bounds(stage: str):
    # Use the product's exact Mac preview profile identifier.
    # noinspection SpellCheckingInspection
    profile = "deck" if stage in ("deck-hidden-loading", "stable-wrong") else "pycab"
    deck = profile == "deck"
    model = {
        "key": SENSOR_KEY,
        "kind": "SENSOR",
        "tmccId": 50,
        "sequence": 5,
        "artworkSource": "file:///current.jpg",
        "sequences": [{"label": "current", "value": 5}],
    }
    order = []

    def item(values, *, parent=None, height=100, visible=True):
        return SimpleNamespace(
            property=lambda name: values.get(name),
            parentItem=lambda: parent,
            height=lambda: height,
            isVisible=lambda: visible,
        )

    workspace = item(
        {
            "activeScope": "ENGINE" if stage == "wrong-scope" else "ACCESSORY",
            "activeAccessoryKey": SENSOR_KEY,
            "activeAccessory": dict(model),
            "previewProfile": profile,
            "deckPane": deck,
            "piLayout": False,
            "accessoryOperatingVisible": True,
        }
    )
    controller = SimpleNamespace(
        _closed=False,
        _operating_snapshot=SimpleNamespace(sensor=lambda address: None if stage == "withheld" else address),
        operatingView=lambda _key: dict(model),
    )

    def graph():
        owning_root = item(
            {"controller": controller, "accessory": dict(model), "deckLayout": deck, "piLayout": False},
            parent=workspace,
        )
        list_view = item(
            {
                "model": model["sequences"],
                "spacing": 3 if deck else 14,
                "contentHeight": 300 if stage == "stable-wrong" else 80,
            },
            height=100,
            parent=owning_root,
        )
        delegate = item({"modelData": model["sequences"][0]}, height=52 if deck else 60, parent=list_view)
        artwork = item({}, visible=not deck, parent=owning_root)
        loaded_image = item({"source": model["artworkSource"]}, parent=artwork)
        return owning_root, list_view, delegate, artwork, loaded_image

    initial_graph = graph()
    active: list[tuple[SimpleNamespace, ...] | None] = [initial_graph]
    root, _choices, choice, _artwork, image = initial_graph
    if stage == "wrong-pane":
        root.parentItem = lambda: None
    if stage == "prior":
        root.property = lambda name: {
            "controller": controller,
            "accessory": dict(model, sequence=4),
            "deckLayout": deck,
            "piLayout": False,
        }.get(name)
    if stage == "wrong-profile":
        root.property = lambda name: {
            "controller": controller,
            "accessory": model,
            "deckLayout": not deck,
            "piLayout": False,
        }.get(name)
    if stage == "wrong-delegate":
        choice.property = lambda _name: {"label": "prior", "value": 4}
    if stage == "wrong-delegate-owner":
        choice.parentItem = lambda: None
    if stage == "wrong-image-owner":
        image.parentItem = lambda: None
    if stage == "wrong-image":
        image.property = lambda _name: "file:///prior.jpg"
    scroll = item({"gutterWidth": 0}, visible=False)

    def current_wait(predicate, diagnostic):
        order.append("wait")
        assert predicate(), diagnostic

    def image_ready(selected):
        current_graph = active[0]
        assert current_graph is not None and selected is current_graph[4]
        order.append("image-ready")
        return stage not in ("loading", "deck-hidden-loading")

    def measured(_window, resolve):
        order.append("layout")
        if stage == "reacquired":
            active[0] = None
            assert resolve() is None, "An absent current target must be reacquired, not unpacked or measured"
            active[0] = graph()
        observed = resolve()
        if stage == "replaced-during-layout":
            controller.operatingView = lambda _key: dict(model, sequence=6)
        if stage == "replaced-graph":
            active[0] = graph()
        return observed

    layout = Mock(side_effect=measured)
    geometry = Mock(side_effect=lambda items: assert_sensor_bounds(profile, items[3], items[1], items[2], scroll))

    def display_current():
        admitted = admit_sensor_view(
            controller, object(), workspace, profile, lambda: active[0], image_ready, waiter=current_wait, layout=layout
        )
        assert admitted == active[0]
        order.append("geometry")
        geometry(admitted)

    if stage in ("replaced-during-layout", "replaced-graph"):
        message = (
            "binding changed during measured layout" if stage == "replaced-during-layout" else "items were replaced"
        )
        with pytest.raises(AssertionError, match=message):
            display_current()
        layout.assert_called_once()
        geometry.assert_not_called()
        assert order[:4] == ["wait", "image-ready", "layout", "image-ready"]
    elif stage in ("current", "reacquired", "deck-hidden-loading", "stable-wrong"):
        if stage == "stable-wrong":
            with pytest.raises(AssertionError, match="All Sensor Track choices must fit"):
                display_current()
        else:
            display_current()
        expected = (
            ["wait", "layout", "geometry"]
            if deck
            else ["wait", "image-ready", "layout", "image-ready", "image-ready", "geometry"]
        )
        assert order == expected
        layout.assert_called_once()
        geometry.assert_called_once_with(active[0])
    else:
        with pytest.raises(AssertionError, match="current Sensor target"):
            display_current()
        layout.assert_not_called()
        geometry.assert_not_called()


@pytest.mark.parametrize("released", [False, True])
@pytest.mark.parametrize("selected_source", [False, True])
def test_actual_sensor_transport_barrier_cannot_complete_by_watchdog_expiry(released, selected_source):
    from threading import Event
    from pytrain.pdi.constants import IrdaAction, PdiCommand
    from pytrain.pdi.irda_req import IrdaReq, IrdaSequence
    from tests.ui.test_qt_info_snapshot import require_release

    send = next(
        node
        for node in ast.walk(ast.parse(SENSOR_CHILD))
        if isinstance(node, ast.FunctionDef) and node.name == "send" and "require_release" in ast.unparse(node)
    )
    release, expired, entered = Mock(), Event(), Event()
    release.wait.return_value = released
    namespace = {
        IrdaReq.__name__: IrdaReq,
        "threads": [],
        "get_ident": lambda: "selected-worker",
        "started": entered,
        "release": release,
        "expired": expired,
        "require_release": require_release,
    }
    exec(compile(ast.Module(body=[send], type_ignores=[]), "<actual Sensor send barrier>", "exec"), namespace)
    request = IrdaReq(50, PdiCommand.IRDA_SET, IrdaAction.SEQUENCE, sequence=IrdaSequence(6))
    namespace["selected_request_ids"] = {id(request)} if selected_source else set()
    if not selected_source:
        with pytest.raises(AssertionError, match="selected Sensor sender"):
            namespace["send"](request)
        assert not entered.is_set() and not expired.is_set() and not namespace["threads"]
        release.wait.assert_not_called()
        return
    if released:
        namespace["send"](request)
        assert not expired.is_set()
    else:
        with pytest.raises(AssertionError):
            namespace["send"](request)
        assert expired.is_set()
    assert entered.is_set() and namespace["threads"] == ["selected-worker"]
    release.wait.assert_called_once_with(5)


@pytest.mark.parametrize("stage", ["withheld", "prior", "wrong-pane", "current", "stable-wrong", "replaced-graph"])
def test_actual_sensor_info_phase_requires_current_publication_before_width_and_capture(stage: str):
    from tests.ui.test_qt_state_info import admit_info_view
    from tests.ui.test_qt_deck_sensor_tracks import assert_sensor_info_width

    factory = next(
        node for node in ast.parse(SENSOR_CHILD).body if isinstance(node, ast.FunctionDef) and node.name == "factory"
    )
    checks = next(node for node in factory.body if isinstance(node, ast.FunctionDef) and node.name == "checks")
    scenario = next(node for node in checks.body if isinstance(node, ast.Try))
    profiles = next(
        node
        for node in scenario.body
        if isinstance(node, ast.For) and isinstance(node.target, ast.Name) and node.target.id == "profile"
    )
    start = next(
        index
        for index, node in enumerate(profiles.body)
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "checkpoint"
    )
    phase = profiles.body[start:-1]
    order, checkpoint, expected_record = [], (3, 4), object()
    model = {"tmccId": 50, "scopeTitle": "Accessory", "inlineIdentity": False}
    controller = SimpleNamespace(model=model)
    content = SimpleNamespace(width=lambda: 20 if stage == "stable-wrong" else 100, scale=lambda: 1)
    details = SimpleNamespace(childItems=lambda: [content], width=lambda: 100)
    workspace = SimpleNamespace()
    info = SimpleNamespace(
        findChild=lambda _kind, _name: details,
        parentItem=lambda: None if stage == "wrong-pane" else workspace,
        property=lambda name: {"controller": controller, "record": model}.get(name),
        isVisible=lambda: True,
    )
    workspace.findChild = lambda _kind, _name: info

    def publication_checkpoint():
        order.append("checkpoint")
        return checkpoint

    def opened(_expression):
        order.append("open")

    def current(scope, address, record, *, after):
        assert order[:2] == ["checkpoint", "open"]
        assert (scope, address, record, after) == ("ACC", 50, expected_record, checkpoint)
        order.append("current")
        return stage not in ("withheld", "prior")

    observation = SimpleNamespace(
        checkpoint=publication_checkpoint,
        current=current,
        token=lambda: (7, 8, "ACC", 50),
        controller=controller,
        publications=[],
        applied=[],
    )

    def waited(predicate, message):
        order.append("wait")
        assert predicate(), message

    def measured(_window, resolve):
        order.append("layout")
        observed = resolve()
        if stage == "replaced-graph":
            new_content = SimpleNamespace(width=lambda: 100, scale=lambda: 1)
            new_details = SimpleNamespace(childItems=lambda: [new_content], width=lambda: 100)
            new_info = SimpleNamespace(
                findChild=lambda _kind, _name: new_details,
                parentItem=lambda: workspace,
                property=lambda name: {"controller": controller, "record": model}.get(name),
                isVisible=lambda: True,
            )
            workspace.findChild = lambda _kind, _name: new_info
        return observed

    layout = Mock(side_effect=measured)

    def admitted(*args, **kwargs):
        return admit_info_view(*args, **kwargs, waiter=waited, layout=layout)

    capture = Mock()
    window = SimpleNamespace(grabWindow=lambda: capture)
    namespace = {
        "info_observation": observation,
        "pane": SimpleNamespace(workspace=workspace, evaluate=opened),
        "window": window,
        "QObject": object,
        "expected_record": expected_record,
        "profile": "deck",
        "admit_info_view": admitted,
        "assert_sensor_info_width": assert_sensor_info_width,
    }
    code = compile(ast.Module(body=phase, type_ignores=[]), "<actual Sensor Info publication and width phase>", "exec")
    if stage == "current":
        exec(code, namespace)
        capture.save.assert_called_once_with("/private/tmp/deck-sensor-info.png")
        assert order == ["checkpoint", "open", "wait", "current", "layout", "current"]
    elif stage == "replaced-graph":
        with pytest.raises(AssertionError, match="Sensor Info graph must still be current"):
            exec(code, namespace)
        assert "layout" in order
        capture.save.assert_not_called()
    elif stage == "stable-wrong":
        with pytest.raises(AssertionError, match="Sensor Info fields must fill"):
            exec(code, namespace)
        assert "layout" in order
        capture.save.assert_not_called()
    else:
        with pytest.raises(AssertionError, match="intended Info publication"):
            exec(code, namespace)
        layout.assert_not_called()
        capture.save.assert_not_called()


@pytest.mark.parametrize("stage", ["no-op", "wrong-target", "wrong-sequence", "held", "prior-complete", "current"])
def test_sensor_actual_source_and_queue_require_selected_whole_send_before_display(controller, monkeypatch, stage: str):
    from queue import Queue
    from threading import Condition
    from functools import partial
    from pytrain.pdi.irda_req import IrdaReq
    from pytrain.pdi.pdi_req import PdiReq
    from pytrain_ui.qt.command_sender import QueuedCommandSender
    from tests.ui.delivery_support import DeliveryRecorder
    from tests.ui.test_qt_relative_throttles import current_deliveries, finish_deliveries

    order, selected = [], []
    worker = SimpleNamespace(
        _lock=Condition(),
        _closed=False,
        _coalesce_throttles=False,
        _normal=Queue(),
        delivery_group=SimpleNamespace(generation=0),
    )
    recorder = DeliveryRecorder(partial(QueuedCommandSender.submit, worker))
    monkeypatch.setattr(controller._command_sender, "submit", recorder.submit)
    controller._descriptors[SENSOR_KEY] = SimpleNamespace(kind="SENSOR", primary_tmcc_id=50)

    def waited(predicate, message):
        assert predicate(), message

    def sent(packet):
        order.append(("send-enter", packet))
        if selected:
            assert selected[0].request is packet
            assert not selected[0].completed.is_set()
            with pytest.raises(AssertionError, match="accepted deliveries did not finish"):
                finish_deliveries(selected, waited)
        order.append(("send-return", packet))

    monkeypatch.setattr(PdiReq, "send", sent)

    def returned():
        worker._normal.put(None)
        QueuedCommandSender._run(worker)
        order.append("worker-return")

    if stage == "prior-complete":
        controller.setSensorSequence(SENSOR_KEY, 6)
        returned()
        assert recorder.admitted[0].completed.is_set()
        order.clear()
    checkpoint = len(recorder.admitted)
    if stage == "no-op":
        monkeypatch.setattr(controller, "setSensorSequence", Mock())
    if stage == "wrong-target":
        controller._descriptors[SENSOR_KEY].primary_tmcc_id = 51
    controller.setSensorSequence(SENSOR_KEY, 7 if stage == "wrong-sequence" else 6)
    display = Mock(side_effect=lambda _request: order.append("paint"))

    def current_display():
        selected[:] = current_deliveries(
            recorder.admitted,
            checkpoint,
            lambda packet: isinstance(packet, IrdaReq) and packet.tmcc_id == 50 and packet.sequence.value == 6,
        )
        if stage == "current":
            returned()
        finish_deliveries(selected, waited)
        display(selected[0].request)

    if stage == "current":
        current_display()
        request = selected[0].request
        assert order == [("send-enter", request), ("send-return", request), "worker-return", "paint"]
        display.assert_called_once_with(request)
        assert selected[0].completion_count == 1 and selected[0].error_type is None
    else:
        with pytest.raises(AssertionError):
            current_display()
        display.assert_not_called()
        assert not order
    recorder.admitted.clear()
