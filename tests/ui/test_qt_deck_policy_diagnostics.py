#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Original elapsed-time Deck policies, separate from causal functional checks."""

import json
from pathlib import Path
from textwrap import indent

import pytest

from tests.ui.native_deck_support import DECK_RUN, DECK_SETUP, run_native_program
from tests.ui.test_qt_deck import SEQUENTIAL_DOUBLE_TAP


POLICIES = json.loads(Path(__file__).with_name("deck_realtime_policy_sources.json").read_text())


@pytest.mark.qt_gui
@pytest.mark.qt_performance
@pytest.mark.parametrize("name", tuple(POLICIES))
def test_original_elapsed_deck_policy(name):
    namespace = {
        "DECK_SETUP": DECK_SETUP,
        "DECK_RUN": DECK_RUN,
        "SEQUENTIAL_DOUBLE_TAP": SEQUENTIAL_DOUBLE_TAP,
        "indent": indent,
    }
    exec(compile(POLICIES[name], "<original elapsed Deck policy>", "exec"), namespace)
    result = run_native_program(namespace[name], timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "TypeError:" not in result.stderr, result.stderr
    assert "ReferenceError:" not in result.stderr, result.stderr
    assert "Binding loop detected" not in result.stderr, result.stderr


@pytest.mark.parametrize("name", tuple(POLICIES))
def test_original_policy_parent_resolves_all_helpers_before_native_launch(monkeypatch, name):
    import hashlib
    from types import SimpleNamespace
    from unittest.mock import Mock

    launch = Mock(return_value=SimpleNamespace(returncode=0, stdout="", stderr=""))
    monkeypatch.setitem(test_original_elapsed_deck_policy.__globals__, "run_native_program", launch)
    test_original_elapsed_deck_policy(name)
    launch.assert_called_once()
    source = launch.call_args.args[0]
    assert isinstance(source, str)
    compile(source, "<original diagnostic regression>", "exec")
    assert launch.call_args.kwargs == {"timeout": 60}
    if name == "DECK_CHILD":
        assert hashlib.sha256(source.encode()).hexdigest() == (
            "22288766ed75cfc26b57e22a7d75b0e72fb6f44236c8bc7be446e1ec49d9d151"
        )
