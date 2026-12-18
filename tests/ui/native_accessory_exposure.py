#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Manual exposure of unchanged accessory assertions with diagnostic call receipts."""

import ast
from collections import Counter
import os
import subprocess

# The manual test driver uses the repository's separate test requirements.
# noinspection PyPackageRequirements
import pytest

from tests.ui.native_deck_support import run_native_program

# Reuse the original timeout failure reporter so diagnostics retain its full evidence.
# noinspection PyProtectedMember
from tests.ui.test_qt_accessory_snapshot import OPERATING_CHILD, _fail_child_timeout


RECEIPTS = r"""
import json as _receipt_json
import os as _receipt_os
from time import monotonic as _receipt_clock
from PySide6.QtQml import QQmlApplicationEngine as _ReceiptEngine
_receipt_started = _receipt_clock()
def _receipt(name):
    print("ACCESSORY_CALL_RECEIPT " + _receipt_json.dumps({
        "phase": name, "seconds": _receipt_clock() - _receipt_started,
        "pid": _receipt_os.getpid()}), flush=True)
_receipt("scenario_imports_enter")
_receipt_load = _ReceiptEngine.load
def _observed_load(engine, *arguments, **keywords):
    _receipt("qml_load_enter")
    try:
        return _receipt_load(engine, *arguments, **keywords)
    finally:
        _receipt("qml_load_return")
"""

EXECUTOR = r"""
    app.aboutToQuit.connect(lambda: _receipt("about_to_quit"))
    _original_exec = app.exec
    def _observed_exec():
        _receipt("main_executor_enter")
        try:
            return _original_exec()
        finally:
            _receipt("main_executor_return")
    app.exec = _observed_exec
    _original_quit = app.quit
    def _observed_quit():
        _receipt("quit_call_enter")
        try:
            return _original_quit()
        finally:
            _receipt("quit_call_return")
    app.quit = _observed_quit
"""


def instrumented_program(source: str) -> str:
    application = "    applications.append(app)\n"
    run = "    result = run_deck(CommandScope.ENGINE, 1, [], full_screen=False)"
    context = 'with patch("PySide6.QtGui.QGuiApplication", side_effect=factory),'
    assert source.count(application) == source.count(run) == source.count(context) == 1
    result = source.replace(application, application + EXECUTOR)
    result = result.replace(context, 'with patch.object(_ReceiptEngine, "load", _observed_load), ' + context[5:])
    result = result.replace(run, run + '\n    _receipt("run_deck_return")')
    result = result.replace(
        'print("ACCESSORY_CHECKS_COMPLETED", flush=True)',
        'print("ACCESSORY_CHECKS_COMPLETED", flush=True)\n            _receipt("assertions_completed")',
    )
    result = RECEIPTS + result
    original = Counter(
        ast.dump(node, include_attributes=False) for node in ast.walk(ast.parse(source)) if isinstance(node, ast.Assert)
    )
    observed = Counter(
        ast.dump(node, include_attributes=False) for node in ast.walk(ast.parse(result)) if isinstance(node, ast.Assert)
    )
    assert not original - observed, "Diagnostic call receipts must preserve every original assertion"
    return result


@pytest.mark.qt_gui
@pytest.mark.parametrize("attempt", range(int(os.environ.get("PYCAB_ACCESSORY_EXPOSURES", "40"))))
# TemporaryDirectory in run_native_program never suppresses a child exception.
# noinspection PyInconsistentReturns
def test_accessory_call_sequence_exposure(attempt: int):
    print(f"ACCESSORY_EXPOSURE {attempt}", flush=True)
    try:
        result = run_native_program(instrumented_program(OPERATING_CHILD), timeout=20, periodic_tracebacks=True)
    except subprocess.TimeoutExpired as error:
        return _fail_child_timeout(error)
    print(result.stdout, end="", flush=True)
    print(result.stderr, end="", flush=True)
    assert result.returncode == 0, result.stdout + result.stderr
