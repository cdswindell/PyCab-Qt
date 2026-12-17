#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Home launchers supply recoverable defaults without executing their contents."""

from dataclasses import replace
import json
import sys

import pytest

from pytrain_ui.launch_config import LaunchConfig, install, paths, preview
from pytrain_ui.launcher_defaults import load_gui_defaults


@pytest.fixture
def launcher_area(tmp_path, monkeypatch):
    home = tmp_path / "home"
    work = tmp_path / "runtime with spaces"
    home.mkdir()
    work.mkdir()
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(home / ".local/share"))
    return home, work


@pytest.mark.parametrize("mode", ["cab", "controls"])
def test_generated_launcher_restores_configuration_and_startup_entries(launcher_area, mode, tmp_path):
    home, work = launcher_area
    config = LaunchConfig(
        mode=mode,
        working_directory=str(work),
        connection="base",
        address="192.0.2.8",
        ser2=True,
        port="/dev/custom",
        baudrate=19200,
        initial_scope="train",
        startup_mode="roster",
        width=1024,
        height=600,
        windowed=True,
        full_screen=False,
        scale=1.25,
        row_height="large",
        panels=("power,routes", "accessories,switches"),
        first_screen="power",
        columns=3,
        launch_id=45,
        track_id=18,
        echo=True,
        debug=True,
        display_fallback=":9",
        environment=(("LITERAL", "$(touch never-run)"),),
    )
    locations = install(config, desktop=True, autostart=True, home=home)
    loaded = load_gui_defaults(tmp_path, home)
    assert loaded.launcher == locations["launcher"]
    assert loaded.desktop is True and loaded.autostart is True
    assert loaded.warnings == ()
    restored = loaded.config
    # Literal field names must match the LaunchConfig API exactly.
    # noinspection SpellCheckingInspection
    for field in (
        "mode",
        "working_directory",
        "interpreter",
        "connection",
        "address",
        "ser2",
        "port",
        "baudrate",
        "width",
        "height",
        "windowed",
        "full_screen",
        "scale",
        "row_height",
        "panels",
        "first_screen",
        "columns",
        "launch_id",
        "track_id",
        "echo",
        "debug",
        "display_fallback",
        "environment",
    ):
        assert getattr(restored, field) == getattr(config, field), field
    assert restored.command() == config.command()


def test_home_file_overrides_stale_profile_and_recovers_after_bad_values(launcher_area):
    home, work = launcher_area
    locations = paths(home, work)
    locations["config"].write_text(json.dumps({"launch": {"echo": True, "debug": True, "tmcc_id": 12}}))
    locations["launcher"].write_text(
        f'cd -- "{work}" || exit 1\n'
        f'exec "{sys.executable}" -m pytrain_ui.qt.pycab 81 -scope train '
        '-width nope -height 540 -scale-by nan -row-height large -unknown 222 "$@"\n'
    )
    loaded = load_gui_defaults(work, home)
    assert loaded.config.tmcc_id == 81
    assert loaded.config.initial_scope == "train" and loaded.config.startup_behavior == "target"
    assert loaded.config.height == 540 and loaded.config.width is None
    assert loaded.config.scale == 1 and loaded.config.row_height == "large"
    assert loaded.config.echo is False and loaded.config.debug is False
    assert len(loaded.warnings) == 3


def test_bad_quoting_retains_preceding_complete_arguments(launcher_area):
    home, work = launcher_area
    paths(home, work)["launcher"].write_text(
        f'exec "{sys.executable}" -m pytrain_ui.qt.pycab -echo -row-height large -width "unfinished\n'
    )
    loaded = load_gui_defaults(work, home)
    assert loaded.config.echo and loaded.config.row_height == "large"
    assert loaded.config.width is None
    assert any("quotation" in note for note in loaded.warnings)
    assert any("missing value" in note for note in loaded.warnings)


def test_shell_statements_and_literal_substitutions_are_never_executed(launcher_area):
    home, work = launcher_area
    marker = work / "must-not-exist"
    literal = f"$(touch {marker})"
    config = LaunchConfig(working_directory=str(work), environment=(("LITERAL", literal),))
    source = preview(config, home)
    paths(home, work)["launcher"].write_text(f'touch "{marker}"\n' + source)
    loaded = load_gui_defaults(work, home)
    assert not marker.exists()
    assert loaded.config.environment == (("LITERAL", literal),)
    assert any("not evaluated" in warning for warning in loaded.warnings)


@pytest.mark.parametrize("contents", [b"\xff", b"#!/bin/sh\n# no command\n", b"cd\nexec python3 -m unrelated\n"])
def test_unreadable_or_unrecognized_file_returns_defaults_and_explanation(launcher_area, contents):
    home, work = launcher_area
    paths(home, work)["launcher"].write_bytes(contents)
    loaded = load_gui_defaults(work, home)
    assert loaded.config.directory == work
    assert loaded.config.interpreter == sys.executable
    assert loaded.warnings


def test_missing_launcher_keeps_existing_profile_behavior(launcher_area):
    home, work = launcher_area
    paths(home, work)["config"].write_text(json.dumps({"launch": {"row_height": "large"}}))
    loaded = load_gui_defaults(work, home)
    assert loaded.launcher is None and loaded.warnings == ()
    assert loaded.config.row_height == "large"
    assert loaded.desktop is None and loaded.autostart is None


def test_script_edit_removes_stale_flags_and_environment_from_saved_profile(launcher_area):
    home, work = launcher_area
    config = LaunchConfig(working_directory=str(work), echo=True, debug=True, environment=(("OLD", "value"),))
    locations = install(config, home=home)
    locations["launcher"].write_text(preview(replace(config, echo=False, debug=False, environment=()), home))
    loaded = load_gui_defaults(work, home)
    assert loaded.config.echo is False and loaded.config.debug is False
    assert loaded.config.environment == ()


def test_selected_interpreter_and_continued_command_are_restored(launcher_area):
    home, work = launcher_area
    python = home / "python-selected"
    python.symlink_to(sys.executable)
    source = f'exec "{python}" -m src.pytrain_ui.qt.pycab -echo ' + chr(92) + chr(10)
    source += '-row-height large -scale-by 1.5 "$@"\n'
    paths(home, work)["launcher"].write_text(source)
    loaded = load_gui_defaults(work, home)
    assert loaded.config.interpreter == str(python)
    assert loaded.config.echo and loaded.config.row_height == "large"
    assert loaded.config.scale == 1.5
    assert not loaded.warnings


def test_malformed_path_cannot_stop_loading_other_settings(launcher_area):
    home, work = launcher_area
    paths(home, work)["launcher"].write_text(
        'cd "bad' + chr(0) + 'path"\n' + f'exec "{sys.executable}" -m pytrain_ui.qt.pycab -echo\n'
    )
    loaded = load_gui_defaults(work, home)
    assert loaded.config.directory == work
    assert loaded.warnings
