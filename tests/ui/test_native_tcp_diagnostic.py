"""Display-free protocol controls for the opt-in TCP lifecycle evidence."""

import ast
import __future__
import copy
import inspect
import textwrap
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
from threading import Event, Thread
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock

import pytest

from tests.ui import native_tcp_diagnostic as diagnostic
from tests.ui.test_qt_deck import TCP_FEEDBACK_CHILD


class FailingStream(StringIO):
    def write(self, _value: str) -> int:
        raise OSError("closed")


# Exact private application lifecycle statements are the subject of these controls.
# noinspection PyProtectedMember
def actual_run_seams():
    from pytrain_ui.qt import app

    tree = ast.parse(textwrap.dedent(inspect.getsource(app._run)))
    load = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Expr)
        and isinstance(node.value, ast.Call)
        and ast.unparse(node.value.func) == "engine.load"
    ]
    executor = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Return)
        and isinstance(node.value, ast.Call)
        and ast.unparse(node.value.func) == "app.exec"
    ]
    cleanup = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.For)
        and ast.unparse(node.target) == "(name, close)"
        and ast.unparse(node.iter) == "cleanup"
    ]
    assert len(load) == len(executor) == len(cleanup) == 1
    model = ast.parse("def _run(value=default_value(), *, keyword=default_keyword()): pass")
    return_statement, cleanup_statement = executor[0], cleanup[0]
    assert isinstance(return_statement, ast.stmt) and isinstance(cleanup_statement, ast.stmt)
    model.body[0].body = [
        copy.deepcopy(load[0]),
        ast.Try(
            body=[copy.deepcopy(return_statement)], handlers=[], orelse=[], finalbody=[copy.deepcopy(cleanup_statement)]
        ),
    ]
    return ast.unparse(ast.fix_missing_locations(model))


FAKE_RUN = actual_run_seams()


def fake_runtime(
    *,
    stage: str | None = None,
    error: BaseException | None = None,
    gate: Event | None = None,
    entered: Event | None = None,
    flags: int = 0,
):
    module = ModuleType("fake_tcp_app")
    events, defaults = [], []
    value, keyword = object(), object()

    def action(name):
        events.append(name)
        if name == stage:
            if entered is not None:
                entered.set()
            if gate is not None:
                assert gate.wait(1), "Controlled stage must release"
            if error is not None:
                raise error
        return 11

    module.__dict__.update(
        events=events,
        cleanup=[],
        QUrl=SimpleNamespace(fromLocalFile=lambda path: path),
        qml_path="controlled QML path",
        log=SimpleNamespace(warning=lambda _message, _name, failure: events.append(("caught", type(failure).__name__))),
        default_value=lambda: defaults.append("value") or value,
        default_keyword=lambda: defaults.append("keyword") or keyword,
        engine=SimpleNamespace(load=lambda _value: action("load"), retire=lambda: action("close")),
        app=SimpleNamespace(exec=lambda: action("exec")),
        controller=SimpleNamespace(close=lambda: action("controller")),
    )
    module.cleanup = [("QML view", module.engine.retire), ("controller", module.controller.close)]
    exec(compile(FAKE_RUN, "fake_tcp_app.py", "exec", flags=flags, dont_inherit=True), module.__dict__)
    return SimpleNamespace(module=module, events=events, defaults=defaults, value=value, keyword=keyword)


@pytest.mark.parametrize("flags", [0, __future__.annotations.compiler_flag])
def test_actual_transformed_runner_keeps_globals_defaults_flags_and_executor(monkeypatch, flags: int):
    c = fake_runtime(flags=flags)
    phases = []
    monkeypatch.setattr(diagnostic, "phase", lambda label: phases.append(label))
    original, executor = c.module._run, c.module.app.exec
    with diagnostic.observe_app_run(c.module, FAKE_RUN) as observed:
        assert observed is c.module._run
        assert observed.__globals__ is original.__globals__
        assert observed.__defaults__ is original.__defaults__
        assert observed.__kwdefaults__ is original.__kwdefaults__
        assert observed.__annotations__ is original.__annotations__
        assert (observed.__code__.co_flags & __future__.annotations.compiler_flag) == flags
        assert observed() == 11
        assert c.module.app.exec is executor
    assert c.module._run is original
    assert diagnostic.HOOK not in c.module.__dict__
    assert c.defaults == ["value", "keyword"]
    assert c.events == ["load", "exec", "close", "controller"]
    assert phases == [
        "run-body.enter",
        "engine-load.enter",
        "engine-load.return",
        "selected-exec.enter",
        "selected-exec.return",
        "cleanup:QML view.enter",
        "cleanup:QML view.return",
        "cleanup:controller.enter",
        "cleanup:controller.return",
        "run-body.return",
    ]


@pytest.mark.parametrize("stage", ["load", "exec", "close"])
@pytest.mark.parametrize("kind", [AssertionError, KeyboardInterrupt, SystemExit])
def test_actual_transformed_runner_preserves_error_cancel_identity_and_cleanup(
    monkeypatch, stage: str, kind: type[BaseException]
):
    primary = kind("original failure")
    c = fake_runtime(stage=stage, error=primary)
    original = c.module._run
    phases = []
    monkeypatch.setattr(diagnostic, "phase", lambda label: phases.append(label))
    with diagnostic.observe_app_run(c.module, FAKE_RUN):
        if stage == "close" and kind is AssertionError:
            assert c.module._run() == 11  # Original cleanup catches ordinary errors and continues.
            assert c.events[-1] == "controller"
            assert "cleanup:QML view.error" in phases and phases[-1] == "run-body.return"
        else:
            with pytest.raises(kind) as captured:
                c.module._run()
            assert captured.value is primary
            assert phases[-1] == ("run-body.error" if kind is AssertionError else "run-body.cancel")
    assert c.module._run is original
    assert diagnostic.HOOK not in c.module.__dict__


@pytest.mark.parametrize(
    "stage, label", [("load", "engine-load"), ("exec", "selected-exec"), ("close", "cleanup:QML view")]
)
def test_actual_transformed_held_stage_has_enter_but_no_return_before_release(monkeypatch, stage: str, label: str):
    gate, entered = Event(), Event()
    c = fake_runtime(stage=stage, gate=gate, entered=entered)
    phases, results = [], []
    monkeypatch.setattr(diagnostic, "phase", lambda name: phases.append(name))
    with diagnostic.observe_app_run(c.module, FAKE_RUN):
        worker = Thread(target=lambda: results.append(c.module._run()))
        worker.start()
        try:
            assert entered.wait(1)
            assert label + ".enter" in phases and label + ".return" not in phases
            assert results == []
        finally:
            gate.set()
            worker.join(1)
        assert not worker.is_alive()
    assert results == [11] and label + ".return" in phases


@pytest.mark.parametrize("replacement", ["runner", "hook"])
def test_observer_restores_only_bindings_that_it_still_owns(replacement: str):
    c = fake_runtime()
    foreign = object()
    original = c.module._run
    with diagnostic.observe_app_run(c.module, FAKE_RUN):
        if replacement == "runner":
            c.module._run = foreign
        else:
            c.module.__dict__[diagnostic.HOOK] = foreign
    assert c.module._run is (foreign if replacement == "runner" else original)
    if replacement == "hook":
        assert c.module.__dict__[diagnostic.HOOK] is foreign
    else:
        assert diagnostic.HOOK not in c.module.__dict__


@pytest.mark.parametrize("stage", ["load", "executor", "cleanup"])
@pytest.mark.parametrize("mutation", ["missing", "duplicate"])
def test_run_source_seams_fail_closed(stage: str, mutation: str):
    anchor = {
        "load": "    engine.load(QUrl.fromLocalFile(str(qml_path)))",
        "executor": "        return app.exec()",
        "cleanup": "                close()",
    }[stage]
    replacement = (
        "    pass" if stage == "load" else "        return 11" if stage == "executor" else "                pass"
    )
    changed = FAKE_RUN.replace(anchor, replacement if mutation == "missing" else anchor + "\n" + anchor)
    with pytest.raises(AssertionError):
        diagnostic.observed_code(changed, "changed.py", 0)


@pytest.mark.parametrize("fault", [OSError("full stream"), KeyboardInterrupt("observer cancellation")])
def test_logging_faults_cannot_replace_application_cancel(monkeypatch, fault: BaseException):
    monkeypatch.setattr(diagnostic, "print", Mock(side_effect=fault), raising=False)
    original = SystemExit(7)
    with pytest.raises(SystemExit) as captured:
        with diagnostic.PhaseSpan("controlled"):
            Mock(side_effect=original)()
    assert captured.value is original
    assert original.__notes__ == ["TCP lifecycle output failed: " + type(fault).__name__] * 2


def test_original_tcp_program_strips_to_exact_same_ast_and_installs_before_alias():
    observed = ast.parse(diagnostic.tcp_diagnostic_source(TCP_FEEDBACK_CHILD))
    assert ast.dump(diagnostic.stripped(observed), include_attributes=False) == ast.dump(
        ast.parse(TCP_FEEDBACK_CHILD), include_attributes=False
    )
    outer = next(
        node
        for node in observed.body
        if isinstance(node, ast.With) and ast.unparse(node.items[0].context_expr).startswith("_tcp_observe_run(")
    )
    assert isinstance(outer.body[0], ast.ImportFrom)
    assert outer.body[0].module == "pytrain_ui.qt.app" and outer.body[0].names[0].name == "_run"
    assert not any(isinstance(node, ast.ImportFrom) and node.module == "PySide6.QtQml" for node in observed.body)
    original_app_import = next(
        index
        for index, node in enumerate(observed.body)
        if isinstance(node, ast.ImportFrom) and node.module == "pytrain_ui.qt.app"
    )
    observer_app_alias = next(
        index
        for index, node in enumerate(observed.body)
        if isinstance(node, ast.Import) and any(alias.asname == "_tcp_app_module" for alias in node.names)
    )
    assert observer_app_alias > original_app_import


@pytest.mark.parametrize(
    "anchor", ["Published Reset feedback must reach the selected cab", "from pytrain_ui.qt.app import _run"]
)
def test_scenario_observation_rejects_missing_unique_seam(anchor: str):
    with pytest.raises(AssertionError):
        diagnostic.tcp_diagnostic_source(TCP_FEEDBACK_CHILD.replace(anchor, anchor + "_changed"))


@pytest.mark.parametrize("enabled, arguments", [(False, ("deck", "hold-publication")), (True, ("single",))])
def test_default_or_non_target_result_is_silent_exact_object(monkeypatch, enabled: bool, arguments: tuple[str, ...]):
    monkeypatch.setenv(diagnostic.FLAG, "1" if enabled else "0")
    completed = subprocess.CompletedProcess(["child"], 0, "out", "err")
    runner = Mock(return_value=completed)
    out, err = StringIO(), StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        result = diagnostic.run_tcp_program(runner, TCP_FEEDBACK_CHILD, arguments=arguments, timeout=20)
    assert result is completed
    runner.assert_called_once_with(TCP_FEEDBACK_CHILD, arguments=arguments, timeout=20)
    assert out.getvalue() == err.getvalue() == ""


@pytest.mark.parametrize("code", [0, 1])
def test_opt_in_completed_streams_both_exposed_without_changing_result(monkeypatch, code: int):
    monkeypatch.setenv(diagnostic.FLAG, "1")
    completed = subprocess.CompletedProcess(["child"], code, "complete output", "complete error")
    runner = Mock(return_value=completed)
    out, err = StringIO(), StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        result = diagnostic.run_tcp_program(
            runner, TCP_FEEDBACK_CHILD, arguments=("deck", "hold-publication"), timeout=20
        )
    assert result is completed
    assert runner.call_args.kwargs == dict(arguments=("deck", "hold-publication"), timeout=20)
    assert runner.call_args.args[0] != TCP_FEEDBACK_CHILD
    assert out.getvalue() == "complete output" and err.getvalue().endswith("complete error")
    assert "subprocess.return" in err.getvalue()


@pytest.mark.parametrize("fault_channel", [None, "stdout", "stderr"])
def test_timeout_forwards_each_partial_channel_independently_and_reraises_same_exception(
    monkeypatch, fault_channel: str | None
):
    monkeypatch.delenv(diagnostic.FLAG, raising=False)
    original = subprocess.TimeoutExpired(["actual child"], 20, output=b"partial out", stderr=b"partial err")
    out, err = StringIO(), StringIO()
    broken = FailingStream()
    if fault_channel == "stdout":
        out = broken
    elif fault_channel == "stderr":
        err = broken
    with redirect_stdout(out), redirect_stderr(err), pytest.raises(subprocess.TimeoutExpired) as captured:
        diagnostic.run_tcp_program(
            Mock(side_effect=original), TCP_FEEDBACK_CHILD, arguments=("deck", "hold-publication"), timeout=20
        )
    assert captured.value is original and original.timeout == 20 and original.cmd == ["actual child"]
    assert original.stdout == b"partial out" and original.stderr == b"partial err"
    if fault_channel != "stdout":
        assert out.getvalue() == "partial out"
    if fault_channel != "stderr":
        assert err.getvalue() == "partial err"


@pytest.mark.parametrize("kind", [RuntimeError, KeyboardInterrupt, SystemExit])
def test_runner_errors_and_cancellations_remain_the_same_object(monkeypatch, kind: type[BaseException]):
    monkeypatch.delenv(diagnostic.FLAG, raising=False)
    original = kind("original")
    with pytest.raises(kind) as captured:
        diagnostic.run_tcp_program(
            Mock(side_effect=original), TCP_FEEDBACK_CHILD, arguments=("deck", "hold-publication"), timeout=20
        )
    assert captured.value is original


def test_observer_helper_has_no_qt_imports():
    source = Path(diagnostic.__file__).read_text()
    imported = [node.module for node in ast.walk(ast.parse(source)) if isinstance(node, ast.ImportFrom)]
    assert not any(name and (name.startswith("PySide") or "pytrain_ui" in name) for name in imported)


def test_actual_whole_app_runner_compiles_without_running_imports_or_changing_globals():
    from pytrain_ui.qt import app

    original = app._run
    with diagnostic.observe_app_run(app) as observed:
        assert observed.__globals__ is original.__globals__
        assert observed.__defaults__ is original.__defaults__
        assert observed.__kwdefaults__ is original.__kwdefaults__
        assert observed.__code__.co_flags == original.__code__.co_flags
    assert app._run is original and diagnostic.HOOK not in original.__globals__


def test_timeout_reporting_note_fault_cannot_skip_other_channel_or_replace_primary(monkeypatch):
    monkeypatch.delenv(diagnostic.FLAG, raising=False)
    original = subprocess.TimeoutExpired(["child"], 20, output=b"out", stderr=b"err")
    original.add_note = Mock(side_effect=RuntimeError("note unavailable"))
    out = FailingStream()
    err = StringIO()
    with redirect_stdout(out), redirect_stderr(err), pytest.raises(subprocess.TimeoutExpired) as captured:
        diagnostic.run_tcp_program(
            Mock(side_effect=original), TCP_FEEDBACK_CHILD, arguments=("deck", "hold-publication"), timeout=20
        )
    assert captured.value is original and err.getvalue() == "err"


def test_actual_compiled_source_is_archived_with_exact_line_mapping(tmp_path, monkeypatch):
    import hashlib
    import json

    monkeypatch.setenv(diagnostic.OUTPUT, str(tmp_path))
    c = fake_runtime()
    with diagnostic.observe_app_run(c.module, FAKE_RUN) as observed:
        path = Path(observed.__code__.co_filename)
        assert path.is_file()
        records = [
            json.loads(line)
            for receipt in tmp_path.glob("sources-*.jsonl")
            for line in receipt.read_text().splitlines()
        ]
        assert len(records) == 1 and records[0]["path"] == str(path)
        assert records[0]["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
        assert records[0]["compiled_filename"] == str(path)
        tree = ast.parse(path.read_text())
        assert ast.dump(diagnostic.stripped(tree), include_attributes=False) == ast.dump(
            ast.parse(FAKE_RUN), include_attributes=False
        )
        assert c.module._run() == 11


def test_artifact_write_fault_cannot_change_real_return_or_binding_restoration(tmp_path, monkeypatch):
    monkeypatch.setenv(diagnostic.OUTPUT, str(tmp_path))
    monkeypatch.setattr(Path, "write_text", Mock(side_effect=OSError("read only")))
    c = fake_runtime()
    original = c.module._run
    with diagnostic.observe_app_run(c.module, FAKE_RUN) as observed:
        assert observed.__code__.co_filename == "<TCP observed app._run>"
        assert c.module._run() == 11
    assert c.module._run is original


def test_actual_call_site_return_receipt_is_after_assignment_not_inner_body(monkeypatch):
    phases, events = [], []
    gate, entered = Event(), Event()
    monkeypatch.setattr(diagnostic, "phase", lambda label: phases.append(label))
    tree = ast.parse(diagnostic.tcp_diagnostic_source(TCP_FEEDBACK_CHILD))
    call_site = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.With) and ast.unparse(node.items[0].context_expr) == "_tcp_span('run-call')"
    )

    def actual_call(*_args, **_kwargs):
        entered.set()
        assert gate.wait(1)
        events.append("returned")
        return 11

    namespace = dict(
        _tcp_span=diagnostic.PhaseSpan, _run=actual_call, CommandScope=SimpleNamespace(ENGINE="ENGINE"), mode="deck"
    )
    worker = Thread(
        target=lambda: exec(
            compile(ast.Module(body=[call_site], type_ignores=[]), "actual original TCP call_site", "exec"), namespace
        )
    )
    worker.start()
    try:
        assert entered.wait(1)
        assert phases == ["run-call.enter"] and "result" not in namespace
    finally:
        gate.set()
        worker.join(1)
    assert not worker.is_alive()
    assert namespace["result"] == 11 and events == ["returned"]
    assert phases == ["run-call.enter", "run-call.return"]


# Artifact metadata uses literal subprocess protocol keys.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize("outcome", ["completed", "timeout"])
def test_opt_in_process_artifacts_keep_exact_streams_and_same_outcome(tmp_path, monkeypatch, outcome: str):
    import hashlib
    import json

    monkeypatch.setenv(diagnostic.FLAG, "1")
    monkeypatch.setenv(diagnostic.OUTPUT, str(tmp_path))
    if outcome == "completed":
        original = subprocess.CompletedProcess(["child"], 1, "healthy out", "healthy err")
        result = diagnostic.run_tcp_program(
            Mock(return_value=original), TCP_FEEDBACK_CHILD, arguments=("deck", "hold-publication"), timeout=20
        )
        assert result is original
    else:
        original = subprocess.TimeoutExpired(["child"], 20, output=b"partial out\xff", stderr=b"partial err")
        with pytest.raises(subprocess.TimeoutExpired) as captured:
            diagnostic.run_tcp_program(
                Mock(side_effect=original), TCP_FEEDBACK_CHILD, arguments=("deck", "hold-publication"), timeout=20
            )
        assert captured.value is original
    records = list(tmp_path.glob("subprocess-*.json"))
    assert len(records) == 1
    record = json.loads(records[0].read_text())
    assert record["returncode"] == (1 if outcome == "completed" else None)
    assert record["timeout"] == (20 if outcome == "timeout" else None)
    for channel, value in (("stdout", original.stdout), ("stderr", original.stderr)):
        raw = value if isinstance(value, bytes) else value.encode()
        path = Path(record["channels"][channel]["path"])
        assert path.read_bytes() == raw
        assert record["channels"][channel]["sha256"] == hashlib.sha256(raw).hexdigest()


def test_failed_process_artifact_write_does_not_change_completed_result(tmp_path, monkeypatch):
    monkeypatch.setenv(diagnostic.FLAG, "1")
    monkeypatch.setenv(diagnostic.OUTPUT, str(tmp_path))
    monkeypatch.setattr(Path, "write_bytes", Mock(side_effect=OSError("disk full")))
    original = subprocess.CompletedProcess(["child"], 1, "out", "err")
    assert (
        diagnostic.run_tcp_program(
            Mock(return_value=original), TCP_FEEDBACK_CHILD, arguments=("deck", "hold-publication"), timeout=20
        )
        is original
    )


# Artifact metadata uses literal subprocess protocol keys.
# noinspection SpellCheckingInspection
def test_real_passing_pytest_default_capture_cannot_hide_saved_process_evidence(tmp_path):
    import json
    import os
    import sys
    from xml.etree.ElementTree import parse

    test = tmp_path / "test_passing_capture.py"
    test.write_text(
        r"""import subprocess
from unittest.mock import Mock
from tests.ui.native_tcp_diagnostic import run_tcp_program
from tests.ui.test_qt_deck import TCP_FEEDBACK_CHILD

def test_actual_wrapper():
    completed = subprocess.CompletedProcess(["mock child"], 1, "SAVED_HEALTHY_OUT", "SAVED_HEALTHY_ERR")
    assert run_tcp_program(Mock(return_value=completed), TCP_FEEDBACK_CHILD,
                           arguments=("deck", "hold-publication"), timeout=20) is completed
""",
        encoding="utf-8",
    )
    output = tmp_path / "evidence"
    xml = tmp_path / "passing.xml"
    root = Path(__file__).resolve().parents[2]
    result = subprocess.run(
        [sys.executable, "-m", "pytest", str(test), "-q", "-o", "addopts=", "--junitxml=" + str(xml)],
        cwd=root,
        env=dict(
            os.environ,
            PYTHONPATH=str(root) + os.pathsep + str(root / "src"),
            PYTRAIN_QT_TCP_PHASE_DIAGNOSTIC="1",
            PYTRAIN_QT_TCP_PHASE_OUTPUT=str(output),
        ),
        capture_output=True,
        text=True,
        check=False,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "SAVED_HEALTHY_OUT" not in result.stdout + result.stderr
    assert not list(parse(xml).iter("failure"))
    records = list(output.glob("subprocess-*.json"))
    assert len(records) == 1
    receipt = json.loads(records[0].read_text())
    assert receipt["returncode"] == 1
    assert Path(receipt["channels"]["stdout"]["path"]).read_text() == "SAVED_HEALTHY_OUT"
    assert Path(receipt["channels"]["stderr"]["path"]).read_text() == "SAVED_HEALTHY_ERR"
