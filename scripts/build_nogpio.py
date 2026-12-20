#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Build the no-GPIO GUI variant without changing the working checkout."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from setuptools_scm import get_version


def main():
    root = Path(__file__).resolve().parents[1]
    version = get_version(root=str(root), version_scheme="only-version", fallback_version="0.1.0")
    destination = Path(os.environ.get("PYCAB_BUILD_OUTDIR", root / "dist-nogpio")).resolve()
    env = dict(os.environ, SETUPTOOLS_SCM_PRETEND_VERSION=version)
    with TemporaryDirectory(prefix="pycab-nogpio-") as temporary:
        staged = Path(temporary)
        for name in ("src", "LICENSE", "README.md", "pyproject.toml", "setup.py", "MANIFEST.in", "scripts"):
            source = root / name
            if source.is_dir():
                shutil.copytree(
                    source, staged / name, ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.egg-info")
                )
            else:
                shutil.copy2(source, staged / name)
        project = staged / "pyproject.toml"
        text = project.read_text().replace('name = "pycab-qt"', 'name = "pycab-qt-nogpio"')
        text = text.replace('"pytrain-ogr >=', '"pytrain-ogr-nogpio >=')
        project.write_text(text)
        subprocess.run(
            [sys.executable, "-m", "build", "--outdir", str(destination), *sys.argv[1:]],
            cwd=staged,
            env=env,
            check=True,
        )


if __name__ == "__main__":
    main()
