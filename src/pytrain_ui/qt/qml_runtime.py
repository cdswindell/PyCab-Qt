#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Compatibility settings applied before constructing a QML engine."""

import os
import sys


def configure_qml_memory() -> None:
    """Avoid observed Qt 6.12 incremental-GC lifetime warnings on Linux and macOS."""
    if sys.platform not in {"linux", "darwin"}:
        return
    from PySide6.QtCore import qVersion

    if qVersion().startswith("6.12.") and not os.environ.get("QV4_GC_TIMELIMIT"):
        # Loader creation exposed reclaimed QML member storage on Linux and
        # macOS. Extend the same compatibility workaround, not an upstream fix.
        # The supported setting retains garbage collection with full cycles.
        # Honor explicit user tuning.
        os.environ["QV4_GC_TIMELIMIT"] = "0"
