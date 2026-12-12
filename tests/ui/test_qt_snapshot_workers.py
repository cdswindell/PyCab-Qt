"""Snapshot capture reuses workers without sharing blocked reads or Qt ownership."""

import logging
from threading import Event, current_thread, get_ident
from types import SimpleNamespace

import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QEvent, QObject
from shiboken6 import isValid

from pytrain_ui.qt import snapshot_loader as module
from pytrain_ui.qt.snapshot_loader import SnapshotLoader
from tests.ui.native_deck_support import wait_until


@pytest.fixture
def snapshots():
    application = QCoreApplication.instance() or QCoreApplication([])
    parent = QObject(application)
    loaders, threads = [], []

    def create(read, **kwargs):
        def capture():
            threads.append(current_thread())
            return read()

        loader = SnapshotLoader(capture, parent, **kwargs)
        loaders.append(loader)
        return loader

    yield SimpleNamespace(application=application, parent=parent, create=create, threads=threads)
    for owned_loader in loaders:
        if isValid(owned_loader):
            owned_loader.close()
    if isValid(parent):
        parent.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    for worker in set(threads):
        worker.join(1)
    application.processEvents()
    assert all(not worker.is_alive() for worker in threads)


def test_default_captures_reuse_the_same_worker_and_publish_on_qt(snapshots):
    reads, values = [], []
    owner_thread = get_ident()

    def read():
        reads.append(get_ident())
        return len(reads)

    loader = snapshots.create(read)
    loader.ready.connect(lambda value: values.append((value, get_ident())))
    for count in range(1, 5):
        loader.refresh()
        wait_until(lambda: len(values) == count)
    assert values == [(count, owner_thread) for count in range(1, 5)]
    assert all(thread != owner_thread for thread in reads)
    # Thread identifiers can be reused after exit; require the actual same daemon.
    assert all(worker is snapshots.threads[0] for worker in snapshots.threads)
    assert snapshots.threads[0].daemon and snapshots.threads[0].is_alive()


@pytest.mark.parametrize("publish_intermediate", [False, True])
def test_default_reader_coalesces_a_blocked_burst_and_preserves_publication_policy(snapshots, publish_intermediate):
    entered, release = Event(), Event()
    reads, values = [], []

    def read():
        reads.append(len(reads) + 1)
        if len(reads) == 1:
            entered.set()
            assert release.wait(3)
        return len(reads)

    loader = snapshots.create(read, publish_intermediate=publish_intermediate)
    loader.ready.connect(values.append)
    try:
        loader.refresh()
        wait_until(entered.is_set)
        for _ in range(1000):
            loader.refresh()
        snapshots.application.processEvents()
        assert reads == [1] and not values
        release.set()
        wait_until(lambda: values and values[-1] == 2)
        assert reads == [1, 2]
        assert values == ([1, 2] if publish_intermediate else [2])
        assert snapshots.threads[0] is snapshots.threads[1]
    finally:
        release.set()


def test_a_blocked_reader_does_not_starve_an_independent_loader(snapshots):
    entered, release = Event(), Event()
    first_values, second_values = [], []

    def blocked():
        entered.set()
        assert release.wait(3)
        return "first"

    first = snapshots.create(blocked)
    second = snapshots.create(lambda: "second")
    first.ready.connect(first_values.append)
    second.ready.connect(second_values.append)
    try:
        first.refresh()
        wait_until(entered.is_set)
        second.refresh()
        wait_until(lambda: second_values == ["second"])
        assert not release.is_set() and not first_values
        assert snapshots.threads[0] is not snapshots.threads[1]
        release.set()
        wait_until(lambda: first_values == ["first"])
    finally:
        release.set()


def test_close_does_not_wait_for_a_blocked_capture_or_publish_its_late_result(snapshots):
    entered, release, finished = Event(), Event(), Event()
    values = []

    def read():
        entered.set()
        try:
            assert release.wait(3)
            return "late"
        finally:
            finished.set()

    loader = snapshots.create(read)
    loader.ready.connect(values.append)
    try:
        loader.refresh()
        wait_until(entered.is_set)
        loader.close()
        assert not finished.is_set() and not release.is_set()
        loader.refresh()
        release.set()
        wait_until(finished.is_set)
        snapshots.threads[0].join(1)
        snapshots.application.processEvents()
        assert not values and len(snapshots.threads) == 1
    finally:
        release.set()


def test_parent_deletion_never_makes_the_reader_emit_through_a_deleted_qt_object(snapshots, caplog):
    caplog.set_level(logging.DEBUG, logger="pytrain_ui.qt.snapshot_loader")
    entered, release, finished = Event(), Event(), Event()
    values = []

    def read():
        entered.set()
        try:
            assert release.wait(3)
            return "late"
        finally:
            finished.set()

    loader = snapshots.create(read)
    loader.ready.connect(values.append)
    try:
        loader.refresh()
        wait_until(entered.is_set)
        snapshots.parent.deleteLater()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        assert not isValid(loader) and not finished.is_set()
        release.set()
        wait_until(finished.is_set)
        snapshots.threads[0].join(1)
        snapshots.application.processEvents()
        assert not values
        assert "Discarding snapshot after Qt shutdown" not in caplog.text
    finally:
        release.set()


def test_default_reader_reports_an_error_once_and_recovers_on_its_existing_worker(snapshots, caplog):
    reads, values = [], []

    def read():
        reads.append(True)
        if len(reads) == 1:
            raise OSError("controlled snapshot failure")
        return "recovered"

    loader = snapshots.create(read)
    loader.ready.connect(values.append)
    loader.refresh()
    wait_until(lambda: "controlled snapshot failure" in caplog.text)
    assert not values and caplog.text.count("controlled snapshot failure") == 1
    loader.refresh()
    wait_until(lambda: values == ["recovered"])
    assert snapshots.threads[0] is snapshots.threads[1]


def test_a_failed_worker_start_can_be_retried_without_publishing_or_losing_ownership(snapshots, monkeypatch, caplog):
    values, closed = [], []
    actual_tasks = module.BackgroundTasks
    loader = snapshots.create(lambda: "recovered")
    loader.ready.connect(values.append)

    class FailedTasks(QObject):
        def submit(self, _work, _completed):
            raise RuntimeError("controlled worker startup failure")

        @staticmethod
        def close():
            closed.append(True)

    attempts = []

    def tasks(parent):
        if parent is loader:
            attempts.append(True)
            if len(attempts) == 1:
                return FailedTasks(parent)
        return actual_tasks(parent)

    monkeypatch.setattr(module, "BackgroundTasks", tasks)
    loader.refresh()
    wait_until(lambda: "controlled worker startup failure" in caplog.text)
    assert closed == [True] and not values and not snapshots.threads
    loader.refresh()
    wait_until(lambda: values == ["recovered"])
    assert attempts == [True, True] and len(snapshots.threads) == 1
