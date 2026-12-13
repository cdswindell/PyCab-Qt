"""Diagnostic sampling never attaches to reused/stopped targets or leaks pipes."""

import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tests.ui import startup_load_profile as diagnostic


def test_linux_stat_decoding_preserves_command_names_with_spaces():
    fields = ["S"] + [str(number) for number in range(4, 53)]
    result = diagnostic.process_stat("4321 (Qt Main (thread)) " + " ".join(fields))
    ticks = diagnostic.os.sysconf("SC_CLK_TCK")
    assert result == {
        "state": "S",
        "cpu_seconds": (14 + 15) / ticks,
        "start_ticks": 22,
        "resident_pages": 24,
        "processor": 39,
    }


# These controls exercise exact subprocess and OS API names.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize("state", [None, {"state": "T"}, {"state": "t"}])
def test_reused_or_already_stopped_target_is_never_attached(tmp_path, monkeypatch, state):
    monkeypatch.setattr(diagnostic, "_target_state", lambda *_args: state)
    monkeypatch.setattr(diagnostic, "_stage", lambda _root: {"phase": "engine-load"})
    (tmp_path / "ptrace-permission.json").write_text('{"returncode": 0}')
    launch = Mock()
    monkeypatch.setattr(diagnostic.subprocess, "Popen", launch)
    diagnostic._native_stack(4321, tmp_path, 22)
    launch.assert_not_called()
    assert json.loads((tmp_path / "native-stack.json").read_text())["skipped"]


# These controls exercise exact subprocess and OS API names.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize("final", [None, {"state": "t"}])
def test_debugger_timeout_kills_own_group_and_only_resumes_same_target(tmp_path, monkeypatch, final):
    statuses = iter([{"state": "S"}, final])
    monkeypatch.setattr(diagnostic, "_target_state", lambda *_args: next(statuses))
    monkeypatch.setattr(diagnostic, "_stage", lambda _root: {"phase": "engine-load"})
    (tmp_path / "ptrace-permission.json").write_text('{"returncode": 0}')
    process = SimpleNamespace(
        pid=8000,
        returncode=-9,
        poll=lambda: None,
        stdout=Mock(),
        stderr=Mock(),
        communicate=Mock(
            side_effect=[
                diagnostic.subprocess.TimeoutExpired("gdb", 4),
                diagnostic.subprocess.TimeoutExpired("gdb", 1, output=b"native frame", stderr=b"native detail"),
            ]
        ),
    )
    launch, kill_group, resume = Mock(return_value=process), Mock(), Mock()
    monkeypatch.setattr(diagnostic.subprocess, "Popen", launch)
    monkeypatch.setattr(diagnostic.os, "killpg", kill_group)
    monkeypatch.setattr(diagnostic.os, "kill", resume)
    diagnostic._native_stack(4321, tmp_path, 22)
    kill_group.assert_called_once_with(8000, diagnostic.signal.SIGKILL)
    if final is None:
        resume.assert_not_called()
    else:
        resume.assert_called_once_with(4321, diagnostic.signal.SIGCONT)
    process.stdout.close.assert_called_once_with()
    process.stderr.close.assert_called_once_with()
    arguments = launch.call_args.kwargs
    assert arguments["stdin"] == diagnostic.subprocess.DEVNULL
    assert arguments["close_fds"] and arguments["start_new_session"]
    result = json.loads((tmp_path / "native-stack.json").read_text())
    assert result["timed_out"] and result["debugger_pipes_did_not_close_after_group_kill"]
    assert result["stdout"] == "native frame" and result["stderr"] == "native detail"
    assert result["attach_overhead_seconds"] >= 0


def test_external_watcher_exits_before_attaching_after_pid_reuse(tmp_path, monkeypatch):
    states = iter(
        [
            {"process": {"start_ticks": 22, "state": "R"}},
            {"process": {"start_ticks": 23, "state": "R"}},
        ]
    )
    monkeypatch.setattr(diagnostic, "_sample", lambda _pid: next(states))
    monkeypatch.setattr(diagnostic, "_stage", lambda _root: {"phase": "imports-complete"})
    monkeypatch.setattr(diagnostic, "sleep", lambda _seconds: None)
    attach = Mock()
    monkeypatch.setattr(diagnostic, "_native_stack", attach)
    diagnostic.watch(4321, tmp_path, 22)
    attach.assert_not_called()
    records = [json.loads(line) for line in (tmp_path / "samples.jsonl").read_text().splitlines()]
    assert len(records) == 2 and records[1]["child_retired_or_pid_reused"]


@pytest.mark.parametrize("raises", [False, True])
def test_profiling_write_failure_never_replaces_engine_result(tmp_path, monkeypatch, capsys, raises):
    result, failure = object(), ValueError("original engine outcome")

    class Engine:
        def __init__(self):
            self.calls = []

        def load(self, requested_url):
            self.calls.append(requested_url)
            if raises:
                raise failure
            return result

    def failed_write(*_args):
        raise OSError("diagnostic disk unavailable")

    monkeypatch.setattr(diagnostic, "_write", failed_write)
    # The private seam isolates native profiling from actual Qt construction.
    # noinspection PyProtectedMember
    diagnostic._install_load_profile(Engine, tmp_path)
    url = SimpleNamespace(toString=lambda: "test:///main.qml")
    engine = Engine()
    if raises:
        with pytest.raises(ValueError) as caught:
            engine.load(url)
        assert caught.value is failure
    else:
        assert engine.load(url) is result
    assert engine.calls == [url]
    assert "DIAGNOSTIC_PROFILE_ERROR OSError" in capsys.readouterr().err


@pytest.mark.parametrize("completed", [False, True])
def test_post_test_evidence_drain_is_bounded_and_reports_missing_watcher(tmp_path, completed):
    folder = tmp_path / "owned-child"
    folder.mkdir()
    (folder / "watcher-requested.json").write_text("{}")
    if completed:
        (folder / "watcher-complete.json").write_text("{}")
    diagnostic.drain(tmp_path, timeout=0)
    result = json.loads((tmp_path / "evidence-drain.json").read_text())
    assert result["completed"] is completed
    assert result["pending_watchers"] == ([] if completed else ["owned-child"])
