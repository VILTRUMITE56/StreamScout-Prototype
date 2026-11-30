"""Conservative temporary-session cleanup."""

import os
import shutil
from pathlib import Path

from streamscout.errors import ScoutError

MARKER = ".streamscout-owned"


def make_session_dir(work_root: Path, session_id: str) -> Path:
    if not session_id or any(c not in "0123456789abcdef-" for c in session_id):
        raise ScoutError("INVALID_SESSION", "Invalid session identifier.")
    work_root.mkdir(parents=True, exist_ok=True)
    target = work_root / session_id
    target.mkdir(exist_ok=False)
    (target / MARKER).write_text(session_id, encoding="ascii")
    return target


def clean_session_dir(work_root: Path, session_id: str, output_root: Path) -> None:
    root = work_root.resolve(strict=True)
    output = output_root.resolve(strict=False)
    target = root / session_id
    if root == output or root in output.parents or output in root.parents:
        raise ScoutError("CLEANUP_PENDING", "Work and output directories overlap.", 409)
    if target.is_symlink() or target.is_junction() or target.parent != root or not target.is_dir():
        raise ScoutError("CLEANUP_PENDING", "Temporary directory is not safely owned.", 409)
    if (target / MARKER).read_text(encoding="ascii") != session_id:
        raise ScoutError("CLEANUP_PENDING", "Temporary ownership marker is invalid.", 409)
    for current, dirs, files in os.walk(target, followlinks=False):
        for name in dirs + files:
            item = Path(current) / name
            if item.is_symlink() or item.is_junction():
                raise ScoutError("CLEANUP_PENDING", "Temporary directory contains a link.", 409)
    shutil.rmtree(target)
