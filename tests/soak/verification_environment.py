#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Bind soak dependencies to the actual successful full-run Python environment."""

import argparse
from importlib import metadata
import json
import os
from pathlib import Path
import re
import sys

from packaging.version import Version

EXCLUDED = {"pip", "pycab-qt-nogpio"}
RECEIPT = "QT_FULL_ENVIRONMENT "


def require(condition, message):
    if not condition:
        raise ValueError(message)


def installed_pins():
    return {
        re.sub(r"[-_.]+", "-", distribution.metadata["Name"]).lower(): distribution.version
        for distribution in metadata.distributions()
        if re.sub(r"[-_.]+", "-", distribution.metadata["Name"]).lower() not in EXCLUDED
    }


def verified_environment(serialized, source_sha, python_version):
    value = json.loads(serialized)
    require(type(value) is dict and set(value) == {"source_sha", "python", "pins"}, "Invalid full-run receipt schema")
    require(re.fullmatch("[0-9a-f]{40}", source_sha), "Invalid source identity")
    require(
        value["source_sha"] == source_sha and value["python"] == python_version,
        "The full-run source and Python runtime must match this soak",
    )
    pins = value["pins"]
    require(type(pins) is dict and pins.get("pyside6") == "6.12.1", "The verified Qt baseline must be6.12.1")
    require(not EXCLUDED.intersection(pins), "Only dependency pins belong in the receipt")
    for name, version in pins.items():
        require(type(name) is str and re.fullmatch("[a-z0-9]+(?:-[a-z0-9]+)*", name), "Invalid package name")
        require(type(version) is str and re.fullmatch("[A-Za-z0-9][A-Za-z0-9.!+_-]*", version), "Invalid version pin")
        Version(version)
    return value


def write_requirements(serialized, source_sha, python_version, destination):
    value = verified_environment(serialized, source_sha, python_version)
    Path(destination).write_text("".join(f"{name}=={version}\n" for name, version in sorted(value["pins"].items())))


def check_installed(serialized, source_sha, python_version, pins):
    value = verified_environment(serialized, source_sha, python_version)
    require(pins == value["pins"], "Installed dependencies differ from the successful full-run environment")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("emit", "write", "check"))
    parser.add_argument("--source-sha", required=True)
    parser.add_argument("--output")
    arguments = parser.parse_args()
    if arguments.action == "emit":
        require(re.fullmatch("[0-9a-f]{40}", arguments.source_sha), "Invalid source identity")
        print(
            RECEIPT
            + json.dumps(
                {"source_sha": arguments.source_sha, "python": sys.version, "pins": installed_pins()}, sort_keys=True
            )
        )
    elif arguments.action == "write":
        require(arguments.output, "A selected requirements file is required")
        write_requirements(os.environ["QT_VERIFIED_ENVIRONMENT"], arguments.source_sha, sys.version, arguments.output)
    else:
        check_installed(os.environ["QT_VERIFIED_ENVIRONMENT"], arguments.source_sha, sys.version, installed_pins())


if __name__ == "__main__":
    main()
