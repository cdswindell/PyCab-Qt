"""One opt-in current-source native crash measurement; not an acceptance fix."""

import ast
import copy
import sys
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from tests.ui.native_crash_diagnostic import run_native_crash_child
from tests.ui.native_tcp_diagnostic import source_receipt

PHASE_IMPORT = (
    "from tests.ui.native_tcp_diagnostic import phase as _hn_phase, "
    "PhaseSpan as _hn_span, observe_app_run as _hn_observe"
)


def _mark(label: ast.expr) -> ast.Expr:
    return ast.Expr(ast.Call(ast.Name("_hn_phase", ast.Load()), [label], []))


def _span(statement: ast.stmt, label: ast.expr) -> ast.With:
    return ast.With(
        [ast.withitem(ast.Call(ast.Name("_hn_span", ast.Load()), [label], []))],
        [statement],
    )


class _Strip(ast.NodeTransformer):
    def visit_ImportFrom(self, node):
        return None if node.module == "tests.ui.native_tcp_diagnostic" else node

    def visit_Import(self, node):
        return None if len(node.names) == 1 and node.names[0].asname == "_hn_app" else node

    def visit_Expr(self, node):
        call = node.value
        return (
            None
            if isinstance(call, ast.Call) and isinstance(call.func, ast.Name) and call.func.id == "_hn_phase"
            else self.generic_visit(node)
        )

    def visit_With(self, node):
        if all(
            isinstance(i.context_expr, ast.Call)
            and isinstance(i.context_expr.func, ast.Name)
            and i.context_expr.func.id in {"_hn_span", "_hn_observe"}
            for i in node.items
        ):
            return [self.visit(statement) for statement in node.body]
        return self.generic_visit(node)


def stripped(tree: ast.AST) -> ast.AST:
    return ast.fix_missing_locations(_Strip().visit(copy.deepcopy(tree)))


def instrument_snapshot(source: str) -> str:
    assert "_hn_" not in source
    original = ast.parse(source)
    counts = dict(app_import=0, factory=0, checks=0, run=0)

    class Observe(ast.NodeTransformer):
        def visit_ImportFrom(self, node):
            if node.module == "pytrain_ui.qt.app":
                counts["app_import"] += 1
                return [node, ast.Import([ast.alias("pytrain_ui.qt.app", "_hn_app")])]
            return node

        def visit_FunctionDef(self, node):
            self.generic_visit(node)
            if node.name in {"factory", "checks"}:
                counts[node.name] += 1
                node.body.insert(0, _mark(ast.Constant(node.name + ".enter")))
            return node

        def visit_Return(self, node):
            if isinstance(node.value, ast.Name) and node.value.id == "app":
                return [_mark(ast.Constant("factory.return")), node]
            return self.generic_visit(node)

        def visit_Assign(self, node):
            if (
                isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Name)
                and node.value.func.id == "run_deck"
            ):
                counts["run"] += 1
                return ast.With(
                    [
                        ast.withitem(
                            ast.Call(
                                ast.Name("_hn_observe", ast.Load()),
                                [ast.Name("_hn_app", ast.Load())],
                                [],
                            )
                        ),
                        ast.withitem(
                            ast.Call(
                                ast.Name("_hn_span", ast.Load()),
                                [ast.Constant("run-deck-call")],
                                [],
                            )
                        ),
                    ],
                    [node],
                )
            if isinstance(node.value, ast.Call):
                spelling = ast.unparse(node.value.func)
                if spelling in {"QGuiApplication", "original", "catalog.operatingView"}:
                    return _span(node, ast.Constant(spelling))
            return self.generic_visit(node)

        def visit_Expr(self, node):
            call = node.value
            if isinstance(call, ast.Call):
                spelling = ast.unparse(call.func)
                if spelling in {
                    "app.quit",
                    "window.close",
                    "release.set",
                    "holder.join",
                    "catalog.reload",
                    "catalog._refresh_operating",
                    "pane.evaluate",
                    "sequential_double_tap",
                    "QTest.mouseClick",
                    "QCoreApplication.sendPostedEvents",
                    "receipts.published",
                    "held.set",
                    "request.component_entered.set",
                    "request.component_finished.set",
                    "require_release",
                }:
                    return _span(node, ast.Constant(spelling))
                if spelling == "completed.append":
                    return [node, _mark(ast.Constant("checks.body-complete"))]
                if spelling == "traceback.print_exc":
                    return [_mark(ast.Constant("checks.exception")), node]
            return self.generic_visit(node)

    observed = Observe().visit(copy.deepcopy(original))
    assert isinstance(observed, ast.Module)
    # The second profile loop belongs to the unused availability branch and remains instrumented as well.
    assert counts == dict(app_import=1, factory=1, checks=1, run=1), counts
    observed.body[0:0] = ast.parse(PHASE_IMPORT + '\n_hn_phase("child.enter")\n').body
    assert ast.dump(stripped(observed), include_attributes=False) == ast.dump(original, include_attributes=False)
    text = ast.unparse(ast.fix_missing_locations(observed)) + "\n"
    assert ast.dump(stripped(ast.parse(text)), include_attributes=False) == ast.dump(original, include_attributes=False)
    return text


def run_observed_snapshot(source, *, timeout=20):
    assert timeout == 20
    observed = instrument_snapshot(source)
    source_receipt(
        "accessory-snapshot-child",
        observed,
        original_filename="<native Qt scenario>",
        flags=0,
        compiled_filename="<native Qt scenario>",
    )
    with TemporaryDirectory(prefix="pycab-native-settings-") as settings_directory:
        environment = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QUICK_BACKEND="software")
        bootstrap = (
            "from PySide6.QtCore import QSettings\n"
            "QSettings.setDefaultFormat(QSettings.IniFormat)\n"
            f"QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, {settings_directory!r})\n"
            f"_native_scenario = {observed!r}\n"
            "exec(compile(_native_scenario, '<native Qt scenario>', 'exec'))"
        )
        source_receipt(
            "accessory-snapshot-bootstrap",
            bootstrap,
            original_filename="<string>",
            flags=0,
            compiled_filename="<string>",
        )
        result = run_native_crash_child(bootstrap, env=environment, cwd=Path.cwd(), timeout=timeout)
    for value, stream in ((result.stdout, sys.stdout), (result.stderr, sys.stderr)):
        # Reporting faults remain secondary to the original child outcome.
        # noinspection PyBroadException
        try:
            print(value, file=stream, flush=True)
        except Exception:
            pass
    return result
