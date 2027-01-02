"""Release 0.1.0 project compatibility, limits and recovery tests."""

from __future__ import annotations

import json
import os
import zipfile
from pathlib import Path

import numpy as np
import pytest

from graphmatrix.bridge.runtime import BridgeError, BridgeRuntime
from graphmatrix.core.model import FORMAT_VERSION, Project, migrate_payload
from graphmatrix.gpui.document import _sample_project

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "projects"


def _save_sample(path: Path) -> Project:
    project = _sample_project()
    project.save(path)
    return project


def test_format_fixtures_open_and_upgrade_across_versions(tmp_path):
    for version in (1, 2, 3, 4):
        fixture = FIXTURES / f"v{version}.rsproj"
        assert fixture.is_file(), fixture
        project = Project.open(fixture)
        assert project.name == "Compatibility"
        assert [b.name for b in project.workbooks] == ["Data"]
        assert project.workbooks[0].sheet("Meas").column("Y").units == ""
        assert project.workbooks[0].sheet("Meas").column("Y").comment == "linear"
        assert project.workbooks[0].sheet("Meas").num_rows == 4
        assert [g.name for g in project.graphs] == ["Graph1"]
        # Saving always writes the current format and survives reopen.
        upgraded = tmp_path / f"upgraded-v{version}.rsproj"
        project.save(upgraded)
        with zipfile.ZipFile(upgraded) as zf:
            manifest = json.loads(zf.read("project.json"))
        assert manifest["version"] == FORMAT_VERSION == 4
        reopened = Project.open(upgraded)
        assert reopened.workbooks[0].sheet("Meas").num_rows == 4
        assert reopened.graphs[0].title == "Linear"


def test_migrations_are_explicit_and_reject_future_or_invalid_versions():
    assert (
        migrate_payload({"format": "graphmatrix-project", "version": 1})["version"] == 4
    )
    assert (
        migrate_payload(
            {"format": "graphmatrix-project", "version": 2, "versions": []}
        )["version"]
        == 4
    )
    assert (
        migrate_payload(
            {"format": "graphmatrix-project", "version": 3, "versions": []}
        )["version"]
        == 4
    )
    with pytest.raises(ValueError, match="newer GraphMatrix"):
        migrate_payload({"format": "graphmatrix-project", "version": 5})
    with pytest.raises(ValueError, match="invalid project version"):
        migrate_payload({"format": "graphmatrix-project", "version": "abc"})
    with pytest.raises(ValueError, match="unsupported project format"):
        migrate_payload({"format": "graphmatrix-project", "version": 0})


def test_malformed_truncated_and_oversized_archives_fail_cleanly(tmp_path):
    path = tmp_path / "bad.rsproj"
    path.write_bytes(b"PK\x03\x04truncated")
    with pytest.raises(ValueError, match="not a GraphMatrix project"):
        Project.open(path)

    # Missing manifest.
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("arrays/x.npy", b"x")
    with pytest.raises(ValueError, match=r"missing project\.json"):
        Project.open(path)

    # Unsafe entry path.
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("project.json", json.dumps({"format": "graphmatrix-project"}))
        zf.writestr("../escape", b"x")
    with pytest.raises(ValueError, match="unsafe entry path"):
        Project.open(path)

    # Oversized manifest (compared against a patched limit).
    from graphmatrix.core.model import project as project_module

    original = project_module.MAX_MANIFEST_BYTES
    try:
        project_module.MAX_MANIFEST_BYTES = 64
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr(
                "project.json",
                json.dumps({"format": "graphmatrix-project", "name": "x" * 500}),
            )
        with pytest.raises(ValueError, match="manifest exceeds"):
            Project.open(path)
    finally:
        project_module.MAX_MANIFEST_BYTES = original


def test_bad_array_shape_dtype_and_missing_entry_are_rejected(tmp_path):
    manifest = {
        "format": "graphmatrix-project",
        "version": 3,
        "name": "Bad",
        "workbooks": [
            {
                "name": "B",
                "sheets": [
                    {
                        "name": "S",
                        "columns": [
                            {
                                "name": "X",
                                "col_type": "X",
                                "dtype": "float64",
                                "array": "arrays/col_00000.npy",
                            }
                        ],
                    }
                ],
            }
        ],
    }
    path = tmp_path / "bad-array.rsproj"

    def write(array_bytes: bytes | None = None):
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("project.json", json.dumps(manifest))
            if array_bytes is not None:
                zf.writestr("arrays/col_00000.npy", array_bytes)

    import io

    buffer = io.BytesIO()
    np.save(buffer, np.zeros((2, 2)))
    write(buffer.getvalue())
    with pytest.raises(ValueError, match="must be 1-D"):
        Project.open(path)

    buffer = io.BytesIO()
    np.save(buffer, np.array(["a", "b"], dtype=object), allow_pickle=True)
    write(buffer.getvalue())
    with pytest.raises(ValueError, match="invalid array entry"):
        Project.open(path)

    write(None)
    with pytest.raises(ValueError, match="missing array entry"):
        Project.open(path)

    manifest["workbooks"][0]["sheets"][0]["columns"][0]["array"] = "../escape.npy"
    write(b"x")
    with pytest.raises(ValueError, match="invalid array entry reference"):
        Project.open(path)


def test_failed_save_preserves_existing_project_and_removes_temp(tmp_path, monkeypatch):
    path = tmp_path / "atomic.rsproj"
    original = _save_sample(path)
    original_name = original.name
    original_bytes = path.read_bytes()
    before_tmp = set(tmp_path.iterdir())

    def fail_after_write(tmp, dst):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "replace", fail_after_write)
    with pytest.raises(OSError, match="No space left"):
        original.save(path)
    monkeypatch.undo()

    assert path.read_bytes() == original_bytes
    leftovers = {p for p in tmp_path.iterdir() if p.name.endswith(".tmp")}
    assert leftovers == set()
    assert before_tmp.isdisjoint(
        p for p in tmp_path.iterdir() if p.name.endswith(".tmp")
    )
    # Editing the project in memory and failing to save still leaves the file.
    original.name = "Changed"
    monkeypatch.setattr(os, "replace", fail_after_write)
    with pytest.raises(OSError):
        original.save(path)
    monkeypatch.undo()
    assert Project.open(path).name == original_name
    assert path.read_bytes() == original_bytes


def test_backup_is_written_and_can_be_recovered(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    path = tmp_path / "recover.rsproj"
    runtime = BridgeRuntime()
    runtime.project_new({})
    runtime.graph_create({"name": "Original"})
    runtime.project_save({"path": str(path)})
    first_bytes = path.read_bytes()

    # Overwrite with a new revision: old copy becomes .bak.
    runtime.graph_create({"name": "Second"})
    runtime.project_save({"path": str(path)})
    backup = Project.backup_path(path)
    assert backup.is_file()
    assert backup.read_bytes() == first_bytes

    # Corrupt the main file: open fails with a backup hint, recovery opens .bak.
    path.write_bytes(b"corrupt")
    with pytest.raises(BridgeError, match="backup is available"):
        runtime.project_open({"path": str(path)})
    info = runtime.project_recovery_info({"path": str(path)})
    assert info["backup_available"] is True
    recovered = runtime.project_recover_backup({"path": str(path)})
    assert recovered["recovered"] is True
    assert [g.name for g in runtime.state.project.graphs] == ["Original"]
    assert runtime.state.project_path == str(path)
    assert runtime.state.dirty is True


def test_interrupted_autosave_with_corrupt_meta_still_recovers(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    path = tmp_path / "crash.rsproj"
    runtime = BridgeRuntime()
    runtime.project_new({})
    runtime.project_save({"path": str(path)})
    runtime.graph_create({"name": "Unsaved"})
    info = runtime.project_recovery_info({"path": str(path)})
    assert info["available"] is True
    _recovery, meta = runtime._recovery_paths(str(path))
    meta.write_text("{interrupted", encoding="utf-8")

    fresh = BridgeRuntime()
    info2 = fresh.project_recovery_info({"path": str(path)})
    assert info2["available"] is True
    assert info2["meta_ok"] is False
    recovered = fresh.project_recover_autosave({"path": str(path)})
    assert recovered["snapshot"]["project"]["graphs"][0]["name"] == "Unsaved"
    assert recovered["meta_ok"] is False
    assert recovered["path"] == str(path)


def test_process_crash_leaves_no_partial_target_and_orphan_temp_is_ignored(
    tmp_path, monkeypatch
):
    path = tmp_path / "process.rsproj"
    project = _save_sample(path)
    good = path.read_bytes()
    # Simulate a crash between temp creation and os.replace by leaving a
    # half-written temp file in the directory.
    orphan = path.with_name(f".{path.name}.99999.tmp")
    orphan.write_bytes(b"partial")
    assert Project.open(path).workbooks
    assert path.read_bytes() == good
    # A new save still succeeds and atomically replaces the target.
    project.name = "After crash"
    project.save(path)
    assert Project.open(path).name == "After crash"


def test_autosave_failure_does_not_corrupt_previous_recovery(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    path = tmp_path / "autosave.rsproj"
    runtime = BridgeRuntime()
    runtime.project_new({})
    runtime.project_save({"path": str(path)})
    runtime.graph_create({"name": "Good autosave"})
    info = runtime.project_recovery_info({"path": str(path)})
    assert info["available"] is True
    recovery, _meta = runtime._recovery_paths(str(path))
    previous = recovery.read_bytes()

    # Force the next autosave write to fail (disk full/permission denied).
    from graphmatrix.core.model import project as project_module

    def fail_save(self, target):
        raise OSError(13, "Permission denied")

    monkeypatch.setattr(project_module.Project, "save", fail_save)
    runtime._last_autosave = 0.0
    runtime.graph_create({"name": "Not persisted"})
    assert recovery.read_bytes() == previous
