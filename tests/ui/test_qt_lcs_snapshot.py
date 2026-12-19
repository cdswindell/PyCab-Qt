#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""LCS settings and address maps remain usable while live component capture waits."""

from threading import Event, Thread, get_ident
from types import SimpleNamespace
from unittest.mock import Mock

from typing import Any, cast

# Test dependencies are declared separately in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QCoreApplication, QEvent

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.pdi.bpc2_req import Bpc2Req
from pytrain.pdi.constants import Bpc2Action, PdiCommand
from pytrain.pdi.pdi_device import PdiDevice
from pytrain.pdi.pdi_state_store import PdiStateStore
from pytrain.pdi.pdi_listener import PdiDispatcher
from pytrain.protocol.constants import CommandScope
from pytrain_ui.qt import lcs_snapshot as module
from pytrain_ui.qt.lcs_controller import LcsConfigController
from tests.ui.test_qt_record_transactions import records as records
from tests.ui.snapshot_read_receipts import SnapshotReadReceipts
from tests.ui.worker_return_receipts import cleanup_owned
from tests.ui.sender_queue_receipts import ExplicitReleaseGate


@pytest.fixture
def configurator(records, monkeypatch):
    app, states = records
    packet = Bpc2Req(8, PdiCommand.BPC2_RX, Bpc2Action.CONFIG, mode=2, restore=False)
    packets = [Bpc2Req(packet.as_bytes)]
    monkeypatch.setattr(ComponentStateStore, "is_built", lambda: True)
    monkeypatch.setattr(PdiStateStore, "is_built", lambda: True)
    monkeypatch.setattr(
        PdiStateStore, "get", lambda: SimpleNamespace(keys=lambda: [PdiDevice.BPC2], get_all=lambda _key: packets)
    )
    sender = Mock()
    controller = cast(Any, LcsConfigController(command_sender=sender, background_refresh=True))
    controller.selectConfiguredModule("bpc2", 8, "ACC")
    yield app, states, controller, sender, packets
    controller.close()
    app.processEvents()


# Observe the actual original address-loader submission and application seams.
# noinspection PyProtectedMember
@pytest.fixture
def address_reads(configurator):
    app, _states, controller, _sender, _packets = configurator
    loader = controller._address_loader
    assert loader is not None and not loader._pending
    original_read, original_submit = loader._read, loader._submit
    reads = SnapshotReadReceipts(original_read, original_submit, loader._closed)
    loader._read, loader._submit = reads.read, reads.submit
    loader.ready.connect(reads.published)
    try:
        yield reads, loader
    finally:

        def returned():
            reads.wait_returned(reads.requests, timeout=2)

        def restore():
            loader._read, loader._submit = original_read, original_submit

        def disconnect():
            assert loader.ready.disconnect(reads.published) is not False

        cleanup_owned(returned, restore, disconnect)


# Verify the actual post-action capture, publication and current owner assignment.
# noinspection PyProtectedMember
def address_publication(_app, controller, observer, action):
    reads, loader = observer
    checkpoint = len(reads.requests)
    action()

    # Observe the actual selected loader and its current controller assignment.
    # noinspection PyProtectedMember
    def current():
        if loader._pending or loader._dirty or loader._timer.isActive():
            return False
        return any(
            reads.worker_returned(request)
            and reads.worker_complete(request)
            and reads.delivered(request)
            and controller._address_snapshot is request.result
            for request in reads.requests[checkpoint:]
        )

    reads.settle(loader, timeout=2)
    assert current(), "The originating address capture must be applied to its current controller"


@pytest.mark.parametrize("close_pending", [False, True])
def test_lcs_queries_edits_configure_and_close_do_not_wait_on_live_component(
    configurator, monkeypatch, close_pending, address_reads
):
    app, states, controller, sender, _packets = configurator
    state = states[CommandScope.ACC][8]
    held, entered, finished = Event(), Event(), Event()
    release = ExplicitReleaseGate()
    capture = module.detached_state
    threads = []
    owner = get_ident()
    changed = Mock()

    def read(value, copies=None):
        if value is state:
            entered.set()
            threads.append(get_ident())
        result = capture(value, copies)
        if value is state:
            finished.set()
        return result

    def hold():
        with state.synchronizer:
            held.set()
            assert release.wait(3)

    monkeypatch.setitem(vars(module), "detached_state", read)
    holder = Thread(target=hold)
    holder.start()
    try:
        assert held.wait(1)
        for _ in range(1000):
            controller.refreshModules()
        reads, loader = address_reads
        assert loader._timer.isActive()
        loader._timer.stop()
        loader._timer.timeout.emit()
        assert entered.wait(2)
        # No configurator property should consult the live stores after capture.
        original = ComponentStateStore.get

        def checked_store():
            assert get_ident() != owner
            return original()

        monkeypatch.setattr(ComponentStateStore, "get", checked_store)
        assert controller.property("modules")[0]["module"] == "BPC2"
        assert controller.property("assignments") and controller.property("conflicts") == []
        assert controller.property("currentConfiguration")
        controller.setOptionChecked("restore", True)
        assert next(option for option in controller.property("options") if option["key"] == "restore")["checked"]
        if close_pending:
            controller.close()
            controller.changed.connect(changed)
        else:
            # Configure uses the displayed draft without waiting for discovery.
            assert controller.configure() == ""
            sender.submit.assert_called_once()
        assert not finished.is_set()
        release.set()
        assert finished.wait(2)
        reads, loader = address_reads
        selected = reads.requests[-1]
        reads.wait_returned((selected,), timeout=2)
        QCoreApplication.sendPostedEvents(loader, QEvent.Type.MetaCall)
        if close_pending:
            reads.assert_discarded(selected)
            changed.assert_not_called()
        else:
            assert next(option for option in controller.property("options") if option["key"] == "restore")["checked"]
        assert threads and all(thread != owner for thread in threads)
        assert len(threads) <= 2
    finally:

        def holder_returned():
            holder.join(1)
            assert not holder.is_alive()
            assert not release.expired, "The fixture's held-state watchdog must not count as an intended release"

        cleanup_owned(release.set, holder_returned)


def test_reported_refresh_does_not_replace_a_touched_option(configurator, address_reads):
    app, _states, controller, _sender, packets = configurator
    controller.setOptionChecked("restore", True)
    packet = Bpc2Req(8, PdiCommand.BPC2_RX, Bpc2Action.CONFIG, mode=2, restore=False)
    packets[0] = Bpc2Req(packet.as_bytes)
    completed = Event()
    # Observe the reader boundary even when identical reported data emits no change.
    # noinspection PyProtectedMember
    controller._address_loader.ready.connect(lambda _snapshot: completed.set())
    address_publication(app, controller, address_reads, controller.refreshModules)
    assert completed.is_set()
    assert controller.property("modeKey") == "acc_8"
    assert next(option for option in controller.property("options") if option["key"] == "restore")["checked"]


def test_cached_config_packet_is_detached_from_later_live_packet_mutation(configurator, address_reads):
    app, _states, controller, _sender, packets = configurator
    completed = Event()
    # Observe both initial seeding and the later metadata capture explicitly.
    # noinspection PyProtectedMember
    loader = controller._address_loader
    assert loader is not None
    loader.ready.connect(lambda _snapshot: completed.set())
    address_publication(app, controller, address_reads, controller.refreshModules)
    assert completed.is_set()
    completed.clear()
    before = controller.property("currentConfiguration")
    # Mutate the live packet; the shown capture owns its previous mode value.
    vars(packets[0])["_mode"] = 3
    vars(packets[0])["_restore"] = True
    assert controller.property("currentConfiguration") == before
    address_publication(app, controller, address_reads, controller.refreshModules)
    assert completed.is_set()
    assert controller.property("currentConfiguration") != before
    # Fresh reported metadata does not silently change the displayed draft mode.
    assert controller.property("modeKey") == "acc_8"


def test_close_does_not_wait_for_readback_subscription_cleanup(configurator, monkeypatch):
    app, _states, controller, sender, _packets = configurator
    entered, finished = Event(), Event()
    release = ExplicitReleaseGate()
    owner = get_ident()
    threads = []

    def unsubscribe(*_args, **_kwargs):
        threads.append(get_ident())
        entered.set()
        try:
            assert release.wait(2)
        finally:
            finished.set()

    from pytrain_ui.qt import retirement as retirement_module
    from pytrain_ui.qt import lcs_controller as lcs_module

    workers = []
    original_thread = retirement_module.Thread

    def observed_thread(*args, **kwargs):
        worker = original_thread(*args, **kwargs)
        workers.append(worker)
        return worker

    # Replace the real runtime-owned callback at this deliberate test seam.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(retirement_module, "Thread", observed_thread)
    # Replace the real runtime-owned callback at this deliberate test seam.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(lcs_module, "retirements", retirement_module.RetirementWorkers())
    dispatcher = Mock()
    dispatcher.unsubscribe.side_effect = unsubscribe
    monkeypatch.setattr(PdiDispatcher, "is_built", lambda: True)
    monkeypatch.setattr(PdiDispatcher, "get", lambda: dispatcher)
    assert controller.configure() == ""
    try:
        controller.close()
        sender.close.assert_called_once()
        assert entered.wait(2)
        assert not finished.is_set()
        assert threads and all(thread != owner for thread in threads)
    finally:

        def returned():
            assert finished.wait(2)
            assert workers
            for worker in workers:
                worker.join(1)
                assert not worker.is_alive(), "The original subscription retirement must fully return"
            assert not release.expired, "The subscription watchdog is not an intended fixture release"

        cleanup_owned(release.set, returned)


def test_close_continues_remaining_resources_after_ordinary_cleanup_failure(configurator, monkeypatch):
    _app, _states, controller, sender, _packets = configurator
    # Inject an ordinary resource failure at the owned cleanup boundary.
    # noinspection PyProtectedMember
    assets = controller._assets
    original = assets.close
    failed = Mock(side_effect=RuntimeError("asset cleanup failed"))
    # noinspection PyProtectedMember
    # Replace the real runtime-owned callback at this deliberate test seam.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(assets, "close", failed)
    controller.close()
    failed.assert_called_once()
    sender.close.assert_called_once()
    # Restore the resource and exercise the explicit retry without gating exit.
    # noinspection PyProtectedMember
    # Replace the real runtime-owned callback at this deliberate test seam.
    # noinspection PyUnresolvedReferences
    monkeypatch.setattr(assets, "close", original)
    controller.close()
    assert sender.close.call_count == 2


@pytest.mark.parametrize("address, port", [(8, 1), (10, 3)])
def test_lcs_roster_port_resolves_primary_module_from_snapshot(configurator, monkeypatch, address, port, address_reads):
    app, _states, controller, sender, _packets = configurator
    address_publication(app, controller, address_reads, lambda: None)
    assert controller.modules
    owner = get_ident()
    original = ComponentStateStore.get

    def checked_store():
        assert get_ident() != owner, "Roster module lookup must use its captured map on the GUI thread"
        return original()

    monkeypatch.setattr(ComponentStateStore, "get", checked_store)
    target = controller.modulesForAddress(address, "ACC")
    assert target == [
        {"deviceKey": "bpc2", "module": "BPC2", "tmccId": 8, "scope": "ACC", "port": port, "selectedId": address}
    ]
    assert controller.modulesForAddress(address, "SWITCH") == []
    assert controller.modulesForAddress(address, "invalid") == []
    sender.assert_not_called()


@pytest.mark.parametrize("edit_before_discovery", [False, True])
def test_late_initial_configuration_populates_only_untouched_options(
    configurator, edit_before_discovery, address_reads
):
    app, _states, controller, _sender, packets = configurator
    packets.clear()
    address_publication(app, controller, address_reads, lambda: controller.selectConfiguredModule("bpc2", 60, "ACC"))
    assert not controller.modules
    loaded = Mock()
    controller.initialConfigurationLoaded.connect(loaded)
    if edit_before_discovery:
        controller.setOptionChecked("restore", False)
    packet = Bpc2Req(60, PdiCommand.BPC2_RX, Bpc2Action.CONFIG, mode=2, restore=True)
    packets.append(Bpc2Req(packet.as_bytes))
    address_publication(app, controller, address_reads, controller.refreshModules)
    assert "Restore last relay settings on power-up: On" in controller.currentConfiguration
    assert controller.modeKey == "acc_8"
    restore = next(option for option in controller.options if option["key"] == "restore")
    assert restore["checked"] is not edit_before_discovery
    assert loaded.call_count == (0 if edit_before_discovery else 1)
    address_publication(app, controller, address_reads, controller.refreshModules)
    assert loaded.call_count == (0 if edit_before_discovery else 1), "Initial values must be accepted only once"


@pytest.mark.parametrize("fault", ["old", "held", "unpublished", "wrong_owner", "dirty", "pending", "timer", None])
def test_address_capture_admission_rejects_unfinished_or_unapplied_source(fault):
    result = object()
    record = SimpleNamespace(result=result)
    requests = [record] if fault == "old" else []
    reads = SimpleNamespace(
        requests=requests,
        worker_returned=lambda _request: fault != "held",
        worker_complete=lambda _request: True,
        delivered=lambda _request: fault != "unpublished",
        settle=lambda _loader, **_kwargs: None,
    )
    loader = SimpleNamespace(
        _dirty=fault == "dirty", _pending=fault == "pending", _timer=SimpleNamespace(isActive=lambda: fault == "timer")
    )
    controller = SimpleNamespace(_address_snapshot=object() if fault == "wrong_owner" else result)

    def action():
        if fault != "old":
            requests.append(record)

    if fault is None:
        address_publication(None, controller, (reads, loader), action)
    else:
        with pytest.raises(AssertionError):
            address_publication(None, controller, (reads, loader), action)
