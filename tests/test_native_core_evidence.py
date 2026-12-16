"""Postmortem setup avoids optional source reads while retaining strict evidence checks."""

import json
from pathlib import Path
import struct
import sys

import pytest

from tests.soak import native_core_evidence as evidence


# Exact debugger settings and native file names retain their public spelling.
# noinspection SpellCheckingInspection
def test_location_only_frames_are_configured_before_loading_the_core(tmp_path):
    core = tmp_path / "core.123.11.456"
    script = tmp_path / "postmortem.gdb"
    arguments = evidence.debugger_arguments(core, sys.executable, script)
    location = arguments.index("set print frame-info location")
    assert arguments[location - 1] == "-iex", "Source display must be disabled before core loading"
    assert location < arguments.index("--core")
    assert arguments[arguments.index("--exec") + 1] == sys.executable
    assert arguments[arguments.index("--core") + 1] == str(core)
    assert arguments[-2:] == ["-x", str(script)]
    assert "set auto-load off" in arguments
    assert "set debuginfod enabled off" in arguments


# ELF struct format strings retain the exact binary protocol spelling.
# noinspection SpellCheckingInspection
def minimal_core(path: Path):
    """Build complete ELF notes/load bounds without retaining any process memory."""
    header = struct.pack("<16sHHIQQQIHHHHHH", b"\x7fELF\x02\x01", 4, 62, 1, 0, 64, 0, 0, 64, 56, 2, 0, 0, 0)
    notes = struct.pack("<IIQQQQQQ", 4, 0, 176, 0, 0, 1, 1, 1)
    load = struct.pack("<IIQQQQQQ", 1, 0, 177, 0, 0, 1, 1, 1)
    path.write_bytes(header + notes + load + b"\0\0")


# GDB protocol fields and diagnostic text must retain their exact spelling.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize(
    "defect",
    ["none", "incomplete", "warning", "truncated", "may-not-match", "does-not-match", "duplicate", "exit"],
)
def test_complete_receipt_is_required_and_debugger_diagnostics_remain_fatal(tmp_path, monkeypatch, defect: str):
    core = tmp_path / "core.123.11.456"
    minimal_core(core)
    record = {"executable": sys.executable, "executable_sha256": evidence.digest(sys.executable)}
    receipt = {"complete": defect != "incomplete", "signal": 11, "all_thread_unwind_complete": True}
    diagnostic = {
        "warning": "warning: core file may be incomplete\n",
        "truncated": "Core file truncated\n",
        "may-not-match": "core file may not match specified executable file\n",
        "does-not-match": "core file does not match executable\n",
    }.get(defect, "")

    def debugger(_arguments, destination):
        line = evidence.RECEIPT + json.dumps(receipt) + "\n"
        (destination / "stdout.log").write_text(line * (2 if defect == "duplicate" else 1))
        (destination / "stderr.log").write_text(diagnostic)
        return 1 if defect == "exit" else 0

    monkeypatch.setattr(evidence, "run_debugger", debugger)
    output = tmp_path / "analysis"
    if defect != "none":
        with pytest.raises(evidence.EvidenceError, match="Incomplete core|one successful receipt"):
            evidence.analyze(core, record, output)
        assert not (output / "result.json").exists()
        return
    result = evidence.analyze(core, record, output)
    assert result["complete"] is True
    assert result["signal"] == 11
    assert result["all_thread_unwind_complete"] is True
    assert result["provenance"] == record
    assert result["core"]["sha256"] == evidence.digest(core)
    assert result["raw_core_uploaded"] is False
    assert json.loads((output / "result.json").read_text()) == result
