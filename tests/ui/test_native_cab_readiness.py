#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Actual cache/application boundaries for the selected native Cab publication."""

import ast
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from pytrain.protocol.constants import CommandScope
from pytrain_ui.contracts import EngineViewState
from pytrain_ui.qt.cab_controller import CabController
from pytrain_ui.qt.cab_snapshot import CabFrame, CabStateCache, CachedCabStateAdapter
from tests.ui.native_cab_readiness import current_cab_frame
from tests.ui.test_qt_deck import DISABLED_THROTTLE_CHILD


# This source-bound fixture delegates to the actual production private callback.
# noinspection PyProtectedMember
@pytest.fixture
def published_cab():
    state = SimpleNamespace(scope=CommandScope.ENGINE, tmcc_id=8, is_deleted=False, speed=0, ramp=None)
    view_data = EngineViewState(scope="ENGINE", tmcc_id=8, road_name="Current")
    record = object()
    frame = CabFrame(state, view_data, record)
    cache = SimpleNamespace(
        snapshot=SimpleNamespace(targets=[], frames={(CommandScope.ENGINE, 8): frame}),
        changed=SimpleNamespace(emit=Mock()),
        _schedule_expiry=Mock(),
    )
    cache.get = lambda scope, address: CabStateCache.get(cache, scope, address)
    cab = SimpleNamespace(
        scope="ENGINE",
        tmccId=8,
        _pending_target=None,
        _closed=False,
        presentation_cache=cache,
        _cab_cache=cache,
        _state_port=CachedCabStateAdapter(frame),
        _snapshot=view_data,
        _target_generation=1,
        _reload_roster=Mock(),
        _controller_throttle_preview_timer=SimpleNamespace(isActive=lambda: False),
        _notify_state_changed=Mock(),
    )
    cab._on_state = lambda generation, data: CabController._on_state(cab, generation, data)
    workspace = Mock()
    view = Mock()
    view.property.return_value = cab
    workspace.findChild.return_value = view
    pane = SimpleNamespace(workspace=workspace, cab=cab)
    return pane, workspace, cache, frame, view


def test_equal_noop_recapture_is_valid_without_a_new_controller_notification(published_cab):
    pane, workspace, cache, frame, _view = published_cab
    fresh = CabFrame(
        SimpleNamespace(**vars(frame.state)),
        EngineViewState(scope="ENGINE", tmcc_id=8, road_name="Current"),
        frame.live,
    )
    assert fresh == frame and fresh is not frame
    CabStateCache._apply(cache, SimpleNamespace(targets=[], frames={(CommandScope.ENGINE, 8): fresh}))
    cache.changed.emit.assert_not_called()
    assert pane.cab._state_port.frame is frame
    assert current_cab_frame(pane, workspace, "ENGINE", 8) is fresh


def test_changed_cache_cannot_admit_before_actual_controller_apply(published_cab):
    pane, workspace, cache, frame, _view = published_cab
    fresh = CabFrame(
        SimpleNamespace(**vars(frame.state)),
        EngineViewState(scope="ENGINE", tmcc_id=8, road_name="Changed"),
        frame.live,
    )
    CabStateCache._apply(cache, SimpleNamespace(targets=[], frames={(CommandScope.ENGINE, 8): fresh}))
    cache.changed.emit.assert_called_once()
    assert current_cab_frame(pane, workspace, "ENGINE", 8) is None
    CabController._apply_cab_cache(pane.cab)
    assert current_cab_frame(pane, workspace, "ENGINE", 8) is fresh


@pytest.mark.parametrize("fault", ["workspace", "pending", "scope", "id", "view_owner", "deleted", "missing_frame"])
def test_selected_cab_publication_rejects_wrong_or_incomplete_owner(published_cab, fault):
    pane, workspace, cache, frame, view = published_cab
    if fault == "workspace":
        pane.workspace = Mock()
    elif fault == "pending":
        pane.cab._pending_target = (CommandScope.ENGINE, 8, True)
    elif fault == "scope":
        pane.cab.scope = "TRAIN"
    elif fault == "id":
        pane.cab.tmccId = 9
    elif fault == "view_owner":
        view.property.return_value = object()
    elif fault == "deleted":
        frame.state.is_deleted = True
    else:
        cache.snapshot.frames = {}
    assert current_cab_frame(pane, workspace, "ENGINE", 8) is None


def test_stable_bad_disabled_appearance_reaches_the_original_assertion(published_cab):
    pane, workspace, _cache, _frame, _view = published_cab
    assert current_cab_frame(pane, workspace, "ENGINE", 8) is not None
    source = ast.parse(DISABLED_THROTTLE_CHILD)
    original = next(
        node
        for node in ast.walk(source)
        if isinstance(node, ast.Assert) and ast.unparse(node.test).startswith("not throttle.isEnabled()")
    )
    throttle, thumb = Mock(), Mock()
    throttle.isEnabled.return_value = True
    throttle.property.return_value = 1.0
    thumb.property.return_value = False
    with pytest.raises(AssertionError):
        exec(
            compile(ast.Module(body=[original], type_ignores=[]), "<original throttle appearance assertion>", "exec"),
            {"throttle": throttle, "thumb": thumb},
        )
