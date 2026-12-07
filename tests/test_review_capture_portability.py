"""Platform-neutral review persistence and model-free worker prerequisites."""
import json
import sys

import pytest

from gnb_player import review_capture


def test_peak_memory_diagnostics_optional_without_posix_resource(monkeypatch):
    monkeypatch.setitem(sys.modules, 'resource', None)
    assert review_capture.peak_rss_kib() is None


def test_atomic_review_receipt_without_directory_fsync(tmp_path, monkeypatch):
    monkeypatch.delattr(review_capture.os, 'O_DIRECTORY', raising=False)
    receipt = tmp_path / 'receipt.json'
    review_capture.atomic_json(receipt, {'status': 'ready'})
    review_capture.atomic_json(receipt, {'status': 'finished'})
    assert json.loads(receipt.read_text()) == {'status': 'finished'}
    assert list(tmp_path.iterdir()) == [receipt]


def test_private_review_job_lease_excludes_second_job_and_releases(tmp_path):
    lock = tmp_path / 'review.lock'
    with review_capture.review_lease(lock):
        with pytest.raises(RuntimeError, match='coordination lock'):
            with review_capture.review_lease(lock):
                pytest.fail('A second job may not acquire the same review lease')
    with review_capture.review_lease(lock):
        assert lock.stat().st_size == 0
    assert lock.read_bytes() == b''


def test_private_review_job_lease_rejects_symlink(tmp_path):
    target = tmp_path / 'not-a-lock'
    target.write_text('unchanged')
    link = tmp_path / 'review.lock'
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip('Host cannot construct a symbolic-link fixture')
    with pytest.raises(ValueError, match='symbolic link'):
        with review_capture.review_lease(link):
            pytest.fail('The review lease must never follow user-supplied links')
    assert target.read_text() == 'unchanged'
