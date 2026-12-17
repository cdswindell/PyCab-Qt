#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Deck Sensor Track actions keep their applied choice and use the available pane."""

import os
import subprocess
import sys

import pytest

from tests.ui.test_qt_deck import BUTTON_CHILD, DECK_CHILD


# The persisted Sensor Track row uses this exact protocol-scoped key.
# noinspection SpellCheckingInspection
SENSOR_KEY = "irda:50"


def plain(value):
    return value.toVariant() if hasattr(value, "toVariant") else value


# This scoped observer reads the published detached snapshot and closed flag, never live Core state.
# noinspection PyProtectedMember
def admit_sensor_view(controller, window, workspace, profile, resolve, image_ready, *, waiter=None, layout=None):
    """Admit the current Sensor model, owning delegates and image before measuring layout."""
    from tests.ui.native_deck_support import wait_for_native_layout, wait_until

    waiter, layout = waiter or wait_until, layout or wait_for_native_layout

    # Only these private primitives identify the already-published owner data.
    # noinspection PyProtectedMember
    def bound(items):
        if not items or any(item is None for item in items[:4]) or (profile != "deck" and items[4] is None):
            return False
        root, choices, choice, _artwork, image = items

        def belongs(item, owner):
            while item is not None and item is not owner:
                item = item.parentItem()
            return item is owner

        owners_match = (
            belongs(root, workspace)
            and belongs(choices, root)
            and belongs(choice, choices)
            and belongs(_artwork, root)
            and (image is None or image.parentItem() is _artwork)
        )
        snapshot = controller._operating_snapshot
        if not owners_match or controller._closed or snapshot is None or snapshot.sensor(50) is None:
            return False
        current = controller.operatingView(SENSOR_KEY)
        expected_choice = next((value for value in current.get("sequences", ()) if value["value"] == 5), None)

        def displayed_image_ready():
            if profile == "deck":
                return True
            source = image.property("source")
            source = source.toString() if hasattr(source, "toString") else source
            return bool(current.get("artworkSource")) and source == current["artworkSource"] and image_ready(image)

        return (
            workspace.property("activeScope") == "ACCESSORY"
            and workspace.property("activeAccessoryKey") == SENSOR_KEY
            and workspace.property("accessoryOperatingVisible")
            and workspace.property("previewProfile") == profile
            and workspace.property("deckPane") is (profile == "deck")
            and current.get("key") == SENSOR_KEY
            and current.get("kind") == "SENSOR"
            and current.get("tmccId") == 50
            and plain(workspace.property("activeAccessory")) == current
            and root.property("controller") is controller
            and plain(root.property("accessory")) == current
            and root.property("deckLayout") is (profile == "deck")
            and root.property("piLayout") == workspace.property("piLayout")
            and plain(choices.property("model")) == current.get("sequences")
            and expected_choice is not None
            and plain(choice.property("modelData")) == expected_choice
            and displayed_image_ready()
        )

    waiter(lambda: bound(resolve()), "The current Sensor target, profile, delegates and image did not bind")

    def measured():
        items = resolve()
        if not bound(items):
            return None
        return tuple(items) if profile != "deck" else tuple(items[:3])

    observed = layout(window, measured)
    current_items = resolve()
    assert bound(current_items), "The current Sensor binding changed during measured layout"
    expected = tuple(current_items) if profile != "deck" else tuple(current_items[:3])
    assert (
        observed is not None
        and len(observed) == len(expected)
        and all(actual is intended for actual, intended in zip(observed, expected))
    ), "The measured Sensor items were replaced after their layout observation"
    return current_items


def assert_sensor_bounds(profile, artwork, choices, choice, scroll_bar):
    """The original bounds remain an oracle after admission, never a readiness predicate."""
    assert artwork.isVisible() is (profile != "deck"), profile
    assert choices.property("spacing") == (3 if profile == "deck" else 14)
    assert choice.height() == (52 if profile == "deck" else 60)
    if profile == "deck":
        assert choices.property("contentHeight") <= choices.height() + 1, (
            "All Sensor Track choices must fit",
            choices.property("contentHeight"),
            choices.height(),
        )
        assert not scroll_bar.isVisible() and scroll_bar.property("gutterWidth") == 0


def assert_sensor_info_width(content, details):
    assert abs(content.width() * content.scale() - details.width()) <= 1, (
        "Sensor Info fields must fill the available width",
        content.width(),
        content.scale(),
        details.width(),
    )


# Native Qt/PDI names keep their required API spelling in this isolated scene.
# noinspection SpellCheckingInspection
SENSOR_CHILD = (
    BUTTON_CHILD[: BUTTON_CHILD.index("def factory(argv):")]
    + r"""
from threading import Event, get_ident
from PySide6.QtQml import QQmlEngine, QQmlExpression
from pytrain.pdi.pdi_req import PdiReq
from pytrain.pdi.irda_req import IrdaReq
from tests.ui.delivery_support import DeliveryRecorder
from tests.ui.test_qt_relative_throttles import current_deliveries, finish_deliveries
from tests.ui.test_qt_info_snapshot import require_release
from tests.ui.test_qt_state_info import InfoPublication, admit_info_view
from tests.ui.test_qt_deck_sensor_tracks import admit_sensor_view, assert_sensor_bounds, assert_sensor_info_width

applications = []
def factory(argv):
    app = QGuiApplication(argv)
    applications.append(app)
    release, started, expired = Event(), Event(), Event()
    def checks():
        window = native_window(app, 'deck')
        info_observation, recorder = None, None
        try:
            deck = QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            pane = deck.left
            deck.focusPane("left")
            controller = pane.controllers["accessoryCatalogController"]
            info_controller = pane.controllers["stateInfoController"]
            expected_record = store.get_state(CommandScope.ACC, 50, create=False)
            assert expected_record is not None
            info_observation = InfoPublication(info_controller)
            sender = controller._command_sender
            assert not sender._coalesce_throttles
            selected_request_ids = set()
            original_submit = sender.submit
            def selected_submit(request, **kwargs):
                selected_request_ids.add(id(request))
                return original_submit(request, **kwargs)
            recorder = DeliveryRecorder(selected_submit)
            def resolve_sensor():
                root = pane.evaluate("accessoryOperatingView")
                root = root.toQObject() if hasattr(root, "toQObject") else root
                if root is None:
                    return None
                choices = visual_named(root, "sensorSequenceList")
                choice = visual_named(choices, "sensorSequence-5") if choices is not None else None
                artwork = visual_named(root, "accessoryArtwork")
                images = ([] if artwork is None else [child for child in artwork.childItems()
                          if child.metaObject().indexOfProperty("source") >= 0
                          and child.metaObject().indexOfProperty("status") >= 0])
                assert len(images) <= 1, "The selected Sensor artwork must have one exact Image owner"
                return root, choices, choice, artwork, images[0] if images else None
            def image_ready(image):
                expression = QQmlExpression(QQmlEngine.contextForObject(image), image, "status === Image.Ready")
                value = expression.evaluate()
                assert not expression.hasError(), expression.error().toString()
                return value[0] if isinstance(value, tuple) else value
            def admit_sensor(profile):
                return admit_sensor_view(controller, window, pane.workspace, profile, resolve_sensor, image_ready)
            for profile in ("pi", "pycab", "deck"):
                pane.workspace.setProperty("deckPane", profile == "deck")
                pane.workspace.setProperty("previewProfile", profile)
                pane.evaluate('window.changeScope("ACCESSORY",false); '
                              'window.activeAccessoryKey="irda:50";window.accessoryOperatingVisible=true')
                _root, choices, choice, artwork, _image = admit_sensor(profile)
                scroll_bar = visual_named(pane.workspace, "sensorSequenceScrollBar")
                assert_sensor_bounds(profile, artwork, choices, choice, scroll_bar)
                checkpoint = info_observation.checkpoint()
                pane.evaluate('window.openStateInfo("ACC",50,false,"SENSOR",true)')
                def resolve_info():
                    info = pane.workspace.findChild(QObject, "accessoryDeviceStateInfo")
                    if info is None:
                        return None
                    details = info.findChild(QObject, "stateInfoDetails")
                    return (info, details, details.childItems()[0]) if details is not None else None
                info, details, content = admit_info_view(info_observation, window, pane.workspace,
                    resolve_info, "ACC", 50, expected_record, after=checkpoint)
                current_info = resolve_info()
                assert current_info is not None and len(current_info) == 3 and all(
                    observed is current for observed, current in zip((info, details, content), current_info)
                ), "The measured Sensor Info graph must still be current before width or capture"
                assert info.isVisible()
                if profile == "deck":
                    assert_sensor_info_width(content, details)
                    window.grabWindow().save("/private/tmp/deck-sensor-info.png")
                pane.evaluate('window.closeStateInfo()')
            pane.workspace.setProperty("deckPane",True)
            admit_sensor("deck")
            def press(name, button=None):
                deck._router.handle(DeckAction(name,"left",1.0,"pressed",button))
                deck._router.handle(DeckAction(name,"left",0.0,"released",button))
            def selected():
                return next(value for value in range(10)
                            if visual_named(pane.workspace,"sensorSequence-"+str(value)).property("selected"))
            def open_sensor():
                pane.evaluate('window.activeAccessoryKey="irda:50";window.accessoryOperatingVisible=true')
                admit_sensor("deck")
                assert selected() == 5
            with patch.object(controller,"setSensorSequence") as write:
                for cancel, button in (("reset",2),("dpad_left",None)):
                    open_sensor()
                    press("dpad_down")
                    assert selected() == 6
                    press(cancel,button)
                    assert not pane.workspace.property("accessoryOperatingVisible")
                    assert not write.called, "Cancel must return without writing an option"
                    assert controller.operatingView("irda:50")["sequence"] == 5
                for confirm, button, steps, value in (
                    ("sequence_control",0,1,6),("dpad_right",None,2,7)
                ):
                    open_sensor()
                    for _ in range(steps):
                        press("dpad_down")
                    press(confirm,button)
                    assert not pane.workspace.property("accessoryOperatingVisible")
                    assert write.call_args.args == ("irda:50",value)
                assert write.call_count == 2
                open_sensor()
                press("dpad_up")
                assert selected() == 4
                press("reset",2)
                assert not pane.workspace.property("accessoryOperatingVisible")
                assert write.call_count == 2, "Cancel must never undo a previously applied request"
                open_sensor()
                press("bell",1)
                assert not pane.workspace.property("accessoryOperatingVisible")
                assert write.call_count == 2
            threads = []
            def send(request, **_kwargs):
                if isinstance(request,IrdaReq):
                    assert id(request) in selected_request_ids, "The packet must belong to the selected Sensor sender"
                    threads.append(get_ident())
                    assert request.tmcc_id == 50 and request.sequence.value == 6
                    started.set()
                    require_release(release, expired, 5)
            with patch.object(PdiReq,"send",send), patch.object(sender, "submit", recorder.submit):
                for confirm,button in (("sequence_control",0),("dpad_right",None)):
                    open_sensor()
                    started.clear(); release.clear(); expired.clear()
                    selected_request_ids.clear()
                    checkpoint = len(recorder.admitted)
                    press("dpad_down")
                    press(confirm,button)
                    assert not pane.workspace.property("accessoryOperatingVisible")
                    current = current_deliveries(recorder.admitted, checkpoint,
                        lambda request: isinstance(request, IrdaReq) and request.tmcc_id == 50
                        and request.sequence.value == 6)
                    wait_until(started.is_set)
                    assert not expired.is_set() and threads[-1] != get_ident()
                    assert not any(record.completed.is_set() for record in current)
                    assert not window.grabWindow().isNull()
                    assert not expired.is_set(), "Rendering must return before the selected barrier expires"
                    release.set()
                    finish_deliveries(current)
                    assert not expired.is_set(), "Watchdog expiry must never acknowledge controlled release"
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            release.set()
            for retire in (
                lambda: finish_deliveries(tuple(recorder.admitted)) if recorder is not None else None,
                lambda: info_observation.close() if info_observation is not None else None,
            ):
                try:
                    retire()
                except BaseException:
                    traceback.print_exc()
                    failures.append(True)
            if recorder is not None:
                recorder.admitted.clear()
            window.close()
            app.quit()
    when_native_ready(app, checks,
                      window_query=lambda: native_window(app, 'deck'),
                      on_failure=failures.append)
    return app
"""
    + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :]
)


@pytest.mark.qt_gui
def test_deck_sensor_artwork_info_and_apply_cancel_back_remain_responsive():
    result = subprocess.run(
        [sys.executable, "-c", SENSOR_CHILD],
        env=dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software"),
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr
