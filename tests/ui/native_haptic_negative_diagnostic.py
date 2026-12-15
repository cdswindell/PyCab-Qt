"""One opt-in current-source native crash measurement; not an acceptance fix."""

import ast
import copy
import sys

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


def instrument_haptic(source: str) -> str:
    assert "_hn_" not in source
    original = ast.parse(source)
    counts = dict(app_import=0, factory=0, checks=0, tap=0, scope=0, run=0, withheld=0, profiles=0)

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
            elif node.name in {"tap", "scope", "withhold_accessory_target"}:
                key = "withheld" if node.name == "withhold_accessory_target" else node.name
                counts[key] += 1
                label = (
                    ast.BinOp(ast.Constant("scope:"), ast.Add(), ast.Name("name", ast.Load()))
                    if node.name == "scope"
                    else ast.Constant(node.name)
                )
                node.body = [
                    ast.With(
                        [ast.withitem(ast.Call(ast.Name("_hn_span", ast.Load()), [label], []))],
                        node.body,
                    )
                ]
            return node

        def visit_Return(self, node):
            if isinstance(node.value, ast.Name) and node.value.id == "app":
                return [_mark(ast.Constant("factory.return")), node]
            return self.generic_visit(node)

        def visit_For(self, node):
            self.generic_visit(node)
            if ast.unparse(node.target) == "(profile, width, height)":
                counts["profiles"] += 1
                node.body.insert(
                    0,
                    _mark(
                        ast.BinOp(
                            ast.Constant("profile:"),
                            ast.Add(),
                            ast.Name("profile", ast.Load()),
                        )
                    ),
                )
            return node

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
            return self.generic_visit(node)

        def visit_Expr(self, node):
            call = node.value
            if isinstance(call, ast.Call):
                spelling = ast.unparse(call.func)
                if spelling == "app.quit":
                    return _span(node, ast.Constant("app-quit-call"))
                if spelling == "completed.append":
                    return [node, _mark(ast.Constant("checks.body-complete"))]
                if spelling == "traceback.print_exc":
                    return [_mark(ast.Constant("checks.exception")), node]
            return self.generic_visit(node)

    observed = Observe().visit(copy.deepcopy(original))
    assert isinstance(observed, ast.Module)
    # The second profile loop belongs to the unused availability branch and remains instrumented as well.
    assert counts == dict(app_import=1, factory=1, checks=1, tap=1, scope=1, run=1, withheld=1, profiles=2), counts
    observed.body[0:0] = ast.parse(PHASE_IMPORT + '\n_hn_phase("child.enter")\n').body
    assert ast.dump(stripped(observed), include_attributes=False) == ast.dump(original, include_attributes=False)
    text = ast.unparse(ast.fix_missing_locations(observed)) + "\n"
    assert ast.dump(stripped(ast.parse(text)), include_attributes=False) == ast.dump(original, include_attributes=False)
    return text


def run_observed_negative(source, *, root, environment):
    observed = instrument_haptic(source)
    source_receipt(
        "haptic-negative-child", observed, original_filename="<string>", flags=0, compiled_filename="<string>"
    )
    result = run_native_crash_child(observed, env=environment, cwd=root, timeout=30)
    # Independent raw files from gdb are authoritative even if pytest omits passing output.
    for value, stream in ((result.stdout, sys.stdout), (result.stderr, sys.stderr)):
        # noinspection PyBroadException
        try:
            print(value, file=stream, flush=True)
        # Ordinary output faults are secondary; cancellation still propagates.
        except Exception:
            pass
    return result
