#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Earlier ramp releases cannot acknowledge completion of a later gesture."""

from tests.ui.ramp_observations import RampObservations


def test_repeated_prior_release_cannot_complete_a_new_ramp_generation():
    observations = RampObservations()
    previous, current = object(), object()
    observations.admitted(1, previous)
    observations.released(previous)
    checkpoint = observations.checkpoint(1)
    observations.released(previous)
    assert observations.completed_after(1, checkpoint) is None
    observations.admitted(1, current)
    observations.released(previous)
    assert observations.completed_after(1, checkpoint) is None
    observations.released(current)
    assert observations.completed_after(1, checkpoint) is current


def test_release_before_registry_return_waits_for_exact_admission_and_target():
    observations = RampObservations()
    current, other_target = object(), object()
    checkpoint = observations.checkpoint(1)
    observations.released(current)
    assert observations.completed_after(1, checkpoint) is None
    observations.admitted(2, other_target)
    observations.released(other_target)
    assert observations.completed_after(1, checkpoint) is None
    observations.admitted(1, current)
    assert observations.completed_after(1, checkpoint) is current
