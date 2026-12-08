"""Pure contract checks and real Windows kernel tests on generated files only."""
from contextlib import contextmanager
import ctypes
import os
import subprocess
import sys
import uuid

import pytest

from gnb_player import windows_draft_storage as windows


@pytest.mark.parametrize('name', ['.', '..', '', 'child/file', 'child\\file', 'file:stream',
                                 'bad\x00file', 'AUX.txt', 'NUL .txt', 'LPT³.log', 'tag.', 'tag '])
def test_namespace_components_reject_path_and_device_aliases(name):
    with pytest.raises(ValueError):
        windows.component(name)


def test_native_names_and_structure_offsets_are_explicit():
    assert windows.component('name 雨.json') == 'name 雨.json'.encode('utf-16-le')
    assert windows.drive_and_parts(r'C:\Users\Name With Spaces\cache') == (
        'C:\\', ('Users', 'Name With Spaces', 'cache'))
    for alias in (r'C:relative', r'\\server\share\cache', r'\\?\C:\cache', r'\\.\C:\cache'):
        with pytest.raises(ValueError):
            windows.drive_and_parts(alias)
    assert ctypes.sizeof(windows.U32) == 4
    assert windows.RenameInfo.filename.offset == (20 if ctypes.sizeof(windows.HANDLE) == 8 else 12)


def test_native_rename_uses_existing_parent_and_never_resolves_absolute_path():
    calls = []
    class Fake:
        @staticmethod
        def set_information(handle, iosb, payload, size, cls):
            info = windows.RenameInfo.from_buffer(payload)
            address = ctypes.addressof(payload) + windows.RenameInfo.filename.offset
            calls.append((handle, cls, info.root, info.replace,
                          ctypes.string_at(address, info.filename_bytes).decode('utf-16-le')))
            return 0
    directory = windows.Directory(Fake, 31, object())
    directory._rename(41, 'evidence 雨.json', False)
    directory._rename(42, 'a.json', True)
    assert calls == [(41,10,None,0,'evidence 雨.json'),(42,10,None,1,'a.json')]
    with pytest.raises(ValueError):
        directory._rename(42, '..\\forbidden.txt', True)


def test_publish_flushes_verifies_and_cleans_by_handle(tmp_path, monkeypatch):
    events = []
    class Fake:
        @staticmethod
        def write(handle, chunk, length, written, overlapped):
            events.append(('write',handle,chunk));written._obj.value=length;return True
        @staticmethod
        def flush(handle):
            events.append(('flush',handle));return True
        @staticmethod
        def set_information(handle, iosb, payload, size, cls):
            events.append(('cleanup',handle,cls));return 0
    directory = windows.Directory(Fake, 31, object())
    @contextmanager
    def child(name, **options):
        events.append(('temp',options['mode']))
        yield 41, None
    monkeypatch.setattr(directory, '_child', child)
    monkeypatch.setattr(directory, 'stable', lambda:events.append(('verified',)))
    monkeypatch.setattr(directory, 'read', lambda name, max_bytes:b'externally changed')
    monkeypatch.setattr(directory, '_rename', lambda *args:pytest.fail('Do not replace changed text'))
    temporary = '.draft-' + 'a'*32 + '.tmp'
    with pytest.raises(ValueError, match='changed while saving'):
        directory.publish('draft.json', temporary, b'new', original=b'old', maximum=100)
    assert events == [('temp',2),('write',41,b'new'),('flush',41),('verified',),('cleanup',41,13)]


on_windows = pytest.mark.skipif(sys.platform != 'win32', reason='Requires real Win32 NTFS handles')


@on_windows
def test_native_round_trip_excludes_second_writer_and_preserves_create_only(tmp_path):
    folder = tmp_path/'cache'/'recognition-drafts'
    name='draft 雨.json'
    def temporary():
        return '.draft-'+uuid.uuid4().hex+'.tmp'
    with windows.opened_directory(folder, create=True) as pinned:
        with pinned.lock('.writer.lock'):
            with pytest.raises(OSError):
                with pinned.lock('.writer.lock'):
                    pytest.fail('No second writer can obtain the exclusive handle')
            assert pinned.publish(name,temporary(),b'machine',original=None, maximum=100)
            assert not pinned.publish(name,temporary(),b'other',original=None, maximum=100)
            assert pinned.read(name,100)==b'machine'
            prior = pinned.entry(name)
            assert pinned.publish(name,temporary(),b'human',original=b'machine',maximum=100)
            after = pinned.entry(name)
            assert after.file_id != prior.file_id and after.volume == prior.volume
            assert (folder/name).read_bytes()==b'human'
        with pinned.lock('.writer.lock'):
            assert pinned.read(name,100)==b'human'
    assert not list(folder.glob('.draft-*.tmp'))


@on_windows
def test_native_directory_is_pinned_and_reparse_point_is_not_traversed(tmp_path):
    original = tmp_path/'original'; original.mkdir()
    moved = tmp_path/'moved'
    with windows.opened_directory(original) as pinned:
        with pytest.raises(OSError):
            original.rename(moved)
        pinned.stable()
    original.rename(moved)
    outside = tmp_path/'outside'; outside.mkdir()
    link = moved/'junction'
    result = subprocess.run(['cmd.exe','/d','/c','mklink','/J',str(link),str(outside)],
                            capture_output=True, check=False)
    if result.returncode:
        pytest.skip('This Windows runner cannot construct a junction fixture')
    try:
        with pytest.raises((OSError, ValueError)):
            with windows.opened_directory(link/'forbidden', create=True):
                pytest.fail('The junction must not be opened as a trusted parent')
        assert not (outside/'forbidden').exists()
    finally:
        link.rmdir()


@on_windows
def test_native_reader_refuses_hardlinks_and_an_open_handle_denies_writes(tmp_path):
    target = tmp_path/'original.json';target.write_bytes(b'unchanged')
    alias = tmp_path/'alias.json';os.link(target,alias)
    with windows.opened_directory(tmp_path) as pinned:
        with pytest.raises((OSError, ValueError)):
            pinned.read('alias.json',100)
        alias.unlink()
        with pinned._child('original.json', access=windows._READ_DATA) as (handle, entry):
            with pytest.raises(OSError):
                target.write_bytes(b'outside writer')
            assert windows._entry(pinned.api,handle,directory=False)==entry
        assert pinned.read('original.json',100)==b'unchanged'
