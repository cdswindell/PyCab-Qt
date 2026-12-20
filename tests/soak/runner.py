#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Run and summarize isolated, failure-preserving Linux regression iterations."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
from importlib import metadata
import json
import os
from pathlib import Path
import platform
import signal
import subprocess
import sys
import time
from typing import Any, Sequence
from xml.etree import ElementTree


class Phase:
    def __init__(self, name: str, arguments: tuple[str, ...], timeout_seconds: float, native: bool = False):
        self.name = name
        self.arguments = arguments
        self.timeout_seconds = timeout_seconds
        self.native = native


PHASE_POLICY = "units-and-functional-v3"
DIAGNOSTIC_WORKFLOW = "qt-performance.yml"
# Preserve the subprocess API field in retained JSON artifacts.
# noinspection SpellCheckingInspection
RETURN_CODE = "returncode"

# Two Qt applications leave CPU headroom for rendering and background work.
# Four parallel full Deck startups reproduced 20-second child timeouts after
# assertions completed; reducing concurrency preserves every test and deadline.
PHASES = (
    Phase("units", ("-vv", "-o", "faulthandler_timeout=60"), 300),
    Phase(
        "functional",
        (
            "-o",
            "addopts=",
            "-m",
            "qt_gui and not qt_performance",
            "-n",
            "2",
            "--dist=loadfile",
            "-vv",
            "--tb=short",
            "-o",
            "faulthandler_timeout=120",
        ),
        1800,
        True,
    ),
)


def plan(iterations: int, seed_start: int) -> dict:
    if not 1 <= iterations <= 100:
        raise ValueError("Use between 1 and 100 iterations")
    if not 0 <= seed_start <= 4_294_967_295 - iterations + 1:
        raise ValueError("Every Python hash seed must be an unsigned 32-bit integer")
    return {"include": [{"iteration": index, "seed": seed_start + index - 1} for index in range(1, iterations + 1)]}


def package_versions() -> dict[str, str]:
    versions = {}
    for name in ("pycab-qt-nogpio", "pytrain-ogr-nogpio", "PySide6", "pygame-ce", "pytest", "pytest-xdist"):
        try:
            versions[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            versions[name] = "not installed"
    return versions


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def cleanup_process_group(process: subprocess.Popen, grace_seconds: float = 2) -> bool:
    """Retire only this phase's private process group, including orphaned children."""
    try:
        os.killpg(process.pid, signal.SIGTERM)
    except ProcessLookupError:
        return False
    deadline = time.monotonic() + grace_seconds
    while time.monotonic() < deadline:
        process.poll()
        try:
            os.killpg(process.pid, 0)
        except ProcessLookupError:
            return True
        except PermissionError:
            # macOS may deny probing a private group after its leader was reaped.
            process.wait(timeout=grace_seconds)
            return True
        time.sleep(0.05)
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    return True


def execute(
    command: list[str], repository: Path, environment: dict[str, str], log: Path, timeout_seconds: float
) -> dict:
    started = time.monotonic()
    process = None
    timed_out = False
    cleanup_needed = False
    with log.open("w", encoding="utf-8") as output:
        output.write("Command: " + json.dumps(command) + "\n")
        output.flush()
        try:
            process = subprocess.Popen(
                command,
                cwd=repository,
                env=environment,
                stdout=output,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            try:
                process.wait(timeout=timeout_seconds)
            except subprocess.TimeoutExpired:
                timed_out = True
                output.write(f"\nSOAK TIMEOUT after {timeout_seconds:g} seconds\n")
                output.flush()
        except OSError as error:
            output.write(f"\nUnable to start phase: {error}\n")
            return {
                RETURN_CODE: 127,
                "timed_out": False,
                "elapsed_seconds": time.monotonic() - started,
                "error": str(error),
            }
        finally:
            if process is not None:
                cleanup_needed = cleanup_process_group(process)
                process.wait()
    assert process is not None, "A completed phase must own its process"
    return {
        RETURN_CODE: process.returncode,
        "timed_out": timed_out,
        "elapsed_seconds": time.monotonic() - started,
        "cleanup_needed": cleanup_needed,
        "pid": process.pid,
    }


def junit_result(path: Path) -> dict:
    result: dict[str, Any] = {
        "tests": 0,
        "failures": 0,
        "errors": 0,
        "skipped": 0,
        "failed_test_cases": [],
        "test_case_ids": [],
    }
    try:
        tree = ElementTree.parse(path)
    except (OSError, ElementTree.ParseError) as error:
        return dict(result, report_error=str(error))
    for case in tree.iter("testcase"):
        result["tests"] += 1
        identity = case.get("classname", "") + "::" + case.get("name", "")
        if not case.get("name") or identity in result["test_case_ids"]:
            result["report_error"] = "Missing or duplicate test identity"
        result["test_case_ids"].append(identity)
        if case.find("skipped") is not None:
            result["skipped"] += 1
        for kind in ("failure", "error"):
            for failure in case.findall(kind):
                result["failures" if kind == "failure" else "errors"] += 1
                result["failed_test_cases"].append(
                    {
                        "id": case.get("classname", "") + "::" + case.get("name", ""),
                        "kind": kind,
                        "message": failure.get("message", "")[:1000],
                    }
                )
    if not result["tests"]:
        result["report_error"] = "The phase produced no test cases"
    return result


def phase_is_clean(phase: dict) -> bool:
    """Require successful execution and complete evidence; report skips separately."""
    return (
        type(phase.get(RETURN_CODE)) is int
        and phase[RETURN_CODE] == 0
        and phase.get("timed_out") is False
        and phase.get("cleanup_needed") is False
        and not phase.get("report_error")
        and type(phase.get("tests")) is int
        and phase["tests"] > 0
        and all(type(phase.get(key)) is int and phase[key] == 0 for key in ("failures", "errors"))
        and type(phase.get("skipped")) is int
        and 0 <= phase["skipped"] <= phase["tests"]
        and phase.get("failed_test_cases") == []
    )


def run_iteration(
    repository: Path,
    output: Path,
    iteration: int,
    seed: int,
    source_sha: str,
    harness_sha: str,
    phases: Sequence[Phase] = PHASES,
) -> dict:
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    profile = output / "profile"
    environment = dict(os.environ, PYTHONHASHSEED=str(seed), PYTHONUNBUFFERED="1")
    for variable, name in (("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache"), ("XDG_DATA_HOME", "data")):
        directory = profile / name
        directory.mkdir(parents=True, exist_ok=True)
        environment[variable] = str(directory)
    result: dict[str, Any] = {
        "iteration": iteration,
        "seed": seed,
        "source_sha": source_sha,
        "harness_sha": harness_sha,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "python": sys.version,
        "platform": platform.platform(),
        "runner_image": os.environ.get("ImageVersion", "unknown"),
        "packages": package_versions(),
        "ordering": "Default pytest collection order; two-worker loadfile scheduling for functional GUI tests",
        "phase_policy": PHASE_POLICY,
        "diagnostics": {"status": "not_run", "workflow": DIAGNOSTIC_WORKFLOW},
        "phases": [],
        "status": "running",
    }
    record = output / "iteration.json"
    write_json(record, result)
    for phase in phases:
        phase_environment = dict(environment)
        if phase.native:
            phase_environment.update(QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
        junit = output / f"{phase.name}.xml"
        command = [sys.executable, "-m", "pytest", *phase.arguments, f"--junitxml={junit}"]
        print(f"Iteration {iteration}, seed {seed}: starting {phase.name}", flush=True)
        execution = execute(command, repository, phase_environment, output / f"{phase.name}.log", phase.timeout_seconds)
        report = junit_result(junit)
        phase_result = dict(vars(phase), **execution, **report)
        phase_result["status"] = "passed" if phase_is_clean(phase_result) else "failed"
        result["phases"].append(phase_result)
        write_json(record, result)
        print(
            f"Iteration {iteration}: {phase.name} {phase_result['status']} ({execution['elapsed_seconds']:.2f}s)",
            flush=True,
        )
    result["status"] = (
        "passed" if result["phases"] and all(phase["status"] == "passed" for phase in result["phases"]) else "failed"
    )
    result["finished_at"] = datetime.now(timezone.utc).isoformat()
    write_json(record, result)
    return result


def aggregate_reports(directory: Path, expected: int, source_sha: str, harness_sha: str) -> dict:
    if type(expected) is not int or not 1 <= expected <= 100:
        raise ValueError("Use between 1 and 100 expected iterations")
    reports = {}
    problems = []
    for path in sorted(directory.rglob("iteration.json")):
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
            index = report["iteration"]
            if type(index) is not int or not 1 <= index <= expected or index in reports:
                raise ValueError(f"Duplicate or invalid iteration number: {index}")
            if report["source_sha"] != source_sha or report["harness_sha"] != harness_sha:
                raise ValueError(f"Source/harness mismatch in iteration {index}")
            if report.get("status") not in {"passed", "failed", "running"}:
                raise ValueError(f"Invalid status in iteration {index}")
            if report.get("phase_policy") != PHASE_POLICY:
                raise ValueError(f"Unexpected phase policy in iteration {index}")
            phases = report.get("phases")
            if not isinstance(phases, list):
                raise ValueError(f"Invalid phase reports in iteration {index}")
            if report["status"] == "passed" and (
                len(phases) != len(PHASES)
                or {phase.get("name") for phase in phases} != {phase.name for phase in PHASES}
                or any(phase.get("status") != "passed" or not phase_is_clean(phase) for phase in phases)
            ):
                raise ValueError(f"Incomplete or unclean passing report in iteration {index}")
            if report["status"] == "passed":
                for phase in phases:
                    raw = junit_result(path.parent / f"{phase['name']}.xml")
                    fields = ("tests", "failures", "errors", "skipped", "failed_test_cases", "test_case_ids")
                    if raw.get("report_error") or any(raw[key] != phase.get(key) for key in fields):
                        raise ValueError(f"Raw JUnit mismatch for {phase['name']} in iteration {index}")
            reports[index] = report
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            problems.append(f"{path}: {error}")
    cohort = {}
    for index, report in sorted(reports.items()):
        if report["status"] != "passed":
            continue
        for phase in report["phases"]:
            identities = sorted(phase["test_case_ids"])
            if phase["name"] in cohort and identities != cohort[phase["name"]]:
                problems.append(f"Test identity cohort changed for {phase['name']} in iteration {index}")
            else:
                cohort[phase["name"]] = identities
    missing = [index for index in range(1, expected + 1) if index not in reports]
    passed = [index for index, report in reports.items() if report["status"] == "passed"]
    failed = [index for index, report in reports.items() if report["status"] != "passed"]
    test_failures = Counter()
    timings = []
    phase_failures = []
    totals = Counter()
    for index, report in sorted(reports.items()):
        iteration_failures = set()
        timings.append(
            {"iteration": index, "seconds": sum(phase.get("elapsed_seconds", 0) for phase in report.get("phases", []))}
        )
        for phase in report.get("phases", []):
            for key in ("tests", "failures", "errors", "skipped"):
                totals[key] += phase.get(key, 0)
            iteration_failures.update(failure["id"] for failure in phase.get("failed_test_cases", []))
            if phase["status"] != "passed":
                phase_failures.append(
                    {
                        "iteration": index,
                        "phase": phase["name"],
                        "seed": report.get("seed"),
                        RETURN_CODE: phase.get(RETURN_CODE),
                        "timed_out": phase.get("timed_out", False),
                        "report_error": phase.get("report_error"),
                    }
                )
        test_failures.update(iteration_failures)
    return {
        "source_sha": source_sha,
        "harness_sha": harness_sha,
        "phase_policy": PHASE_POLICY,
        "diagnostics": {"status": "not_included", "workflow": DIAGNOSTIC_WORKFLOW, "source_sha": source_sha},
        "expected_iterations": expected,
        "reported_iterations": len(reports),
        "passed_iterations": sorted(passed),
        "failed_iterations": sorted(failed),
        "missing_iterations": missing,
        "problems": problems,
        "test_totals": dict(totals),
        "failed_test_counts": dict(test_failures.most_common()),
        "phase_failures": phase_failures,
        "timings": timings,
        "status": "passed" if len(passed) == expected and not problems else "failed",
    }


def markdown_summary(result: dict) -> str:
    lines = [
        "# Linux Qt soak results",
        "",
        f"Source: `{result['source_sha']}`",
        f"Harness: `{result['harness_sha']}`",
        "",
        f"Iterations: **{len(result['passed_iterations'])} passed**, **{len(result['failed_iterations'])} failed**, "
        f"**{len(result['missing_iterations'])} missing** / {result['expected_iterations']} requested.",
        "",
        "Functional policy: units plus native GUI tests excluding `qt_performance`.",
        f"Test cases: {result['test_totals'].get('tests', 0)} reported, "
        f"{result['test_totals'].get('failures', 0)} failures, "
        f"{result['test_totals'].get('errors', 0)} errors, "
        f"{result['test_totals'].get('skipped', 0)} skipped.",
        "Skipped cases are retained and counted separately; they do not fail an iteration.",
        "Performance diagnostics are not included or claimed passed; "
        "run `qt-performance.yml` separately on the same source SHA.",
        "Every iteration retains its seed, package versions, phase logs, and JUnit reports in its artifact.",
        "",
    ]
    if result["timings"]:
        durations = [float(item["seconds"]) for item in result["timings"]]
        lines += [
            f"Phase runtime per iteration: {min(durations):.1f}–{max(durations):.1f} seconds; "
            f"{sum(durations):.1f} total runner seconds.",
            "",
        ]
    if result["failed_test_counts"]:
        lines += ["## Failing test frequency", "", "| Test case | Failed iterations |", "| --- | ---: |"]
        lines += [
            f"| `{name.replace('|', '&#124;')}` | {count} |" for name, count in result["failed_test_counts"].items()
        ]
    if result["phase_failures"]:
        lines += [
            "",
            "## Failed phases",
            "",
            "| Iteration | Seed | Phase | Exit | Timeout |",
            "| ---: | ---: | --- | ---: | --- |",
        ]
        lines += [
            f"| {phase['iteration']} | {phase['seed']} | {phase['phase']} | "
            f"{phase[RETURN_CODE]} | {phase['timed_out']} |"
            for phase in result["phase_failures"]
        ]
    if result["missing_iterations"]:
        lines += ["", "Missing iteration reports: " + ", ".join(map(str, result["missing_iterations"]))]
    if result["problems"]:
        lines += ["", "## Report problems", "", *[f"- {problem}" for problem in result["problems"]]]
    return "\n".join(lines) + "\n"


def append_step_summary(text: str) -> None:
    destination = os.environ.get("GITHUB_STEP_SUMMARY")
    if destination:
        with Path(destination).open("a", encoding="utf-8") as output:
            output.write(text)


def lock_environment(output: Path, wheel: Path, source_sha: str, harness_sha: str) -> None:
    output.mkdir(parents=True, exist_ok=True)
    pins = {
        distribution.metadata["Name"].lower().replace("_", "-"): distribution.version
        for distribution in metadata.distributions()
    }
    pins.pop("pip", None)
    pins.pop("pycab-qt-nogpio", None)
    (output / "requirements-soak.txt").write_text(
        "".join(f"{name}=={version}\n" for name, version in sorted(pins.items())), encoding="utf-8"
    )
    write_json(
        output / "environment.json",
        {
            "source_sha": source_sha,
            "harness_sha": harness_sha,
            "python": sys.version,
            "packages": package_versions(),
            "wheel": wheel.name,
            "wheel_sha256": hashlib.sha256(wheel.read_bytes()).hexdigest(),
        },
    )


def git_sha(repository: Path) -> str:
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repository, text=True).strip()


def main(arguments=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    planning = commands.add_parser("plan")
    planning.add_argument("--iterations", type=int, required=True)
    planning.add_argument("--seed-start", type=int, required=True)
    locking = commands.add_parser("lock")
    locking.add_argument("--output", type=Path, required=True)
    locking.add_argument("--wheel", type=Path, required=True)
    checking = commands.add_parser("check-inputs")
    checking.add_argument("--directory", type=Path, required=True)
    running = commands.add_parser("run")
    running.add_argument("--repository", type=Path, required=True)
    running.add_argument("--output", type=Path, required=True)
    running.add_argument("--iteration", type=int, required=True)
    running.add_argument("--seed", type=int, required=True)
    gathering = commands.add_parser("aggregate")
    gathering.add_argument("--directory", type=Path, required=True)
    gathering.add_argument("--output", type=Path, required=True)
    gathering.add_argument("--expected", type=int, required=True)
    for command in (locking, checking, running, gathering):
        command.add_argument("--source-sha", required=True)
        command.add_argument("--harness-sha", required=True)
    args = parser.parse_args(arguments)
    if args.command == "plan":
        try:
            print(json.dumps(plan(args.iterations, args.seed_start), separators=(",", ":")))
        except ValueError as error:
            parser.error(str(error))
    elif args.command == "lock":
        lock_environment(args.output, args.wheel, args.source_sha, args.harness_sha)
    elif args.command == "check-inputs":
        inputs = json.loads((args.directory / "environment.json").read_text(encoding="utf-8"))
        if inputs["source_sha"] != args.source_sha or inputs["harness_sha"] != args.harness_sha:
            parser.error("The downloaded inputs do not match this campaign's pinned revisions")
        wheel = args.directory / inputs["wheel"]
        if hashlib.sha256(wheel.read_bytes()).hexdigest() != inputs["wheel_sha256"]:
            parser.error("The downloaded wheel checksum does not match the prepared inputs")
    elif args.command == "run":
        if platform.system() != "Linux":
            parser.error("Run the native soak on Linux")
        if git_sha(args.repository) != args.source_sha:
            parser.error("The source checkout does not match the pinned revision")
        result = run_iteration(
            args.repository, args.output, args.iteration, args.seed, args.source_sha, args.harness_sha
        )
        append_step_summary(
            f"## Iteration {args.iteration}: {result['status']}\n\nSeed: `{args.seed}`. Source: `{args.source_sha}`.\n"
        )
        return int(result["status"] != "passed")
    else:
        result = aggregate_reports(args.directory, args.expected, args.source_sha, args.harness_sha)
        write_json(args.output / "summary.json", result)
        summary = markdown_summary(result)
        (args.output / "summary.md").write_text(summary, encoding="utf-8")
        append_step_summary(summary)
        print(summary)
        return int(result["status"] != "passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
