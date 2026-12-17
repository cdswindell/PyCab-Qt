#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Native source launches honor explicit rosters and validate engine/train startup IDs."""

import pytest

from tests.ui.native_deck_support import DECK_RUN, DECK_SETUP, run_native_program


# The embedded scenario uses the existing Qt and PyTrain API spellings.
# noinspection SpellCheckingInspection
SCOPE_CHILD = (
    (
        DECK_SETUP
        + r"""
from src.pytrain_ui.qt.app import _run
scope_name = sys.argv[1]
address = None if sys.argv[2] == "none" else int(sys.argv[2])
startup_mode = sys.argv[3]
expected_id = address if (scope_name, address) in {("engine", 1), ("train", 41)} else None
if startup_mode == "remember":
    QGuiApplication.setOrganizationName("PyTrain")
    QGuiApplication.setApplicationName("PyTrain")
    from src.pytrain_ui.qt.session import save_cab_target
    expected_id = 41 if scope_name == "train" else 1
    save_cab_target(CommandScope.TRAIN if scope_name == "train" else CommandScope.ENGINE, expected_id)
elif startup_mode == "roster":
    expected_id = None
valid = expected_id is not None
def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            window = native_window(app, 'cab')
            workspace = window.property("workspace")
            assert window.property("activeScope") == scope_name.upper()
            if scope_name in {"engine", "train"}:
                assert workspace.property("engineCatalogVisible") is not valid
                controller = workspace.property("cabController")
                if valid:
                    wait_until(lambda: controller.tmccId == expected_id)
                    assert controller.scope == scope_name.upper()
                else:
                    assert controller.tmccId == 0
            assert ComponentStateStore.get_state(CommandScope.ENGINE, 999, create=False) is None
            assert ComponentStateStore.get_state(CommandScope.TRAIN, 999, create=False) is None
            assert ComponentStateStore.get_state(CommandScope.ENGINE, 0, create=False) is None
        except BaseException:
            traceback.print_exc()
            failures.append(True)
        finally:
            app.quit()
    when_native_ready(app, checks,
                      window_query=lambda: native_window(app, 'cab'),
                      on_failure=failures.append)
    return app
"""
        + DECK_RUN.replace(
            "result = run_deck(CommandScope.ENGINE, 1, [], full_screen=False)",
            "result = _run(CommandScope.ENGINE, address, [], initial_scope=scope_name, startup_mode=startup_mode, full_screen=False)",
        )
        .replace("    stop.assert_called_once_with()", "")
        .replace(
            # Exercise real single-cab restoration instead of the Deck harness's stub.
            'patch("pytrain_ui.qt.session.restore_engine", return_value=None)',
            'patch("pytrain_ui.qt.session.restore_deck_pane", return_value=None)',
        )
    )
    .replace("pytrain_ui.", "src.pytrain_ui.")
    .replace("src.src.", "src.")
)


@pytest.mark.qt_gui
@pytest.mark.parametrize(
    "scope,address,startup_mode",
    [
        ("route", None, "target"),
        ("accessory", None, "target"),
        ("switch", None, "target"),
        ("engine", None, "target"),
        ("train", None, "target"),
        ("engine", 1, "target"),
        ("train", 41, "target"),
        ("engine", 999, "target"),
        ("train", 999, "target"),
        ("engine", 999, "remember"),
        ("train", 999, "remember"),
        ("engine", 1, "roster"),
        ("train", 41, "roster"),
    ],
)
def test_source_cab_opens_the_selected_scope_and_only_existing_targets(scope, address, startup_mode):
    result = run_native_program(
        SCOPE_CHILD, arguments=(scope, "none" if address is None else str(address), startup_mode), timeout=20
    )
    assert result.returncode == 0, result.stdout + result.stderr
