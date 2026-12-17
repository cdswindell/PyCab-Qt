#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Version of the imported PyCab-Qt code, independent of core PyTrain."""

from functools import cache
from pathlib import Path


def get_version() -> str:
    """Use live Git metadata in a checkout and embedded build metadata elsewhere."""
    root = Path(__file__).resolve().parents[2]
    if (root / ".git").exists() and (root / "pyproject.toml").is_file():
        return _checkout_version(root)

    from ._version import version

    return version


@cache
def _checkout_version(root: Path) -> str:
    """Resolve a checkout once; imported code keeps its version until restart."""
    from setuptools_scm import get_version as get_git_version

    return get_git_version(root=str(root), version_scheme="only-version", fallback_version="0.1.0")


def get_display_version() -> str:
    """Mark development builds with a plus, keeping the full version internally."""
    release, separator, _ = get_version().partition("+")
    return release + separator
