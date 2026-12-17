"""Postmortem setup avoids optional source reads while retaining strict evidence checks."""

import json
import os
from pathlib import Path
import resource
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


# ELF binary formats intentionally retain their protocol spelling.
# noinspection SpellCheckingInspection
@pytest.mark.parametrize("defect", ["short-header", "magic", "program-headers", "segment", "notes", "memory"])
def test_invalid_core_records_structural_metadata_without_starting_the_debugger(tmp_path, monkeypatch, defect: str):
    core = tmp_path / "core.123.11.2"
    minimal_core(core)
    contents = bytearray(core.read_bytes())
    if defect == "short-header":
        contents = contents[:63]
    elif defect == "magic":
        contents[0] = 0
    elif defect == "program-headers":
        contents = contents[:100]
    elif defect == "segment":
        contents = contents[:177]
    elif defect == "notes":
        struct.pack_into("<I", contents, 64, 1)
    elif defect == "memory":
        struct.pack_into("<I", contents, 120, 4)
    core.write_bytes(contents)
    debugger_calls = []
    monkeypatch.setattr(evidence, "run_debugger", lambda *args: debugger_calls.append(args))
    output = tmp_path / "analysis"
    with pytest.raises(evidence.EvidenceError):
        evidence.analyze(core, {}, output)
    metadata = json.loads((output / "core-metadata.json").read_text())
    assert metadata["file_size"] == len(contents)
    assert metadata["elf_complete"] is False
    assert metadata["validation_error"].startswith("EvidenceError:")
    assert metadata["raw_core_uploaded"] is False
    assert not debugger_calls
    assert not (output / "result.json").exists()


# ELF layouts and Linux capture metadata retain their protocol spelling.
# noinspection SpellCheckingInspection
def test_truncation_extent_and_limits_are_saved_before_owned_core_cleanup(tmp_path, monkeypatch):
    core = tmp_path / "core.123.11.2"
    minimal_core(core)
    contents = bytearray(core.read_bytes())
    struct.pack_into("<Q", contents, 64 + 32, 200)
    struct.pack_into("<Q", contents, 120 + 8, 4096)
    struct.pack_into("<Q", contents, 120 + 32, 99)
    core.write_bytes(contents)
    record = {
        "pid": 123,
        "uid": os.getuid(),
        "birth_ticks": 1,
        "first_seen": 1,
        "gone_at": 3,
        "coredump_filter": "00000033",
        "capture_limits": {"Max core file size": {"soft": "536870912", "hard": "unlimited", "units": "bytes"}},
    }
    monkeypatch.setattr(evidence, "identity", lambda _pid: None)
    original_save = evidence.save
    saved_before_cleanup = []

    def save_while_owned(path, value):
        if path.name == "core-metadata.json":
            saved_before_cleanup.append(core.exists())
        original_save(path, value)

    monkeypatch.setattr(evidence, "save", save_while_owned)
    output = tmp_path / "analysis"
    with pytest.raises(evidence.EvidenceError, match="Postmortem evidence incomplete"):
        evidence.collect(tmp_path, [record], output)
    assert saved_before_cleanup == [True]
    assert not core.exists()
    metadata = json.loads((output / core.name / "core-metadata.json").read_text())
    assert metadata["file_size"] == 178
    assert metadata["expected_extent"] == 4195, (
        "The final extent must include headers after the first truncated segment"
    )
    assert metadata["truncated_segments"] == 2
    assert metadata["program_headers_complete"] is True
    assert metadata["elf_complete"] is False
    assert metadata["configured_core_limit"] == evidence.CORE_LIMIT
    assert metadata["collector_core_limits"] == list(resource.getrlimit(resource.RLIMIT_CORE))
    assert metadata["collector_file_limits"] == list(resource.getrlimit(resource.RLIMIT_FSIZE))
    assert metadata["observed_process_capture_limits"] == record["capture_limits"]
    assert metadata["observed_process_coredump_filter"] == record["coredump_filter"]
    assert metadata["allocated_bytes"] >= 0 and metadata["free_bytes_before_cleanup"] > 0
    collection = json.loads((output / "collection.json").read_text())
    assert collection["results"] == []
    assert collection["errors"] == [{"core": core.name, "error": "EvidenceError: Truncated core segment"}]


def test_owned_core_is_retained_if_structural_metadata_cannot_be_saved(tmp_path, monkeypatch):
    core = tmp_path / "core.123.11.2"
    minimal_core(core)
    core.write_bytes(core.read_bytes()[:-1])
    record = {"pid": 123, "uid": os.getuid(), "birth_ticks": 1, "first_seen": 1, "gone_at": 3}
    monkeypatch.setattr(evidence, "identity", lambda _pid: None)
    original_save = evidence.save

    def failed_metadata_save(path, value):
        if path.name == "core-metadata.json":
            raise OSError("Metadata disk failure")
        original_save(path, value)

    monkeypatch.setattr(evidence, "save", failed_metadata_save)
    output = tmp_path / "analysis"
    with pytest.raises(evidence.EvidenceError, match="Postmortem evidence incomplete"):
        evidence.collect(tmp_path, [record], output)
    assert core.exists(), "Cleanup must preserve the owned core when its bounded metadata could not be retained"
    collection = json.loads((output / "collection.json").read_text())
    assert collection["results"] == []
    assert collection["errors"][-1]["error"] == "Core metadata not preserved; owned core retained untouched"
