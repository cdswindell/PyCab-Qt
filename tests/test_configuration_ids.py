#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Configuration IDs obey scope limits before a launcher or touch draft is accepted."""

from dataclasses import replace

import pytest

from pytrain_ui.launch_config import LaunchConfig
from pytrain_ui.qt import configure_cli
from pytrain_ui.qt.configuration_input import validate_entry


SCOPE_LIMITS = (("engine", 9999), ("train", 9999), ("switch", 99), ("route", 99), ("accessory", 99))


@pytest.mark.parametrize("scope,maximum", SCOPE_LIMITS)
@pytest.mark.parametrize("edge", ["minimum", "maximum"])
def test_profile_and_touch_entry_accept_scope_boundaries(scope, maximum, edge):
    address = 1 if edge == "minimum" else maximum
    config = LaunchConfig(initial_scope=scope, tmcc_id=address, installation="package")
    config.validate()
    validate_entry("tmcc_id", str(address), scope=scope)


@pytest.mark.parametrize("scope,maximum", SCOPE_LIMITS)
@pytest.mark.parametrize("edge", ["zero", "negative", "above-maximum"])
def test_profile_touch_entry_and_cli_reject_ids_outside_scope_limits(scope, maximum, edge):
    address = {"zero": 0, "negative": -1, "above-maximum": maximum + 1}[edge]
    config = LaunchConfig(initial_scope=scope, tmcc_id=address, installation="package")
    with pytest.raises(ValueError, match=f"between 1 and {maximum}"):
        config.validate()
    with pytest.raises(ValueError, match=f"1–{maximum}"):
        validate_entry("tmcc_id", str(address), scope=scope)
    with pytest.raises(ValueError, match=f"between 1 and {maximum}"):
        configure_cli.configuration(LaunchConfig(installation="package"), {"initial_scope": scope, "tmcc_id": address})


@pytest.mark.parametrize("scope,maximum", SCOPE_LIMITS)
@pytest.mark.parametrize("value", [True, 1.5, "37"])
def test_profile_ids_require_whole_numbers_instead_of_coercing_bad_saved_values(scope, maximum, value):
    config = replace(LaunchConfig(initial_scope=scope, installation="package"), tmcc_id=value)
    with pytest.raises(ValueError, match=f"whole number between 1 and {maximum}"):
        config.validate()


@pytest.mark.parametrize("scope", ["engine", "train"])
@pytest.mark.parametrize("address", [1, 9999])
def test_cli_preserves_valid_engine_and_train_targets(scope, address):
    config = configure_cli.configuration(
        LaunchConfig(installation="package"), {"initial_scope": scope, "tmcc_id": address}
    )
    assert config.tmcc_id == address and config.startup_behavior == "target"
    assert str(address) in config.command()


@pytest.mark.parametrize("scope", ["switch", "route", "accessory"])
def test_switching_scope_discards_an_inherited_engine_id_before_applying_new_limits(scope):
    saved = LaunchConfig(initial_scope="engine", tmcc_id=9999, startup_mode="target", installation="package")
    config = configure_cli.configuration(saved, {"initial_scope": scope})
    assert config.tmcc_id is None and config.startup_behavior == "roster"


@pytest.mark.parametrize("address", [1, 99])
def test_track_accessory_id_accepts_both_boundaries(address):
    LaunchConfig(track_id=address, installation="package").validate()
    validate_entry("track_id", str(address))


@pytest.mark.parametrize("address", [0, 100, 1.5, True])
def test_track_accessory_id_rejects_invalid_values(address):
    config = replace(LaunchConfig(installation="package"), track_id=address)
    with pytest.raises(ValueError, match="between 1 and 99"):
        config.validate()
