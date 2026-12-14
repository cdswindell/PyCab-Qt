"""Graphics-free controls for opt-in LCS timeout reporting and outcome preservation."""

import ast
import hashlib
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tests.ui import test_qt_lcs_scrolling as module


# The AST matches real Qt identifiers, not alternate test spellings.
# noinspection SpellCheckingInspection
def test_diagnostic_preserves_original_child_assertions_inputs_and_budgets():
    original = module.LCS_DELIVERY_CHILD
    diagnostic = module.lcs_delivery_diagnostic_source(original)
    assert (
        hashlib.sha256(original.encode()).hexdigest()
        == "27614fff22be7b57435d1090e2ccc8ffbde482f4e530b4432101c16f4b88414b"
    )
    before, after = ast.parse(original), ast.parse(diagnostic)
    assert [ast.dump(n) for n in ast.walk(before) if isinstance(n, ast.Assert)] == [
        ast.dump(n) for n in ast.walk(after) if isinstance(n, ast.Assert)
    ]
    selected = {"tap", "top", "wait_until", "wait_for_native_layout", "wait_for_native_target", "finish_deliveries"}

    # noinspection SpellCheckingInspection
    def inputs(tree):
        return [
            ast.dump(n)
            for n in ast.walk(tree)
            if isinstance(n, ast.Call)
            and (
                isinstance(n.func, ast.Name)
                and n.func.id in selected
                or isinstance(n.func, ast.Attribute)
                and isinstance(n.func.value, ast.Name)
                and n.func.value.id == "QTest"
            )
        ]

    assert inputs(before) == inputs(after)
    assert "unblock.wait(3)" in diagnostic
    assert "faulthandler.dump_traceback_later(18)" in diagnostic
    compile(diagnostic, "<diagnostic child>", "exec")


@pytest.mark.parametrize("failure", [None, OSError("closed log"), KeyboardInterrupt("cancelled logger")])
def test_phase_logger_is_best_effort(failure):
    tree = ast.parse(module.lcs_delivery_diagnostic_source(module.LCS_DELIVERY_CHILD))
    phase = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "lcs_phase")
    output = Mock(side_effect=failure)
    namespace = {"print": output, "diagnostic_monotonic": lambda: 12, "_diagnostic_started": 10, "get_ident": lambda: 7}
    exec(compile(ast.Module(body=[phase], type_ignores=[]), "<actual diagnostic logger>", "exec"), namespace)
    namespace["lcs_phase"]("selected-send-entry")
    output.assert_called_once_with("LCS_PHASE", "selected-send-entry", 2, 7, flush=True)


@pytest.mark.parametrize("primary", [None, RuntimeError("selected executor failed"), KeyboardInterrupt("cancelled")])
def test_diagnostic_executor_uses_actual_selected_executor_and_preserves_outcome(primary):
    tree = ast.parse(module.lcs_delivery_diagnostic_source(module.LCS_DELIVERY_CHILD))
    factory = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "factory")
    wrapper = next(n for n in factory.body if isinstance(n, ast.FunctionDef) and n.name == "diagnostic_exec")
    actual = Mock(return_value=17, side_effect=primary)
    order = []
    namespace = {"actual_exec": actual, "lcs_phase": order.append}
    exec(compile(ast.Module(body=[wrapper], type_ignores=[]), "<actual selected executor wrapper>", "exec"), namespace)
    if primary is None:
        assert namespace["diagnostic_exec"]() == 17
    else:
        with pytest.raises(type(primary)) as caught:
            namespace["diagnostic_exec"]()
        assert caught.value is primary
    actual.assert_called_once_with()
    assert order == ["selected-exec-entry", "selected-exec-return"]
    assert wrapper.args.args == []
    assert not any(isinstance(n, ast.Name) and n.id == "app" for n in ast.walk(wrapper))


@pytest.mark.parametrize(
    "partial", [(b"before timeout\xff", b"stack\n"), ("current generation", "failure"), (None, None)]
)
def test_timeout_report_forwards_partial_stdio_without_mutating_exception(monkeypatch, partial):
    error = subprocess.TimeoutExpired(["selected child"], 20, output=partial[0], stderr=partial[1])
    output = Mock()
    monkeypatch.setattr("builtins.print", output)
    module.report_lcs_delivery_timeout(error)
    assert output.call_count == 2
    values = [call.args[1] for call in output.call_args_list]
    assert values == [(v.decode("utf-8", errors="replace") if isinstance(v, bytes) else v) or "" for v in partial]
    assert error.stdout is partial[0] and error.stderr is partial[1] and error.timeout == 20


@pytest.mark.parametrize("diagnostic", [False, True])
def test_runner_preserves_default_source_and_original_timeout(monkeypatch, diagnostic):
    monkeypatch.setenv("PYTRAIN_QT_LCS_PHASE_DIAGNOSTIC", "1" if diagnostic else "0")
    result = SimpleNamespace(returncode=0, stdout="", stderr="")
    run = Mock(return_value=result)
    monkeypatch.setattr(module.subprocess, "run", run)
    assert module.run_lcs_delivery_child() is result
    call = run.call_args
    assert call.args[0][:2] == [module.sys.executable, "-c"]
    assert (call.args[0][2] is module.LCS_DELIVERY_CHILD) is (not diagnostic)
    assert call.kwargs["timeout"] == 20
    assert call.kwargs["capture_output"] and call.kwargs["text"] and not call.kwargs["check"]
    assert call.kwargs["env"]["QT_QPA_PLATFORM"] == "offscreen"
    assert call.kwargs["env"]["QT_QUICK_BACKEND"] == "software"


@pytest.mark.parametrize("report_error", [None, OSError("broken log"), KeyboardInterrupt("report cancelled")])
def test_timeout_reporting_cannot_replace_original_exception(monkeypatch, report_error):
    monkeypatch.setenv("PYTRAIN_QT_LCS_PHASE_DIAGNOSTIC", "1")
    primary = subprocess.TimeoutExpired(["selected child"], 20, output=b"last phase", stderr=b"stack")
    monkeypatch.setattr(module.subprocess, "run", Mock(side_effect=primary))
    report = Mock(side_effect=report_error)
    monkeypatch.setattr(module, "report_lcs_delivery_timeout", report)
    with pytest.raises(subprocess.TimeoutExpired) as caught:
        module.run_lcs_delivery_child()
    assert caught.value is primary
    report.assert_called_once_with(primary)


def test_primary_cancellation_is_not_replaced_by_timeout_reporting(monkeypatch):
    monkeypatch.setenv("PYTRAIN_QT_LCS_PHASE_DIAGNOSTIC", "1")
    primary = KeyboardInterrupt("scenario cancelled")
    monkeypatch.setattr(module.subprocess, "run", Mock(side_effect=primary))
    report = Mock()
    monkeypatch.setattr(module, "report_lcs_delivery_timeout", report)
    with pytest.raises(KeyboardInterrupt) as caught:
        module.run_lcs_delivery_child()
    assert caught.value is primary
    report.assert_not_called()


@pytest.mark.parametrize("mutation", ["missing", "duplicate"])
def test_diagnostic_requires_each_exact_current_source_seam(mutation):
    seam = "    app = QGuiApplication(argv)"
    source = module.LCS_DELIVERY_CHILD.replace(
        "\n" + seam + "\n", "\n" if mutation == "missing" else "\n" + seam + "\n" + seam + "\n", 1
    )
    with pytest.raises(ValueError, match="exactly one LCS diagnostic seam"):
        module.lcs_delivery_diagnostic_source(source)


@pytest.mark.parametrize("diagnostic", [False, True])
@pytest.mark.parametrize("exit_status", [0, 7])
def test_actual_runner_forwards_completed_phases_only_when_opted_in(monkeypatch, diagnostic, exit_status):
    monkeypatch.setenv("PYTRAIN_QT_LCS_PHASE_DIAGNOSTIC", "1" if diagnostic else "0")
    result = subprocess.CompletedProcess(
        ["selected child"], exit_status, "LCS_PHASE checks-body-complete\n", "stack detail\n"
    )
    run = Mock(return_value=result)
    output = Mock()
    monkeypatch.setattr(module.subprocess, "run", run)
    monkeypatch.setattr("builtins.print", output)
    assert module.run_lcs_delivery_child() is result
    if diagnostic:
        assert output.call_args_list == [
            (("LCS_COMPLETED_STDOUT", result.stdout), {"file": module.sys.stdout, "flush": True}),
            (("LCS_COMPLETED_STDERR", result.stderr), {"file": module.sys.stderr, "flush": True}),
        ]
    else:
        output.assert_not_called()
    assert result.returncode == exit_status
    assert result.stdout == "LCS_PHASE checks-body-complete\n" and result.stderr == "stack detail\n"


@pytest.mark.parametrize("exit_status", [0, 7])
@pytest.mark.parametrize("fault", [OSError("closed logger"), KeyboardInterrupt("logger cancelled")])
def test_actual_runner_preserves_completed_record_when_output_fails(monkeypatch, exit_status, fault):
    monkeypatch.setenv("PYTRAIN_QT_LCS_PHASE_DIAGNOSTIC", "1")
    result = subprocess.CompletedProcess(["selected child"], exit_status, "last phase", "last diagnostic")
    monkeypatch.setattr(module.subprocess, "run", Mock(return_value=result))
    output = Mock(side_effect=fault)
    monkeypatch.setattr("builtins.print", output)
    assert module.run_lcs_delivery_child() is result
    assert output.call_count == 2, "A broken stdout logger must not skip the independent stderr attempt"
    assert result.returncode == exit_status


@pytest.mark.parametrize("primary", [RuntimeError("application failed"), KeyboardInterrupt("application cancelled")])
def test_completed_output_reporting_cannot_replace_application_failure(monkeypatch, primary):
    monkeypatch.setenv("PYTRAIN_QT_LCS_PHASE_DIAGNOSTIC", "1")
    monkeypatch.setattr(module.subprocess, "run", Mock(side_effect=primary))
    report = Mock()
    monkeypatch.setattr(module, "report_lcs_delivery_completed", report)
    with pytest.raises(type(primary)) as caught:
        module.run_lcs_delivery_child()
    assert caught.value is primary
    report.assert_not_called()
