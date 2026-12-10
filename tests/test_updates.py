"""Native updates target one GUI variant and do not restart after failures."""

from importlib import metadata
from unittest.mock import Mock

import pytest

from pytrain_ui import updates


@pytest.mark.parametrize("package", updates.PACKAGES)
def test_installed_update_selects_matching_gui_variant(monkeypatch, tmp_path, package):
    monkeypatch.setattr(updates, "__file__", str(tmp_path / "site-packages/pytrain_ui/updates.py"))

    def version(name):
        if name != package:
            raise metadata.PackageNotFoundError(name)
        return "0.1.0"

    monkeypatch.setattr(updates.metadata, "version", version)
    run = Mock()
    monkeypatch.setattr(updates.subprocess, "run", run)
    assert package in updates.update_native_gui()
    run.assert_called_once_with([updates.sys.executable, "-m", "pip", "install", "--upgrade", package], check=True)


def test_source_update_uses_its_own_repository(monkeypatch, tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / "pyproject.toml").touch()
    monkeypatch.setattr(updates, "__file__", str(tmp_path / "src/pytrain_ui/updates.py"))
    run = Mock()
    monkeypatch.setattr(updates.subprocess, "run", run)
    assert "core installation is unchanged" in updates.update_native_gui()
    run.assert_called_once_with(["git", "-C", str(tmp_path), "pull", "--ff-only"], check=True)


def test_failed_update_propagates_without_a_restart(monkeypatch, tmp_path):
    (tmp_path / ".git").mkdir()
    (tmp_path / "pyproject.toml").touch()
    monkeypatch.setattr(updates, "__file__", str(tmp_path / "src/pytrain_ui/updates.py"))
    monkeypatch.setattr(updates.subprocess, "run", Mock(side_effect=updates.subprocess.CalledProcessError(1, "git")))
    with pytest.raises(updates.subprocess.CalledProcessError):
        updates.update_native_gui()
