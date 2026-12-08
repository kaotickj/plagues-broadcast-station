"""The Linux operational snapshot tool refuses writes without its safety primitives."""
import importlib.util
import os
from pathlib import Path
import sys

import pytest


def test_missing_dir_fd_refuses_to_create_any_backup(tmp_path, monkeypatch):
    path = Path(__file__).resolve().parents[1] / 'scripts/station_snapshot.py'
    spec = importlib.util.spec_from_file_location('station_snapshot_capability', path)
    snapshot = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, spec.name, snapshot)
    spec.loader.exec_module(snapshot)
    # On Linux simulate absent capability; on Windows also exercises the
    # same rejection normally used before opening or writing any path.
    monkeypatch.setattr(os, "supports_dir_fd", frozenset())
    out = tmp_path / 'would-be-backup'
    with pytest.raises(snapshot.SnapshotError, match='directory-relative'):
        with snapshot._directory(out, create=True):
            pytest.fail('An unsupported backend opened the directory')
    assert not out.exists()
