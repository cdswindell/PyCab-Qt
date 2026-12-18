"""Native two-pane routing for physical Deck volume-key impulses."""

from pathlib import Path

# pytest is declared in tests/requirements.txt, outside the runtime dependencies.
# noinspection PyPackageRequirements
import pytest

from tests.ui.native_deck_support import run_native_program

# Keep real Qt and QML in a separate process; only hardware and transport are mocked.
# noinspection SpellCheckingInspection
NATIVE_VOLUME_CHILD = r"""
from unittest.mock import patch
from pytrain_ui.controls.steam_deck_input import DeckAction
from tests.ui.native_deck_support import populate_deck_store, run_deck_checks
from tests.ui.native_cab_readiness import observe_selected_cab

store = populate_deck_store()

def checks(app, window, deck):
    deck._timer.stop()
    for pane, scope, address in ((deck.left, "ENGINE", 1), (deck.right, "TRAIN", 41)):
        assert pane.cab.selectAddress(scope, address)
        pane.evaluate('window.changeScope("' + scope + '", false); window.engineCatalogVisible = false')
        observe_selected_cab(window, pane, scope, address,
            lambda pane=pane: [pane.workspace])
    with patch.object(deck.left, "on_engine_command") as left_send, \
         patch.object(deck.right, "on_engine_command") as right_send:
        deck.focusPane("left")
        deck._router.handle(DeckAction("volume_up", "focused", 1.0, "pressed", native_key=115))
        left_send.assert_called_once_with("VOLUME_UP")
        right_send.assert_not_called()
        deck.focusPane("right")
        deck._router.handle(DeckAction("volume_down", "focused", 1.0, "pressed", native_key=114))
        right_send.assert_called_once_with("VOLUME_DOWN")
        deck.showControls()
        deck._router.handle(DeckAction("volume_up", "focused", 1.0, "pressed", native_key=115))
        assert right_send.call_count == 1
        deck.closeControls()
        # UI routing must not arm a timer that could outlive a hardware release.
        deck._router.tick(10.0)
        deck._router.tick(11.0)
        assert right_send.call_count == 1
        assert left_send.call_count == 1
    print("NATIVE_VOLUME_FOCUS_OK", flush=True)

run_deck_checks(checks)
"""


@pytest.mark.qt_gui
def test_native_volume_uses_the_actual_focused_engine_and_train_panes():
    root = Path(__file__).resolve().parents[2]
    result = run_native_program(
        NATIVE_VOLUME_CHILD,
        environment={"PYTHONPATH": str(root / "src") + ":" + str(root)},
        timeout=45,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "NATIVE_VOLUME_FOCUS_OK" in result.stdout
