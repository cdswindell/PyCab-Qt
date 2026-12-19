#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Shared voice support stays optional and uses the tested published release."""

from pathlib import Path
import tomllib

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet


def test_shared_voice_dependency_is_optional_and_pinned():
    root = Path(__file__).resolve().parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text())["project"]
    voice = [Requirement(item) for item in project["optional-dependencies"]["voice"]]
    assert len(voice) == 1
    dependency = voice[0]
    assert dependency.name == "pytrain-mcp"
    assert dependency.specifier == SpecifierSet("==0.9.1")
    assert dependency.extras == {"openai", "local-voice"}
    # PyCab already supplies the platform's PyTrain distribution.
    assert "native" not in dependency.extras
    assert all(Requirement(item).name != "pytrain-mcp" for item in project["dependencies"])
