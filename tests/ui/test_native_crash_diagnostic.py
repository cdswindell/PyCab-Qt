"""Display-free controls for native signal receipts, cleanup and unchanged input."""

import ast
import json
import signal
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tests.ui import native_crash_diagnostic as diagnostic
from tests.ui import test_qt_haptic_buttons as haptic


# These controls name the actual debugger, subprocess, and Qt APIs.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize("code,sig,expected", [(0, None, 0), (7, None, 7), (None, 11, -11)])
def test_terminal_receipt_controls_inferior_status_not_debugger_status(code, sig, expected):
    text = "MARK " + json.dumps({"signal": sig, "exit_code": code}) + "\n"
    assert diagnostic.terminal_returncode(text, "MARK") == expected


# These controls name the actual debugger, subprocess, and Qt APIs.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize(
    "value",
    [
        "",
        "MARK {}\n",
        'MARK {"signal":11,"exit_code":0}\n',
        'MARK {"signal":true,"exit_code":null}\n',
        'MARK {"signal":null,"exit_code":-1}\n',
        'MARK {"signal":null,"exit_code":0}\nMARK {"signal":null,"exit_code":0}\n',
    ],
)
def test_missing_ambiguous_or_invalid_terminal_receipt_fails_closed(value):
    with pytest.raises(diagnostic.DiagnosticProtocolError):
        diagnostic.terminal_returncode(value, "MARK")


# These controls name the actual debugger, subprocess, and Qt APIs.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize("returncode", [0, 7, 139])
def test_actual_runner_uses_terminal_receipt_and_same_thirty_second_deadline(monkeypatch, tmp_path, returncode):
    process = Mock(returncode=returncode)
    process.pid = 1024
    process.communicate.return_value = ('MARK {"signal":11,"exit_code":null}\n', "inferior stderr")
    launch = Mock(return_value=process)
    monkeypatch.setattr(diagnostic.sys, "platform", "linux")
    monkeypatch.setattr(diagnostic.uuid, "uuid4", lambda: SimpleNamespace(hex="fixed"))
    monkeypatch.setattr(diagnostic, "terminal_returncode", lambda text, marker: diagnostic_receipt(text, marker))
    monkeypatch.setattr(diagnostic.subprocess, "Popen", launch)
    result = diagnostic.run_native_crash_child("pass", env={}, cwd=tmp_path, output=tmp_path)
    assert result.returncode == -11 and result.stderr == "inferior stderr"
    assert result.args == [diagnostic.sys.executable, "-c", "pass"]
    process.communicate.assert_called_once_with(timeout=30)
    arguments, options = launch.call_args
    assert arguments[0][:5] == ["gdb", "--nx", "--nh", "--batch", "--return-child-result"]
    assert options["start_new_session"] is True
    assert options["cwd"] == tmp_path and options["env"] == {}
    assert options["stdout"] == subprocess.PIPE and options["stderr"] == subprocess.PIPE


def diagnostic_receipt(text, marker):
    assert marker == "NATIVE_CRASH_TERMINAL_fixed"
    assert text.startswith("MARK ")
    return -11


# These controls name the actual debugger, subprocess, and Qt APIs.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize("primary", [subprocess.TimeoutExpired(["child"], 30), KeyboardInterrupt("cancel")])
def test_timeout_or_cancel_kills_owned_descendants_and_debugger_group_then_reaps(monkeypatch, tmp_path, primary):
    process = Mock(pid=1024, returncode=-9)
    process.communicate.side_effect = [primary, ("partial phases", "partial stack")]
    process.poll.return_value = -9
    monkeypatch.setattr(diagnostic.sys, "platform", "linux")
    monkeypatch.setattr(diagnostic.subprocess, "Popen", Mock(return_value=process))
    monkeypatch.setattr(diagnostic, "_descendants", lambda pid: {2048: "owned-start"})
    kills = []
    monkeypatch.setattr(diagnostic, "_kill_owned", lambda owned: kills.append(("children", owned)))
    monkeypatch.setattr(diagnostic.os, "killpg", lambda pid, sig: kills.append(("group", pid, sig)))
    monkeypatch.setattr(diagnostic, "_identity", lambda pid: None)
    with pytest.raises(type(primary)) as caught:
        diagnostic.run_native_crash_child("pass", env={}, cwd=tmp_path, output=tmp_path)
    assert caught.value is primary
    assert kills == [
        ("children", {2048: "owned-start"}),
        ("group", 1024, signal.SIGKILL),
        ("children", {2048: "owned-start"}),
    ]
    assert process.communicate.call_args_list[0].kwargs == {"timeout": 30}
    assert process.communicate.call_args_list[1].kwargs == {"timeout": 3}
    cleanup = json.loads(next(tmp_path.rglob("cleanup.json")).read_text())
    assert cleanup["live"] == [] and cleanup["debugger_reaped"]
    if isinstance(primary, subprocess.TimeoutExpired):
        assert primary.stdout == "partial phases" and primary.stderr == "partial stack"


def test_kill_owned_does_not_kill_reused_pid(monkeypatch):
    monkeypatch.setattr(diagnostic, "_identity", lambda pid: (1, "S", "new-start"))
    kill = Mock()
    monkeypatch.setattr(diagnostic.os, "kill", kill)
    diagnostic._kill_owned({123: "old-start"})
    kill.assert_not_called()


# These controls name the actual debugger, subprocess, and Qt APIs.
# noinspection SpellCheckingInspection
def test_debugger_capture_forwards_first_signal_then_disables_repeat_stops():
    source = diagnostic._debugger_script("MARK")
    assert "set startup-with-shell off" in source
    assert "set disable-randomization off" in source
    assert "handle SIGSEGV stop print pass" in source
    assert (
        source.index("thread apply all bt full")
        < source.index("nostop print pass")
        < source.index('gdb.execute("continue")')
    )
    for required in (
        "info registers",
        "x/i $pc",
        "info sharedlibrary",
        "info proc mappings",
        "$_exitsignal",
        "$_exitcode",
    ):
        assert required in source
    assert "QT_DIAGNOSTIC_DEBUGGER_PID" in source
    assert "_libc.prctl(1, 9, 0, 0, 0)" in diagnostic._bootstrap("pass")
    assert "os.getppid() != int" in diagnostic._bootstrap("pass")


# These controls name the actual debugger, subprocess, and Qt APIs.
# noinspection SpellCheckingInspection
def test_phase_builder_preserves_every_original_assertion_input_and_wait():
    original = haptic.ROSTER_HAPTIC_CHILD
    marked = haptic.haptic_crash_diagnostic_source(original)
    before, after = ast.parse(original), ast.parse(marked)
    assert [ast.dump(node) for node in ast.walk(before) if isinstance(node, ast.Assert)] == [
        ast.dump(node) for node in ast.walk(after) if isinstance(node, ast.Assert)
    ]

    def calls(tree):
        return [
            ast.dump(node)
            for node in ast.walk(tree)
            if isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "QTest"
        ]

    assert calls(before) == calls(after)
    assert "faulthandler.enable()" in marked and "dump_traceback_later(5, repeat=True)" in marked
    compile(marked, "<diagnostic>", "exec")


@pytest.mark.parametrize("mutation", ["missing", "duplicate"])
def test_phase_seams_must_be_exactly_one_current_line(mutation):
    seam = "\n    app = QGuiApplication(argv)\n"
    source = haptic.ROSTER_HAPTIC_CHILD.replace(seam, "\n" if mutation == "missing" else seam + seam, 1)
    with pytest.raises(ValueError, match="exactly one"):
        haptic.haptic_crash_diagnostic_source(source)


@pytest.mark.parametrize("case", ["roster-mouse", "route-edit", "availability"])
def test_non_target_cases_remain_original_subprocess_even_opted_in(monkeypatch, tmp_path, case):
    monkeypatch.setenv("PYTRAIN_QT_HAPTIC_NATIVE_CRASH_DIAGNOSTIC", "1")
    run = Mock(return_value=object())
    monkeypatch.setattr(haptic.subprocess, "run", run)
    result = haptic.run_roster_haptic_child(case, root=tmp_path, environment={})
    assert result is run.return_value
    assert run.call_args.args[0][2] is haptic.ROSTER_HAPTIC_CHILD
    assert run.call_args.kwargs["timeout"] == 30


def test_target_completed_result_and_both_streams_preserved(monkeypatch, tmp_path):
    monkeypatch.setenv("PYTRAIN_QT_HAPTIC_NATIVE_CRASH_DIAGNOSTIC", "1")
    result = subprocess.CompletedProcess(["child"], -11, "native stack", "phase stream")
    runner = Mock(return_value=result)
    monkeypatch.setattr(diagnostic, "run_native_crash_child", runner)
    printer = Mock(side_effect=OSError("logger closed"))
    monkeypatch.setattr("builtins.print", printer)
    assert haptic.run_roster_haptic_child("roster-touch", root=tmp_path, environment={}) is result
    assert printer.call_count == 2
    assert runner.call_args.kwargs["timeout"] == 30


# These controls name the actual debugger, subprocess, and Qt APIs.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize("primary", [subprocess.TimeoutExpired(["child"], 30), KeyboardInterrupt("cancel")])
def test_cleanup_faults_do_not_replace_timeout_or_cancellation(monkeypatch, tmp_path, primary):
    process = Mock(pid=1024, returncode=-9)
    process.communicate.side_effect = [primary, subprocess.TimeoutExpired(["gdb"], 3), ("phase", "stack")]
    process.poll.return_value = -9
    monkeypatch.setattr(diagnostic.sys, "platform", "linux")
    monkeypatch.setattr(diagnostic.subprocess, "Popen", Mock(return_value=process))
    monkeypatch.setattr(diagnostic, "_descendants", lambda pid: {})
    monkeypatch.setattr(diagnostic.os, "killpg", Mock(side_effect=OSError("group disappeared")))
    actual_write = diagnostic.Path.write_text

    def write(path, value):
        if path.name.endswith(".log") or path.name == "cleanup.json":
            raise OSError("artifact unavailable")
        return actual_write(path, value)

    monkeypatch.setattr(diagnostic.Path, "write_text", write)
    with pytest.raises(type(primary)) as caught:
        diagnostic.run_native_crash_child("pass", env={}, cwd=tmp_path, output=tmp_path)
    assert caught.value is primary
    assert process.communicate.call_args_list[-1].kwargs == {"timeout": 1}
    process.kill.assert_called_once_with()
    assert any("final" not in note and "save stdout" in note for note in primary.__notes__)


# These controls use the actual Linux prctl API name.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize("prctl_result,parent", [(1, 123), (0, 456)])
def test_bootstrap_rejects_missing_parent_death_policy_or_reparenting(prctl_result, parent):
    entered = []
    libc = SimpleNamespace(prctl=Mock(return_value=prctl_result))
    modules = {
        "ctypes": SimpleNamespace(CDLL=lambda *_args, **_kwargs: libc, get_errno=lambda: 22),
        "os": SimpleNamespace(getppid=lambda: parent, environ={"QT_DIAGNOSTIC_DEBUGGER_PID": "123"}),
    }
    import builtins

    namespace = {"__builtins__": dict(vars(builtins), __import__=lambda name, *args: modules[name]), "entered": entered}
    with pytest.raises(RuntimeError):
        exec(diagnostic._bootstrap("entered.append(True)"), namespace)
    assert not entered
    libc.prctl.assert_called_once_with(1, 9, 0, 0, 0)


# The fake exposes the actual Linux prctl API.
# noinspection SpellCheckingInspection
def test_bootstrap_runs_unchanged_source_only_after_parent_death_policy():
    entered = []
    libc = SimpleNamespace(prctl=Mock(return_value=0))
    modules = {
        "ctypes": SimpleNamespace(CDLL=lambda *_args, **_kwargs: libc, get_errno=lambda: 0),
        "os": SimpleNamespace(getppid=lambda: 123, environ={"QT_DIAGNOSTIC_DEBUGGER_PID": "123"}),
    }
    import builtins

    namespace = {"__builtins__": dict(vars(builtins), __import__=lambda name, *args: modules[name]), "entered": entered}
    exec(diagnostic._bootstrap("entered.append(True)"), namespace)
    assert entered == [True]


def test_linux_preflight_rejects_marker_without_native_sections(monkeypatch, tmp_path):
    results = [
        subprocess.CompletedProcess([], 7, "", ""),
        subprocess.CompletedProcess([], -11, "NATIVE_CRASH_STOP_BEGIN\n", ""),
    ]
    monkeypatch.setattr(diagnostic, "run_native_crash_child", Mock(side_effect=results))
    with pytest.raises(diagnostic.DiagnosticProtocolError, match="complete actual fatal"):
        diagnostic.self_check(tmp_path)


def test_default_target_path_does_not_start_debugger(monkeypatch, tmp_path):
    monkeypatch.delenv("PYTRAIN_QT_HAPTIC_NATIVE_CRASH_DIAGNOSTIC", raising=False)
    run = Mock(return_value=object())
    debugger = Mock()
    monkeypatch.setattr(haptic.subprocess, "run", run)
    monkeypatch.setattr(diagnostic, "run_native_crash_child", debugger)
    assert haptic.run_roster_haptic_child("roster-touch", root=tmp_path, environment={}) is run.return_value
    assert run.call_args.args[0][2] is haptic.ROSTER_HAPTIC_CHILD
    debugger.assert_not_called()


@pytest.mark.parametrize("ready", [False, True])
def test_timeout_preflight_requires_actual_inferior_stop_admission(monkeypatch, tmp_path, ready):
    timeout_directory = tmp_path / "timeout" / "child"
    timeout_directory.mkdir(parents=True)
    (timeout_directory / "cleanup.json").write_text(
        json.dumps({"owned": {"123": "start"}, "live": [], "debugger_reaped": True})
    )
    timeout = subprocess.TimeoutExpired(["gdb"], 5, output="NATIVE_CRASH_TIMEOUT_READY" if ready else "")
    results = [
        subprocess.CompletedProcess([], 7, "", ""),
        subprocess.CompletedProcess([], -11, 'NATIVE_CRASH_CAPTURE_RESULT {"complete":true}\n', ""),
        timeout,
    ]
    run = Mock(side_effect=results)
    monkeypatch.setattr(diagnostic, "run_native_crash_child", run)
    if ready:
        diagnostic.self_check(tmp_path)
        assert json.loads((tmp_path / "preflight.json").read_text())[-1]["case"] == "timeout"
    else:
        with pytest.raises(diagnostic.DiagnosticProtocolError, match="before the real inferior"):
            diagnostic.self_check(tmp_path)
    assert run.call_args.kwargs["timeout"] == 5
