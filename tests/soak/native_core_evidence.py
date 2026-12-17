"""Passive core evidence for one original Linux workload; never an acceptance fix."""

import argparse
import ast
import hashlib
import json
import os
from pathlib import Path
import re
import resource
import signal
import stat
import struct
import subprocess
import sys
from threading import Event, Thread
from time import monotonic, time

CORE_LIMIT = 2 * 1024**3
POOL_LIMIT = 8 * 1024**3
MIN_FREE = 16 * 1024**3
OUTPUT_LIMIT = 4 * 1024**2
ANALYSIS_SECONDS = 30
RECEIPT = "PASSIVE_CORE_RECEIPT "


class EvidenceError(RuntimeError):
    """The observation cannot support a complete, attributed native diagnosis."""


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, indent=2) + "\n")
    temporary.replace(path)


def digest(path):
    value = hashlib.sha256()
    with Path(path).open("rb") as stream:
        while chunk := stream.read(1024**2):
            value.update(chunk)
    return value.hexdigest()


def identity(pid):
    try:
        parts = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return {
            "pid": pid,
            "state": parts[0],
            "parent": int(parts[1]),
            "group": int(parts[2]),
            "session": int(parts[3]),
            "birth_ticks": int(parts[19]),
        }
    except (OSError, ValueError, IndexError):
        return None


# Linux capture-filter paths retain their exact kernel spelling.
# noinspection SpellCheckingInspection
def snapshot(pid):
    first = identity(pid)
    if first is None:
        return None
    try:
        base = Path(f"/proc/{pid}")
        arguments = (base / "cmdline").read_bytes().rstrip(b"\0").split(b"\0")
        environment = (base / "environ").read_bytes().split(b"\0")
        node = next(
            (
                item.split(b"=", 1)[1].decode(errors="replace")
                for item in environment
                if item.startswith(b"PYTEST_CURRENT_TEST=")
            ),
            None,
        )
        executable = (base / "exe").resolve(strict=True)
        value = dict(
            first,
            uid=base.stat().st_uid,
            executable=str(executable),
            executable_sha256=digest(base / "exe"),
            pytest_current_test=node,
            arguments_sha256=hashlib.sha256(b"\0".join(arguments)).hexdigest(),
            first_seen=time(),
            last_seen=time(),
            coredump_filter=(base / "coredump_filter").read_text().strip(),
            capture_limits={
                match[0]: {"soft": match[1], "hard": match[2], "units": "bytes"}
                for match in re.findall(
                    r"^(Max (?:core )?file size)\s+(\S+)\s+(\S+)\s+bytes\s*$",
                    (base / "limits").read_text(),
                    re.MULTILINE,
                )
            },
        )
        if b"-c" in arguments:
            source = arguments[arguments.index(b"-c") + 1].decode()
            value["python_c_sha256"] = hashlib.sha256(source.encode()).hexdigest()
            try:
                tree = ast.parse(source)
                for statement in tree.body:
                    if isinstance(statement, ast.Assign) and any(
                        isinstance(target, ast.Name) and target.id == "_native_scenario" for target in statement.targets
                    ):
                        scenario = ast.literal_eval(statement.value)
                        if type(scenario) is str:
                            value["scenario_sha256"] = hashlib.sha256(scenario.encode()).hexdigest()
            except (SyntaxError, ValueError, TypeError):
                pass
        final = identity(pid)
        return value if final is not None and final["birth_ticks"] == first["birth_ticks"] else None
    except (OSError, ValueError, IndexError):
        return None


def retire_tree(process, records):
    """Kill only the unreaped root group and fresh birth-validated descendants."""
    current = {}
    for path in Path("/proc").glob("[0-9]*/stat"):
        item = identity(int(path.parent.name))
        if item is not None:
            current[item["pid"]] = item
    owned = {
        record["pid"]
        for record in records
        if record["pid"] in current and current[record["pid"]]["birth_ticks"] == record["birth_ticks"]
    }
    # Popen has not reaped this root, so its PID cannot have been reused.
    if process.returncode is None and process.pid in current:
        owned.add(process.pid)
    while True:
        following = {pid for pid, item in current.items() if item["parent"] in owned} - owned
        if not following:
            break
        owned |= following
    tokens = {pid: current[pid]["birth_ticks"] for pid in owned}
    # The original runner gives each pytest phase a separate session/group.
    # Retire its validated leader group before individual PID kills so late
    # native children sharing that group cannot escape the ownership snapshot.
    for pid, born in tokens.items():
        live = identity(pid)
        if live is not None and live["birth_ticks"] == born and live["group"] == pid and live["session"] == pid:
            try:
                os.killpg(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    for pid, born in tokens.items():
        live = identity(pid)
        if live is not None and live["birth_ticks"] == born and live["state"] != "Z":
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
    if process.returncode is None:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=3)
    remaining = [
        pid
        for pid, born in tokens.items()
        if (live := identity(pid)) is not None and live["birth_ticks"] == born and live["state"] != "Z"
    ]
    if remaining:
        raise EvidenceError("Owned process retirement incomplete: " + repr(remaining))


class Ownership:
    """Sample only process metadata; never attach to or call into an inferior."""

    def __init__(self, process, cores, pattern):
        self.process = process
        self.cores = cores
        self.pattern = pattern
        self.records = {}
        self.errors = []
        self.capture_disabled = False
        self.unsafe = Event()
        self.closed = Event()
        initial = snapshot(process.pid)
        if initial is None:
            raise EvidenceError("Workload root vanished before ownership registration")
        self.records[(process.pid, initial["birth_ticks"])] = initial
        self.thread = Thread(target=self.run, name="passive process provenance", daemon=True)

    def scan(self):
        configured = Path("/proc/sys/kernel/core_pattern").read_text().strip()
        disabled = configured == "/dev/null" and self.capture_disabled
        if configured != self.pattern and not disabled:
            raise EvidenceError("Core pattern changed during the observation")
        current = {}
        for path in Path("/proc").glob("[0-9]*/stat"):
            item = identity(int(path.parent.name))
            if item is not None:
                current[item["pid"]] = item
        owned = {pid for (pid, born) in self.records if pid in current and current[pid]["birth_ticks"] == born}
        while True:
            following = {pid for pid, item in current.items() if item["parent"] in owned} - owned
            if not following:
                break
            owned |= following
        now = time()
        for pid in owned:
            key = pid, current[pid]["birth_ticks"]
            if key not in self.records:
                item = snapshot(pid)
                if item is not None:
                    self.records[key] = item
            elif current[pid]["state"] != "Z":
                self.records[key]["last_seen"] = now
        for key, record in self.records.items():
            if key[0] not in current or current[key[0]]["birth_ticks"] != key[1]:
                record.setdefault("gone_at", now)
        occupied = sum(path.stat().st_blocks * 512 for path in self.cores.glob("core.*") if path.is_file())
        if occupied >= POOL_LIMIT and not any(error.startswith("Core budget") for error in self.errors):
            self.errors.append("Core budget exceeded; capture disabled, original workload continues")
            self.disable_capture()

    def disable_capture(self):
        actual = Path("/proc/sys/kernel/core_pattern").read_text().strip()
        if actual != self.pattern:
            raise EvidenceError("Core pattern changed before budget protection")
        subprocess.run(
            ["sudo", "-n", "sysctl", "-w", "kernel.core_pattern=/dev/null"],
            check=True,
            capture_output=True,
            text=True,
            timeout=5,
        )
        self.capture_disabled = True

    def run(self):
        try:
            while not self.closed.is_set():
                self.scan()
                self.closed.wait(0.2)
        except Exception as error:
            self.errors.append(type(error).__name__ + ": " + str(error))
            try:
                if not self.capture_disabled:
                    self.disable_capture()
            except Exception as capture_error:
                self.errors.append("Capture disable failed: " + type(capture_error).__name__)
                self.unsafe.set()

    def stop(self):
        self.closed.set()
        self.thread.join(5)
        if self.thread.is_alive():
            raise EvidenceError("Provenance observer did not stop")
        self.scan()


# ELF struct format strings retain the exact binary protocol spelling.
# noinspection SpellCheckingInspection
def complete_elf(path, metadata=None):
    """Reject truncated ELF notes/load segments before invoking the debugger."""
    size = path.stat().st_size
    metadata = {} if metadata is None else metadata
    metadata.update(file_size=size, expected_extent=None, program_headers_complete=False, elf_complete=False)
    with path.open("rb") as stream:
        header = stream.read(64)
        if len(header) != 64 or header[:6] != b"\x7fELF\x02\x01":
            raise EvidenceError("Expected a complete little-endian ELF64 core")
        values = struct.unpack("<16sHHIQQQIHHHHHH", header)
        kind, machine, offset, entry_size, count = values[1], values[2], values[5], values[9], values[10]
        if kind != 4 or machine != 62 or entry_size != 56 or not 0 < count < 65535:
            raise EvidenceError("Unsupported or incomplete core header")
        if offset + count * entry_size > size:
            raise EvidenceError("Truncated core program headers")
        segments = []
        for index in range(count):
            stream.seek(offset + index * entry_size)
            segment = struct.unpack("<IIQQQQQQ", stream.read(entry_size))
            segments.append(segment)
        # Read every header before rejecting so later extents survive owned-core cleanup.
        truncated = [segment for segment in segments if segment[5] and segment[2] + segment[5] > size]
        metadata.update(
            program_headers_complete=True,
            expected_extent=max(
                64, offset + count * entry_size, *(segment[2] + segment[5] for segment in segments if segment[5])
            ),
            segments=count,
            truncated_segments=len(truncated),
        )
        if truncated:
            raise EvidenceError("Truncated core segment")
        if not any(segment[0] == 4 and segment[5] for segment in segments):
            raise EvidenceError("Core has no complete notes")
        if not any(segment[0] == 1 and segment[5] for segment in segments):
            raise EvidenceError("Core has no captured memory")
    metadata["elf_complete"] = True
    return {"size": size, "segments": count, "sha256": digest(path)}


# Native debugger commands retain their exact documented spelling.
# noinspection SpellCheckingInspection
GDB_SCRIPT = r"""
set pagination off
set confirm off
set print frame-arguments none
set print address on
set print thread-events off
python
import gdb, json, hashlib, pathlib
result = {"signal": int(gdb.parse_and_eval("$_siginfo.si_signo")),
          "pc": int(gdb.newest_frame().pc()),
          "fatal_thread": gdb.selected_thread().global_num,
          "library": gdb.solib_name(gdb.newest_frame().pc()), "sections": {}}
for command in ("thread apply all bt", "info registers", "x/i $pc", "info sharedlibrary", "info proc mappings"):
    value = gdb.execute(command, to_string=True)
    result["sections"][command] = value
    print("PASSIVE_CORE_SECTION", command, flush=True)
    print(value, flush=True)
files = []
for item in gdb.objfiles():
    path = pathlib.Path(item.filename)
    if path.is_file():
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk: break
                digest.update(chunk)
        files.append({"path": str(path), "sha256": digest.hexdigest(), "build_id": getattr(item, "build_id", None)})
result["files"] = files
result["complete"] = (result["pc"] > 0 and result["signal"] > 0
                      and "#0" in result["sections"]["thread apply all bt"]
                      and "0x" in result["sections"]["x/i $pc"]
                      and all(result["sections"].values()) and bool(files))
result["unwind_limitations"] = [line for value in result["sections"].values() for line in value.splitlines()
                                if "Cannot access memory" in line or "Backtrace stopped" in line]
result["all_thread_unwind_complete"] = not result["unwind_limitations"]
result["sections"] = {name: {"bytes": len(value.encode()), "sha256": hashlib.sha256(value.encode()).hexdigest()}
                      for name, value in result["sections"].items()}
print("PASSIVE_CORE_RECEIPT " + json.dumps(result), flush=True)
end
quit
"""


# Debugger command names must retain their documented spelling.
# noinspection SpellCheckingInspection
def debugger_arguments(core, executable, script):
    return [
        "gdb",
        "--nx",
        "--nh",
        "--batch",
        "-iex",
        "set auto-load off",
        "-iex",
        "set print frame-arguments none",
        # Keep symbolic locations without opening optional source files while loading the core.
        "-iex",
        "set print frame-info location",
        "-iex",
        "set debuginfod enabled off",
        "--exec",
        executable,
        "--core",
        str(core),
        "-x",
        str(script),
    ]


def run_debugger(arguments, destination):
    """Bound execution and retained streams even when the debugger exits quickly."""
    failure = None
    process = None
    # Preserve an active cancellation through owned debugger cleanup and reporting.
    # noinspection PyBroadException
    try:
        with (destination / "stdout.log").open("w") as out, (destination / "stderr.log").open("w") as err:
            process = subprocess.Popen(arguments, stdout=out, stderr=err, text=True, start_new_session=True)
            deadline = monotonic() + ANALYSIS_SECONDS
            while process.poll() is None:
                if monotonic() >= deadline:
                    raise EvidenceError("Postmortem analysis exceeded its independent deadline")
                if Path(out.name).stat().st_size + Path(err.name).stat().st_size > OUTPUT_LIMIT:
                    raise EvidenceError("Postmortem output exceeded its budget")
                try:
                    process.wait(timeout=0.1)
                except subprocess.TimeoutExpired:
                    pass
    except BaseException as error:
        failure = error
    finally:
        if process is not None:
            try:
                retire_tree(process, [])
            except (OSError, subprocess.SubprocessError, EvidenceError) as error:
                if failure is None:
                    failure = error
        sizes = {
            name: (destination / name).stat().st_size
            for name in ("stdout.log", "stderr.log")
            if (destination / name).exists()
        }
        if sum(sizes.values()) > OUTPUT_LIMIT:
            remaining = OUTPUT_LIMIT
            retained = {}
            for name, size in sizes.items():
                count = min(size, remaining)
                with (destination / name).open("r+b") as stream:
                    stream.truncate(count)
                retained[name] = count
                remaining -= count
            save(
                destination / "overflow.json",
                {"original_sizes": sizes, "retained_sizes": retained, "evidence_complete": False},
            )
            if failure is None:
                failure = EvidenceError("Postmortem output overflow; retained streams were bounded")
    if failure is not None:
        raise failure
    return process.returncode


# Recorded Linux capture-filter fields retain their exact kernel spelling.
# noinspection SpellCheckingInspection
def analyze(core, record, destination):
    destination.mkdir(parents=True, exist_ok=True)
    filesystem = os.statvfs(core.parent)
    status = core.stat()
    metadata = {
        "allocated_bytes": status.st_blocks * 512,
        "file_device": status.st_dev,
        "file_inode": status.st_ino,
        "configured_core_limit": CORE_LIMIT,
        "configured_pool_limit": POOL_LIMIT,
        "collector_core_limits": resource.getrlimit(resource.RLIMIT_CORE),
        "collector_file_limits": resource.getrlimit(resource.RLIMIT_FSIZE),
        "observed_process_capture_limits": record.get("capture_limits"),
        "observed_process_coredump_filter": record.get("coredump_filter"),
        "free_bytes_before_cleanup": filesystem.f_bavail * filesystem.f_frsize,
        "raw_core_uploaded": False,
    }
    try:
        info = complete_elf(core, metadata)
    except Exception as error:
        metadata["validation_error"] = type(error).__name__ + ": " + str(error)
        raise
    finally:
        # Persist bounded structural evidence before collect() removes the owned raw core.
        save(destination / "core-metadata.json", metadata)
    if digest(record["executable"]) != record["executable_sha256"]:
        raise EvidenceError("Executable changed between observation and postmortem")
    script = destination / "postmortem.gdb"
    script.write_text(GDB_SCRIPT)
    debugger_code = run_debugger(debugger_arguments(core, record["executable"], script), destination)
    stdout = (destination / "stdout.log").read_text()
    stderr = (destination / "stderr.log").read_text()
    matches = re.findall(r"^" + RECEIPT + r"(\{[^\n]*})$", stdout, re.MULTILINE)
    if debugger_code != 0 or len(matches) != 1:
        raise EvidenceError("Postmortem debugger did not produce one successful receipt")
    result = json.loads(matches[0])
    if result.get("complete") is not True or re.search(
        "warning:|truncated|may not match|does not match", stderr, re.IGNORECASE
    ):
        raise EvidenceError("Incomplete core or mismatched native image")
    result.update(core=info, provenance=record, raw_core_uploaded=False)
    save(destination / "result.json", result)
    return result


# Receipts retain the actual subprocess returncode field name.
# noinspection SpellCheckingInspection
def bounded_analysis_control(core, record, output):
    """Prove a deliberately stopped postmortem debugger is killed and reaped."""
    output.mkdir(parents=True, exist_ok=True)
    script = output / "blocked.gdb"
    script.write_text("python\nimport signal\nprint('PASSIVE_ANALYSIS_BLOCK_READY', flush=True)\nsignal.pause()\nend\n")
    log_path = output / "stdout.log"
    with log_path.open("w") as log:
        process = subprocess.Popen(
            debugger_arguments(core, record["executable"], script),
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        ready = False
        deadline = monotonic() + 10
        try:
            while process.poll() is None and monotonic() < deadline:
                if "PASSIVE_ANALYSIS_BLOCK_READY" in log_path.read_text():
                    ready = True
                    break
                try:
                    process.wait(timeout=0.1)
                except subprocess.TimeoutExpired:
                    pass
            if not ready:
                raise EvidenceError("Analysis control never reached its actual blocking receipt")
            try:
                process.wait(timeout=0.2)
            except subprocess.TimeoutExpired:
                pass
            else:
                raise EvidenceError("Analysis control did not block")
        finally:
            if process.poll() is None:
                retire_tree(process, [])
            process.wait(timeout=3)
    if not ready or process.returncode != -signal.SIGKILL:
        raise EvidenceError("Analysis timeout cleanup was not proven")
    save(
        output / "result.json",
        {
            "actual_ready_receipt": ready,
            "debugger_returncode": process.returncode,
            "debugger_reaped": True,
            "application_failure": False,
        },
    )


def attributed_cores(directory, records, errors=None):
    result = []
    errors = [] if errors is None else errors
    for path in directory.glob("core.*"):
        match = re.fullmatch(r"core\.(\d+)\.(\d+)\.(\d+)", path.name)
        if match is None:
            continue
        pid, sig, epoch = map(int, match.groups())
        candidates = [
            record
            for record in records
            if record["pid"] == pid
            and record["uid"] == os.getuid()
            and record["first_seen"] - 1 <= epoch <= record.get("gone_at", time()) + 1
        ]
        metadata = path.lstat()
        if len(candidates) != 1 or not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.getuid():
            errors.append({"core": path.name, "error": "Unattributed core retained untouched"})
            continue
        writer = identity(pid)
        if writer is not None and writer["birth_ticks"] == candidates[0]["birth_ticks"] and writer["state"] != "Z":
            errors.append({"core": path.name, "error": "Owned core writer still live; left untouched"})
            continue
        result.append((path, sig, candidates[0], (metadata.st_dev, metadata.st_ino)))
    return result


def collect(directory, records, output):
    results, errors = [], []
    for path, expected_signal, record, token in attributed_cores(directory, records, errors):
        try:
            result = analyze(path, record, output / path.name)
            if result["signal"] != expected_signal:
                raise EvidenceError("Kernel filename signal and actual core disagree")
            results.append(result)
        except Exception as error:
            errors.append({"core": path.name, "error": type(error).__name__ + ": " + str(error)})
        finally:
            metadata = path.lstat()
            if (metadata.st_dev, metadata.st_ino) != token:
                raise EvidenceError("Owned core identity changed; left untouched")
            if (output / path.name / "core-metadata.json").is_file():
                path.unlink()
            else:
                errors.append(
                    {"core": path.name, "error": "Core metadata not preserved; owned core retained untouched"}
                )
    save(output / "collection.json", {"results": results, "errors": errors, "raw_cores_uploaded": False})
    if errors:
        raise EvidenceError("Postmortem evidence incomplete; see collection.json")
    return results


# The Linux core-filter field retains its exact kernel spelling.
# noinspection SpellCheckingInspection
def prepare(directory, pattern, output):
    if sys.platform != "linux" or os.getuid() == 0:
        raise EvidenceError("Run as the ordinary owner on Linux")
    if directory.resolve() != directory or not directory.is_dir() or directory.stat().st_uid != os.getuid():
        raise EvidenceError("Core directory is not the exact private owner directory")
    if any(directory.glob("core.*")):
        raise EvidenceError("Residual core files must remain untouched; capture admission blocked")
    if directory.stat().st_mode & 0o077:
        raise EvidenceError("Core directory must be private")
    if Path("/proc/sys/kernel/core_pattern").read_text().strip() != pattern:
        raise EvidenceError("Kernel core pattern differs from the job-owned pattern")
    if pattern != str(directory / "core.%P.%s.%t") or len(pattern) >= 128:
        raise EvidenceError("Unsupported or excessive kernel core pattern")
    filesystem = os.statvfs(directory)
    free = filesystem.f_bavail * filesystem.f_frsize
    if free < MIN_FREE:
        raise EvidenceError("Insufficient free disk budget before capture")
    _, hard = resource.getrlimit(resource.RLIMIT_CORE)
    if hard != resource.RLIM_INFINITY and hard < CORE_LIMIT:
        raise EvidenceError("Hard core limit cannot support the reviewed core budget")
    resource.setrlimit(resource.RLIMIT_CORE, (CORE_LIMIT, hard))
    # Include file-backed private/shared pages so deleted Qt heap mappings remain
    # available to the postmortem debugger. Preserve every inherited capture bit.
    filter_path = Path("/proc/self/coredump_filter")
    inherited_filter = int(filter_path.read_text().strip(), 16)
    filter_path.write_text(f"0x{inherited_filter | 0x0C:x}\n")
    save(
        output / "capture-environment.json",
        {
            "pattern": pattern,
            "core_limit": CORE_LIMIT,
            "pool_limit": POOL_LIMIT,
            "pool_limit_kind": "sampled-disable-threshold; in-flight cores can overshoot",
            "free_bytes": free,
            "python": sys.version,
            "executable": sys.executable,
            "executable_sha256": digest(sys.executable),
            "coredump_filter": Path("/proc/self/coredump_filter").read_text().strip(),
        },
    )


# Signal controls and subprocess returncode fields retain their protocol names.
# noinspection SpellCheckingInspection
def preflight(directory, pattern, output):
    prepare(directory, pattern, output)
    checks = []
    all_records = []
    try:
        for name, source, expected in (
            ("exit", "raise SystemExit(7)", 7),
            ("segv", "import ctypes; ctypes.string_at(0)", -11),
        ):
            process = subprocess.Popen(
                [sys.executable, "-c", "import sys; sys.stdin.buffer.read(1); " + source],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
            )
            observer = None
            try:
                observer = Ownership(process, directory, pattern)
                all_records.extend(observer.records.values())
                observer.thread.start()
                process.communicate(b"x", timeout=10)
            finally:
                primary = sys.exception()
                try:
                    retire_tree(process, list(observer.records.values()) if observer is not None else [])
                except (OSError, subprocess.SubprocessError, EvidenceError) as error:
                    if primary is None:
                        raise
                    # Cleanup reporting must not replace the original failure or cancellation.
                    # noinspection PyBroadException
                    try:
                        primary.add_note("Secondary process retirement: " + type(error).__name__)
                    except Exception:
                        pass
                if observer is not None:
                    observer.stop()
                    all_records.extend(record for record in observer.records.values() if record not in all_records)
            if process.returncode != expected or observer.errors:
                raise EvidenceError("Actual core protocol child outcome failed: " + name)
            if name == "segv":
                unowned = []
                owned = attributed_cores(directory, list(observer.records.values()), unowned)
                if len(owned) != 1 or unowned:
                    raise EvidenceError("Deliberate fault lacks one attributed core")
                bounded_analysis_control(owned[0][0], owned[0][2], output / "bounded-analysis")
            save(output / name / "process-provenance.json", {"records": list(observer.records.values())})
            captured = collect(directory, list(observer.records.values()), output / name)
            if name == "segv" and not captured[0]["all_thread_unwind_complete"]:
                raise EvidenceError("Known-valid preflight stack could not be completely unwound")
            if (name == "exit" and captured) or (name == "segv" and len(captured) != 1):
                raise EvidenceError("Normal-exit or deliberate-signal core count mismatch")
            checks.append({"case": name, "returncode": process.returncode, "captures": len(captured)})
    finally:
        primary = sys.exception()
        try:
            collect(directory, all_records, output / "final-cleanup")
        except Exception as error:
            if primary is None:
                raise
            # Secondary note faults cannot mask an active cancellation.
            # noinspection PyBroadException
            try:
                primary.add_note("Secondary owned-core cleanup: " + type(error).__name__)
            except Exception:
                pass
    save(output / "preflight.json", {"checks": checks, "application_failure": False})


# Receipts retain the actual subprocess returncode field name.
# noinspection SpellCheckingInspection
def run_workload(arguments, directory, pattern, output):
    prepare(directory, pattern, output)
    if not arguments or arguments[0] != sys.executable:
        raise EvidenceError("Workload must use the reviewed Python executable")
    primary = None
    observer = None
    process = None
    cleanup_errors = []
    # The external observer must preserve cancellation while retiring owned processes.
    # noinspection PyBroadException
    try:
        with (output / "workload-driver.log").open("w") as log:
            process = subprocess.Popen(arguments, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            observer = Ownership(process, directory, pattern)
            observer.thread.start()
            deadline = monotonic() + 2200
            while process.poll() is None:
                if observer.unsafe.is_set():
                    raise EvidenceError("Unsafe capture observer; measurement aborted without a test verdict")
                if monotonic() >= deadline:
                    raise EvidenceError("Measurement orchestrator deadline exceeded")
                try:
                    process.wait(timeout=0.2)
                except subprocess.TimeoutExpired:
                    pass
    except BaseException as error:
        primary = error
    finally:
        if process is not None:
            try:
                retire_tree(process, list(observer.records.values()) if observer is not None else [])
            except (OSError, subprocess.SubprocessError, EvidenceError) as error:
                cleanup_errors.append(type(error).__name__ + ": " + str(error))
        if observer is not None:
            try:
                observer.stop()
            except Exception as error:
                cleanup_errors.append(type(error).__name__ + ": " + str(error))
    records = list(observer.records.values()) if observer is not None else []
    observer_errors = observer.errors if observer is not None else ["Observer root was not registered"]
    save(
        output / "process-provenance.json",
        {
            "records": records,
            "observer_errors": observer_errors,
            "cleanup_errors": cleanup_errors,
            "workload_returncode": process.returncode if process is not None else None,
            "runtime_source_wrapped": False,
            "live_ptrace": False,
            "orchestrator_failure": type(primary).__name__ if primary is not None else None,
        },
    )
    results = []
    try:
        results = collect(directory, records, output / "postmortem")
    except Exception as error:
        cleanup_errors.append(type(error).__name__ + ": " + str(error))
    save(
        output / "measurement.json",
        {
            "workload_returncode": process.returncode if process is not None else None,
            "captures": len(results),
            "observer_errors": observer_errors,
            "cleanup_errors": cleanup_errors,
            "acceptance_run": False,
            "fix_claim": False,
            "core_write_overhead_counts_in_original_child_deadline": True,
        },
    )
    if primary is not None:
        raise primary
    if observer_errors or cleanup_errors:
        raise EvidenceError("Observation failed; original workload outcome is retained in provenance")
    return process.returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("preflight", "run"))
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--pattern", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--command-file", type=Path)
    options = parser.parse_args()
    options.output.mkdir(parents=True, exist_ok=True)
    if options.action == "preflight":
        preflight(options.directory, options.pattern, options.output)
        return 0
    if options.command_file is None:
        raise EvidenceError("An exact structured workload command is required")
    arguments = json.loads(options.command_file.read_text())
    if type(arguments) is not list or not all(type(value) is str for value in arguments):
        raise EvidenceError("Invalid workload command receipt")
    return run_workload(arguments, options.directory, options.pattern, options.output)


if __name__ == "__main__":
    raise SystemExit(main())
