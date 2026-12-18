#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Manually expose the exact unit prefix and preserve native stacks on a hang."""

import argparse
import gc
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from time import monotonic
import xml.etree.ElementTree as ET

# Manual diagnostic requirements are declared in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

TARGET = "tests/ui/test_qt_admin_quit.py::test_quit_respects_node_selection_and_normal_shutdown[True-True]"
EXPECTED_CASES = 2114
EXPECTED_FULL_CASES = 3689


class _Prefix:
    def __init__(self, output: Path):
        self.output = output

    # Pytest requires this exact collection-hook API name.
    # noinspection SpellCheckingInspection
    @pytest.hookimpl(trylast=True)
    def pytest_collection_modifyitems(self, config: pytest.Config, items: list[pytest.Item]):
        index = next(i for i, item in enumerate(items) if item.nodeid == TARGET)
        omitted = items[index + 1 :]
        items[:] = items[: index + 1]
        config.hook.pytest_deselected(items=omitted)
        self.output.write_text(json.dumps([item.nodeid for item in items], indent=2) + "\n")


def _native_stack(pid: int, output: Path):
    command = [
        "sudo",
        "-n",
        "gdb",
        "--batch",
        "--pid",
        str(pid),
        "--ex",
        "set pagination off",
        "--ex",
        "thread apply all bt",
        "--ex",
        "detach",
    ]
    with output.open("w") as log:
        try:
            result = subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, timeout=8, check=False)
            log.write(f"\nDebugger return code: {result.returncode}\n")
        except (OSError, subprocess.TimeoutExpired) as error:
            log.write(f"\nUnable to capture native stack: {error}\n")


def _attempt(index: int, threshold: int, directory: Path, native_stack: bool, full_cli: bool):
    output = directory / f"attempt-{index}"
    output.mkdir()
    command = [
        sys.executable,
        "-m",
        "tests.ui.unit_connection_exposure",
        "--child",
        "--gc-threshold",
        str(threshold),
        "--output",
        str(output),
    ]
    expected_cases = EXPECTED_CASES
    if full_cli:
        command = [
            sys.executable,
            "-m",
            "pytest",
            "-vv",
            "-o",
            "faulthandler_timeout=10",
            f"--junitxml={output / 'units.xml'}",
        ]
        expected_cases = EXPECTED_FULL_CASES
    environment = dict(os.environ, PYTHONUNBUFFERED="1")
    for variable, name in (("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache"), ("XDG_DATA_HOME", "data")):
        profile = output / "profile" / name
        profile.mkdir(parents=True)
        environment[variable] = str(profile)
    timed_out = False
    with (output / "pytest.log").open("w") as log:
        process = subprocess.Popen(
            command, env=environment, stdout=log, stderr=subprocess.STDOUT, start_new_session=True
        )
        deadline = monotonic() + 60
        try:
            try:
                process.wait(timeout=45)
            except subprocess.TimeoutExpired:
                if native_stack:
                    _native_stack(process.pid, output / "native-stack.log")
                try:
                    process.wait(timeout=max(0, deadline - monotonic()))
                except subprocess.TimeoutExpired:
                    timed_out = True
        finally:
            if process.poll() is None:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                process.wait()
    xml = output / "units.xml"
    cases, failures, errors, skipped = 0, 0, 0, 0
    if xml.exists():
        tree = ET.parse(xml)
        cases = sum(1 for _ in tree.iter("testcase"))
        failures = sum(1 for _ in tree.iter("failure"))
        errors = sum(1 for _ in tree.iter("error"))
        skipped = sum(1 for _ in tree.iter("skipped"))
    # Preserve the subprocess API field spelling in the diagnostic receipt.
    # noinspection SpellCheckingInspection
    result = {
        "attempt": index,
        "gc_threshold": threshold,
        "returncode": process.returncode,
        "timed_out": timed_out,
        "tests": cases,
        "failures": failures,
        "errors": errors,
        "skipped": skipped,
        "mode": "full_pytest_cli" if full_cli else "selected_prefix",
        "expected_cases": expected_cases,
        "passed": process.returncode == 0
        and not timed_out
        and cases == expected_cases
        and failures == errors == skipped == 0,
    }
    (output / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--child", action="store_true")
    parser.add_argument("--attempts", type=int, default=40)
    parser.add_argument("--gc-threshold", type=int, default=0)
    parser.add_argument("--native-stack", action="store_true")
    parser.add_argument("--full-cli", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    output = options.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    if options.child:
        if options.gc_threshold:
            gc.set_threshold(options.gc_threshold, 10, 10)
        return pytest.main(
            ["-vv", "-o", "faulthandler_timeout=10", f"--junitxml={output / 'units.xml'}"],
            plugins=[_Prefix(output / "selected-nodes.json")],
        )
    assert options.attempts > 0 and options.gc_threshold >= 0
    assert not options.full_cli or options.gc_threshold == 0, "The full CLI preserves default collection settings"
    results = []
    for index in range(1, options.attempts + 1):
        result = _attempt(index, options.gc_threshold, output, options.native_stack, options.full_cli)
        results.append(result)
        print(json.dumps(result), flush=True)
        (output / "results.json").write_text(json.dumps(results, indent=2) + "\n")
        if not result["passed"]:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
