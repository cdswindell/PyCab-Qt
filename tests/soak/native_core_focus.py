"""Finite exposure of the original accessory case; not acceptance or retries."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from time import monotonic, sleep
from xml.etree import ElementTree

from native_core_evidence import EvidenceError, identity, retire_tree, save

TARGET = "tests/ui/test_qt_accessory_snapshot.py::test_native_deck_operating_snapshot_does_not_block_both_panes"
BASELINE = "d9233929823e2b70229e4726e74e5dd7c4dbdf76"
CASE_PARENT_CAP = 45
EXPERIMENT_CAP = 1800


def command(output):
    return [
        sys.executable,
        "-m",
        "pytest",
        "-o",
        "addopts=",
        "-m",
        "qt_gui",
        "-n",
        "0",
        "-vv",
        "--tb=short",
        "-o",
        "faulthandler_timeout=120",
        f"--junitxml={output / 'case.xml'}",
        TARGET,
    ]


# Receipts preserve the exact subprocess API field names.
# noinspection SpellCheckingInspection
def case_result(item, finished: float | None = None):
    result = {key: item[key] for key in ("invocation", "pid", "birth_ticks", "started_at")}
    finished = monotonic() if finished is None else finished
    result.update(
        finished_at=finished,
        returncode=item["process"].returncode,
        elapsed_seconds=finished - item["started_at"],
        orchestrator_failure=item.get("orchestrator_failure"),
    )
    path = item["directory"] / "case.xml"
    try:
        if not path.exists():
            raise EvidenceError("Missing original target JUnit outcome")
        cases = list(ElementTree.parse(path).getroot().iter("testcase"))
        if (
            len(cases) != 1
            or cases[0].get("classname") != "tests.ui.test_qt_accessory_snapshot"
            or cases[0].get("name") != TARGET.split("::")[1]
        ):
            raise EvidenceError("Focused invocation did not run exactly the original target")
        case = cases[0]
        duration = case.get("time")
        if duration is None:
            raise EvidenceError("Original target duration is missing")
        result["test"] = {
            "seconds": float(duration),
            "failure": case.findtext("failure"),
            "error": case.findtext("error"),
            "skipped": case.find("skipped") is not None,
        }
        result["passed"] = (
            result["returncode"] == 0
            and case.find("failure") is None
            and case.find("error") is None
            and case.find("skipped") is None
            and result["orchestrator_failure"] is None
        )
    except (OSError, ValueError, TypeError, ElementTree.ParseError, EvidenceError) as error:
        result.update(passed=False, evidence_failure=type(error).__name__ + ": " + str(error))
    save(item["directory"] / "result.json", result)
    return result


def propagate(primary, errors):
    cancellations = [error for _label, error in errors if not isinstance(error, Exception)]
    selected = primary
    if selected is None:
        selected = cancellations[0] if cancellations else (errors[0][1] if errors else None)
    elif isinstance(selected, Exception) and cancellations:
        selected = cancellations[0]
    if selected is not None:
        for label, error in errors:
            if error is not selected:
                # Secondary reporting cannot replace the selected cancellation or failure.
                # noinspection PyBroadException
                try:
                    selected.add_note(label + ": " + type(error).__name__)
                except BaseException:
                    pass
        raise selected


def run_focus(repository, output, cores, *, count=100, workers=4, seed=12319, factory=None, clock=None, pause=None):
    if not 1 <= count <= 100 or not 1 <= workers <= 4 or seed != 12319:
        raise EvidenceError("Unreviewed focused exposure limits or seed")
    factory = subprocess.Popen if factory is None else factory
    clock = monotonic if clock is None else clock
    pause = sleep if pause is None else pause
    output.mkdir(parents=True, exist_ok=True)
    environment = dict(
        os.environ,
        PYTHONHASHSEED=str(seed),
        PYTHONUNBUFFERED="1",
        QT_QPA_PLATFORM="offscreen",
        QT_QUICK_BACKEND="software",
    )
    for variable, name in (("XDG_CONFIG_HOME", "config"), ("XDG_CACHE_HOME", "cache"), ("XDG_DATA_HOME", "data")):
        directory = output / "profile" / name
        directory.mkdir(parents=True, exist_ok=True)
        environment[variable] = str(directory)
    if environment.get("PYTRAIN_QT_ACCESSORY_NATIVE_DIAGNOSTIC"):
        raise EvidenceError("Source-recompiled observer must not leak into the original workload")
    active, outcomes = {}, []
    admitted = 0
    stopped = None
    started = clock()
    primary = None
    descriptor = {
        "target": TARGET,
        "baseline": BASELINE,
        "seed": seed,
        "maximum_invocations": count,
        "maximum_native_workers": workers,
        "original_child_cap_seconds": 20,
        "case_parent_guard_seconds": CASE_PARENT_CAP,
        "experiment_guard_seconds": EXPERIMENT_CAP,
        "focused_exposure": True,
        "acceptance_run": False,
        "retry_to_green": False,
        "runtime_source_wrapped": False,
        "admitted": [],
        "maximum_active_observed": 0,
        "outcomes": outcomes,
    }
    save(output / "experiment.json", descriptor)
    # Preserve original outcomes and cancellation while retiring only owned process trees.
    # noinspection PyBroadException
    try:
        while active or (admitted < count and stopped is None):
            found = sorted(path.name for path in cores.glob("core.*"))
            if found and stopped is None:
                stopped = {"reason": "core-observed", "files": found, "observed_at": clock()}
                print("FOCUS_STOP_ADMISSION " + json.dumps(stopped), flush=True)
            for index, item in list(active.items()):
                process = item["process"]
                if process.poll() is None and clock() - item["started_at"] >= CASE_PARENT_CAP:
                    item["orchestrator_failure"] = "Pytest parent guard exceeded; original child cap unchanged"
                    retire_tree(process, [])
                if process.poll() is not None:
                    item["stream"].close()
                    result = case_result(item, clock())
                    outcomes.append(result)
                    del active[index]
                    print("FOCUS_OUTCOME " + json.dumps(result), flush=True)
                    if not result["passed"] and stopped is None:
                        stopped = {
                            "reason": "first-nonzero-or-incomplete-outcome",
                            "invocation": index,
                            "observed_at": clock(),
                        }
            if clock() - started >= EXPERIMENT_CAP:
                raise EvidenceError("Focused experiment deadline reached; no further admission")
            while stopped is None and admitted < count and len(active) < workers:
                # Check again immediately before each admission; never wait for a green outcome.
                found = sorted(path.name for path in cores.glob("core.*"))
                if found:
                    stopped = {"reason": "core-observed", "files": found, "observed_at": clock()}
                    break
                admitted += 1
                directory = output / f"invocation-{admitted:03d}"
                directory.mkdir()
                stream = (directory / "pytest.log").open("w")
                try:
                    process = factory(
                        command(directory),
                        cwd=repository,
                        env=environment,
                        stdout=stream,
                        stderr=subprocess.STDOUT,
                        start_new_session=True,
                    )
                except BaseException:
                    stream.close()
                    raise
                token = identity(process.pid)
                item = {
                    "invocation": admitted,
                    "pid": process.pid,
                    "birth_ticks": token["birth_ticks"] if token is not None else None,
                    "started_at": clock(),
                    "process": process,
                    "stream": stream,
                    "directory": directory,
                }
                active[admitted] = item
                descriptor["maximum_active_observed"] = max(descriptor["maximum_active_observed"], len(active))
                descriptor["admitted"].append(
                    {key: item[key] for key in ("invocation", "pid", "birth_ticks", "started_at")}
                )
                print("FOCUS_ADMITTED " + str(admitted) + " pid=" + str(process.pid), flush=True)
            descriptor.update(stop_admission=stopped, active=list(active), completed=len(outcomes))
            save(output / "experiment.json", descriptor)
            if active:
                pause(0.05)
    except BaseException as error:
        primary = error
    finally:
        cleanup_errors = []
        unretired = []

        def attempt(label, operation):
            # Every admitted peer must receive cleanup even if an earlier action is canceled.
            # noinspection PyBroadException
            try:
                return operation()
            except BaseException as cleanup_error:
                cleanup_errors.append((label, cleanup_error))
                return None

        for index, item in list(active.items()):
            attempt("retire invocation " + str(index), lambda owned_item=item: retire_tree(owned_item["process"], []))
            if attempt("poll invocation " + str(index), item["process"].poll) is None:
                unretired.append(index)
            attempt("close invocation " + str(index), item["stream"].close)
            item["orchestrator_failure"] = "Experiment interrupted; not an original test verdict"
            result = attempt(
                "record invocation " + str(index), lambda owned_item=item: case_result(owned_item, clock())
            )
            if result is None:
                result = {key: item[key] for key in ("invocation", "pid", "birth_ticks", "started_at")}
                result.update(
                    returncode=item["process"].returncode,
                    passed=False,
                    evidence_failure="Interrupted outcome reporting; raw files retained",
                    orchestrator_failure=item["orchestrator_failure"],
                )
            outcomes.append(result)
        descriptor.update(
            stop_admission=stopped,
            active=[],
            unretired=unretired,
            completed=len(outcomes),
            cleanup_errors=[{"operation": label, "type": type(error).__name__} for label, error in cleanup_errors],
            elapsed_seconds=clock() - started,
            orchestrator_failure=type(primary).__name__ if primary else None,
        )
        descriptor["status"] = (
            "passed-no-reproduction"
            if (
                not stopped
                and not cleanup_errors
                and primary is None
                and len(outcomes) == count
                and all(item["passed"] for item in outcomes)
            )
            else "stopped-or-failed"
        )
        attempt("final descriptor", lambda: save(output / "experiment.json", descriptor))
    propagate(primary, cleanup_errors)
    return 0 if descriptor["status"] == "passed-no-reproduction" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--core-directory", type=Path, required=True)
    options = parser.parse_args()
    source = options.repository / "tests/ui/test_qt_accessory_snapshot.py"
    expected = subprocess.check_output(
        ["git", "-C", str(options.repository), "show", BASELINE + ":tests/ui/test_qt_accessory_snapshot.py"]
    )
    if source.read_bytes() != expected:
        raise EvidenceError("Original target source differs from the frozen baseline")
    save(
        options.output / "source.json",
        {"path": str(source), "sha256": hashlib.sha256(expected).hexdigest(), "baseline": BASELINE, "target": TARGET},
    )
    return run_focus(options.repository.resolve(), options.output.resolve(), options.core_directory.resolve())


if __name__ == "__main__":
    raise SystemExit(main())
