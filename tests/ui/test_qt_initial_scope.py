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
valid = (scope_name, address) in {("engine", 1), ("train", 41)}
def factory(argv):
    app = QGuiApplication(argv)
    def checks():
        try:
            window = next(w for w in app.allWindows() if w.isVisible())
            workspace = window.property("workspace")
            assert window.property("activeScope") == scope_name.upper()
            if scope_name in {"engine", "train"}:
                assert workspace.property("engineCatalogVisible") is not valid
                controller = workspace.property("cabController")
                if valid:
                    wait_until(lambda: controller.tmccId == address)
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
    QTimer.singleShot(400, checks)
    return app
"""
        + DECK_RUN.replace(
            "result = run_deck(CommandScope.ENGINE, 1, [], full_screen=False)",
            "result = _run(CommandScope.ENGINE, address, [], initial_scope=scope_name, full_screen=False)",
        ).replace("    stop.assert_called_once_with()", "")
    )
    .replace("pytrain_ui.", "src.pytrain_ui.")
    .replace("src.src.", "src.")
)


@pytest.mark.qt_gui
@pytest.mark.parametrize(
    "scope,address",
    [
        ("route", None),
        ("accessory", None),
        ("switch", None),
        ("engine", None),
        ("train", None),
        ("engine", 1),
        ("train", 41),
        ("engine", 999),
        ("train", 999),
    ],
)
def test_source_cab_opens_the_selected_scope_and_only_existing_targets(scope, address):
    result = run_native_program(SCOPE_CHILD, arguments=(scope, "none" if address is None else str(address)), timeout=20)
    assert result.returncode == 0, result.stdout + result.stderr
