"""Cross-process ownership for physical motor moves; STOP bypasses it."""
from __future__ import annotations

import fcntl
from pathlib import Path


def acquire_motor_lease():
    path = Path.home() / '.cache' / 'jerry' / 'motor.lock'
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    handle = path.open('a+')
    try:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        handle.close()
        raise RuntimeError('Another process owns the robot motors') from exc
    return handle


def release_motor_lease(handle):
    if handle is not None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
        handle.close()
