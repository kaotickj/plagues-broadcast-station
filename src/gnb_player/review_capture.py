from collections.abc import Mapping
from contextlib import contextmanager
from pathlib import Path
import json,os,stat,sys,tempfile

def atomic_json(path, value, exclusive=False):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    if exclusive and path.exists():raise FileExistsError(path)
    payload=json.dumps(value,ensure_ascii=False,indent=2,allow_nan=False).encode('utf-8')
    tmp=None
    try:
        with tempfile.NamedTemporaryFile(prefix='.'+path.name+'.',suffix='.tmp',dir=path.parent,delete=False) as f:
            tmp=Path(f.name);f.write(payload);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path);tmp=None
        # Win32 lacks a directory descriptor for fsync; the file was
        # flushed before the atomic replace on all platforms.
        if hasattr(os,'O_DIRECTORY'):
            fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
            try:os.fsync(fd)
            finally:os.close(fd)
    finally:
        if tmp is not None:tmp.unlink(missing_ok=True)

def peak_rss_kib():
    """Optional process telemetry, not an execution requirement."""
    try:
        import resource
    except ImportError:
        return None
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak // 1024 if sys.platform == 'darwin' else peak


@contextmanager
def review_lease(path):
    """Nonblocking private-job lease on Linux and Windows; close releases it."""
    path = Path(path)
    if path.is_symlink():
        raise ValueError('The review coordination lock must not be a symbolic link.')
    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0), 0o600)
    try:
        opened, current = os.fstat(fd), path.lstat()
        if not stat.S_ISREG(current.st_mode) or not os.path.samestat(opened, current):
            raise ValueError('The review coordination lock must be a stable regular file.')
        try:
            if os.name == 'nt':
                import msvcrt
                # A CRT byte-range lease may extend past EOF without writing.
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError('Could not acquire the review coordination lock. Wait for the current job or check the lock permissions.') from error
        yield
    finally:
        os.close(fd)


def plain(value):
    if hasattr(value,'detach'):value=value.detach().cpu()
    if hasattr(value,'tolist'):return plain(value.tolist())
    if isinstance(value,Mapping):return {str(k):plain(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)):return [plain(v) for v in value]
    if value is None or type(value) in (str,int,float,bool):return value
    raise TypeError('Unsupported JSON value: '+type(value).__name__)

def save_sequences(generated,path,metadata):
    value=generated['sequences'] if isinstance(generated,Mapping) else generated.sequences
    rows=plain(value)
    if rows and type(rows[0]) is int:rows=[rows]
    if not isinstance(rows,list) or any(not isinstance(row,list) or any(type(t) is not int for t in row) for row in rows):
        raise TypeError('Expected a batch of one-dimensional integer token sequences')
    raw={**plain(metadata),'return_type':type(generated).__name__,'sequences':rows}
    atomic_json(path,raw,exclusive=True)
    return rows

def compact_segments(generated):
    batches=generated.get('segments') if isinstance(generated,Mapping) else getattr(generated,'segments',None)
    if batches is None:return None
    # Preserve native times/tokens, excluding potentially huge decoder caches in result.
    return [[{k:plain(seg[k]) for k in ['start','end','tokens','idxs'] if k in seg} for seg in batch] for batch in batches]
