"""Shared local snapshot lock; no source-specific dependency."""
from contextlib import contextmanager
import os
from datetime import timezone, timedelta

TAIPEI = timezone(timedelta(hours=8))

@contextmanager
def snapshot_lock(path):
    """Use an OS lock so an interrupted run cannot leave the cache locked."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_suffix('.lock').open('a+b') as stream:
        if os.name == 'nt':
            import msvcrt
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield

