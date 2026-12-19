#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Source-bound automatic catalog publication receipts, without forced refresh."""

from time import monotonic, sleep
from collections.abc import Callable

from tests.ui.snapshot_read_receipts import SnapshotReadReceipts
from tests.ui.worker_return_receipts import cleanup_owned


# Compare the actual controller-owned captured snapshot, not a wanted display value.
# noinspection PyProtectedMember
def applied_catalog(controller, result):
    if hasattr(controller, "_read_snapshot"):
        return controller._read_snapshot is result
    if not isinstance(result, tuple) or len(result) != 4:
        return False
    return result == (controller.engines, controller.trains, controller.typeFilters, controller.operatingStates)


# The test observes the original loader callbacks and their real owner fields.
# noinspection PyProtectedMember
class NativeCatalogReads:
    def __init__(self, catalog=None, switches=None, routes=None, *, owners=None, loader_for=None, applied=None):
        self.owners = (
            dict(owners)
            if owners is not None
            else {
                "ENGINE": (catalog,),
                "TRAIN": (catalog,),
                "SWITCH": (switches, routes),
                "ROUTE": (switches, routes),
            }
        )
        self._applied = applied or applied_catalog
        resolve_loader = loader_for or self._default_loader
        controllers = list(dict.fromkeys(owner for group in self.owners.values() for owner in group))
        assert controllers and all(owner is not None for owner in controllers)
        self.records = {}
        self.pending = {}
        self.restores = []
        try:
            loaders = [resolve_loader(controller) for controller in controllers]
            assert all(loader is not None for loader in loaders)
            self._wait(
                lambda: all(
                    not loader._pending and not loader._dirty and not loader._timer.isActive() for loader in loaders
                )
            )
            for controller, loader in zip(controllers, loaders, strict=True):
                original_read, original_submit = loader._read, loader._submit
                reads = SnapshotReadReceipts(original_read, original_submit, loader._closed)
                loader._read, loader._submit = reads.read, reads.submit
                self.restores.append(
                    lambda owner=loader, read=original_read, submit=original_submit: self._restore(owner, read, submit)
                )
                loader.ready.connect(reads.published)
                self.restores.append(lambda owner=loader, observer=reads: self._disconnect(owner, observer))
                self.records[controller] = (loader, reads)
        except BaseException:
            self.close()
            raise

    @staticmethod
    def _disconnect(loader, observer):
        assert loader.ready.disconnect(observer.published) is not False, (
            "The originating snapshot observer did not disconnect"
        )

    @staticmethod
    def _default_loader(controller):
        return controller._loader

    @staticmethod
    def _restore(loader, read, submit):
        loader._read, loader._submit = read, submit

    @staticmethod
    def _wait(predicate: Callable[[], bool], *, timeout: float = 2):
        from PySide6.QtCore import QCoreApplication

        deadline = monotonic() + timeout
        while not predicate() and monotonic() < deadline:
            QCoreApplication.processEvents()
            sleep(0.002)
        assert predicate(), "The originating automatic snapshot publication did not finish"

    def arm(self, scope, address):
        for controller in self.owners.get(scope.name, ()):
            _loader, reads = self.records[controller]
            self.pending[controller] = {
                "scope": scope,
                "address": address,
                "checkpoint": len(reads.requests),
                "applied": False,
            }

    def current(self, controller, checkpoint):
        loader, reads = self.records[controller]
        if loader._pending or loader._dirty or loader._timer.isActive():
            return False
        return any(
            reads.worker_returned(request)
            and reads.delivered(request)
            and reads.worker_complete(request)
            and self._applied(controller, request.result)
            for request in reads.requests[checkpoint:]
        )

    def invalidated(self, controller, changes):
        selected = self.pending.get(controller)
        if selected is None:
            return
        assert isinstance(selected, dict)
        if any(change.scope == selected["scope"] and change.address == selected["address"] for change in changes):
            _loader, reads = self.records[controller]
            selected["checkpoint"] = len(reads.requests)
            selected["applied"] = True

    def settle(self):
        from PySide6.QtCore import QCoreApplication, QEvent

        selected = tuple(self.pending.items())
        deadline = monotonic() + 2
        QCoreApplication.sendPostedEvents(None, QEvent.Type.MetaCall)
        self._wait(
            lambda: all(selected_record["applied"] for _owner, selected_record in selected),
            timeout=max(0, deadline - monotonic()),
        )
        for controller, record in selected:
            assert record["applied"], "The originating invalidation did not reach its owner"
            loader, reads = self.records[controller]
            reads.settle(loader, timeout=max(0, deadline - monotonic()))
            assert self.current(controller, record["checkpoint"]), (
                "The originating automatic snapshot publication did not finish"
            )
        self.pending.clear()

    def close(self):
        operations, self.restores = self.restores, []
        cleanup_owned(*reversed(operations))
