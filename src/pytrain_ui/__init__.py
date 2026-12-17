#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Toolkit-independent presentation package for PyTrain.

The UI package depends on :mod:`pytrain`; core PyTrain code must not depend on
this package. Concrete GUI implementations live in subpackages such as
:mod:`pytrain_ui.qt`.
"""

# Source launchers import src.pytrain_ui. Make the same public import available
# to buttons.py without modifying sys.path or requiring an editable installation.
import importlib
import sys

if __name__ == "src.pytrain_ui":
    public_package = sys.modules.setdefault("pytrain_ui", sys.modules[__name__])
    if public_package is not sys.modules[__name__]:
        sys.modules[__name__ + ".selection"] = importlib.import_module("pytrain_ui.selection")

from .selection import CabSelection, CabSelectionMonitor, cab_selection

from .version import get_version

from .contracts import CabCommandPort, CabStatePort, EngineViewState, StateListener
from .profiles import EngineControlProfile, resolve_engine_control_profile

sys.modules.setdefault("pytrain_ui.selection", sys.modules[CabSelectionMonitor.__module__])

__all__ = [
    "CabCommandPort",
    "CabSelection",
    "CabSelectionMonitor",
    "cab_selection",
    "CabStatePort",
    "EngineControlProfile",
    "EngineViewState",
    "StateListener",
    "get_version",
    "resolve_engine_control_profile",
]
