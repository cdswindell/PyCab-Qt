"""Five independent native layout probes for diagnostic worker 1."""

import pytest

from tests.ui.roster_layout_diagnostic import run_layout_diagnostic


@pytest.mark.qt_gui
@pytest.mark.parametrize("attempt", range(1, 6))
def test_roster_layout_diagnostic_shard_1(attempt: int):
    """Retain original layout failures and every child diagnostic receipt."""
    result = run_layout_diagnostic()
    print(f"ROSTER_DIAGNOSTIC shard=1 attempt={attempt} returncode={result.returncode}")
    print(result.stdout)
    print(result.stderr)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert "ROW6_PREFIX_COMPLETE" in result.stdout, result.stdout
