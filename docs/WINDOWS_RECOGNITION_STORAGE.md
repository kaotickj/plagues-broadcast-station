# Windows recognition cache safety

This is the original application's private recognition draft and failed-decoder
evidence path, separate from canonical lyrics, playback, and approval. The
Windows implementation requires a fixed local NTFS volume with usable native
file-ID and change metadata. Network shares, substituted drives, reparse
points, device names, streams, and hard-linked data files are not accepted.
Unknown or unsupported storage fails closed; there is no string-path fallback.

A root handle is validated, then each single child is opened relative to its
pinned parent's live handle. Native no-reparse opens and opened attributes reject
links rather than following them. The ancestor handles remain open without delete
sharing until the operation finishes. A bounded read denies write/delete sharing
and checks the native volume/file identity, data size, last write and change
timestamps on the open handle and the same name in the pinned parent. Access
timestamps are deliberately not a change signal. Raw recovery reads never
modify files or UI approval state.

New Windows cache entries have a protected current-user/SYSTEM ACL. Existing
ancestor permissions are never changed. A draft save takes the private exclusive
job handle, writes and flushes an exclusive temporary file and commits the same
owned handle to a simple name in its existing directory. Initial publication
cannot replace a competing file, and human saves compare the opened raw revision
again before commit. The protocol serializes cooperating writers. As with the
POSIX implementation, a separate process ignoring the lock can still race after
the final revision check. This is not snapshot backup, a power-loss durability
guarantee, or general support for editable drafts on unsupported filesystems.

References: [relative NtCreateFile opens](https://learn.microsoft.com/en-us/windows/win32/api/winternl/nf-winternl-ntcreatefile),
[OBJECT_ATTRIBUTES no-reparse flag](https://learn.microsoft.com/en-us/windows/win32/api/ntdef/ns-ntdef-_object_attributes),
[opened file identity](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_id_info),
[opened change timestamps](https://learn.microsoft.com/en-us/windows/win32/api/winbase/ns-winbase-file_basic_info),
and [same-directory rename by handle](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ntifs/ns-ntifs-_file_rename_information).

Native tests use generated local files to verify exclusive access, publication
collision and replacement, rename pinning, junction refusal, and hard-link
refusal. Local Linux runs exercise the format, explicit error/cleanup contracts,
and unchanged POSIX code; they do not qualify the Windows kernel calls. Require
fresh native Windows tests and the packaged application smoke before release.
