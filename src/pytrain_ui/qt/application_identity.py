"""Program display names without changing the existing Qt settings namespace."""

import logging
import sys

log = logging.getLogger(__name__)


def application_display_name(*, layout=False, standalone_panel=None):
    if layout:
        return "PyControls"
    return {"routes": "PyRoutes", "lcs": "PyLCS"}.get(standalone_panel, "PyCab")


def prepare_application_identity(name):
    """Name desktop processes before Qt startup; failure is nonfatal."""
    if sys.platform not in {"darwin", "win32"}:
        return
    try:
        from setproctitle import setproctitle

        setproctitle(name)
    except (ImportError, OSError, RuntimeError):
        log.warning("Unable to set the desktop application name to %s", name, exc_info=True)
