"""Opt-in Linux native crash evidence; never an acceptance or timeout repair."""

import argparse
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import uuid


class DiagnosticProtocolError(RuntimeError):
    """The debugger did not prove the inferior's terminal outcome."""


def _text(value):
    return value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value or ""


def _identity(pid):
    try:
        value = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()
        return int(value[1]), value[0], value[19]
    except (OSError, ValueError, IndexError):
        return None


def _descendants(pid):
    owned = {}
    parents = {pid}
    while parents:
        following = set()
        for path in Path("/proc").glob("[0-9]*/stat"):
            child = int(path.parent.name)
            identity = _identity(child)
            if identity is not None and identity[0] in parents and child not in owned:
                owned[child] = identity[2]
                following.add(child)
        parents = following
    return owned


def _kill_owned(owned):
    for pid, started in owned.items():
        identity = _identity(pid)
        if identity is not None and identity[2] == started and identity[1] != "Z":
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def _bootstrap(source):
    # This runs before any Qt import. The debugger sets the exact expected parent.
    return (
        """import ctypes, os
_libc = ctypes.CDLL(None, use_errno=True)
if _libc.prctl(1, 9, 0, 0, 0) != 0:
    raise RuntimeError("Unable to establish diagnostic parent-death cleanup: " + str(ctypes.get_errno()))
if os.getppid() != int(os.environ["QT_DIAGNOSTIC_DEBUGGER_PID"]):
    raise RuntimeError("Diagnostic debugger parent changed before bootstrap")
exec(compile("""
        + repr(source)
        + """, '<string>', 'exec'))
"""
    )


# Exact debugger commands and subprocess API identifiers must retain their spelling.
# noinspection SpellCheckingInspection
def _debugger_script(marker):
    return (
        """set pagination off
set confirm off
set startup-with-shell off
set disable-randomization off
set debuginfod enabled off
set auto-load python-scripts off
handle SIGSEGV stop print pass
handle SIGBUS stop print pass
handle SIGILL stop print pass
handle SIGFPE stop print pass
handle SIGABRT stop print pass
handle SIGSTOP nostop noprint pass
python
import gdb, json, os
gdb.execute("set environment QT_DIAGNOSTIC_DEBUGGER_PID " + str(os.getpid()))
end
run
python
if gdb.selected_inferior().pid:
    print("NATIVE_CRASH_STOP_BEGIN", flush=True)
    capture = {}
    for command in ("info program", "thread apply all bt full", "info registers", "x/i $pc",
                    "info sharedlibrary", "info proc mappings"):
        try:
            value = gdb.execute(command, to_string=True)
            print("NATIVE_CRASH_SECTION", command, flush=True)
            print(value, flush=True)
            capture[command] = value
        except gdb.error as error:
            print("NATIVE_CRASH_CAPTURE_ERROR", command, str(error), flush=True)
    complete = ("#0" in capture.get("thread apply all bt full", "")
                and bool(capture.get("info registers", ""))
                and "0x" in capture.get("x/i $pc", "")
                and bool(capture.get("info sharedlibrary", ""))
                and bool(capture.get("info proc mappings", "")))
    print("NATIVE_CRASH_CAPTURE_RESULT", json.dumps({"complete": complete, "sections": sorted(capture)}), flush=True)
    print("NATIVE_CRASH_STOP_END", flush=True)
    # A Python faulthandler may re-raise the original signal. Never stop it twice.
    for name in ("SIGSEGV", "SIGBUS", "SIGILL", "SIGFPE", "SIGABRT"):
        gdb.execute("handle " + name + " nostop print pass")
    gdb.execute("continue")
if gdb.selected_inferior().pid:
    raise RuntimeError("Inferior still live after diagnostic continuation")
def terminal(name):
    value = gdb.parse_and_eval(name)
    return None if value.type.code == gdb.TYPE_CODE_VOID else int(value)
print("""
        + repr(marker)
        + """, json.dumps({"signal": terminal("$_exitsignal"), "exit_code": terminal("$_exitcode")}), flush=True)
end
quit
"""
    )


# Exact debugger commands and subprocess API identifiers must retain their spelling.
# noinspection SpellCheckingInspection
def terminal_returncode(output: str, marker: str):
    matches = re.findall(r"^" + re.escape(marker) + r" (\{[^\n]*})$", output, re.MULTILINE)
    if len(matches) != 1:
        raise DiagnosticProtocolError("Expected exactly one debugger terminal receipt")
    receipt: dict[str, object] = json.loads(matches[0])
    sig: object = receipt.get("signal")
    code: object = receipt.get("exit_code")
    if sig is None:
        if type(code) is not int or not 0 <= code <= 255:
            raise DiagnosticProtocolError("Invalid debugger exit-code receipt")
        return code
    if code is not None or type(sig) is not int or not 0 < sig < signal.NSIG:
        raise DiagnosticProtocolError("Invalid or ambiguous debugger signal receipt")
    return -sig


# Exact debugger commands and subprocess API identifiers must retain their spelling.
# noinspection SpellCheckingInspection
def run_native_crash_child(source, *, env, cwd, timeout=30, output=None, debugger="gdb"):
    """Preserve inferior status; the original deadline includes debugger overhead."""
    if sys.platform != "linux":
        raise DiagnosticProtocolError("Native crash capture requires Linux /proc and gdb")
    output = Path(output or env.get("PYTRAIN_QT_NATIVE_CRASH_OUTPUT", "native-crash-evidence")) / str(os.getpid())
    output.mkdir(parents=True, exist_ok=True)
    marker = "NATIVE_CRASH_TERMINAL_" + uuid.uuid4().hex
    script = output / "debugger.gdb"
    script.write_text(_debugger_script(marker))
    arguments = [
        debugger,
        "--nx",
        "--nh",
        "--batch",
        "--return-child-result",
        "-x",
        str(script.resolve()),
        "--args",
        sys.executable,
        "-c",
        _bootstrap(source),
    ]
    process = subprocess.Popen(
        arguments, env=env, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except BaseException as primary:
        # The inferior may use a separate process group. Kill identified descendants
        # before the debugger; PR_SET_PDEATHSIG also covers parent-death races.
        errors = []

        def attempt(label, operation):
            try:
                return operation()
            except BaseException as cleanup_error:
                errors.append(label + ": " + type(cleanup_error).__name__)
                return None

        owned = attempt("descendant snapshot", lambda: _descendants(process.pid)) or {}
        attempt("kill descendants", lambda: _kill_owned(owned))
        attempt("kill debugger group", lambda: os.killpg(process.pid, signal.SIGKILL))
        collected = attempt("reap debugger", lambda: process.communicate(timeout=3))
        if collected is None:
            attempt("kill descendants again", lambda: _kill_owned(owned))
            attempt("kill debugger", process.kill)
            collected = attempt("final bounded reap", lambda: process.communicate(timeout=1))
        stdout, stderr = collected or (_text(getattr(primary, "stdout", "")), _text(getattr(primary, "stderr", "")))
        attempt("final kill descendants", lambda: _kill_owned(owned))
        attempt("save stdout", lambda: (output / "stdout.log").write_text(_text(stdout)))
        attempt("save stderr", lambda: (output / "stderr.log").write_text(_text(stderr)))
        live = [
            pid
            for pid, started in owned.items()
            if (current := _identity(pid)) is not None and current[2] == started and current[1] != "Z"
        ]
        cleanup = {"owned": owned, "live": live, "debugger_reaped": process.poll() is not None}
        attempt("save cleanup", lambda: (output / "cleanup.json").write_text(json.dumps(cleanup)))
        if isinstance(primary, subprocess.TimeoutExpired):
            primary.output, primary.stderr = stdout, stderr
        if live or not cleanup["debugger_reaped"]:
            errors.append("Owned process cleanup incomplete: " + repr(cleanup))
        for error in errors:
            primary.add_note(error)
        raise
    for name, value in (("stdout.log", stdout), ("stderr.log", stderr)):
        try:
            (output / name).write_text(value)
        except OSError as error:
            stderr += "\nDiagnostic artifact write failed: " + type(error).__name__
    # gdb's own numeric exit code is not an inferior signal receipt.
    if process.returncode < 0:
        raise DiagnosticProtocolError("Debugger itself was terminated by a signal")
    code = terminal_returncode(stdout, marker)
    try:
        (output / "result.json").write_text(
            json.dumps({"inferior_returncode": code, "debugger_returncode": process.returncode})
        )
    except OSError as error:
        stderr += "\nDiagnostic result write failed: " + type(error).__name__
    return subprocess.CompletedProcess([sys.executable, "-c", source], code, stdout, stderr)


# Exact debugger commands and subprocess API identifiers must retain their spelling.
# noinspection SpellCheckingInspection
def self_check(output):
    """Actual Linux debugger preflight, before any Qt workload is admitted."""
    output = Path(output)
    results = []
    for name, source, expected in (
        ("exit", "raise SystemExit(7)", 7),
        ("segv", "import os, signal; os.kill(os.getpid(), signal.SIGSEGV)", -signal.SIGSEGV),
    ):
        result = run_native_crash_child(source, env=dict(os.environ), cwd=Path.cwd(), timeout=10, output=output / name)
        if result.returncode != expected:
            raise DiagnosticProtocolError(name + " did not preserve the exact inferior status")
        if name == "segv":
            receipts = re.findall(r"^NATIVE_CRASH_CAPTURE_RESULT (\{[^\n]*})$", result.stdout, re.MULTILINE)
            if len(receipts) != 1 or json.loads(receipts[0]).get("complete") is not True:
                raise DiagnosticProtocolError("Missing complete actual fatal signal-stop capture")
        results.append({"case": name, "returncode": result.returncode})
    try:
        run_native_crash_child(
            (
                'import os, signal; print("NATIVE_CRASH_TIMEOUT_READY", flush=True); '
                "os.kill(os.getpid(), signal.SIGSTOP); signal.pause()"
            ),
            env=dict(os.environ),
            cwd=Path.cwd(),
            timeout=5,
            output=output / "timeout",
        )
    except subprocess.TimeoutExpired as error:
        if "NATIVE_CRASH_TIMEOUT_READY" not in _text(error.stdout):
            raise DiagnosticProtocolError("Timeout occurred before the real inferior announced its stop") from error
        cleanup = json.loads(next((output / "timeout").rglob("cleanup.json")).read_text())
        if not cleanup["owned"] or cleanup["live"] or not cleanup["debugger_reaped"]:
            raise DiagnosticProtocolError("Timeout preflight left an owned process alive")
        results.append({"case": "timeout", "cleanup": cleanup})
    else:
        raise DiagnosticProtocolError("Stopped inferior failed to exercise timeout cleanup")
    (output / "preflight.json").write_text(json.dumps(results, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--self-check", action="store_true", required=True)
    parser.add_argument("--output", type=Path, required=True)
    options = parser.parse_args()
    self_check(options.output)


if __name__ == "__main__":
    main()
