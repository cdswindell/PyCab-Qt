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


def resolve_initial_selection(scope_name: str, tmcc_id: int | None) -> InitialSelection:
    if scope_name not in {"route", "accessory", "switch", "engine", "train"}:
        raise ValueError("Choose Route, Accessory, Switch, Engine, or Train")
    engine_scope = scope_name in {"engine", "train"}
    scope = CommandScope.TRAIN if scope_name == "train" else CommandScope.ENGINE
    address = 0
    if engine_scope and tmcc_id is not None and 1 <= tmcc_id <= 9999:
        state = ComponentStateStore.get_state(scope, tmcc_id, create=False)
        if state is not None and not state.is_deleted:
            address = tmcc_id
    return InitialSelection(scope, address, scope_name.upper(), engine_scope and address == 0)
