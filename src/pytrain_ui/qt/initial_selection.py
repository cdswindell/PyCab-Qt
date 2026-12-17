#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Resolve an explicit startup choice against the synchronized roster without creating records."""

from dataclasses import dataclass

from pytrain.db.component_state_store import ComponentStateStore
from pytrain.protocol.constants import CommandScope


@dataclass(frozen=True)
class InitialSelection:
    scope: CommandScope
    tmcc_id: int
    workspace_scope: str
    show_catalog: bool


def resolve_initial_selection(scope_name: str, tmcc_id: int | None, startup_mode: str = "target") -> InitialSelection:
    if scope_name not in {"route", "accessory", "switch", "engine", "train"}:
        raise ValueError("Choose Route, Accessory, Switch, Engine, or Train")
    if startup_mode not in {"remember", "roster", "target"}:
        raise ValueError("Choose remember, roster, or a specified ID")
    engine_scope = scope_name in {"engine", "train"}
    scope = CommandScope.TRAIN if scope_name == "train" else CommandScope.ENGINE
    address = 0
    if engine_scope and startup_mode == "remember":
        from .session import restore_cab_target

        tmcc_id = restore_cab_target(scope)
    elif startup_mode == "roster":
        tmcc_id = None
    if engine_scope and tmcc_id is not None and 1 <= tmcc_id <= 9999:
        state = ComponentStateStore.get_state(scope, tmcc_id, create=False)
        if state is not None and not state.is_deleted:
            address = tmcc_id
    return InitialSelection(scope, address, scope_name.upper(), engine_scope and address == 0)
