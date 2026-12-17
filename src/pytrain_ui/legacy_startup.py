#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Retire the previous make_gui startup pair without running its shell script."""

from configparser import ConfigParser, Error as ConfigError
from dataclasses import dataclass
from datetime import datetime, timezone
import logging
from pathlib import Path
import shlex
import shutil
from tempfile import NamedTemporaryFile


@dataclass(frozen=True)
class LegacyStartup:
    entry: Path
    launcher: Path
    source: str


def find_legacy_startup(home: Path, directory: Path) -> LegacyStartup | None:
    """Match only the old autostart entry that invokes its existing home script."""
    launcher = home / "launch_pytrain.bash"
    entry = directory / "pytrain.desktop"
    if entry.is_symlink() or launcher.is_symlink() or not entry.is_file() or not launcher.is_file():
        return None
    try:
        source = entry.read_text(encoding="utf-8")
        if sum(line.strip() == "[Desktop Entry]" for line in source.splitlines()) != 1:
            return None
        parser = ConfigParser(interpolation=None, delimiters=("=",))
        parser.optionxform = str
        parser.read_string(source)
        if parser.defaults() or not parser.has_section("Desktop Entry"):
            return None
        settings = parser["Desktop Entry"]
        if settings.get("Type") != "Application" or settings.get("Hidden", "false").lower() == "true":
            return None
        command = shlex.split(settings.get("Exec", ""))
        if len(command) == 2 and command[0] in {"/bin/sh", "/bin/bash", "sh", "bash"}:
            command = command[1:]
        if len(command) != 1 or not Path(command[0]).is_absolute() or Path(command[0]).resolve() != launcher.resolve():
            return None
        return LegacyStartup(entry, launcher, source)
    except (OSError, UnicodeError, ConfigError, ValueError) as exc:
        logging.getLogger(__name__).warning("Could not inspect legacy startup %s; left unchanged: %s", entry, exc)
        return None


def disable_legacy_startup(home: Path, directory: Path) -> Path | None:
    """Back up and disable the matching desktop entry after the new install succeeds."""
    legacy = find_legacy_startup(home, directory)
    if legacy is None:
        return None
    lines = legacy.source.splitlines(keepends=True)
    start = next(index for index, line in enumerate(lines) if line.strip() == "[Desktop Entry]")
    end = next((index for index in range(start + 1, len(lines)) if lines[index].strip().startswith("[")), len(lines))
    lines[start] = lines[start].rstrip("\r\n") + "\n"
    for index in range(start + 1, end):
        if lines[index].partition("=")[0].strip() == "Hidden":
            lines[index] = "Hidden=true\n"
            break
    else:
        lines.insert(start + 1, "Hidden=true\n")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    backup = legacy.entry.with_name(legacy.entry.name + ".bak." + stamp)
    with NamedTemporaryFile("w", encoding="utf-8", dir=directory, prefix=".pycab-legacy-", delete=False) as stream:
        temporary = Path(stream.name)
        stream.write("".join(lines))
    try:
        temporary.chmod(legacy.entry.stat().st_mode & 0o777)
        if legacy.entry.read_text(encoding="utf-8") != legacy.source:
            raise ValueError(f"Legacy startup changed during installation; left unchanged: {legacy.entry}")
        shutil.copy2(legacy.entry, backup)
        temporary.replace(legacy.entry)
    finally:
        temporary.unlink(missing_ok=True)
    return backup
