#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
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
            runner.RETURN_CODE: 0 if status == "passed" else 1,
            "timed_out": False,
            "cleanup_needed": False,
            "failed_test_cases": [{"id": "same::failure"}] if status == "failed" else [],
            "test_case_ids": ["same::failure"],
            "elapsed_seconds": 2,
        }
        for name in ("units", "functional")
    ]
    directory.mkdir(parents=True, exist_ok=True)
    for phase in phases:
        failure = '<failure message="failure"/>' if status == "failed" else ""
        (directory / f"{phase['name']}.xml").write_text(
            f'<testsuite><testcase classname="same" name="failure">{failure}</testcase></testsuite>',
            encoding="utf-8",
        )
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


@pytest.mark.parametrize("kind", ["cleanup", "timeout", "exit", "missing_cleanup", "empty", "bad_count"])
def test_phase_requires_complete_clean_execution(kind: str):
    phase = {
        runner.RETURN_CODE: 0,
        "timed_out": False,
        "cleanup_needed": False,
        "tests": 1,
        "failures": 0,
        "errors": 0,
        "skipped": 0,
        "failed_test_cases": [],
    }
    assert runner.phase_is_clean(phase)
    if kind == "cleanup":
        phase["cleanup_needed"] = True
    elif kind == "timeout":
        phase["timed_out"] = True
    elif kind == "exit":
        phase[runner.RETURN_CODE] = 1
    elif kind == "missing_cleanup":
        del phase["cleanup_needed"]
    elif kind == "empty":
        phase["tests"] = 0
    else:
        phase["tests"] = True
    assert not runner.phase_is_clean(phase)


@pytest.mark.parametrize(
    "kind", ["skip", "cleanup", "raw_skip", "raw_missing", "raw_failure", "raw_count", "raw_identity"]
)
def test_saved_passing_status_cannot_hide_unclean_or_different_raw_result(tmp_path, kind: str):
    _report(tmp_path / "one", 1, "passed")
    path = tmp_path / "one" / "iteration.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    if kind in {"skip", "cleanup"}:
        report["phases"][0]["skipped" if kind == "skip" else "cleanup_needed"] = 1 if kind == "skip" else True
        runner.write_json(path, report)
    else:
        raw = path.parent / "units.xml"
        if kind == "raw_missing":
            raw.unlink()
        else:
            child = {"raw_skip": "<skipped/>", "raw_failure": "<failure/>", "raw_count": "", "raw_identity": ""}[kind]
            second = '<testcase classname="other" name="second"/>' if kind == "raw_count" else ""
            owner = "wrong" if kind == "raw_identity" else "same"
            raw.write_text(
                f'<testsuite><testcase classname="{owner}" name="failure">{child}</testcase>{second}</testsuite>'
            )
    summary = runner.aggregate_reports(tmp_path, 1, "source", "harness")
    assert summary["status"] == "failed"
    assert summary["problems"]
    assert not summary["passed_iterations"]


@pytest.mark.parametrize("kind", ["skip", "cleanup"])
def test_iteration_preserves_skips_and_cleanup_with_distinct_outcomes(tmp_path, monkeypatch, kind: str):
    seen = []

    def execute(_command, _repository, _environment, log, _timeout):
        name = log.stem
        seen.append(name)
        log.write_text("retained phase output")
        skipped = '<skipped message="controlled skip"/>' if name == "units" and kind == "skip" else ""
        log.with_suffix(".xml").write_text(
            f'<testsuite><testcase classname="{name}" name="case">{skipped}</testcase></testsuite>'
        )
        return {
            runner.RETURN_CODE: 0,
            "timed_out": False,
            "cleanup_needed": name == "units" and kind == "cleanup",
            "elapsed_seconds": 0.0,
        }

    monkeypatch.setattr(runner, "execute", execute)
    result = runner.run_iteration(tmp_path, tmp_path / "out", 1, 73, "source", "harness")
    assert seen == ["units", "functional"]
    expected_status = "passed" if kind == "skip" else "failed"
    assert result["status"] == expected_status
    assert [phase["status"] for phase in result["phases"]] == [expected_status, "passed"]
    summary = runner.aggregate_reports(tmp_path / "out", 1, "source", "harness")
    assert summary["status"] == expected_status
    assert summary["test_totals"] == {"tests": 2, "failures": 0, "errors": 0, "skipped": int(kind == "skip")}
    assert summary["problems"] == []
    assert (tmp_path / "out/units.xml").exists()
    assert (tmp_path / "out/units.log").read_text() == "retained phase output"
    assert result["phases"][0]["skipped" if kind == "skip" else "cleanup_needed"]


@pytest.mark.parametrize("cases", ['<testcase name="same"/><testcase name="same"/>', '<testcase classname="missing"/>'])
def test_raw_junit_rejects_duplicate_or_missing_case_identity(tmp_path, cases):
    path = tmp_path / "cases.xml"
    path.write_text(f"<testsuite>{cases}</testsuite>")
    assert runner.junit_result(path)["report_error"] == "Missing or duplicate test identity"


def test_aggregate_compares_raw_identity_cohort_between_clean_iterations(tmp_path):
    _report(tmp_path / "one", 1, "passed")
    _report(tmp_path / "two", 2, "passed")
    path = tmp_path / "two/iteration.json"
    report = json.loads(path.read_text())
    report["phases"][0]["test_case_ids"] = ["different::case"]
    runner.write_json(path, report)
    (path.parent / "units.xml").write_text('<testsuite><testcase classname="different" name="case"/></testsuite>')
    summary = runner.aggregate_reports(tmp_path, 2, "source", "harness")
    assert summary["status"] == "failed"
    assert summary["problems"] == ["Test identity cohort changed for units in iteration 2"]


@pytest.mark.parametrize("expected", [0, 101, True])
def test_aggregate_rejects_invalid_expected_iteration_count(tmp_path, expected):
    with pytest.raises(ValueError, match="between 1 and 100"):
        runner.aggregate_reports(tmp_path, expected, "source", "harness")


def test_boolean_iteration_cannot_acknowledge_first_integer_iteration(tmp_path):
    _report(tmp_path / "one", True, "passed")
    summary = runner.aggregate_reports(tmp_path, 1, "source", "harness")
    assert summary["status"] == "failed"
    assert summary["missing_iterations"] == [1]
    assert summary["problems"]


@pytest.mark.parametrize("skipped", [0, 1, 2])
def test_valid_skips_do_not_fail_an_otherwise_clean_phase(skipped: int):
    phase = {
        runner.RETURN_CODE: 0,
        "timed_out": False,
        "cleanup_needed": False,
        "tests": 2,
        "failures": 0,
        "errors": 0,
        "skipped": skipped,
        "failed_test_cases": [],
    }
    assert runner.phase_is_clean(phase)


@pytest.mark.parametrize("skipped", [-1, 3, True, None, "1"])
def test_invalid_skip_count_cannot_make_a_phase_clean(skipped):
    phase = {
        runner.RETURN_CODE: 0,
        "timed_out": False,
        "cleanup_needed": False,
        "tests": 2,
        "failures": 0,
        "errors": 0,
        "skipped": skipped,
        "failed_test_cases": [],
    }
    assert not runner.phase_is_clean(phase)


@pytest.mark.parametrize("has_failure", [False, True], ids=["skip-only", "skip-with-failure"])
def test_real_skips_remain_visible_without_masking_assertion_failures(tmp_path, has_failure: bool):
    units = tmp_path / "test_units.py"
    units.write_text("def test_pass():\n    assert True\n", encoding="utf-8")
    functional = tmp_path / "test_functional.py"
    functional.write_text(
        "import pytest\n\ndef test_optional():\n    pytest.skip('optional dependency absent')\n"
        + ("\ndef test_failure():\n    assert False, 'retained assertion'\n" if has_failure else ""),
        encoding="utf-8",
    )
    phases = [
        runner.Phase(name, ("-q", "-o", "addopts=", str(source)), 30)
        for name, source in (("units", units), ("functional", functional))
    ]
    destination = tmp_path / "reports"
    report = runner.run_iteration(tmp_path, destination, 1, 73, "source", "harness", phases)
    expected_status = "failed" if has_failure else "passed"
    assert report["status"] == expected_status
    assert [phase["status"] for phase in report["phases"]] == ["passed", expected_status]
    summary = runner.aggregate_reports(destination, 1, "source", "harness")
    assert summary["status"] == expected_status
    assert summary["test_totals"] == {
        "tests": 2 + int(has_failure),
        "failures": int(has_failure),
        "errors": 0,
        "skipped": 1,
    }
    assert summary["failed_iterations"] == ([1] if has_failure else [])
    assert summary["passed_iterations"] == ([] if has_failure else [1])
    assert summary["problems"] == []
    assert summary["failed_test_counts"] == ({"test_functional::test_failure": 1} if has_failure else {})
    markdown = runner.markdown_summary(summary)
    assert "1 skipped." in markdown
    assert "Skipped cases are retained and counted separately" in markdown
    assert "optional dependency absent" in (destination / "functional.xml").read_text(encoding="utf-8")
