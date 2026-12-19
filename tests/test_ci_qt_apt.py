#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Qt dependency indexes exclude unrelated runner feeds without weakening APT trust."""

import json
import os
from pathlib import Path
import subprocess
import sys

# Test dependencies are declared separately in tests/requirements.txt.
# noinspection PyPackageRequirements
import pytest

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ("release-checks.yml", "linux-soak.yml", "qt-performance.yml")
STEP = "      - name: Install Qt dependencies using signed Ubuntu sources only\n"
UBUNTU_SOURCES = "/etc/apt/sources.list.d/ubuntu.sources"


def dependency_script(name):
    source = (ROOT / ".github/workflows" / name).read_text()
    assert source.count(STEP) == 1
    section = source.split(STEP, 1)[1]
    assert section.startswith("        shell: bash\n        run: |\n")
    lines = []
    for line in section.split("        run: |\n", 1)[1].splitlines():
        if not line.startswith("          "):
            break
        lines.append(line[10:])
    return "\n".join(lines) + "\n"


# APT option keys intentionally retain their public API spelling.
# noinspection SpellCheckingInspection
def test_all_three_workflows_use_identical_isolated_signed_source_installation():
    scripts = [dependency_script(name) for name in WORKFLOWS]
    assert scripts == [scripts[0]] * 3
    script = scripts[0]
    assert script.count(UBUNTU_SOURCES) == 1
    assert 'test -s "$qt_ubuntu_sources"' in script
    assert "Dir::Etc::sourcelist=$qt_ubuntu_sources" in script
    assert "Dir::Etc::sourceparts=-" in script
    assert "Dir::State::lists=$qt_apt_lists" in script
    assert "allow-unauthenticated" not in script.lower() and "allowinsecure" not in script.lower()
    assert "trusted=yes" not in script.lower() and "||" not in script
    assert "retry" not in script.lower()


# Exact package/tool identifiers are assertions, not prose spellings.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize("failure", ["none", "update", "install", "missing-source"])
def test_actual_apt_shell_preserves_failure_and_uses_only_its_selected_source_and_lists(tmp_path, failure: str):
    source = tmp_path / "ubuntu.sources"
    contents = (
        "Types: deb\nURIs: https://archive.ubuntu.com/ubuntu\nSuites: noble noble-updates\n"
        "Components: main universe\nSigned-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg\n"
    )
    if failure != "missing-source":
        source.write_text(contents)
    log, binaries = tmp_path / "calls.jsonl", tmp_path / "bin"
    binaries.mkdir()
    sudo = binaries / "sudo"
    sudo.write_text(
        f"#!{sys.executable}\n"
        + r"""
import json, os, pathlib, shutil, sys
arguments=sys.argv[1:]
with open(os.environ["QT_APT_TEST_LOG"],"a") as output:
    output.write(json.dumps(arguments)+"\n")
command=arguments[0]
if command=="apt-get":
    stage="update" if arguments[-1]=="update" else "install"
    if os.environ["QT_APT_TEST_FAILURE"]==stage:
        sys.exit(41 if stage=="update" else 42)
elif command=="rm":
    path=pathlib.Path(arguments[-1]).resolve()
    assert str(path).startswith("/private/tmp/pycab-qt-apt.") or str(path).startswith("/tmp/pycab-qt-apt.")
    shutil.rmtree(path)
elif command not in {"chown","chmod"}:
    raise AssertionError("Unexpected privileged command: "+repr(arguments))
"""
    )
    sudo.chmod(0o755)
    script = dependency_script(WORKFLOWS[0]).replace(UBUNTU_SOURCES, str(source))
    result = subprocess.run(
        ["bash", "-c", script],
        env=dict(
            os.environ,
            PATH=str(binaries) + os.pathsep + os.environ["PATH"],
            QT_APT_TEST_LOG=str(log),
            QT_APT_TEST_FAILURE=failure,
        ),
        capture_output=True,
        text=True,
        timeout=10,
    )
    calls = [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []
    if failure == "missing-source":
        assert result.returncode != 0 and not calls
        return
    assert source.read_text() == contents, "The existing Ubuntu Signed-By definition must remain unchanged"
    installs = [arguments for arguments in calls if arguments[0] == "apt-get"]
    assert len(installs) == (1 if failure == "update" else 2)
    lists = None
    for arguments in installs:
        assert arguments[:5] == [
            "apt-get",
            "-o",
            "Dir::Etc::sourcelist=" + str(source),
            "-o",
            "Dir::Etc::sourceparts=-",
        ]
        assert arguments[5] == "-o" and arguments[6].startswith("Dir::State::lists=/tmp/pycab-qt-apt.")
        current_lists = arguments[6].split("=", 1)[1]
        assert lists is None or current_lists == lists
        lists = current_lists
    assert installs[0][7:] == ["update"]
    if failure != "update":
        assert installs[1][7:] == [
            "install",
            "-y",
            "libegl1",
            "libopengl0",
            "libxkbcommon0",
            "libva-drm2",
            "libva-x11-2",
            "libpulse0",
        ]
    assert calls[-1] == ["rm", "-rf", "--", lists]
    assert isinstance(lists, str)
    assert not Path(lists).exists(), "Only this installation's temporary indexes must be retired"
    assert result.returncode == {"none": 0, "update": 41, "install": 42}[failure], result.stdout + result.stderr
