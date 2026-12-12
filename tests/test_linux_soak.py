"""Exercise diagnostic execution without hiding failures or losing later phases."""

import json
import os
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


def test_failure_retains_reports_and_does_not_prevent_later_phases(tmp_path):
    phases = []
    for name in ("units", "functional", "latency"):
        source = tmp_path / f"test_{name}.py"
        # The environment variable name is a Python-defined constant.
        # noinspection SpellCheckingInspection
        assertion = (
            "assert False, 'retained failure'" if name == "units" else "assert os.environ['PYTHONHASHSEED'] == '73'"
        )
        source.write_text(f"import os\n\ndef test_{name}():\n    {assertion}\n", encoding="utf-8")
        phases.append(runner.Phase(name, ("-q", "-o", "addopts=", str(source)), 30))
    destination = tmp_path / "results"
    report = runner.run_iteration(tmp_path, destination, 1, 73, "source", "harness", phases)
    assert report["status"] == "failed"
    assert [phase["status"] for phase in report["phases"]] == ["failed", "passed", "passed"]
    for name in ("units", "functional", "latency"):
        assert (destination / f"{name}.xml").is_file()
        assert (destination / f"{name}.log").is_file()
    summary = runner.aggregate_reports(destination, 1, "source", "harness")
    assert summary["status"] == "failed"
    assert summary["test_totals"]["tests"] == 3
    assert summary["failed_test_counts"] == {"test_units::test_units": 1}
    assert summary["failed_iterations"] == [1]
    assert "retained failure" in (destination / "units.log").read_text(encoding="utf-8")


def test_timeout_retains_partial_output_and_reaps_process(tmp_path):
    log = tmp_path / "timeout.log"
    result = runner.execute(
        [sys.executable, "-c", "import time; print('before sleep', flush=True); time.sleep(30)"],
        tmp_path,
        dict(os.environ),
        log,
        1,
    )
    assert result["timed_out"]
    assert result["returncode"] != 0
    assert "before sleep" in log.read_text(encoding="utf-8")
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
        for name in ("units", "functional", "latency")
    ]
    runner.write_json(
        directory / "iteration.json",
        {
            "iteration": iteration,
            "seed": iteration,
            "source_sha": "source",
            "harness_sha": "harness",
            "status": status,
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
    assert len(summary["phase_failures"]) == 6


@pytest.mark.parametrize("corruption", ["duplicate", "malformed", "revision", "empty"])
def test_aggregation_never_treats_invalid_reports_as_success(tmp_path, corruption):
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
