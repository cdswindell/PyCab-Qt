"""Carry row sizing through each PyControls launch interface."""

from unittest.mock import Mock

import pytest

from pytrain_ui.launch_config import LaunchConfig
from pytrain_ui.qt import app, gui
from pytrain_ui.qt.controls_gui import QtControlsGui
from pytrain_ui.qt.pycab import QtCabCli


@pytest.mark.parametrize("row_height", ["small", "large", None])
def test_layout_function_and_buttons_interface_forward_row_size(monkeypatch, row_height):
    run = Mock(return_value=0)
    runtime = Mock()
    monkeypatch.setattr(app, "_run", run)
    monkeypatch.setattr(gui.PyTrain, "current", Mock(return_value=runtime))
    assert app.run_layout(row_height=row_height) == 0
    assert run.call_args.kwargs["row_height"] == row_height
    controls = QtControlsGui(row_height=row_height)
    try:
        assert controls.run() == 0
        assert run.call_args.kwargs.get("row_height") == row_height
        assert run.call_args.kwargs["layout_panels"]
    finally:
        controls.close()


@pytest.mark.parametrize("row_height", ["small", "large"])
def test_generated_controls_launcher_and_buttons_file_record_row_size(row_height):
    config = LaunchConfig(mode="controls", row_height=row_height)
    options = QtCabCli.command_parser().parse_args(config.command()[3:])
    assert options.layout and options.row_height == row_height
    assert f"'row_height': '{row_height}'" in config.buttons_source()


def test_invalid_controls_row_size_does_not_register_a_gui(monkeypatch):
    runtime = Mock()
    monkeypatch.setattr(gui.PyTrain, "current", Mock(return_value=runtime))
    with pytest.raises(ValueError, match="row height"):
        QtControlsGui(row_height="tiny")
    runtime.register_startup_gui.assert_not_called()
