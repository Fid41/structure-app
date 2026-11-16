"""The lock file `job.mtsd.lock`, present while a project is open (spec 08 §2, step 2).

It holds the owning process id. On open (founder, unit 3.2):
- no lock: the last session closed cleanly;
- lock whose process is running: the project is open in another window (refused);
- lock whose process is gone (or an unreadable lock): the last session crashed.
"""

import json
import os
import sys
from datetime import datetime
from enum import StrEnum
from pathlib import Path

from engine.io.errors import ProjectFileError


class LockState(StrEnum):
    NONE = "none"
    IN_USE = "in_use"
    CRASHED = "crashed"


class ProjectInUseError(ProjectFileError):
    """Another running app instance has the project open."""


def lock_path(project_path: Path) -> Path:
    return project_path.with_name(project_path.name + ".lock")


def lock_state(project_path: Path) -> LockState:
    lock = lock_path(project_path)
    if not lock.exists():
        return LockState.NONE
    try:
        pid = int(json.loads(lock.read_text(encoding="utf-8"))["pid"])
    except (OSError, ValueError, KeyError, TypeError):
        return LockState.CRASHED
    return LockState.IN_USE if pid_running(pid) else LockState.CRASHED


def acquire_lock(project_path: Path, now: datetime) -> LockState:
    """Take the lock; returns NONE or CRASHED (what was found). Raises if in use."""
    state = lock_state(project_path)
    if state is LockState.IN_USE:
        raise ProjectInUseError(f"{project_path.name} is already open in another window")
    record = {"pid": os.getpid(), "opened": now.isoformat()}
    lock_path(project_path).write_text(json.dumps(record), encoding="utf-8")
    return state


def release_lock(project_path: Path) -> None:
    lock_path(project_path).unlink(missing_ok=True)


def pid_running(pid: int) -> bool:
    """Whether a process with this id exists (no new dependency: ctypes / os.kill)."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        return _windows_pid_running(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists, owned by another user
    return True


_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_STILL_ACTIVE = 259
_ERROR_ACCESS_DENIED = 5


def _windows_pid_running(pid: int) -> bool:
    if sys.platform != "win32":  # narrows for mypy; never reached elsewhere
        return False
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenProcess.restype = wintypes.HANDLE
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ctypes.get_last_error() == _ERROR_ACCESS_DENIED
    try:
        code = wintypes.DWORD()
        if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
            return True
        return code.value == _STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)
