"""Exercise functional soak execution without hiding failures or claiming diagnostics passed."""

import json
import os
import signal
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock, call
from pathlib import Path
import sys

import pytest

from tests.soak import runner


def test_plan_covers_every_iteration_with_unique_reproducible_seeds():
    rows = runner.plan(100, 900)["include"]
    assert [row["iteration"] for row in rows] == list(range(1, 101))
    assert [row["seed"] for row in rows] == list(range(900, 1000))


@pytest.mark.parametrize("count,seed", [(0, 1), (101, 1), (1, -1), (2, 4_294_967_295)])
def test_invalid_campaign_is_rejected(count, seed):
    with pytest.raises(ValueError):
        runner.plan(count, seed)


@pytest.mark.parametrize("failed_phase", ["units", "functional"])
def test_failure_retains_reports_and_does_not_prevent_later_phases(tmp_path, failed_phase):
    phases = []
    for name in ("units", "functional"):
        source = tmp_path / f"test_{name}.py"
        # The environment variable name is a Python-defined constant.
        # noinspection SpellCheckingInspection
        assertion = (
            "assert False, 'retained failure'"
            if name == failed_phase
            else "assert os.environ['PYTHONHASHSEED'] == '73'"
        )
        source.write_text(f"import os\n\ndef test_{name}():\n    {assertion}\n", encoding="utf-8")
        phases.append(runner.Phase(name, ("-q", "-o", "addopts=", str(source)), 30))
    destination = tmp_path / "results"
    report = runner.run_iteration(tmp_path, destination, 1, 73, "source", "harness", phases)
    assert report["status"] == "failed"
    assert [phase["status"] for phase in report["phases"]] == [
        "failed" if name == failed_phase else "passed" for name in ("units", "functional")
    ]
    assert report["diagnostics"] == {"status": "not_run", "workflow": "qt-performance.yml"}
    for name in ("units", "functional"):
        assert (destination / f"{name}.xml").is_file()
        assert (destination / f"{name}.log").is_file()
    summary = runner.aggregate_reports(destination, 1, "source", "harness")
    assert summary["status"] == "failed"
    assert summary["test_totals"]["tests"] == 2
    assert summary["failed_test_counts"] == {f"test_{failed_phase}::test_{failed_phase}": 1}
    assert summary["failed_iterations"] == [1]
    assert "retained failure" in (destination / f"{failed_phase}.log").read_text(encoding="utf-8")


@pytest.mark.parametrize("output_ready", [False, True], ids=["before-output", "partial-output"])
def test_timeout_retains_exact_available_output_and_reaps_selected_process(tmp_path, monkeypatch, output_ready: bool):
    log = tmp_path / "timeout.log"
    log.write_text("stale prior process output", encoding="utf-8")
    command, environment = ["selected-child", "--blocked"], {"SELECTED_ENV": "current"}
    process = SimpleNamespace(pid=1234, returncode=None)
    operations, output, retired = Mock(), [], []

    def launch(actual_command, **options):
        assert actual_command is command
        assert options["cwd"] is tmp_path and options["env"] is environment
        assert options["stderr"] is subprocess.STDOUT and options["start_new_session"] is True
        output.append(options["stdout"])
        assert output[0].name == str(log) and not output[0].closed
        return process

    def wait(*args, **kwargs):
        assert not args
        if kwargs:
            assert kwargs == {"timeout": 1} and not retired
            if output_ready:
                output[0].write("current partial output\n")
                output[0].flush()
            raise subprocess.TimeoutExpired(command, 1)
        assert retired == [process], "Only the selected process's actual cleanup can precede its final wait"
        assert "SOAK TIMEOUT after 1 seconds" in log.read_text(encoding="utf-8")
        # subprocess preserves this exact public result field spelling.
        # noinspection SpellCheckingInspection
        process.returncode = -signal.SIGTERM
        return process.returncode

    def cleanup(selected):
        assert selected is process
        retired.append(selected)
        return True

    process_factory, cleanup_group = Mock(side_effect=launch), Mock(side_effect=cleanup)
    process.wait = Mock(side_effect=wait)
    operations.attach_mock(process_factory, "launch")
    operations.attach_mock(process.wait, "wait")
    operations.attach_mock(cleanup_group, "cleanup")
    clock = Mock(side_effect=[100.0, 100.5])
    # Intercept the public subprocess constructor at its existing API seam.
    # noinspection SpellCheckingInspection
    monkeypatch.setattr(runner.subprocess, "Popen", process_factory)
    monkeypatch.setattr(runner, "cleanup_process_group", cleanup_group)
    monkeypatch.setattr(runner, "time", SimpleNamespace(monotonic=clock))
    result = runner.execute(command, tmp_path, environment, log, 1)
    assert operations.mock_calls == [
        call.launch(
            command, cwd=tmp_path, env=environment, stdout=output[0], stderr=subprocess.STDOUT, start_new_session=True
        ),
        call.wait(timeout=1),
        call.cleanup(process),
        call.wait(),
    ]
    assert result == {
        runner.RETURN_CODE: -signal.SIGTERM,
        "timed_out": True,
        "elapsed_seconds": 0.5,
        "cleanup_needed": True,
        "pid": process.pid,
    }
    text = log.read_text(encoding="utf-8")
    assert "stale prior process output" not in text
    assert ("current partial output" in text) is output_ready
    assert text.startswith('Command: ["selected-child", "--blocked"]\n')
    assert text.endswith("SOAK TIMEOUT after 1 seconds\n")
    assert output[0].closed


def test_real_timeout_reaps_blocked_process_without_assuming_interpreter_startup_output(tmp_path):
    log = tmp_path / "timeout.log"
    result = runner.execute(
        [sys.executable, "-c", "import signal; signal.pause()"],
        tmp_path,
        dict(os.environ),
        log,
        1,
    )
    assert result["timed_out"]
    assert result[runner.RETURN_CODE] != 0
    assert "SOAK TIMEOUT" in log.read_text(encoding="utf-8")
    with pytest.raises(ProcessLookupError):
        os.kill(result["pid"], 0)


def _report(directory: Path, iteration: int, status: str = "failed"):
    phases = [
        {
            "name": name,
            "status": status,
            "tests": 1,
            "failures": int(status == "failed"),
            "errors": 0,
            "skipped": 0,
            "failed_test_cases": [{"id": "same::failure"}] if status == "failed" else [],
            "elapsed_seconds": 2,
        }
        for name in ("units", "functional")
    ]
    runner.write_json(
        directory / "iteration.json",
        {
            "iteration": iteration,
            "seed": iteration,
            "source_sha": "source",
            "harness_sha": "harness",
            "status": status,
            "phase_policy": runner.PHASE_POLICY,
            "phases": phases,
        },
    )


def test_aggregation_retains_each_failed_iteration_and_detects_missing_reports(tmp_path):
    _report(tmp_path / "one", 1)
    _report(tmp_path / "two", 2)
    summary = runner.aggregate_reports(tmp_path, 3, "source", "harness")
    assert summary["status"] == "failed"
    assert summary["failed_iterations"] == [1, 2]
    assert summary["missing_iterations"] == [3]
    # Repeated failures of the same case count once per iteration; phase details remain separate.
    assert summary["failed_test_counts"] == {"same::failure": 2}
    assert len(summary["phase_failures"]) == 4


@pytest.mark.parametrize("corruption", ["duplicate", "malformed", "revision", "empty"])
def test_aggregation_never_treats_invalid_reports_as_success(tmp_path, corruption: str):
    _report(tmp_path / "one", 1, "passed")
    if corruption == "duplicate":
        _report(tmp_path / "two", 1, "passed")
    elif corruption == "malformed":
        (tmp_path / "one" / "iteration.json").write_text("{broken", encoding="utf-8")
    else:
        path = tmp_path / "one" / "iteration.json"
        report = json.loads(path.read_text(encoding="utf-8"))
        if corruption == "revision":
            report["source_sha"] = "different"
        else:
            report["phases"] = []
        runner.write_json(path, report)
    summary = runner.aggregate_reports(tmp_path, 1, "source", "harness")
    assert summary["status"] == "failed"
    assert summary["problems"]


def test_default_campaign_excludes_performance_instead_of_claiming_it_passed():
    assert [phase.name for phase in runner.PHASES] == ["units", "functional"]
    functional = runner.PHASES[1]
    assert functional.arguments[functional.arguments.index("-m") + 1] == "qt_gui and not qt_performance"


def test_clean_functional_summary_explicitly_leaves_diagnostics_unreported(tmp_path):
    _report(tmp_path / "one", 1, "passed")
    summary = runner.aggregate_reports(tmp_path, 1, "source", "harness")
    assert summary["status"] == "passed"
    assert summary["diagnostics"] == {
        "status": "not_included",
        "workflow": "qt-performance.yml",
        "source_sha": "source",
    }
    markdown = runner.markdown_summary(summary)
    assert "Performance diagnostics are not included or claimed passed" in markdown
    assert "same source SHA" in markdown


@pytest.mark.parametrize("corruption", ["legacy_policy", "extra_diagnostic", "duplicate_phase", "missing_functional"])
def test_passing_aggregate_requires_exact_functional_policy(tmp_path, corruption: str):
    _report(tmp_path / "one", 1, "passed")
    path = tmp_path / "one" / "iteration.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    if corruption == "legacy_policy":
        del report["phase_policy"]
    elif corruption == "extra_diagnostic":
        report["phases"].append(dict(report["phases"][0], name="latency", status="failed"))
    elif corruption == "duplicate_phase":
        report["phases"].append(dict(report["phases"][0]))
    else:
        report["phases"] = report["phases"][:1]
    runner.write_json(path, report)
    summary = runner.aggregate_reports(tmp_path, 1, "source", "harness")
    assert summary["status"] == "failed" and summary["problems"]
    assert summary["passed_iterations"] == []
