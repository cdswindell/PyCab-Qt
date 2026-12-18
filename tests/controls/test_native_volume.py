"""Exclusive volume capture preserves the Deck's other physical keys."""

from collections.abc import Iterable
from types import SimpleNamespace
from unittest.mock import Mock

# pytest is declared in tests/requirements.txt, outside the runtime dependencies.
# noinspection PyPackageRequirements
import pytest

from pytrain_ui.controls import native_volume
from pytrain_ui.controls.native_volume import VolumeKeyReader
from pytrain_ui.controls.steam_deck_input import ControlProfile, SteamDeckInputProvider

E = SimpleNamespace(EV_SYN=0, EV_KEY=1, EV_MSC=4, EV_FF=21, EV_REP=20, SYN_REPORT=0, SYN_DROPPED=3, MSC_SCAN=4)


def event(kind, code, value):
    return SimpleNamespace(type=kind, code=code, value=value)


class CaptureRig:
    """Feed real event sequences without opening host input devices."""

    def __init__(self, frames: Iterable[tuple[float, list[SimpleNamespace]]], *, fail_mirror=False, fail_grab=False):
        self.time = 10.0
        self.frames = iter(frames)
        self.forwarded = []
        self.operations = []
        self.keys = []
        self.device = Mock()
        self.device.path = "/dev/input/event9"
        # The physical evdev API uses this exact field name.
        # noinspection SpellCheckingInspection
        self.device.info.bustype = 0x11
        self.device.capabilities.return_value = {E.EV_KEY: [30, 42, 114, 115, 116]}
        self.device.active_keys.side_effect = lambda: self.keys
        self.device.read.side_effect = self.read
        self.device.grab.side_effect = self.grab
        self.device.ungrab.side_effect = lambda: self.operations.append("ungrab")
        self.device.close.side_effect = lambda: self.operations.append("source_close")
        self.mirror = Mock()
        self.mirror.write_event.side_effect = lambda value: self.forwarded.append((value.type, value.code, value.value))
        self.mirror.write.side_effect = lambda *value: self.forwarded.append(value)
        self.mirror.close.side_effect = lambda: self.operations.append("mirror_close")
        self.backend = SimpleNamespace(
            ecodes=E, InputDevice=Mock(return_value=self.device), list_devices=lambda: ["source"]
        )
        self.backend.UInput = Mock()
        self.backend.UInput.from_device.side_effect = self.create_mirror
        self.fail_mirror = fail_mirror
        self.fail_grab = fail_grab
        self.reader = VolumeKeyReader(backend=self.backend, clock=lambda: self.time, ready=self.ready)
        self.pending = []
        self.started = False
        self.impulses = []

    def create_mirror(self, *_args, **_kwargs):
        self.operations.append("create_mirror")
        if self.fail_mirror:
            raise PermissionError("virtual input access denied")
        return self.mirror

    def grab(self):
        self.operations.append("grab")
        if self.fail_grab:
            raise OSError("already grabbed")
        self.started = True

    def read(self):
        if not self.started:
            raise BlockingIOError()
        result, self.pending = self.pending, []
        return iter(result)

    def ready(self, *_args):
        frame = next(self.frames, None)
        if frame is None:
            self.impulses.extend(self.reader.drain())
            self.reader.stop()
            return [], [], []
        self.time, self.pending = frame
        return [self.device], [], []


def test_capture_suppresses_volume_but_preserves_scans_power_and_other_keys():
    rig = CaptureRig(
        [
            (10.0, [event(4, 4, 0xE030), event(1, 115, 1), event(0, 0, 0)]),
            (10.3, [event(1, 115, 2), event(1, 115, 0), event(1, 114, 1), event(1, 114, 0)]),
            (10.4, [event(4, 4, 0xE05E), event(1, 116, 1), event(0, 0, 0), event(1, 116, 0)]),
            (10.5, [event(1, 42, 1), event(1, 30, 1), event(1, 30, 2), event(1, 30, 0)]),
        ]
    )
    rig.reader.run()
    assert [item for item in rig.forwarded if item[0] == E.EV_KEY] == [
        (1, 116, 1),
        (1, 116, 0),
        (1, 42, 1),
        (1, 30, 1),
        (1, 30, 2),
        (1, 30, 0),
        (1, 42, 0),
    ]
    assert (4, 4, 0xE05E) in rig.forwarded
    assert (4, 4, 0xE030) not in rig.forwarded
    assert rig.operations[:2] == ["create_mirror", "grab"]
    assert rig.operations[-3:] == ["ungrab", "source_close", "mirror_close"]
    assert rig.backend.UInput.from_device.call_args.kwargs["filtered_types"] == (0, 21, 20)


# The pytest log-capture fixture has a fixed public name.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize("failure", ["fail_mirror", "fail_grab"])
def test_setup_failure_releases_resources_without_taking_over_the_keyboard(failure, caplog):
    rig = CaptureRig([], **{failure: True})
    # Stop retrying after the first failed attempt without suppressing cleanup.
    rig.device.close.side_effect = rig.reader.stop
    rig.reader.run()
    assert rig.device.close.called
    if failure == "fail_mirror":
        rig.device.grab.assert_not_called()
    else:
        rig.mirror.close.assert_called_once()
    assert "Native Deck volume keys" in caplog.text


def test_lost_events_reconcile_nonvolume_keys_and_release_them_on_exit():
    rig = CaptureRig(
        [
            (10.0, [event(1, 42, 1), event(0, 0, 0)]),
            (10.1, [event(0, 3, 0), event(1, 30, 1), event(0, 0, 0)]),
        ]
    )
    rig.reader.run()
    assert (1, 30, 1) not in rig.forwarded
    assert rig.forwarded.count((1, 42, 0)) == 1


def test_external_keyboards_and_virtual_devices_are_never_grabbed():
    rig = CaptureRig([])
    # The physical evdev API uses this exact field name.
    # noinspection SpellCheckingInspection
    rig.device.info.bustype = 3
    rig.device.close.side_effect = rig.reader.stop
    rig.reader.run()
    rig.device.grab.assert_not_called()
    rig.backend.UInput.from_device.assert_not_called()


def test_volume_impulses_are_rate_limited_and_expire_instead_of_replaying_later():
    rig = CaptureRig(
        [
            (10.0, [event(1, 115, 1)]),
            (10.05, [event(1, 115, 2)]),
            (10.25, [event(1, 115, 2)]),
            (10.3, [event(1, 115, 0), event(1, 115, 1)]),
        ]
    )
    rig.reader.run()
    assert rig.impulses == [115, 115, 115]
    assert rig.reader.drain() == []


def test_stale_volume_events_are_discarded_before_dispatch():
    rig = CaptureRig([(10.0, [event(1, 115, 1)]), (11.0, [])])
    rig.reader.run()
    assert rig.impulses == []


def test_off_deck_start_never_imports_evdev_or_opens_input(monkeypatch):
    monkeypatch.setattr(native_volume, "is_deck_hardware", lambda: False)
    rig = CaptureRig([])
    rig.reader.start()
    rig.backend.InputDevice.assert_not_called()
    rig.reader.stop()


# Inject the reader without starting SDL or accessing physical input.
# noinspection PyProtectedMember
def test_provider_drains_native_keys_as_focused_actions_without_gamepad_bindings():
    reader = Mock()
    reader.drain.return_value = [115, 114]
    pygame = SimpleNamespace(event=SimpleNamespace(get=lambda: []))
    provider = SteamDeckInputProvider(ControlProfile.load(), pygame_module=pygame)
    provider._volume_reader = reader
    actions = provider.poll()
    assert [(a.name, a.target, a.native_key, a.button) for a in actions] == [
        ("volume_up", "focused", 115, None),
        ("volume_down", "focused", 114, None),
    ]
    provider.stop()
    reader.stop.assert_called_once()


# The pytest log-capture fixture has a fixed public name.
# noinspection SpellCheckingInspection
def test_virtual_input_library_errors_leave_the_physical_keyboard_available(caplog):
    rig = CaptureRig([])
    rig.backend.UInput.from_device.side_effect = RuntimeError("virtual input setup rejected")
    rig.device.close.side_effect = rig.reader.stop
    rig.reader.run()
    rig.device.grab.assert_not_called()
    rig.device.close.assert_called_once()
    assert "virtual input setup rejected" in caplog.text


# The pytest log-capture fixture has a fixed public name.
# noinspection SpellCheckingInspection
def test_forwarding_backpressure_releases_capture_instead_of_losing_other_keys(caplog):
    rig = CaptureRig([(10.0, [event(1, 30, 1), event(0, 0, 0)])])
    rig.mirror.write_event.side_effect = BlockingIOError("virtual keyboard full")
    rig.device.close.side_effect = rig.reader.stop
    rig.reader.run()
    rig.device.ungrab.assert_called_once()
    rig.device.close.assert_called_once()
    rig.mirror.close.assert_called_once()
    assert "virtual keyboard full" in caplog.text
