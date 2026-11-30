"""Select writable, separate local storage roots at startup."""

import os
import uuid
from pathlib import Path

from streamscout.errors import ScoutError

PROJECT_ROOT = Path(__file__).resolve().parents[4]


def _writable_directory(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    probe = path / (".streamscout-write-" + uuid.uuid4().hex)
    try:
        with probe.open("x", encoding="ascii") as file:
            file.write("ok")
    finally:
        probe.unlink(missing_ok=True)
    return path.resolve(strict=True)


def select_storage_roots() -> tuple[Path, Path, list[str]]:
    """Select per-user defaults with explicit local overrides."""
    appdata = Path(os.environ.get("LOCALAPPDATA") or Path.home())
    output_default = appdata / "StreamScout" / "exports"
    choices = (
        ("work", appdata / "StreamScout" / "work", PROJECT_ROOT / "work"),
        ("output", output_default, None),
    )
    selected: dict[str, Path] = {}
    warnings: list[str] = []
    for name, preferred, fallback in choices:
        configured = os.environ.get(f"STREAMSCOUT_{name.upper()}_DIR")
        if configured:
            try:
                selected[name] = _writable_directory(Path(configured).expanduser())
            except OSError as exc:
                raise ScoutError("WRITE_FAILED", f"Configured {name} directory is not writable.", 503) from exc
            continue
        try:
            selected[name] = _writable_directory(preferred)
        except OSError:
            if fallback is None:
                raise ScoutError("WRITE_FAILED", "Output directory is not writable. Set STREAMSCOUT_OUTPUT_DIR.", 503) from None
            try:
                selected[name] = _writable_directory(fallback)
            except OSError as exc:
                raise ScoutError("WRITE_FAILED", f"No writable {name} directory is available.", 503) from exc
            warnings.append(f"{name.capitalize()} directory: using {selected[name]} because the default is not writable.")
    work, output = selected["work"], selected["output"]
    if work == output or work in output.parents or output in work.parents:
        raise ScoutError("WRITE_FAILED", "Work and output directories must be separate.", 503)
    return work, output, warnings
