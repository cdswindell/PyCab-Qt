#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Standalone Qt LCS module configuration launcher."""

from .standalone import main_for_panel


def main(args: list[str] | None = None) -> int:
    return main_for_panel("lcs", args)


if __name__ == "__main__":
    raise SystemExit(main())
