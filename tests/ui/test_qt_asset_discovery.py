#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Asset discovery and metadata/stat work never run from live Qt getters."""

from pathlib import Path
from threading import Event, get_ident
from unittest.mock import Mock

# Test dependencies are declared separately in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest
from typing import Any

from tests.ui.native_deck_support import run_native_program

pytest.importorskip("PySide6")
from PySide6.QtCore import QCoreApplication, QEvent, QTimer, Qt

from pytrain_ui.qt import artwork as module
from pytrain_ui.qt.artwork import ArtworkLoader
from pytrain_ui.qt.asset_cache import AssetCache
from tests.ui.worker_return_receipts import cleanup_owned, TaskResultReceipt
from tests.ui.test_qt_command_sender import held_gate as held_gate, sender_thread_returned


def publish_ready(application, cache):
    """Deliver the real coalescing timer only after completion scheduled it."""
    assert cache.thread() == application.thread()
    timer = next(timer for timer in cache.findChildren(QTimer) if timer.interval() == 16)
    assert timer.isSingleShot() and timer.isActive()
    timer.stop()
    timer.timeout.emit()


@pytest.fixture
def application():
    return QCoreApplication.instance() or QCoreApplication([])


def test_asset_requests_share_work_and_coalesce_ready_notifications(application):
    jobs, results = [], []
    cache = AssetCache(submit=lambda work, completed: jobs.append((work, completed)))
    cache.ready.connect(results.append)
    first, second = Mock(return_value="one"), Mock(return_value="two")
    try:
        for _ in range(1000):
            assert cache.request("first", first, "loading") == "loading"
        assert len(jobs) == 1
        assert cache.request("second", second) is None
        for queued_read, done in jobs:
            done(queued_read(), None)
        assert cache.request("first", first) == "one"
        assert cache.request("second", second) == "two"
        publish_ready(application, cache)
        assert len(results) == 1
        assert set(results[0]) == {"first", "second"}
        first.assert_called_once()
        second.assert_called_once()
    finally:
        cache.close()


def test_invalidated_asset_results_and_failures_cannot_replace_new_revision(application):
    jobs, results = [], []
    cache = AssetCache(submit=lambda work, completed: jobs.append((work, completed)))
    cache.ready.connect(results.append)
    try:
        cache.request("asset", lambda: "old")
        cache.invalidate()
        cache.request("asset", lambda: "new")
        old_work, old_done = jobs[0]
        new_work, new_done = jobs[1]
        old_done(old_work(), None)
        assert not results
        new_done(new_work(), None)
        publish_ready(application, cache)
        assert bool(results)
        assert cache.request("asset", lambda: pytest.fail("Repeated lookup")) == "new"
        cache.invalidate()
        cache.request("asset", lambda: None, "placeholder")
        jobs[-1][1](None, OSError("unavailable"))
        assert cache.request("asset", lambda: pytest.fail("Error must remain cached until refresh")) == "placeholder"
    finally:
        cache.close()


def test_blocked_file_lookup_leaves_qt_free_and_close_does_not_join(application, tmp_path, held_gate):
    entered, release, done = Event(), held_gate(), Event()
    receipt = None
    calls = []
    cache = AssetCache()

    def resolve(filename):
        calls.append((filename, get_ident()))
        entered.set()
        assert release.wait(2)
        done.set()
        return tmp_path / filename

    try:
        assert cache.image("button.png", resolver=resolve) == ""
        receipt = TaskResultReceipt(cache._tasks)
        assert entered.wait(1)
        for _ in range(100):
            assert cache.image("button.png", resolver=resolve) == ""
        application.processEvents()
        cache.close()
        assert not done.is_set()
        release.set()
        assert done.wait(2)
        sender_thread_returned(cache._tasks._worker)
        receipt.deliver(timeout=2)
        assert calls == [("button.png", calls[0][1])] and calls[0][1] != get_ident()
    finally:

        def retired():
            if cache._tasks._worker is not None:
                sender_thread_returned(cache._tasks._worker)
            if receipt is not None:
                receipt.deliver(timeout=2)

        # Conditional cleanup is invoked for its side effect; no return value is consumed.
        # noinspection PyNoneFunctionAssignment
        cleanup_owned(release.set, cache.close, retired, lambda: receipt.restore() if receipt is not None else None)


@pytest.mark.parametrize("boundary", ["resolve", "stat"])
def test_artwork_request_and_cached_result_never_probe_files_on_qt(
    application, monkeypatch, tmp_path, boundary, held_gate
):
    source = str(tmp_path / "artwork.png")
    owner = get_ident()
    entered, release, prepared = Event(), held_gate(), Event()
    calls, completed = [], []
    original = getattr(Path, boundary)

    def probe(path, *args, **kwargs):
        if str(path) != source:
            return original(path, *args, **kwargs)
        assert get_ident() != owner, "Filesystem probe ran on Qt"
        calls.append(str(path))
        entered.set()
        assert release.wait(2)
        return original(path, *args, **kwargs)

    def prepare(path):
        # Exercise the actual resolver/stat boundary from image preparation.
        candidate = Path(path)
        if boundary == "resolve":
            candidate.resolve()
        else:
            candidate.stat()
        prepared.set()
        return "prepared.png"

    Path(source).touch()
    monkeypatch.setattr(Path, boundary, probe)
    monkeypatch.setattr(module, "cached_artwork", prepare)
    loader = ArtworkLoader()
    published = Event()
    loader.prepared.connect(lambda *_args: published.set(), Qt.ConnectionType.DirectConnection)
    loader.artworkReady.connect(completed.append)
    try:
        assert loader.request(source) == source
        assert entered.wait(1)
        assert loader.request(source) == source and len(calls) == 1
        application.processEvents()
        release.set()
        assert published.wait(2), "The actual artwork producer did not publish its result"
        QCoreApplication.sendPostedEvents(loader, QEvent.Type.MetaCall)
        assert bool(completed)
        assert prepared.is_set() and completed == [source]
        assert loader.request(source) == "prepared.png"
        assert len(calls) == 1, "Cached getters must not stat the prepared image"
    finally:

        def retired():
            if loader._worker is not None:
                sender_thread_returned(loader._worker)

        cleanup_owned(release.set, loader.close, retired)


# Real Deck navigation/repainting during blocked source discovery, JSON, and stat.
# noinspection SpellCheckingInspection
ASSET_CHILD = r"""
from pathlib import Path
from tempfile import mkdtemp
from shutil import rmtree
from contextlib import nullcontext
from threading import local
from PySide6.QtCore import QCoreApplication,QEvent,QObject,Signal
from threading import Event, get_ident, current_thread
from tests.ui.sender_queue_receipts import ExplicitReleaseGate
from tests.ui.test_qt_command_sender import sender_thread_returned
from tests.ui.worker_return_receipts import cleanup_owned
from tests.ui.native_snapshot_steps import SnapshotScenario, SnapshotStep
from types import SimpleNamespace
from PySide6.QtQml import QQmlEngine
from PySide6.QtGui import QImage
from pytrain.protocol.constants import EngineType
from pytrain_ui.qt import cab_controller as cab_module
from pytrain_ui.qt import artwork as artwork_module
applications=[]
asset_workers=[]
asset_owners=[]
asset_gates=[]
asset_patches=[]
asset_directory=Path(mkdtemp(prefix="pycab-asset-io-")).resolve()
asset_origin=local()
def own_patch(patcher):
    asset_patches.append(patcher)
    return patcher.start()
def retire_asset_test():
    import sys
    returned_ok=[False]
    def returned():
        selected=list(asset_workers)
        for owner in asset_owners:
            for worker in (owner._assets._tasks._worker,owner._artwork_loader._worker):
                if worker is not None and not any(worker is old for old in selected): selected.append(worker)
        confirmed=set()
        def join(worker):
            sender_thread_returned(worker)
            confirmed.add(id(worker))
        try:
            cleanup_owned(*(lambda worker=worker: join(worker) for worker in selected))
        finally:
            # An active body failure may retain a secondary join error as a note.
            # Confirm real retirement independently before releasing worker-owned IO.
            returned_ok[0]=(len(confirmed)==len(selected) and all(not worker.is_alive() for worker in selected))
    def discard():
        if not returned_ok[0]: return
        assert asset_owners and asset_workers, "The current asset work must actually be admitted"
        for owner in asset_owners:
            assert owner._assets._tasks._state.closed.is_set() and owner._artwork_loader._closed
        pump=getattr(QCoreApplication.instance(),"_pycab_completion_pump",None)
        if pump is not None: pump.drain()
        for owner in asset_owners:
            assert not owner._assets._tasks._jobs
            QCoreApplication.sendPostedEvents(owner._artwork_loader,QEvent.Type.MetaCall)
        assert all(not gate.expired for gate in asset_gates)
    def release_io():
        if returned_ok[0]:
            cleanup_owned(*(patcher.stop for patcher in reversed(asset_patches)),lambda:rmtree(asset_directory))
        else:
            # Keep the plain global owners until child exit; never tear down a live worker's inputs.
            print("ASSET_IO_RETAINED_FOR_LIVE_WORKER",str(asset_directory),flush=True)
    cleanup_owned(returned,discard,release_io)
    if returned_ok[0] and sys.exception() is None: print("ASSET_WORKERS_RETURNED",flush=True)

class AssetCalls(QObject):
    entered = Signal()

def factory(argv):
    app=QGuiApplication(argv)
    applications.append(app)
    entered,release,finished=Event(),ExplicitReleaseGate(),Event()
    asset_gates.append(release)
    progress = AssetCalls(app)
    def checks():
        return SnapshotScenario(steps())
    def steps():
        window=native_window(app, 'deck')
        try:
            deck=QQmlEngine.contextForObject(window).contextProperty("deckController")
            deck._timer.stop()
            cab=deck.left.controllers["cabController"]
            asset_owners.append(cab)
            owner=get_ident()
            with nullcontext(asset_directory) as folder:
                image=Path(folder)/"product.png"
                picture=QImage(30,30,QImage.Format_RGB32)
                picture.fill(Qt.white)
                assert picture.save(str(image))
                metadata=Path(folder)/"product.json"
                metadata.write_text('{"imageUrl":"https://example.invalid/product.png"}')
                original_find=cab_module.find_file
                original_load=cab_module.json.load
                original_stat=Path.stat
                original_resolve=cab._resolve_artwork_files
                def selected_read(identity):
                    asset_origin.selected=(identity.tmcc_id==1 and identity.bt_id=="test-product"
                                           and identity.engine_type_enum==EngineType.DIESEL)
                    try: return original_resolve(identity)
                    finally: asset_origin.selected=False
                def block():
                    assert get_ident()!=owner
                    if current_thread() not in asset_workers: asset_workers.append(current_thread())
                    entered.set()
                    progress.entered.emit()
                    assert release.wait(8)
                    finished.set()
                def find(filename,**kwargs):
                    if filename=="1.jpg":
                        if sys.argv[-1]=="discovery" and getattr(asset_origin,"selected",False): block()
                        return None
                    if filename=="test-product.json": return str(metadata)
                    if filename=="product.png": return str(image)
                    return original_find(filename,**kwargs)
                def load(reader,*args,**kwargs):
                    if (sys.argv[-1]=="json" and reader.name==str(metadata)
                        and getattr(asset_origin,"selected",False)): block()
                    return original_load(reader,*args,**kwargs)
                def stat(path,*args,**kwargs):
                    if sys.argv[-1]=="stat" and str(path)==str(image): block()
                    return original_stat(path,*args,**kwargs)
                identity=SimpleNamespace(scope=CommandScope.ENGINE,tmcc_id=1,bt_id="test-product",engine_type_enum=EngineType.DIESEL)
                own_patch(patch.object(cab,"_artwork_state",return_value=identity))
                own_patch(patch.object(cab,"_resolve_artwork_files",side_effect=selected_read))
                own_patch(patch.object(cab_module,"find_file",find))
                own_patch(patch.object(cab_module.json,"load",load))
                own_patch(patch.object(Path,"stat",stat))
                with nullcontext():
                    cab.refreshArtwork()
                    assert isinstance(cab.artworkSource,str)
                    yield SnapshotStep(entered.is_set, (progress.entered,))
                    assert entered.is_set()
                    other=visual_named(deck.right.workspace,"scopeButton-ROUTE")
                    QTest.mouseClick(window,Qt.LeftButton,pos=other.mapToScene(other.boundingRect().center()).toPoint())
                    assert deck.right.workspace.property("activeScope")=="ROUTE"
                    assert not finished.is_set() and not window.grabWindow().isNull()
                    window.close()
                    assert not finished.is_set(), "Closing must not wait for blocked asset work"
                    release.set()
                    assert finished.wait(3)
                    assert finished.is_set()
                    assert not release.expired
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            cleanup_owned(release.set,window.close,app.quit)
    when_native_ready(app, checks,
                      window_query=lambda: native_window(app, 'deck'),
                      on_failure=failures.append)
    return app
"""


@pytest.mark.qt_gui
@pytest.mark.parametrize("boundary", ["discovery", "json", "stat"])
def test_real_deck_remains_interactive_during_blocked_artwork_work(boundary: str):

    from tests.ui.test_qt_deck import BUTTON_CHILD, DECK_CHILD

    child = (
        BUTTON_CHILD[: BUTTON_CHILD.index("def factory(argv):")]
        + ASSET_CHILD
        + DECK_CHILD[DECK_CHILD.index('with patch("PySide6.QtGui.QGuiApplication"') :].replace(
            "    result = run_deck(CommandScope.ENGINE, 1, [], full_screen=False)",
            "    try:\n        result = run_deck(CommandScope.ENGINE, 1, [], full_screen=False)"
            "\n    finally:\n        retire_asset_test()",
        )
    )
    result = run_native_program(child, timeout=25, arguments=(boundary,))
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.count("ASSET_WORKERS_RETURNED") == 1, result.stdout + result.stderr
    for error in ("TypeError:", "ReferenceError:", "Binding loop detected"):
        assert error not in result.stderr, result.stderr


@pytest.mark.parametrize("selected", [False, True])
def test_actual_asset_probe_guards_selected_file_without_intercepting_unrelated_owner_io(selected):
    import ast
    import inspect

    function = next(
        node
        for node in ast.walk(
            ast.parse(inspect.getsource(test_artwork_request_and_cached_result_never_probe_files_on_qt))
        )
        if isinstance(node, ast.FunctionDef) and node.name == "probe"
    )
    source = str(Path("selected") / "asset.png")
    original = Mock(return_value=7)
    namespace: dict[str, Any] = {
        "source": source,
        "original": original,
        "get_ident": lambda: 1,
        "owner": 1,
        "calls": [],
        "entered": Event(),
        "release": Event(),
    }
    assert isinstance(function, ast.FunctionDef)
    exec(compile(ast.Module(body=[function], type_ignores=[]), "<actual selected filesystem guard>", "exec"), namespace)
    if selected:
        with pytest.raises(AssertionError, match="Filesystem probe ran on Qt"):
            namespace["probe"](Path(source))
        original.assert_not_called()
    else:
        unrelated = Path("unrelated") / "fixture.txt"
        assert namespace["probe"](unrelated) == 7
        original.assert_called_once_with(unrelated)
    assert namespace["calls"] == [] and not namespace["entered"].is_set()


@pytest.mark.parametrize("marker", [False, True])
def test_actual_asset_parent_rejects_success_without_worker_retirement(monkeypatch, marker):
    from types import SimpleNamespace

    result = SimpleNamespace(returncode=0, stdout="ASSET_WORKERS_RETURNED\n" if marker else "", stderr="")
    monkeypatch.setitem(globals(), "run_native_program", lambda *_args, **_kwargs: result)
    if marker:
        test_real_deck_remains_interactive_during_blocked_artwork_work("discovery")
    else:
        with pytest.raises(AssertionError):
            test_real_deck_remains_interactive_during_blocked_artwork_work("discovery")


@pytest.mark.parametrize("returned", [False, True])
@pytest.mark.parametrize("primary_kind", [None, AssertionError, KeyboardInterrupt, SystemExit])
def test_actual_asset_retirement_retains_worker_owned_io_until_real_return(returned: bool, primary_kind, capsys):
    import ast
    from types import SimpleNamespace

    worker = SimpleNamespace(join=Mock(), is_alive=Mock(return_value=not returned))
    tasks = SimpleNamespace(
        _worker=worker, _state=SimpleNamespace(closed=SimpleNamespace(is_set=lambda: True)), _jobs={}
    )
    loader = SimpleNamespace(_worker=None, _closed=True)
    owner = SimpleNamespace(_assets=SimpleNamespace(_tasks=tasks), _artwork_loader=loader)
    patcher = SimpleNamespace(stop=Mock())
    remove, pump = Mock(), Mock()
    namespace: dict[str, Any] = {
        "asset_workers": [worker],
        "asset_owners": [owner],
        "asset_gates": [],
        "asset_patches": [patcher],
        "asset_directory": Path("owned-asset-fixture"),
        "cleanup_owned": cleanup_owned,
        "sender_thread_returned": sender_thread_returned,
        "rmtree": remove,
        "QCoreApplication": SimpleNamespace(
            instance=lambda: SimpleNamespace(_pycab_completion_pump=pump), sendPostedEvents=Mock()
        ),
        "QEvent": SimpleNamespace(Type=SimpleNamespace(MetaCall=object())),
    }
    function = next(
        node
        for node in ast.parse(ASSET_CHILD).body
        if isinstance(node, ast.FunctionDef) and node.name == "retire_asset_test"
    )
    assert isinstance(function, ast.FunctionDef)
    exec(compile(ast.Module(body=[function], type_ignores=[]), "<actual asset resource retirement>", "exec"), namespace)
    primary = None if primary_kind is None else primary_kind("body failure")

    def run():
        if primary is None:
            namespace["retire_asset_test"]()
        else:
            try:
                Mock(side_effect=primary)()
            finally:
                namespace["retire_asset_test"]()

    if primary is not None:
        with pytest.raises(type(primary)) as caught:
            run()
        assert caught.value is primary
    elif not returned:
        with pytest.raises(AssertionError, match="actual sender worker"):
            run()
    else:
        run()
    if returned:
        patcher.stop.assert_called_once()
        remove.assert_called_once_with(namespace["asset_directory"])
        pump.drain.assert_called_once()
    else:
        patcher.stop.assert_not_called()
        remove.assert_not_called()
        pump.drain.assert_not_called()
    output = capsys.readouterr().out
    assert ("ASSET_WORKERS_RETURNED" in output) is (returned and primary is None)
