"""Filtered GUI checks must retain failures and isolate timing measurements."""

from types import SimpleNamespace

import pytest

from tests.ui import run_gui_suite


@pytest.mark.parametrize(("functional", "performance", "expected"), [(0, 5, 0), (5, 0, 0), (5, 5, 5), (0, 1, 1)])
def test_filtered_phases_preserve_failures_and_only_skip_empty_selections(
    monkeypatch, functional, performance, expected
):
    results = iter((functional, performance))
    monkeypatch.setattr(
        run_gui_suite.subprocess, "run", lambda _command, **_kwargs: SimpleNamespace(returncode=next(results))
    )
    assert run_gui_suite.main(["tests/ui/selected.py"]) == expected
    assert next(results, None) is None, "Both selected phases must have been evaluated"


def test_functional_failure_does_not_start_performance_checks(monkeypatch):
    calls = []

    def run(command, **_kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=1)

    monkeypatch.setattr(run_gui_suite.subprocess, "run", run)
    assert run_gui_suite.main(["tests"]) == 1
    assert len(calls) == 1


def test_user_filters_and_worker_override_apply_without_parallelizing_benchmarks(monkeypatch):
    calls = []

    def run(command, **_kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=0)

    monkeypatch.setattr(run_gui_suite.subprocess, "run", run)
    assert run_gui_suite.main(["tests/ui/selected.py", "-k", "reset", "-m", "custom", "-n", "4"]) == 0
    functional, performance = calls
    assert "tests/ui/selected.py" in functional and "tests/ui/selected.py" in performance
    assert functional[functional.index("-k") + 1] == performance[performance.index("-k") + 1] == "reset"
    assert functional[-1] == "(qt_gui and not qt_performance) and (custom)"
    assert performance[performance.index("-m", 2) + 1] == "(qt_performance) and (custom)"
    assert functional[functional.index("-n", functional.index("-k")) + 1] == "4"
    assert performance[-3:] == ["-n", "0", "-s"]
