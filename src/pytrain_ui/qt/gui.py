#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Buttons-file interface and thread-safe observation of the Qt cab selection."""

from __future__ import annotations

from math import isfinite
from threading import Event, current_thread, main_thread

from pytrain.cli.pytrain import PyTrain
from pytrain.protocol.constants import CommandScope

from ..selection import CabSelection as CabSelection, CabSelectionMonitor, cab_selection
from ..updates import register_runtime_updates


class QtCabGui(CabSelectionMonitor):
    """Register a Qt cab against the current PyTrain runtime from buttons.py.

    Selection callbacks execute on the UI thread and must return promptly. Worker
    threads can instead use wait_for_selection_change(), which retains only the
    latest snapshot and needs no queue or thread when nobody is watching.
    """

    def __init__(
        self,
        *,
        tmcc_id: int | None = None,
        scope: CommandScope = CommandScope.ENGINE,
        width: int | None = None,
        height: int | None = None,
        full_screen: bool | None = None,
        deck: bool | None = None,
        controller_profile: str | None = None,
        row_height: str | None = None,
        initial_scope: str | None = None,
        startup_mode: str | None = None,
        scale_by: float = 1.0,
    ) -> None:
        if not isfinite(scale_by) or scale_by <= 0:
            raise ValueError("The control scale must be finite and positive")
        if scope not in {CommandScope.ENGINE, CommandScope.TRAIN}:
            raise ValueError("Initial cab scope must be ENGINE or TRAIN")
        if tmcc_id is not None and not 1 <= tmcc_id <= 9999:
            raise ValueError("TMCC ID must be between 1 and 9999")
        if any(value is not None and value <= 0 for value in (width, height)):
            raise ValueError("Window dimensions must be positive")
        if row_height is not None and row_height not in ("small", "large"):
            raise ValueError("The row height must be small or large")
        if initial_scope is not None and initial_scope not in {"route", "accessory", "switch", "engine", "train"}:
            raise ValueError("Choose Route, Accessory, Switch, Engine, or Train")
        if startup_mode not in {None, "remember", "roster", "target"}:
            raise ValueError("Choose remember, roster, or a specified ID")
        if startup_mode is not None and initial_scope is None:
            initial_scope = "train" if scope == CommandScope.TRAIN else "engine"
        self._startup_mode = startup_mode
        self._initial_workspace_scope = initial_scope
        self._initial_id = tmcc_id
        self._initial_scope = scope
        self._width = width
        self._height = height
        self._full_screen = full_screen
        self._deck = deck
        self._controller_profile = controller_profile
        self._row_height = row_height
        self._scale_by = scale_by
        super().__init__()
        cab_selection._begin_session()
        self._started = False
        self._close_requested = Event()
        self._runtime = PyTrain.current()
        register_runtime_updates(self._runtime)
        self._runtime.register_startup_gui(self.run, self.close)

    def close(self) -> None:
        """Request event-loop exit from any thread, including before Qt is ready."""
        self._close_requested.set()

    def run(self) -> int:
        """Start the registered presentation on the main thread; reuse PyTrain."""
        if current_thread() is not main_thread():
            raise RuntimeError("QtCabGui must run on the Python main thread")
        with self._condition:
            if self._started:
                raise RuntimeError("The cab has already started")
            self._started = True
        try:
            from pytrain.utils.host_info import is_steam_deck

            from .app import _run

            deck = is_steam_deck() if self._deck is None else self._deck
            if self._close_requested.is_set():
                return 0
            launch_options = {}
            if getattr(self, "_layout_panels", None):
                launch_options = dict(
                    layout_panels=self._layout_panels,
                    launch_id=self._layout_launch_id,
                    track_id=self._layout_track_id,
                    layout_scale_by=self._layout_scale_by,
                    layout_columns=self._layout_columns,
                    layout_show_tabs=self._layout_show_tabs,
                )
            if self._row_height is not None:
                launch_options["row_height"] = self._row_height
            if self._scale_by != 1.0:
                launch_options["cab_scale_by"] = self._scale_by
            if self._initial_workspace_scope is not None:
                launch_options["initial_scope"] = self._initial_workspace_scope
                if self._startup_mode is not None:
                    launch_options["startup_mode"] = self._startup_mode
            return _run(
                self._initial_scope,
                self._initial_id if self._initial_workspace_scope is not None else self._initial_id or 1,
                [],
                deck=deck,
                width=self._width if self._width is not None else (1280 if deck else None),
                height=self._height if self._height is not None else (800 if deck else None),
                controller_profile=self._controller_profile,
                full_screen=self._full_screen,
                explicit_target=self._initial_id is not None,
                interface=self,
                **launch_options,
            )
        finally:
            self._finish_session()
            cab_selection._finish_session()

    @property
    def close_requested(self) -> bool:
        return self._close_requested.is_set()
