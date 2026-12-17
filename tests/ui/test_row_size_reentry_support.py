#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""A fixed reentry capture needs witnessed idle frames, not permanent idleness."""

import pytest

from tests.ui.row_size_reentry_support import has_consecutive_idle_samples


@pytest.mark.parametrize(
    ("pending_flags", "expected"),
    [
        pytest.param([False, True, False, False, False, False, False, False], True, id="recorded-linux-failure"),
        pytest.param([False] * 8, True, id="all-idle"),
        pytest.param([True] * 8, False, id="always-pending"),
        pytest.param([False, True] * 4, False, id="alternating-idle"),
        pytest.param([True] * 7 + [False], False, id="isolated-terminal-idle"),
        pytest.param([True, True, True, False, True, True, True, True], False, id="isolated-intermediate-idle"),
        pytest.param([True, False, False, True, True, True, True, True], True, id="later-pending-preserves-witness"),
        pytest.param([], False, id="no-samples"),
        pytest.param([False], False, id="only-one-idle"),
    ],
)
def test_fixed_capture_requires_consecutive_public_idle_samples(pending_flags, expected):
    assert has_consecutive_idle_samples(pending_flags) is expected
