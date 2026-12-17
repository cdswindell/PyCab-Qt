#
#  PyCab-Qt: Qt cab and layout controls for Lionel TMCC and Legacy trains.
#
#  Copyright (c) 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#
#  SPDX-FileCopyrightText: 2024-2026 Dave Swindell <pytraininfo.gmail.com>
#  SPDX-License-Identifier: LGPL-3.0-only
#
"""Native GUI update ownership and background local availability checks."""

from importlib import metadata
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.request import Request, urlopen

from packaging.specifiers import SpecifierSet
from packaging.tags import sys_tags
from packaging.utils import InvalidSdistFilename, InvalidWheelFilename, parse_sdist_filename, parse_wheel_filename
from packaging.version import Version

from pytrain import installed_package
from pytrain.utils.flatpak_updates import check_flatpak_update, installed_flatpak_tag
from pytrain.utils.host_info import HostInfo, is_linux
from pytrain.utils.update_policy import self_update_disabled

PACKAGES = ("pycab-qt", "pycab-qt-nogpio")


def source_root() -> Path | None:
    """Find the checkout containing the running GUI, including Git worktrees."""
    root = Path(__file__).resolve().parents[2]
    return root if (root / ".git").exists() and (root / "pyproject.toml").is_file() else None


def installed_gui() -> tuple[str, str]:
    installed = []
    for package in PACKAGES:
        try:
            installed.append((package, metadata.version(package)))
        except metadata.PackageNotFoundError:
            continue
    if len(installed) != 1:
        raise RuntimeError("Install exactly one PyCab-Qt package variant before updating")
    return installed[0]


def update_native_gui() -> str:
    """Update this GUI's source or installed distribution, failing before restart."""
    root = source_root()
    if root is not None:
        subprocess.run(["git", "-C", str(root), "pull", "--ff-only"], check=True)
        package = installed_package()
        if package is None:
            package = "pytrain-ogr" if is_linux() and HostInfo().is_pi else "pytrain-ogr-nogpio"
        requirements = "requirements-nogpio.txt" if package == "pytrain-ogr-nogpio" else "requirements.txt"
        subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(root / requirements)], cwd=root, check=True)
        return "Updated PyCab-Qt source and its required dependencies"
    package, _ = installed_gui()
    core_package = "pytrain-ogr-nogpio" if package == "pycab-qt-nogpio" else "pytrain-ogr"
    # Request PyTrain explicitly so pip upgrades an already satisfied dependency too.
    subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", package, core_package], check=True)
    return f"Updated {package} and its required dependencies"


def check_source_update(root: Path) -> str:
    """Fetch upstream metadata without changing checkout files or installing code."""

    def git(*args: str) -> str:
        return subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            check=True,
            timeout=15,
            env=dict(os.environ, GIT_TERMINAL_PROMPT="0"),
        ).stdout.strip()

    branch = git("symbolic-ref", "--short", "HEAD")
    remote = git("config", "--get", f"branch.{branch}.remote")
    ref = git("config", "--get", f"branch.{branch}.merge")
    git("fetch", "--quiet", "--no-tags", remote, ref)
    ahead, behind = map(int, git("rev-list", "--left-right", "--count", "HEAD...FETCH_HEAD").split())
    if behind:
        message = f"This device: PyCab source update available ({behind} commits)"
        return message + ("; branches have diverged" if ahead else "")
    return "This device: PyCab source is current"


def check_package_update() -> str:
    """Find the newest stable PyPI release compatible with this interpreter."""
    package, installed = installed_gui()
    request = Request(
        f"https://pypi.org/simple/{package}/",
        headers={"Accept": "application/vnd.pypi.simple.v1+json", "User-Agent": "PyCab-update-checker"},
    )
    with urlopen(request, timeout=8) as response:
        index = json.load(response)
    python_version = Version(".".join(map(str, sys.version_info[:3])))
    tags = set(sys_tags())
    versions = set()
    for item in index["files"]:
        if item.get("yanked") or not SpecifierSet(item.get("requires-python") or "").contains(python_version):
            continue
        filename = item["filename"]
        try:
            if filename.endswith(".whl"):
                _, version, _, wheel_tags = parse_wheel_filename(filename)
                if not tags.intersection(wheel_tags):
                    continue
            else:
                _, version = parse_sdist_filename(filename)
        except (InvalidSdistFilename, InvalidWheelFilename):
            continue
        if not version.is_prerelease and not version.is_devrelease:
            versions.add(version)
    if not versions:
        raise ValueError("No compatible published PyCab release")
    latest = max(versions)
    if latest > Version(installed):
        return f"This device: PyCab update available — {latest} (installed {installed})"
    return f"This device: PyCab is current ({installed})"


def check_gui_update() -> str:
    """Return local-only status; availability never determines fleet eligibility."""
    try:
        tag = installed_flatpak_tag()
        if tag is not None:
            update = check_flatpak_update(tag)
            if update.available:
                return f"This device: PyCab update available — {update.available_tag}"
            return f"This device: PyCab is current ({tag})"
        if self_update_disabled():
            return "This device: updates are managed externally"
        root = source_root()
        return check_source_update(root) if root is not None else check_package_update()
    except Exception:
        return "This device: unable to check for PyCab updates"


def register_runtime_updates(runtime) -> None:
    """Preserve launch form and give native GUI updates one owner after teardown."""
    runtime.set_gui_restart_command([sys.executable, *sys.orig_argv[1:]])
    if installed_flatpak_tag() is None and not self_update_disabled():
        runtime.set_gui_update_handler(update_native_gui)
