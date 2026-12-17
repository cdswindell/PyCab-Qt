#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""PyTrain buttons loader with an independent Python namespace for callbacks."""

import logging
from pathlib import Path
import runpy

from pytrain.cli.pytrain import ButtonsFileLoader

log = logging.getLogger(__name__)


class CabButtonsFileLoader(ButtonsFileLoader):
    """Reuse PyTrain's loader thread and runtime, retaining script globals.

    Running a script as a module lets its callbacks reference its imports and
    helper functions after loading has finished. No module search path changes
    or second PyTrain instance are needed.
    """

    def run(self) -> None:
        path = Path(self._buttons_file)
        if not path.is_file():
            log.warning('Buttons file "%s" not found, continuing...', path)
            return
        log.info("Loading buttons file: %s...", path)
        try:
            runpy.run_path(str(path), run_name="__pycab_buttons__")
        except Exception:
            log.exception("Problem loading buttons file %s", path)
        else:
            log.info("Buttons registered...")
