#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Single-screen and widescreen layout launcher using the PyTrain lifecycle."""

import sys
from .pycab import QtCabCli, main as cab_main


def main(args: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if args is None else args
    # Validate against PyControls help/options before the shared runtime launcher.
    parser = QtCabCli.command_parser(controls=True)
    if any(value.split("=", 1)[0] in {"-row-height", "--row-height"} for value in arguments):
        parser.error("PyControls uses compact rows; use -scale-by for sizing")
    parser.parse_args(["-layout", *arguments])
    return cab_main(["-layout", *arguments])


if __name__ == "__main__":
    raise SystemExit(main())
