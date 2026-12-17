#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""A small native layer verifies external SIGINT delivery and child cancellation."""

import os
from pathlib import Path
import signal
import subprocess
import sys
from threading import Event, Thread

import pytest


@pytest.mark.qt_gui
@pytest.mark.parametrize("mode", ["idle", pytest.param("busy", marks=pytest.mark.qt_smoke)])
def test_external_ctrl_c_closes_qt_and_cancels_an_active_environment_check(tmp_path: Path, mode: str) -> None:
    root = Path(__file__).resolve().parents[1]
    interpreter = tmp_path / "slow-python"
    interpreter.write_text(
        f"#!{sys.executable}\n"
        "import os\nfrom pathlib import Path\nfrom threading import Event\n"
        "Path('diagnostic.pid').write_text(str(os.getpid()))\n"
        "Event().wait()\n"
    )
    interpreter.chmod(0o755)
    # The native Qt dispatcher announces an exposed, ready event loop. SIGINT
    # comes from this parent process, not from a timer inside the Qt callback.
    # noinspection SpellCheckingInspection
    program = r"""
import signal, sys
from pathlib import Path
from PySide6.QtCore import QAbstractEventDispatcher
from src.pytrain_ui.qt import configure
previous = signal.getsignal(signal.SIGINT)
busy = sys.argv[1] == "busy"
original_show = configure.ConfigurationDialog.show
ready = False

def show(dialog):
    original_show(dialog)
    def announce_ready():
        global ready
        handle = dialog.windowHandle()
        if ready or handle is None or not handle.isExposed():
            return
        if busy and not Path("diagnostic.pid").is_file():
            return
        ready = True
        print("READY_FOR_SIGINT", flush=True)
    QAbstractEventDispatcher.instance().aboutToBlock.connect(announce_ready)
    if busy:
        dialog.fields["interpreter"].setText(str(Path.cwd() / "slow-python"))
        dialog.perform("Install launcher")
configure.ConfigurationDialog.show = show
result = configure.main([])
assert signal.getsignal(signal.SIGINT) is previous
assert not Path(".pycab-launch.json").exists()
assert not (Path.home() / "launch_pycab.bash").exists()
print("INTERRUPT_HANDLED", flush=True)
sys.exit(result)
"""
    process = subprocess.Popen(
        [sys.executable, "-c", program, mode],
        cwd=tmp_path,
        env=dict(
            os.environ,
            PYTHONPATH=str(root),
            QT_QPA_PLATFORM="offscreen",
            HOME=str(tmp_path / "home"),
            XDG_CONFIG_HOME=str(tmp_path / "config"),
        ),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    ready = Event()
    prefix = []

    def read_readiness():
        assert process.stdout is not None
        for line in process.stdout:
            prefix.append(line)
            if "READY_FOR_SIGINT" in line:
                ready.set()
                return

    reader = Thread(target=read_readiness, daemon=True)
    reader.start()
    child_stopped = False
    try:
        # These bounds are deadlock watchdogs, not a guessed GUI settling delay.
        assert ready.wait(8), "Qt never announced exposure and readiness for external SIGINT"
        reader.join(1)
        assert not reader.is_alive()
        process.send_signal(signal.SIGINT)
        output, errors = process.communicate(timeout=8)
        output = "".join(prefix) + output
        assert process.returncode == 130, output + errors
        assert "INTERRUPT_HANDLED" in output
        assert "Traceback" not in errors
        if mode == "busy":
            child_pid = int((tmp_path / "diagnostic.pid").read_text())
            with pytest.raises(ProcessLookupError):
                os.kill(child_pid, 0)
            child_stopped = True
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=8)
        reader.join(1)
        child_file = tmp_path / "diagnostic.pid"
        if child_file.is_file() and not child_stopped:
            try:
                os.kill(int(child_file.read_text()), signal.SIGTERM)
            except ProcessLookupError:
                pass
