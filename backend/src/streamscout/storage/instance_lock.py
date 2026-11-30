"""Hold one StreamScout server per output directory before startup recovery."""

import hashlib
import os
from contextlib import contextmanager
from pathlib import Path

from streamscout.errors import ScoutError


@contextmanager
def single_instance(output_root: Path):
    """Keep a cross-process lock until the server exits, including on crashes."""
    resolved = output_root.resolve(strict=True)
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        create = kernel32.CreateMutexW
        create.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
        create.restype = wintypes.HANDLE
        wait = kernel32.WaitForSingleObject
        wait.argtypes = (wintypes.HANDLE, wintypes.DWORD)
        wait.restype = wintypes.DWORD
        release = kernel32.ReleaseMutex
        release.argtypes = (wintypes.HANDLE,)
        release.restype = wintypes.BOOL
        close = kernel32.CloseHandle
        close.argtypes = (wintypes.HANDLE,)
        close.restype = wintypes.BOOL
        key = hashlib.sha256(str(resolved).casefold().encode("utf-8")).hexdigest()[:32]
        handle = create(None, False, "Local\\StreamScout-" + key)
        if not handle:
            raise ScoutError("INSTANCE_LOCK_FAILED", "The StreamScout instance lock failed.", 503)
        outcome = wait(handle, 0)
        if outcome not in {0, 0x80}:  # WAIT_OBJECT_0 or WAIT_ABANDONED
            close(handle)
            if outcome == 0x102:  # WAIT_TIMEOUT
                raise ScoutError("INSTANCE_RUNNING", "StreamScout is already running for this output folder.", 409)
            raise ScoutError("INSTANCE_LOCK_FAILED", "The StreamScout instance lock failed.", 503)
        try:
            yield
        finally:
            release(handle)
            close(handle)
    else:
        import fcntl

        lock_file = resolved / ".streamscout-instance.lock"
        with lock_file.open("a+b") as file:
            try:
                fcntl.flock(file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise ScoutError("INSTANCE_RUNNING",
                                 "StreamScout is already running for this output folder.", 409) from exc
            try:
                yield
            finally:
                fcntl.flock(file.fileno(), fcntl.LOCK_UN)
