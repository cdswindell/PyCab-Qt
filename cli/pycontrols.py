#!/usr/bin/env python3
#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
import os
import sys

if __name__ == "__main__":
    if __package__ is None:
        # Module startup makes the checkout root importable without patching sys.path.
        # Invoke this source launcher from the repository root.
        os.execv(sys.executable, [sys.executable, "-m", "cli.pycontrols", *sys.argv[1:]])

    from src.pytrain_ui.qt.pycontrols import main

    raise SystemExit(main())
