"""Native GUI update ownership; Flatpak updates remain host-controlled."""

from importlib import metadata
from pathlib import Path
import subprocess
import sys

PACKAGES = ("pycab-qt", "pycab-qt-nogpio")


def update_native_gui() -> str:
    """Update this GUI's source or installed distribution, failing before restart."""
    root = Path(__file__).resolve().parents[2]
    if (root / ".git").exists() and (root / "pyproject.toml").is_file():
        subprocess.run(["git", "-C", str(root), "pull", "--ff-only"], check=True)
        return "Updated PyCab-Qt source; its core installation is unchanged"
    installed = []
    for package in PACKAGES:
        try:
            metadata.version(package)
        except metadata.PackageNotFoundError:
            continue
        installed.append(package)
    if len(installed) != 1:
        raise RuntimeError("Install exactly one PyCab-Qt package variant before updating")
    subprocess.run([sys.executable, "-m", "pip", "install", "--upgrade", installed[0]], check=True)
    return f"Updated {installed[0]} and its compatible dependencies"


def register_runtime_updates(runtime) -> None:
    """Preserve launch form and give native GUI updates one owner after teardown."""
    from pytrain.utils.flatpak_updates import installed_flatpak_tag
    from pytrain.utils.update_policy import self_update_disabled

    runtime.set_gui_restart_command([sys.executable, *sys.orig_argv[1:]])
    if installed_flatpak_tag() is None and not self_update_disabled():
        runtime.set_gui_update_handler(update_native_gui)
