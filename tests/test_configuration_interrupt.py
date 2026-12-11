"""Terminal interrupts close the real configuration event loop and cancel diagnostic children."""

import os
from pathlib import Path
import subprocess
import sys

import pytest


@pytest.mark.parametrize("mode", ["idle", "busy", "keypad"])
def test_ctrl_c_exits_promptly_and_cancels_an_active_environment_check(tmp_path: Path, mode: str) -> None:
    root = Path(__file__).resolve().parents[1]
    interpreter = tmp_path / "slow-python"
    interpreter.write_text(
        f"#!{sys.executable}\n"
        "import os, time\nfrom pathlib import Path\n"
        "Path('diagnostic.pid').write_text(str(os.getpid()))\n"
        "time.sleep(30)\n"
    )
    interpreter.chmod(0o755)
    # The embedded program uses the public Qt timer API spelling.
    # noinspection SpellCheckingInspection
    program = r"""
import os, signal, sys
from pathlib import Path
from PySide6.QtCore import QTimer
from src.pytrain_ui.qt import configure
previous = signal.getsignal(signal.SIGINT)
busy = sys.argv[1] == "busy"
original_show = configure.ConfigurationDialog.show
def show(dialog):
    original_show(dialog)
    if sys.argv[1] == "keypad":
        startup = dialog.fields["startup_mode"]
        startup.setCurrentIndex(startup.findData("target"))
        dialog.open_touch_entry("tmcc_id", "Initial TMCC ID", "integer")
        assert dialog.touch_input is not None
    if busy:
        dialog.fields["interpreter"].setText(str(Path.cwd() / "slow-python"))
        dialog.perform("Install launcher")
    def interrupt():
        if busy and not Path("diagnostic.pid").is_file():
            QTimer.singleShot(20, interrupt)
            return
        os.kill(os.getpid(), signal.SIGINT)
    QTimer.singleShot(200, interrupt)
configure.ConfigurationDialog.show = show
result = configure.main([])
assert signal.getsignal(signal.SIGINT) is previous
assert not Path(".pycab-launch.json").exists()
assert not (Path.home() / "launch_pycab.bash").exists()
print("INTERRUPT_HANDLED", flush=True)
sys.exit(result)
"""
    result = subprocess.run(
        [sys.executable, "-c", program, mode],
        cwd=tmp_path,
        env=dict(
            os.environ,
            PYTHONPATH=str(root),
            QT_QPA_PLATFORM="offscreen",
            HOME=str(tmp_path / "home"),
            XDG_CONFIG_HOME=str(tmp_path / "config"),
        ),
        capture_output=True,
        text=True,
        check=False,
        timeout=8,
    )
    assert result.returncode == 130, result.stdout + result.stderr
    assert "INTERRUPT_HANDLED" in result.stdout
    assert "Traceback" not in result.stderr
    if mode == "busy":
        child_pid = int((tmp_path / "diagnostic.pid").read_text())
        with pytest.raises(ProcessLookupError):
            os.kill(child_pid, 0)
