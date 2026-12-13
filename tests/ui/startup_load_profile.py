"""Diagnostic-only external process evidence for synchronous QML construction."""

import json
import os
import signal
from pathlib import Path
import subprocess
import sys
from time import monotonic, process_time, sleep, thread_time, time_ns


def process_stat(text):
    """Decode stable Linux stat fields despite spaces in the command name."""
    fields = text.rsplit(")", 1)[1].split()
    ticks = os.sysconf("SC_CLK_TCK")
    return {
        "state": fields[0],
        "cpu_seconds": (int(fields[11]) + int(fields[12])) / ticks,
        "start_ticks": int(fields[19]),
        "resident_pages": int(fields[21]),
        "processor": int(fields[36]),
    }


def _read(path):
    try:
        return Path(path).read_text()
    except OSError as error:
        return {"error": type(error).__name__, "errno": error.errno}


def _write(path, value):
    temporary = path.with_suffix(".temporary")
    temporary.write_text(json.dumps(value))
    temporary.replace(path)


def _stage(root):
    try:
        return json.loads((root / "stage.json").read_text())
    except (OSError, ValueError):
        return {}


# Linux kernel fields retain their documented /proc spelling.
# noinspection SpellCheckingInspection
def _sample(pid):
    proc = Path("/proc") / str(pid)
    stat = (proc / "stat").read_text()
    threads = {}
    for directory in (proc / "task").iterdir():
        try:
            threads[directory.name] = {
                **process_stat((directory / "stat").read_text()),
                "wchan": _read(directory / "wchan"),
                "schedstat": _read(directory / "schedstat"),
            }
        except FileNotFoundError:
            continue
    return {
        "monotonic": monotonic(),
        "pid": pid,
        "process": process_stat(stat),
        "threads": threads,
        "target_cgroup": _read(proc / "cgroup"),
        "cgroup_root_cpu_max": _read("/sys/fs/cgroup/cpu.max"),
        "cgroup_root_cpu_stat": _read("/sys/fs/cgroup/cpu.stat"),
        "cgroup_scope": "Root hierarchy only; do not infer the target quota from these counters",
        "cpu_pressure": _read("/proc/pressure/cpu"),
        "load_average": _read("/proc/loadavg"),
    }


def _target_state(pid, identity):
    try:
        status = process_stat((Path("/proc") / str(pid) / "stat").read_text())
    except FileNotFoundError:
        return None
    return status if status["start_ticks"] == identity else None


# Subprocess records retain their documented native field names.
# noinspection SpellCheckingInspection
def _native_stack(pid, root, identity):
    started = monotonic()
    result: dict[str, object] = {"attach_started": started, "timeout_seconds": 4}
    initial = _target_state(pid, identity)
    stage = _stage(root)
    permission = json.loads((root / "ptrace-permission.json").read_text())
    if (
        initial is None
        or initial["state"] in ("T", "t")
        or stage.get("phase") != "engine-load"
        or permission["returncode"]
    ):
        result.update(skipped=True, initial=initial, stage=stage, permission=permission)
        _write(root / "native-stack.json", result)
        return
    result.update(initial=initial, stage=stage)
    command = [
        "gdb",
        "--batch",
        "--nx",
        "-ex",
        "set pagination off",
        "-ex",
        f"attach {pid}",
        "-ex",
        "thread apply all bt 18",
        "-ex",
        "detach",
        "-ex",
        "quit",
    ]
    debugger_started = False
    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            close_fds=True,
            start_new_session=True,
            env=dict(os.environ, DEBUGINFOD_URLS=""),
        )
        debugger_started = True
        try:
            stdout, stderr = process.communicate(timeout=4)
        except subprocess.TimeoutExpired:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
            try:
                stdout, stderr = process.communicate(timeout=1)
            except subprocess.TimeoutExpired as error:

                def text(value):
                    return value.decode(errors="replace") if isinstance(value, bytes) else value or ""

                stdout, stderr = text(error.stdout), text(error.stderr)
                result["debugger_pipes_did_not_close_after_group_kill"] = True
                process.stdout.close()
                process.stderr.close()
            result["timed_out"] = True
        result.update(returncode=process.returncode, stdout=stdout, stderr=stderr)
    except OSError as error:
        result.update(error=type(error).__name__, errno=error.errno)
    finally:
        # Only resume the same child if the debugger introduced a stopped state.
        # Never signal a reused PID or a process that was already stopped.
        final = _target_state(pid, identity)
        if debugger_started and final is not None and final["state"] in ("T", "t"):
            os.kill(pid, signal.SIGCONT)
            result["resume_requested_for_same_owned_pid"] = True
        result["final_state"] = final
        result["final_stage"] = _stage(root)
    returned = monotonic()
    result["attach_returned"] = returned
    result["attach_overhead_seconds"] = returned - started
    result["interpretation"] = "Debugger pauses alter the diagnostic workload; this is not baseline timing"
    _write(root / "native-stack.json", result)


def watch(pid, root, identity):
    """Run outside the Qt child so GIL/native stalls cannot suppress evidence."""
    root = Path(root)
    started, attached = monotonic(), False
    try:
        with (root / "samples.jsonl").open("a", buffering=1) as output:
            while monotonic() - started < 60:
                try:
                    sample = _sample(pid)
                except FileNotFoundError:
                    output.write(json.dumps({"monotonic": monotonic(), "child_gone": True}) + "\n")
                    break
                current_identity = sample["process"]["start_ticks"]
                if identity != current_identity or sample["process"]["state"] == "Z":
                    output.write(json.dumps({"monotonic": monotonic(), "child_retired_or_pid_reused": True}) + "\n")
                    break
                stage = _stage(root)
                sample["stage"] = stage
                output.write(json.dumps(sample) + "\n")
                if not attached and stage.get("phase") == "engine-load" and monotonic() - stage["load_started"] >= 8:
                    attached = True
                    _native_stack(pid, root, identity)
                sleep(2)

    finally:
        _write(
            root / "watcher-complete.json", {"monotonic": monotonic(), "watcher_pid": os.getpid(), "target_pid": pid}
        )


# Subprocess permission records retain the native returncode field name.
# noinspection SpellCheckingInspection
def _instrument_startup_load():
    """Opt-in instrumentation; no wait, warmup, Qt callback or behavior change."""
    directory = os.environ.get("PYCAB_STARTUP_LOAD_DIAGNOSTICS")
    if not directory:
        return
    import ctypes
    from PySide6.QtCore import qVersion
    from PySide6.QtQml import QQmlApplicationEngine

    root = Path(directory) / f"{os.getpid()}-{time_ns()}"
    root.mkdir(parents=True)
    _write(
        root / "provenance.json",
        {
            "pid": os.getpid(),
            "python": sys.version,
            "qt": qVersion(),
            "source": os.environ.get("GITHUB_SHA"),
            "gc": os.environ.get("QV4_GC_TIMELIMIT"),
            "interpreter": os.environ.get("QV4_FORCE_INTERPRETER"),
            "cpu_count": os.cpu_count(),
            "platform": sys.platform,
        },
    )
    _write(root / "stage.json", {"phase": "imports-complete", "monotonic": monotonic()})
    if sys.platform == "linux":
        identity = process_stat((Path("/proc") / str(os.getpid()) / "stat").read_text())["start_ticks"]
        _write(root / "watcher-requested.json", {"target_pid": os.getpid(), "start_ticks": identity})
        with (root / "watcher-launch.log").open("w") as log:
            watcher = subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve()), "--watch", str(os.getpid()), str(root), str(identity)],
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=log,
                close_fds=True,
                start_new_session=True,
            )
        # Nominate this watcher and its gdb descendant, never an unrestricted debugger.
        library = ctypes.CDLL(None, use_errno=True)
        allowed = library.prctl(0x59616D61, watcher.pid, 0, 0, 0)
        _write(
            root / "ptrace-permission.json",
            {
                "watcher_pid": watcher.pid,
                "returncode": allowed,
                "errno": ctypes.get_errno() if allowed else 0,
            },
        )
    _install_load_profile(QQmlApplicationEngine, root)


def instrument_startup_load():
    try:
        _instrument_startup_load()
    except Exception as error:
        _profile_error(error)


def _profile_error(error):
    # Diagnostic transport failures must not alter the selected engine outcome.
    # noinspection PyBroadException
    try:
        print("DIAGNOSTIC_PROFILE_ERROR", type(error).__name__, file=sys.stderr, flush=True)
    except Exception:
        # A broken diagnostic stream must never replace the engine's outcome.
        pass


def _install_load_profile(engine_type, root):
    original = engine_type.load

    def load(engine, url):
        before = (monotonic(), process_time(), thread_time())
        try:
            _write(
                root / "stage.json",
                {
                    "phase": "engine-load",
                    "load_started": before[0],
                    "url": url.toString(),
                    "gc": os.environ.get("QV4_GC_TIMELIMIT"),
                    "interpreter": os.environ.get("QV4_FORCE_INTERPRETER"),
                },
            )
            print("ENGINE_LOAD_DIAGNOSTIC_ENTER", before, flush=True)
        except Exception as error:
            _profile_error(error)
        try:
            return original(engine, url)
        finally:
            try:
                after = (monotonic(), process_time(), thread_time())
                result = {
                    "phase": "engine-return",
                    "monotonic": after[0],
                    "wall_seconds": after[0] - before[0],
                    "process_cpu_seconds": after[1] - before[1],
                    "main_cpu_seconds": after[2] - before[2],
                }
                _write(root / "stage.json", result)
                print("ENGINE_LOAD_DIAGNOSTIC_RETURN", result, flush=True)
            except Exception as error:
                _profile_error(error)

    engine_type.load = load


def drain(directory, timeout=8):
    """Bound post-test evidence collection without joining inside any Qt child."""
    root = Path(directory)
    if not root.exists():
        return
    deadline = monotonic() + timeout
    expected = [file.parent for file in root.glob("*/watcher-requested.json")]
    while True:
        pending = [folder.name for folder in expected if not (folder / "watcher-complete.json").exists()]
        if not pending or monotonic() >= deadline:
            break
        sleep(0.1)
    _write(
        root / "evidence-drain.json",
        {"pending_watchers": pending, "completed": not pending, "timeout_seconds": timeout},
    )


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--drain":
        drain(sys.argv[2])
    else:
        assert len(sys.argv) == 5 and sys.argv[1] == "--watch"
        watch(int(sys.argv[2]), sys.argv[3], int(sys.argv[4]))
