#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Engine artwork trimming preserves originals and meaningful image content."""

import os
from pathlib import Path
from unittest.mock import patch

# Test dependencies are declared separately in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

from tests.ui.native_deck_support import run_native_program

pytest.importorskip("PySide6")
# PySide6 is supplied by the optional qt-gui extra and guarded by importorskip.
# noinspection PyPackageRequirements
from PySide6.QtGui import QColor, QImage, QPainter

from pytrain_ui.qt.artwork import cached_artwork


def write_artwork(path: Path, background: str = "white", top: int = 10, bottom: int = 30) -> bytes:
    image = QImage(60, 40, QImage.Format.Format_ARGB32)
    image.fill(QColor(background))
    painter = QPainter(image)
    painter.fillRect(15, top, 30, bottom - top, QColor("black"))
    painter.end()
    assert image.save(str(path))
    return path.read_bytes()


def test_trims_vertical_white_borders_without_changing_width_or_original(tmp_path: Path) -> None:
    source = tmp_path / "engine.png"
    original = write_artwork(source)
    prepared = cached_artwork(source, directory=tmp_path / "display")
    assert prepared is not None
    result = Path(prepared)
    assert result != source
    trimmed = QImage(str(result))
    assert (trimmed.width(), trimmed.height()) == (60, 24)
    assert trimmed.pixelColor(15, 2) == QColor("black")
    assert source.read_bytes() == original
    modified = result.stat().st_mtime_ns
    assert cached_artwork(source, directory=tmp_path / "display") == str(result)
    assert result.stat().st_mtime_ns == modified


@pytest.mark.parametrize("background", ["#173775", "#d0d0d0"])
def test_preserves_nonwhite_backgrounds(tmp_path: Path, background: str) -> None:
    source = tmp_path / "engine.png"
    write_artwork(source, background)
    assert cached_artwork(source, directory=tmp_path / "display") == str(source)


def test_trims_transparent_borders_and_retains_faint_details(tmp_path: Path) -> None:
    source = tmp_path / "transparent.png"
    write_artwork(source, "transparent")
    image = QImage(str(source))
    image.setPixelColor(30, 4, QColor("#eeeeee"))
    assert image.save(str(source))
    prepared = cached_artwork(source, directory=tmp_path / "display")
    assert prepared is not None
    result = QImage(prepared)
    assert result.height() == 30
    assert result.pixelColor(30, 2) == QColor("#eeeeee")
    assert result.pixelColor(15, 8) == QColor("black")


def test_all_white_artwork_is_left_intact(tmp_path: Path) -> None:
    source = tmp_path / "blank.png"
    image = QImage(60, 40, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    assert image.save(str(source))
    assert cached_artwork(source, directory=tmp_path / "display") == str(source)


def test_source_changes_generate_a_fresh_display_copy(tmp_path: Path) -> None:
    source = tmp_path / "engine.png"
    write_artwork(source)
    stamp = source.stat().st_mtime_ns
    first = cached_artwork(source, directory=tmp_path / "display")
    write_artwork(source, top=5, bottom=35)
    os.utime(source, ns=(stamp + 1_000_000, stamp + 1_000_000))
    second = cached_artwork(source, directory=tmp_path / "display")
    assert second is not None
    assert first != second
    assert QImage(second).height() == 34


def test_cache_write_failure_falls_back_to_original(tmp_path: Path) -> None:
    source = tmp_path / "engine.png"
    original = write_artwork(source)
    with patch("pytrain_ui.qt.artwork.NamedTemporaryFile", side_effect=OSError("Read-only cache")):
        assert cached_artwork(source, directory=tmp_path / "display") == str(source)
    assert source.read_bytes() == original


def test_missing_and_corrupt_artwork_do_not_prevent_display(tmp_path: Path) -> None:
    source = tmp_path / "missing.png"
    assert cached_artwork(source, directory=tmp_path / "display") == str(source)
    source.write_text("Invalid image", encoding="utf-8")
    assert cached_artwork(source, directory=tmp_path / "display") == str(source)
    assert cached_artwork(None, directory=tmp_path / "display") is None


def test_deleted_display_copy_is_rebuilt(tmp_path: Path) -> None:
    source = tmp_path / "engine.png"
    write_artwork(source)
    prepared = cached_artwork(source, directory=tmp_path / "display")
    assert prepared is not None
    result = Path(prepared)
    assert result != source
    result.unlink()
    assert cached_artwork(source, directory=tmp_path / "display") == str(result)
    assert QImage(str(result)).height() == 24


@pytest.mark.qt_gui
def test_artwork_worker_keeps_preparation_and_shutdown_off_the_gui_path(tmp_path: Path) -> None:

    source = tmp_path / "worker.png"
    write_artwork(source)
    child = r"""
import sys
import threading
from unittest.mock import patch
from PySide6.QtCore import QCoreApplication, QEvent, Qt
from pytrain_ui.qt.artwork import ArtworkLoader, cached_artwork
from tests.ui.sender_queue_receipts import ExplicitReleaseGate
from tests.ui.test_qt_command_sender import sender_thread_returned
from tests.ui.worker_return_receipts import cleanup_owned

app = QCoreApplication([])
owner = threading.get_ident()
started, release = threading.Event(), ExplicitReleaseGate()
calls, completions = [], []


def prepare(path):
    assert threading.get_ident() != owner, "Image preparation ran on the GUI thread"
    calls.append(path)
    started.set()
    assert release.wait(5)
    return cached_artwork(path, directory=sys.argv[2])


owned_loaders=[]
with patch("pytrain_ui.qt.artwork.cached_artwork", side_effect=prepare):
    try:
        loader = ArtworkLoader()
        prepared = threading.Event()
        loader.prepared.connect(lambda *_args: prepared.set(), Qt.ConnectionType.DirectConnection)
        owned_loaders.append(loader)
        loader.artworkReady.connect(lambda path: completions.append((path, threading.get_ident())))
        assert loader.request(sys.argv[1]) == sys.argv[1]
        assert started.wait(2)
        assert not release.is_set(), "The GUI request must return before the trim finishes"
        assert loader.request(sys.argv[1]) == sys.argv[1]
        release.set()
        assert prepared.wait(3), "The actual artwork producer did not publish its result"
        QCoreApplication.sendPostedEvents(loader, QEvent.Type.MetaCall)
        assert completions == [(sys.argv[1], owner)], "Completion must return to the GUI owner thread"
        assert len(calls) == 1, "Repeated requests must share pending image work"
        assert loader.request(sys.argv[1]) != sys.argv[1]
        selected_worker=loader._worker
        loader.close()
        sender_thread_returned(selected_worker)
        started.clear()
        release.clear()
        closing_loader = ArtworkLoader()
        owned_loaders.append(closing_loader)
        closing_loader.request(sys.argv[1])
        assert started.wait(2)
        closing_loader.close()
        assert not release.is_set(), "Shutdown must not wait for the image worker"
        release.set()
        sender_thread_returned(closing_loader._worker)
        assert not release.expired
    finally:
        def retire_owned():
            cleanup_owned(*(lambda loader=loader: sender_thread_returned(loader._worker)
                            for loader in owned_loaders if loader._worker is not None))
        def no_expiry():
            assert not release.expired
        cleanup_owned(release.set,*(lambda loader=loader: loader.close() for loader in owned_loaders),
                      retire_owned,no_expiry)
print("ARTWORK_WORKER_OK")
"""
    result = run_native_program(
        child,
        timeout=15,
        arguments=(
            str(source),
            str(tmp_path / "display"),
        ),
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "ARTWORK_WORKER_OK" in result.stdout
