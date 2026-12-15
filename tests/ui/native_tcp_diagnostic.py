"""Opt-in primitive lifecycle evidence for the existing TCP negative control."""

from __future__ import annotations

import ast
import __future__
from contextlib import contextmanager
import copy
import inspect
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import textwrap
from threading import get_ident
from time import monotonic_ns
from types import CodeType, FunctionType

FLAG = "PYTRAIN_QT_TCP_PHASE_DIAGNOSTIC"
OUTPUT = "PYTRAIN_QT_TCP_PHASE_OUTPUT"
HOOK = "_tcp_diagnostic_span"
_MISSING = object()


def phase(label: str) -> str | None:
    """Never let an observer output fault replace an application outcome."""
    try:
        print(
            "TCP_PHASE "
            + json.dumps({"phase": label, "pid": os.getpid(), "thread": get_ident(), "at_ns": monotonic_ns()}),
            file=sys.stderr,
            flush=True,
        )
    except BaseException as error:
        return type(error).__name__
    return None


class PhaseSpan:
    """Store primitive labels only, preserving the exact body's exception."""

    def __init__(self, label: str, detail: str | None = None):
        assert type(label) is str and (detail is None or type(detail) is str)
        self.label = label if detail is None else label + ":" + detail
        self.entry_fault = None

    def __enter__(self):
        self.entry_fault = phase(self.label + ".enter")

    # Observer reporting cannot replace the body's original error or cancellation.
    # noinspection PyBroadException
    def __exit__(self, error_type, error, _traceback):
        outcome = "return" if error_type is None else "error" if issubclass(error_type, Exception) else "cancel"
        fault = phase(self.label + "." + outcome)
        if error is not None:
            for failure in (self.entry_fault, fault):
                if failure is not None:
                    try:
                        error.add_note("TCP lifecycle output failed: " + failure)
                    # Note/reporting faults must not replace the body's original cancellation.
                    # noinspection PyBroadException
                    except BaseException:
                        pass
        return False


def source_receipt(
    kind: str,
    source: str,
    *,
    compiled_filename: str | None = None,
    original_filename: str | None = None,
    flags: int = 0,
) -> str | None:
    """Archive primitive source identity; evidence-write failures remain secondary."""
    directory = os.environ.get(OUTPUT)
    if not directory:
        return None
    try:
        root = Path(directory)
        root.mkdir(parents=True, exist_ok=True)
        path = root / f"{kind}-{os.getpid()}-{monotonic_ns()}.py"
        path.write_text(source, encoding="utf-8")
        receipt = {
            "kind": kind,
            "path": str(path),
            "sha256": hashlib.sha256(source.encode()).hexdigest(),
            "compiled_filename": compiled_filename or str(path),
            "original_filename": original_filename,
            "future_flags": flags,
            "pid": os.getpid(),
        }
        with (root / f"sources-{os.getpid()}.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(receipt) + "\n")
        return str(path)
    except BaseException as error:
        phase("source-receipt.error:" + type(error).__name__)
        return None


def _span(statement, label, *, detail=None, hook=HOOK):
    arguments = [ast.Constant(label)] + ([] if detail is None else [detail])
    return ast.copy_location(
        ast.With(
            items=[
                ast.withitem(context_expr=ast.Call(func=ast.Name(id=hook, ctx=ast.Load()), args=arguments, keywords=[]))
            ],
            body=[statement],
        ),
        statement,
    )


class _Strip(ast.NodeTransformer):
    def visit_Expr(self, node):
        if (
            isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Name)
            and node.value.func.id == "_tcp_phase"
        ):
            return None
        return self.generic_visit(node)

    def visit_With(self, node):
        node = self.generic_visit(node)
        if len(node.items) == 1:
            call = node.items[0].context_expr
            if (
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Name)
                and call.func.id in {HOOK, "_tcp_span", "_tcp_observe_run"}
            ):
                assert node.items[0].optional_vars is None
                return node.body
        return node

    def visit_ImportFrom(self, node):
        if node.module == "tests.ui.native_tcp_diagnostic":
            return None
        return node

    def visit_Import(self, node):
        if any(alias.asname == "_tcp_app_module" for alias in node.names):
            return None
        return node


def stripped(tree):
    return _Strip().visit(copy.deepcopy(tree))


def observed_code(source: str, filename: str, flags: int):
    """Compile exactly three known run seams, without executing defaults/imports."""
    original = ast.parse(textwrap.dedent(source))
    assert len(original.body) == 1 and isinstance(original.body[0], ast.FunctionDef)
    assert original.body[0].name == "_run"
    counts = dict(load=0, executor=0, cleanup=0)

    class Observe(ast.NodeTransformer):
        def visit_Expr(self, node):
            call = node.value
            if isinstance(call, ast.Call) and ast.unparse(call.func) == "engine.load":
                counts["load"] += 1
                return _span(node, "engine-load")
            return self.generic_visit(node)

        def visit_Return(self, node):
            if isinstance(node.value, ast.Call) and ast.unparse(node.value.func) == "app.exec":
                counts["executor"] += 1
                return _span(node, "selected-exec")
            return self.generic_visit(node)

        def visit_For(self, node):
            if ast.unparse(node.target) == "(name, close)" and ast.unparse(node.iter) == "cleanup":
                assert len(node.body) == 1 and isinstance(node.body[0], ast.Try)
                body = node.body[0].body
                assert len(body) == 1 and ast.unparse(body[0]) == "close()"
                counts["cleanup"] += 1
                node.body[0].body = [_span(body[0], "cleanup", detail=ast.Name(id="name", ctx=ast.Load()))]
            return self.generic_visit(node)

    observed = Observe().visit(copy.deepcopy(original))
    assert counts == dict(load=1, executor=1, cleanup=1), f"TCP run lifecycle seams changed: {counts}"
    function = observed.body[0]
    function.body = [
        ast.With(
            items=[
                ast.withitem(
                    context_expr=ast.Call(
                        func=ast.Name(id=HOOK, ctx=ast.Load()), args=[ast.Constant("run-body")], keywords=[]
                    )
                )
            ],
            body=function.body,
        )
    ]
    assert ast.dump(stripped(observed), include_attributes=False) == ast.dump(original, include_attributes=False)
    observed_source = ast.unparse(ast.fix_missing_locations(observed)) + "\n"
    assert ast.dump(stripped(ast.parse(observed_source)), include_attributes=False) == ast.dump(
        original, include_attributes=False
    )
    archived = source_receipt("app-run", observed_source, original_filename=filename, flags=flags)
    compiled_filename = archived or "<TCP observed app._run>"
    compiled = compile(observed_source, compiled_filename, "exec", flags=flags, dont_inherit=True)
    codes = [item for item in compiled.co_consts if isinstance(item, CodeType) and item.co_name == "_run"]
    assert len(codes) == 1
    return codes[0]


# This test observer deliberately retains Python function metadata and the actual internal runner.
# noinspection PyProtectedMember,SpellCheckingInspection
@contextmanager
def observe_app_run(module, source: str | None = None):
    """Keep actual module globals and local Qt imports; never capture an app executor."""
    original = module._run
    assert original.__closure__ is None, "TCP lifecycle observation requires the actual module-level runner"
    future_mask = sum(getattr(__future__, name).compiler_flag for name in __future__.all_feature_names)
    flags = original.__code__.co_flags & future_mask
    code = observed_code(
        source if source is not None else inspect.getsource(original),
        original.__code__.co_filename,
        flags,
    )
    observed = FunctionType(code, original.__globals__, original.__name__, original.__defaults__)
    observed.__kwdefaults__ = original.__kwdefaults__
    observed.__annotations__ = original.__annotations__
    observed.__module__, observed.__qualname__, observed.__doc__ = (
        original.__module__,
        original.__qualname__,
        original.__doc__,
    )
    namespace = original.__globals__
    previous = namespace.get(HOOK, _MISSING)
    namespace[HOOK] = PhaseSpan
    module._run = observed
    try:
        yield observed
    finally:
        if module._run is observed:
            module._run = original
        if namespace.get(HOOK) is PhaseSpan:
            if previous is _MISSING:
                del namespace[HOOK]
            else:
                namespace[HOOK] = previous


def tcp_diagnostic_source(source: str) -> str:
    """Observe only the original TCP program; every original statement survives stripping."""
    original = ast.parse(source)
    counts = {
        key: 0
        for key in (
            "factory",
            "factory_return",
            "run_call",
            "checks",
            "created",
            "publication",
            "selected",
            "sync",
            "swap",
            "sender",
            "quit",
        )
    }

    def marker(label):
        return ast.Expr(
            value=ast.Call(func=ast.Name(id="_tcp_phase", ctx=ast.Load()), args=[ast.Constant(label)], keywords=[])
        )

    class Observe(ast.NodeTransformer):
        def visit_FunctionDef(self, node):
            node = self.generic_visit(node)
            if node.name in {"factory", "checks"}:
                counts[node.name] += 1
                node.body.insert(0, marker(node.name + ".enter"))
                if node.name == "checks":
                    attempt = next(item for item in node.body if isinstance(item, ast.Try))
                    for handler in attempt.handlers:
                        handler.body.insert(0, marker("checks.failure"))
                    attempt.finalbody.insert(0, marker("checks.cleanup.enter"))
                    attempt.finalbody.append(marker("checks.cleanup.return"))
            return node

        def visit_Return(self, node):
            if isinstance(node.value, ast.Name) and node.value.id == "app":
                counts["factory_return"] += 1
                return [marker("factory.return"), node]
            return self.generic_visit(node)

        def visit_Assign(self, node):
            if (
                isinstance(node.value, ast.Call)
                and ast.unparse(node.value.func) == "_run"
                and len(node.targets) == 1
                and ast.unparse(node.targets[0]) == "result"
            ):
                counts["run_call"] += 1
                return _span(node, "run-call", hook="_tcp_span")
            if isinstance(node.value, ast.Call) and ast.unparse(node.value.func) == "QGuiApplication":
                counts["created"] += 1
                return [node, marker("factory.application-created")]
            return self.generic_visit(node)

        def visit_Expr(self, node):
            if not isinstance(node.value, ast.Call):
                return self.generic_visit(node)
            call = node.value
            name = ast.unparse(call.func)
            watched = {
                "window.afterSynchronizing.disconnect": ("sync", "paint-sync-disconnect"),
                "window.frameSwapped.disconnect": ("swap", "paint-swap-disconnect"),
                "sender.close": ("sender", "sender-close"),
                "app.quit": ("quit", "app-quit"),
            }
            if name in watched:
                key, label = watched[name]
                counts[key] += 1
                return _span(node, label, hook="_tcp_span")
            if name == "wait_until" and call.args and ast.unparse(call.args[0]) == "feedback_published":
                counts["publication"] += 1
                return [node, marker("checks.cache-publication")]
            return self.generic_visit(node)

        def visit_Assert(self, node):
            if (
                isinstance(node.msg, ast.Constant)
                and node.msg.value == "Published Reset feedback must reach the selected cab"
            ):
                counts["selected"] += 1
                return [marker("checks.selected-model-assert"), node]
            return self.generic_visit(node)

    observed = Observe().visit(copy.deepcopy(original))
    assert all(value == 1 for value in counts.values()), f"TCP scenario lifecycle seams changed: {counts}"
    aliases = [
        index
        for index, node in enumerate(observed.body)
        if isinstance(node, ast.ImportFrom)
        and node.module == "pytrain_ui.qt.app"
        and [alias.name for alias in node.names] == ["_run"]
    ]
    assert len(aliases) == 1, "TCP runner alias seam changed"
    index = aliases[0]
    imports = ast.parse(
        "from tests.ui.native_tcp_diagnostic import phase as _tcp_phase, "
        "PhaseSpan as _tcp_span, observe_app_run as _tcp_observe_run\n"
        "import pytrain_ui.qt.app as _tcp_app_module"
    ).body
    suffix = ast.With(
        items=[
            ast.withitem(
                context_expr=ast.Call(
                    func=ast.Name(id="_tcp_observe_run", ctx=ast.Load()),
                    args=[ast.Name(id="_tcp_app_module", ctx=ast.Load())],
                    keywords=[],
                )
            )
        ],
        body=observed.body[index:],
    )
    suffix.body.insert(1, marker("observer.installed"))
    observed.body = (
        imports[:1]
        + [marker("child.enter")]
        + observed.body[:index]
        + [marker("fixture.imports-ready")]
        + imports[1:]
        + [suffix]
    )
    assert ast.dump(stripped(observed), include_attributes=False) == ast.dump(original, include_attributes=False)
    observed_source = ast.unparse(ast.fix_missing_locations(observed)) + "\n"
    source_receipt("tcp-child", observed_source, compiled_filename="<native Qt scenario>")
    return observed_source


# Metadata retains the actual subprocess property names.
# noinspection SpellCheckingInspection
def process_receipt(stdout, stderr, *, returncode: int | None = None, timeout: float | None = None):
    """Preserve captured streams even when passing-test JUnit capture is disabled."""
    directory = os.environ.get(OUTPUT)
    if not directory:
        return
    try:
        root = Path(directory)
        root.mkdir(parents=True, exist_ok=True)
        stem = f"subprocess-{os.getpid()}-{monotonic_ns()}"
        receipt = {"pid": os.getpid(), "returncode": returncode, "timeout": timeout, "channels": {}}
        for name, value in (("stdout", stdout), ("stderr", stderr)):
            raw = value if isinstance(value, bytes) else (value or "").encode("utf-8")
            path = root / (stem + "." + name)
            path.write_bytes(raw)
            receipt["channels"][name] = {
                "path": str(path),
                "sha256": hashlib.sha256(raw).hexdigest(),
                "input_type": type(value).__name__,
            }
        (root / (stem + ".json")).write_text(json.dumps(receipt), encoding="utf-8")
    except BaseException as error:
        phase("subprocess-receipt.error:" + type(error).__name__)


def _forward(value, stream) -> str | None:
    if value is None:
        return None
    try:
        print(
            value.decode("utf-8", errors="replace") if isinstance(value, bytes) else value,
            file=stream,
            end="",
            flush=True,
        )
    except BaseException as error:
        return type(error).__name__
    return None


# Timeout reporting must preserve the original failure even when adding a note fails.
# noinspection PyBroadException
def run_tcp_program(runner, source, *, arguments, timeout=20):
    """Keep result/exception identity; only opt-in healthy results expose captured phases."""
    diagnostic = os.environ.get(FLAG) == "1" and arguments == ("deck", "hold-publication")
    selected = tcp_diagnostic_source(source) if diagnostic else source
    if diagnostic:
        phase("subprocess.call.enter")
    try:
        result = runner(selected, arguments=arguments, timeout=timeout)
    except subprocess.TimeoutExpired as original:
        if diagnostic:
            process_receipt(original.stdout, original.stderr, timeout=original.timeout)
        for value, stream in ((original.stdout, sys.stdout), (original.stderr, sys.stderr)):
            fault = _forward(value, stream)
            if fault is not None:
                try:
                    original.add_note("TCP timeout output failed: " + fault)
                # Preserve the same timeout even if its reporting note fails.
                # noinspection PyBroadException
                except BaseException:
                    pass
        raise
    if diagnostic:
        process_receipt(result.stdout, result.stderr, returncode=result.returncode)
        phase("subprocess.return")
        _forward(result.stdout, sys.stdout)
        _forward(result.stderr, sys.stderr)
    return result
