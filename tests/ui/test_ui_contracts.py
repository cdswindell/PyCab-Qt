#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
from dataclasses import FrozenInstanceError

import pytest

from pytrain_ui.contracts import EngineViewState


def test_engine_view_state_is_immutable() -> None:
    state = EngineViewState(scope="ENGINE", tmcc_id=12, road_name="NYC", speed=20)

    assert state.scope == "ENGINE"
    assert state.tmcc_id == 12
    assert state.road_name == "NYC"
    assert state.speed == 20

    with pytest.raises(FrozenInstanceError):
        state.speed = 21  # type: ignore[misc]
