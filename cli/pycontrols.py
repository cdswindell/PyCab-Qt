#!/usr/bin/env python3
#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
from pathlib import Path
import sys

if __name__ == "__main__":
    # Resolve this checkout before any installed GUI, including when launched by file path.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

    from pytrain_ui.qt.pycontrols import main

    raise SystemExit(main())
