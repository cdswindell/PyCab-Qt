"""Compatibility settings applied before constructing a QML engine."""

import os
import sys


def configure_qml_memory() -> None:
    """Avoid Qt 6.12's observed incremental-GC lifetime warnings on Linux."""
    if sys.platform != "linux":
        return
    from PySide6.QtCore import qVersion

    if qVersion().startswith("6.12.") and not os.environ.get("QV4_GC_TIMELIMIT"):
        # Loader creation can access reclaimed QML member storage with the
        # incremental collector. The supported nonincremental mode retains
        # collection while avoiding that failure. Honor explicit user tuning.
        os.environ["QV4_GC_TIMELIMIT"] = "0"
