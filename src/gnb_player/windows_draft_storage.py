"""Native handle primitives for the Windows recognition cache (local NTFS).

A trusted drive root is opened once, and every remaining open is one relative
component under a live directory handle. No pathname fallback is permitted.
The helper is imported lazily so the existing POSIX implementation is unchanged.
"""
from contextlib import ExitStack, contextmanager
import ctypes as c
from dataclasses import dataclass
import errno
import functools
import os
from pathlib import PureWindowsPath
import re
import stat
import sys

U32 = c.c_uint32
I32 = c.c_int32
HANDLE = c.c_void_p
PTR = c.c_void_p
_READ_DATA = 0x1
_WRITE_DATA = 0x2
_TRAVERSE = 0x20
_READ_ATTR = 0x80
_SYNC = 0x00100000
_DELETE = 0x00010000
_SHARE_READ = 0x1
_SHARE_WRITE = 0x2
_OPEN = 1
_CREATE = 2
_OPEN_IF = 3
_DIRECTORY = 0x10
_REPARSE = 0x400
_DISK = 1
_OBJECT_CASE_INSENSITIVE = 0x40
_OBJECT_DONT_REPARSE = 0x1000
_NATIVE_DIRECTORY_FILE = 0x1
_NATIVE_NON_DIRECTORY_FILE = 0x40
_NATIVE_SYNC = 0x20
_NATIVE_OPEN_REPARSE = 0x00200000
_NAME_FLAGS = _OBJECT_CASE_INSENSITIVE | _OBJECT_DONT_REPARSE
_INVALID_HANDLE = c.c_void_p(-1).value


class UnicodeString(c.Structure):
    _fields_ = [('length', c.c_uint16), ('maximum', c.c_uint16), ('buffer', PTR)]


class Attributes(c.Structure):
    _fields_ = [('length', U32), ('parent', HANDLE),
                ('name', c.POINTER(UnicodeString)), ('flags', U32),
                ('security', PTR), ('qos', PTR)]


class IoStatus(c.Structure):
    _fields_ = [('status_or_pointer', PTR), ('information', c.c_size_t)]


class BasicInfo(c.Structure):
    _fields_ = [('created', c.c_int64), ('accessed', c.c_int64),
                ('written', c.c_int64), ('changed', c.c_int64), ('attrs', U32)]


class StandardInfo(c.Structure):
    _fields_ = [('allocation', c.c_int64), ('end', c.c_int64),
                ('links', U32), ('delete_pending', c.c_ubyte), ('directory', c.c_ubyte)]


class FileIdInfo(c.Structure):
    _fields_ = [('serial', c.c_uint64), ('file_id', c.c_ubyte * 16)]


class RenameInfo(c.Structure):
    # FileRenameInformation (not FileRenameInformationEx). The leading
    # BOOLEAN shares the alignment/offset of the union's Windows ULONG.
    _fields_ = [('replace', U32), ('root', HANDLE), ('filename_bytes', U32),
                ('filename', c.c_uint16 * 1)]


@dataclass(frozen=True)
class Entry:
    volume: int
    file_id: bytes
    size: int
    written: int
    changed: int
    attrs: int
    links: int

    @property
    def st_size(self):
        return self.size

    @property
    def st_mode(self):
        return stat.S_IFDIR if self.attrs & _DIRECTORY else stat.S_IFREG


def component(name):
    """Validate a single NTFS name; reject stream, device and traversal aliases."""
    if (not isinstance(name, str) or not name or name in {'.', '..'}
            or name.endswith((' ', '.')) or any(char in '\\/:*?"<>|' or ord(char) < 32 for char in name)
            or re.fullmatch(r'(?i)(CON|PRN|AUX|NUL|CLOCK\$|CONIN\$|CONOUT\$|(?:COM|LPT)[1-9¹²³])',
                            name.split('.', 1)[0].rstrip())):
        raise ValueError('Refusing an invalid Windows cache path component.')
    encoded = name.encode('utf-16-le')
    if len(encoded) > 510:
        raise ValueError('Windows cache name exceeds the supported length.')
    return encoded


def drive_and_parts(value):
    path = PureWindowsPath(value)
    # Reject UNC shares, namespaces, volume aliases supplied by callers,
    # and drive-relative paths. Read the backing volume type by handle below.
    if not re.fullmatch(r'[A-Za-z]:\\', path.anchor):
        raise ValueError('Secure recognition storage needs an absolute local drive path.')
    return path.anchor, tuple(path.parts[1:])


def _bind(dll, name, result, *arguments):
    fn = getattr(dll, name)
    fn.restype, fn.argtypes = result, arguments
    return fn


@functools.lru_cache(maxsize=1)
def _api():
    if sys.platform != 'win32':
        raise OSError('Native Windows cache handles are unavailable.')
    k32 = c.WinDLL('kernel32', use_last_error=True)
    nt = c.WinDLL('ntdll')
    adv = c.WinDLL('advapi32', use_last_error=True)
    class API:
        create_root = _bind(k32, 'CreateFileW', HANDLE, c.c_wchar_p, U32, U32, PTR, U32, U32, HANDLE)
        close = _bind(k32, 'CloseHandle', I32, HANDLE)
        file_type = _bind(k32, 'GetFileType', U32, HANDLE)
        info = _bind(k32, 'GetFileInformationByHandleEx', I32, HANDLE, I32, PTR, U32)
        fixed_type = _bind(k32, 'GetDriveTypeW', U32, c.c_wchar_p)
        final_name = _bind(k32, 'GetFinalPathNameByHandleW', U32, HANDLE, c.c_wchar_p, U32, U32)
        volume = _bind(k32, 'GetVolumeInformationByHandleW', I32, HANDLE, c.c_wchar_p, U32,
                       c.POINTER(U32), c.POINTER(U32), c.POINTER(U32), c.c_wchar_p, U32)
        read = _bind(k32, 'ReadFile', I32, HANDLE, PTR, U32, c.POINTER(U32), PTR)
        write = _bind(k32, 'WriteFile', I32, HANDLE, PTR, U32, c.POINTER(U32), PTR)
        flush = _bind(k32, 'FlushFileBuffers', I32, HANDLE)
        process = _bind(k32, 'GetCurrentProcess', HANDLE)
        localfree = _bind(k32, 'LocalFree', PTR, PTR)
        process_token = _bind(adv, 'OpenProcessToken', I32, HANDLE, U32, c.POINTER(HANDLE))
        token_info = _bind(adv, 'GetTokenInformation', I32, HANDLE, I32, PTR, U32, c.POINTER(U32))
        sid_string = _bind(adv, 'ConvertSidToStringSidW', I32, PTR, c.POINTER(PTR))
        sddl = _bind(adv, 'ConvertStringSecurityDescriptorToSecurityDescriptorW', I32,
                     c.c_wchar_p, U32, c.POINTER(PTR), c.POINTER(U32))
        create = _bind(nt, 'NtCreateFile', I32, c.POINTER(HANDLE), U32, c.POINTER(Attributes),
                       c.POINTER(IoStatus), PTR, U32, U32, U32, U32, PTR, U32)
        set_information = _bind(nt, 'NtSetInformationFile', I32, HANDLE, c.POINTER(IoStatus), PTR, U32, I32)
        dos_error = _bind(nt, 'RtlNtStatusToDosError', U32, I32)
    return API


def _error(code=None):
    code = c.get_last_error() if code is None else code
    if code in (2, 3):
        return FileNotFoundError(errno.ENOENT, 'Windows cache entry not found')
    if code in (80, 183):
        return FileExistsError(errno.EEXIST, 'Windows cache entry already exists')
    return c.WinError(code)


def _status(api, value):
    if value < 0:
        raise _error(api.dos_error(value))
    if value != 0:
        raise OSError('Windows did not report synchronous completion of the cache operation.')


@contextmanager
def _private_security(api, directory):
    """Explicit protected DACL: current user and SYSTEM; do not inherit a share ACL."""
    process_token = HANDLE()
    if not api.process_token(api.process(), 0x8, c.byref(process_token)):
        raise _error()
    sid_text = PTR()
    security = PTR()
    try:
        size = U32()
        api.token_info(process_token, 1, None, 0, c.byref(size))  # TokenUser
        if not 0 < size.value <= 65536:
            raise OSError('Could not identify the current Windows user.')
        buffer = c.create_string_buffer(size.value)
        if not api.token_info(process_token, 1, buffer, size.value, c.byref(size)):
            raise _error()
        sid = c.cast(buffer, c.POINTER(PTR))[0]
        if not api.sid_string(sid, c.byref(sid_text)):
            raise _error()
        owner = c.wstring_at(sid_text)
        inheritance = 'OICI' if directory else ''
        sddl = f'D:P(A;{inheritance};FA;;;{owner})(A;{inheritance};FA;;;SY)'
        if not api.sddl(sddl, 1, c.byref(security), None):
            raise _error()
        yield security
    finally:
        if security:
            api.localfree(security)
        if sid_text:
            api.localfree(sid_text)
        api.close(process_token)


def _entry(api, handle, *, directory):
    if api.file_type(handle) != _DISK:
        raise ValueError('Refusing a non-disk Windows cache handle.')
    basic, info, file_id = BasicInfo(), StandardInfo(), FileIdInfo()
    for number, data in ((0, basic), (1, info), (18, file_id)):
        if not api.info(handle, number, c.byref(data), c.sizeof(data)):
            raise _error()
    if (basic.attrs & _REPARSE or bool(basic.attrs & _DIRECTORY) != directory
            or bool(info.directory) != directory or info.delete_pending):
        raise ValueError('Refusing a Windows reparse point, nonregular or removed cache entry.')
    identity = bytes(file_id.file_id)
    if not any(identity) or not file_id.serial or basic.changed <= 0 or basic.written <= 0:
        raise ValueError('The filesystem did not supply verifiable Windows cache identity.')
    if not directory and info.links != 1:
        raise ValueError('Refusing a hard-linked Windows cache file.')
    return Entry(file_id.serial, identity, info.end, basic.written, basic.changed, basic.attrs, info.links)


def _open_child(api, parent, name, *, directory, mode=_OPEN, access=_READ_ATTR, share=None):
    name_bytes = component(name)
    if share is None:
        share = _SHARE_READ | (_SHARE_WRITE if directory else 0)
    buffer = c.create_string_buffer(name_bytes + b'\0\0')
    string = UnicodeString(len(name_bytes), len(name_bytes) + 2, c.addressof(buffer))
    result, status = HANDLE(), IoStatus()
    creating = mode != _OPEN
    options = _NATIVE_SYNC | _NATIVE_OPEN_REPARSE
    if directory and creating:
        # Directory type and open-reparse flags need not be combined: creation
        # is exclusive, rejects reparses and inspects the new handle afterward.
        options = _NATIVE_SYNC | _NATIVE_DIRECTORY_FILE
    elif not directory:
        options |= _NATIVE_NON_DIRECTORY_FILE
    def open_with(security):
        attributes = Attributes(c.sizeof(Attributes), parent, c.pointer(string), _NAME_FLAGS, security, None)
        code = api.create(c.byref(result), access | _READ_ATTR | _SYNC, c.byref(attributes),
                          c.byref(status), None, 0, share, mode, options, None, 0)
        try:
            _status(api, code)
        except OSError:
            if result.value not in (None, _INVALID_HANDLE):
                api.close(result)
            raise
        if result.value in (None, _INVALID_HANDLE):
            raise OSError('Windows supplied no cache object handle.')
        return result.value
    if creating:
        with _private_security(api, directory) as security:
            handle = open_with(security)
    else:
        handle = open_with(None)
    try:
        entry = _entry(api, handle, directory=directory)
        return handle, entry
    except BaseException:
        api.close(handle)
        raise


class Directory:
    def __init__(self, api, handle, identity):
        self.api, self.handle, self.identity = api, handle, identity

    def stable(self):
        current = _entry(self.api, self.handle, directory=True)
        if (current.volume, current.file_id) != (self.identity.volume, self.identity.file_id):
            raise ValueError('The pinned Windows cache directory changed.')

    @contextmanager
    def _child(self, name, **options):
        handle, info = _open_child(self.api, self.handle, name, directory=False, **options)
        try:
            if info.volume != self.identity.volume:
                raise ValueError('Refusing a Windows cache entry on another volume.')
            yield handle, info
        finally:
            self.api.close(handle)

    def entry(self, name):
        try:
            with self._child(name) as (_, info):
                return info
        except FileNotFoundError:
            return None

    def read(self, name, maximum):
        with self._child(name, access=_READ_DATA) as (handle, before):
            if not 0 < before.size <= maximum:
                raise ValueError('Windows cache file is empty or exceeds its supported size.')
            buffer, received = c.create_string_buffer(65536), U32()
            result = bytearray()
            while len(result) <= maximum:
                requested = min(len(buffer), maximum + 1 - len(result))
                if not self.api.read(handle, buffer, requested, c.byref(received), None):
                    raise _error()
                if not received.value:
                    break
                result.extend(buffer.raw[:received.value])
            if len(result) != before.size or _entry(self.api, handle, directory=False) != before:
                raise ValueError('Windows cache file changed while reading.')
            with self._child(name) as (_, latest):
                if latest != before:
                    raise ValueError('Windows cache file changed while reading.')
            self.stable()
            return bytes(result)

    @contextmanager
    def lock(self, name):
        # Exclusive sharing is enforced by the kernel. Holding this handle
        # prevents a competing process from opening, replacing or relinking it.
        if not name.startswith('.') or not name.endswith('.lock'):
            raise ValueError('Invalid private Windows cache lock name.')
        with self._child(name, mode=_OPEN_IF, access=_READ_DATA | _WRITE_DATA, share=0):
            yield

    def _rename(self, handle, name, replace):
        target = component(name)
        info = c.create_string_buffer(c.sizeof(RenameInfo) + len(target))
        rename = RenameInfo.from_buffer(info)
        rename.replace = bool(replace)
        # A simple destination name with a NULL root renames within the
        # source handle's existing parent, with no absolute path reopening.
        rename.root = None
        rename.filename_bytes = len(target)
        c.memmove(c.addressof(info) + RenameInfo.filename.offset, target, len(target))
        _status(self.api, self.api.set_information(handle, c.byref(IoStatus()), info, len(info), 10))

    def publish(self, name, temporary, raw, *, original, maximum):
        """Commit the exact opened temporary handle, rooted at this directory."""
        component(name)
        if not re.fullmatch(r'\.(draft|failure)-[a-f0-9]{32}\.tmp', temporary):
            raise ValueError('Invalid temporary Windows cache name.')
        if not 0 < len(raw) <= maximum:
            raise ValueError('Invalid Windows cache output size.')
        with self._child(temporary, mode=_CREATE, access=_WRITE_DATA | _DELETE) as (handle, _):
            committed = False
            try:
                for offset in range(0, len(raw), 65536):
                    chunk = raw[offset:offset + 65536]
                    count = U32()
                    if (not self.api.write(handle, chunk, len(chunk), c.byref(count), None)
                            or count.value != len(chunk)):
                        raise _error()
                if not self.api.flush(handle):
                    raise _error()
                self.stable()
                if original is not None and self.read(name, maximum) != original:
                    raise ValueError('The recognition draft changed while saving.')
                try:
                    self._rename(handle, name, original is not None)
                except FileExistsError:
                    if original is None:
                        return False
                    raise
                committed = True
                return True
            finally:
                if not committed:
                    # Never unlink a path we no longer own. If deletion fails,
                    # the private temp file can be reclaimed in a later cleanup.
                    delete = c.c_ubyte(1)
                    self.api.set_information(handle, c.byref(IoStatus()), c.byref(delete), c.sizeof(delete), 13)


@contextmanager
def opened_directory(value, *, create=False):
    drive, parts = drive_and_parts(value)
    api = _api()
    if api.fixed_type(drive) != 3:  # DRIVE_FIXED
        raise ValueError('Secure recognition storage is supported only on fixed local NTFS volumes.')
    root = api.create_root('\\\\?\\' + drive, _READ_ATTR | _TRAVERSE | _SYNC, _SHARE_READ | _SHARE_WRITE, None,
                           3, 0x02000000 | 0x00200000, None)  # OPEN_EXISTING; backup semantics and open-reparse
    if root in (None, _INVALID_HANDLE):
        raise _error()
    with ExitStack() as stack:
        stack.callback(api.close, root)
        filesystem = c.create_unicode_buffer(16)
        if not api.volume(root, None, 0, None, None, None, filesystem, len(filesystem)):
            raise _error()
        root_name = c.create_unicode_buffer(32)
        size = api.final_name(root, root_name, len(root_name), 0)
        if (not 0 < size < len(root_name)
                or root_name.value[:4] != chr(92)*2 + '?' + chr(92)
                or root_name.value[4:].rstrip(chr(92)).casefold() != drive.rstrip(chr(92)).casefold()):
            raise ValueError('Refusing a substituted or nonlocal Windows cache root.')
        if filesystem.value.upper() != 'NTFS':
            raise ValueError('Secure recognition storage is supported only on fixed local NTFS volumes.')
        handle, initial = root, _entry(api, root, directory=True)
        volume = initial.volume
        for name in parts:
            try:
                handle, initial = _open_child(api, handle, name, directory=True, access=_TRAVERSE)
            except FileNotFoundError:
                if not create:
                    raise
                try:
                    handle, initial = _open_child(api, handle, name, directory=True, mode=_CREATE, access=_TRAVERSE)
                except FileExistsError:
                    # A competing directory creator is safe only after a new
                    # no-reparse inspection beneath the previously pinned parent.
                    handle, initial = _open_child(api, handle, name, directory=True, access=_TRAVERSE)
            stack.callback(api.close, handle)
            if initial.volume != volume:
                raise ValueError('Refusing a Windows cache directory on another volume.')
        yield Directory(api, handle, initial)
