import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from streamscout.api.app import create_app
from streamscout.errors import ScoutError
from streamscout.media import (
    DISK_RESERVE_BYTES,
    AcquiredSection,
    ensure_disk_reserve,
    estimated_export_bytes,
    export_one,
    make_output_stage,
    owned_stage_dir,
    prune_abandoned_stages,
    publish_validated,
    reconcile_sidecars,
)


def paths(root: Path) -> tuple[Path, Path]:
    return (root / ".streamscout-staging.mp4",
            root / f"section-1000-2000-{'a' * 32}.mp4")


def test_publication_prepares_sidecar_and_never_replaces_existing_output(tmp_path: Path):
    staging, final = paths(tmp_path)
    staging.write_bytes(b"validated-media")
    publish_validated(staging, final, {"schema_version": 1})
    assert final.read_bytes() == b"validated-media"
    assert not staging.exists()
    sidecar = json.loads(final.with_suffix(".json").read_text(encoding="utf-8"))
    assert sidecar["final_filename"] == final.name

    staging.write_bytes(b"new-media")
    with pytest.raises(ScoutError) as error:
        publish_validated(staging, final, {"schema_version": 1})
    assert error.value.code == "WRITE_FAILED"
    assert final.read_bytes() == b"validated-media"
    assert staging.read_bytes() == b"new-media"


def test_startup_recovers_prepared_sidecar_after_media_rename(tmp_path: Path, monkeypatch):
    staging, final = paths(tmp_path)
    staging.write_bytes(b"validated-media")
    original_rename = Path.rename

    def fail_json_rename(self, target):
        if self.suffix == ".json":
            raise OSError("injected sidecar failure")
        return original_rename(self, target)

    monkeypatch.setattr(Path, "rename", fail_json_rename)
    with pytest.raises(ScoutError) as error:
        publish_validated(staging, final, {"schema_version": 1})
    assert error.value.code == "WRITE_FAILED"
    assert final.read_bytes() == b"validated-media"
    assert staging.with_suffix(".json").is_file()

    monkeypatch.setattr(Path, "rename", original_rename)
    create_app(tmp_path / "work", tmp_path, token="test-token")
    assert final.with_suffix(".json").is_file()
    assert not staging.with_suffix(".json").exists()


def test_sidecar_disk_failure_does_not_publish_media(tmp_path: Path, monkeypatch):
    staging = make_output_stage(tmp_path)
    staging.write_bytes(b"validated-media")
    final = tmp_path / f"section-1000-2000-{'1' * 32}.mp4"

    def fail_after_partial_write(_manifest, file, **_kwargs):
        file.write("{")
        raise OSError("disk full")

    monkeypatch.setattr("streamscout.media.json.dump", fail_after_partial_write)
    with pytest.raises(ScoutError) as error:
        publish_validated(staging, final, {"schema_version": 1})

    assert error.value.code == "WRITE_FAILED"
    assert not final.exists()
    assert not final.with_suffix(".json").exists()
    assert not staging.with_suffix(".json").exists()
    assert staging.read_bytes() == b"validated-media"


def test_media_rename_failure_preserves_staged_and_existing_media(tmp_path: Path, monkeypatch):
    staging = make_output_stage(tmp_path)
    staging.write_bytes(b"validated-media")
    final = tmp_path / f"section-1000-2000-{'2' * 32}.mp4"
    existing = tmp_path / f"section-1000-2000-{'3' * 32}.mp4"
    existing.write_bytes(b"previously-published")
    original_rename = Path.rename

    def fail_media_rename(self, target):
        if self == staging:
            raise OSError("disk full during media rename")
        return original_rename(self, target)

    monkeypatch.setattr(Path, "rename", fail_media_rename)
    with pytest.raises(ScoutError) as error:
        publish_validated(staging, final, {"schema_version": 1})
    assert error.value.code == "WRITE_FAILED"
    assert staging.read_bytes() == b"validated-media"
    assert not staging.with_suffix(".json").exists()
    assert not final.exists()
    assert existing.read_bytes() == b"previously-published"


def test_process_crash_after_media_rename_recovers_sidecar(tmp_path: Path):
    staging = make_output_stage(tmp_path)
    staging.write_bytes(b"validated-media")
    final = tmp_path / f"section-1000-2000-{'4' * 32}.mp4"
    existing = tmp_path / f"section-1000-2000-{'5' * 32}.mp4"
    existing.write_bytes(b"previously-published")
    script = (
        "import os, sys; from pathlib import Path; "
        "from streamscout.media import publish_validated; "
        "old = Path.rename; "
        "\ndef crash_after_media(self, target):"
        "\n result = old(self, target)"
        "\n if self.suffix == '.mp4': os._exit(17)"
        "\n return result"
        "\nPath.rename = crash_after_media"
        "\npublish_validated(Path(sys.argv[1]), Path(sys.argv[2]), {'schema_version': 1})"
    )
    crashed = subprocess.run([sys.executable, "-c", script, str(staging), str(final)],
                             check=False, timeout=15)
    assert crashed.returncode == 17
    assert final.read_bytes() == b"validated-media"
    assert staging.with_suffix(".json").exists()
    assert not final.with_suffix(".json").exists()
    assert reconcile_sidecars(tmp_path) == 1
    assert json.loads(final.with_suffix(".json").read_text(encoding="utf-8"))[
        "final_filename"] == final.name
    assert existing.read_bytes() == b"previously-published"


def test_owned_stage_recovers_sidecar_and_removes_only_its_marker(tmp_path: Path, monkeypatch):
    staging = make_output_stage(tmp_path)
    stage_dir = staging.parent
    assert owned_stage_dir(stage_dir, tmp_path)
    final = tmp_path / f"section-1000-2000-{'c' * 32}.mp4"
    staging.write_bytes(b"validated-media")
    original_rename = Path.rename

    def fail_sidecar_rename(self, target):
        if self == staging.with_suffix(".json"):
            raise OSError("injected crash between publication steps")
        return original_rename(self, target)

    monkeypatch.setattr(Path, "rename", fail_sidecar_rename)
    with pytest.raises(ScoutError):
        publish_validated(staging, final, {"schema_version": 1})
    assert final.read_bytes() == b"validated-media"
    assert staging.with_suffix(".json").is_file()
    monkeypatch.setattr(Path, "rename", original_rename)
    assert reconcile_sidecars(tmp_path) == 1
    assert final.with_suffix(".json").is_file()
    assert not stage_dir.exists()


def test_stage_manifest_records_attempt_and_rejects_corruption(tmp_path: Path):
    attempt_id = str(uuid.uuid4())
    staging = make_output_stage(tmp_path, attempt_id)
    marker = staging.parent / ".streamscout-owned"
    owner = json.loads(marker.read_text(encoding="utf-8"))
    assert owner["schema_version"] == 1
    assert owner["stage_id"] == staging.parent.name
    assert owner["attempt_id"] == attempt_id
    assert owned_stage_dir(staging.parent, tmp_path)

    owner["attempt_id"] = "invalid"
    marker.write_text(json.dumps(owner), encoding="utf-8")
    assert not owned_stage_dir(staging.parent, tmp_path)

    marker.write_text(staging.parent.name, encoding="ascii")
    assert owned_stage_dir(staging.parent, tmp_path)


def test_stage_marker_write_failure_removes_empty_attempt(tmp_path: Path, monkeypatch):
    def disk_full(_fd):
        raise OSError("disk full")

    monkeypatch.setattr("streamscout.media.os.fsync", disk_full)
    with pytest.raises(ScoutError) as error:
        make_output_stage(tmp_path)
    assert error.value.code == "WRITE_FAILED"
    assert not list(tmp_path.iterdir())


def test_prune_abandoned_stage_preserves_recent_and_unknown_files(tmp_path: Path):
    old = make_output_stage(tmp_path)
    old.write_bytes(b"partial")
    recent = make_output_stage(tmp_path)
    recent.write_bytes(b"active")
    unknown = make_output_stage(tmp_path)
    unknown.with_name("notes.txt").write_text("keep", encoding="ascii")
    published = tmp_path / f"section-1000-2000-{'d' * 32}.mp4"
    published.write_bytes(b"published")
    old_time = time.time() - 100
    for item in (old, old.parent / ".streamscout-owned",
                 unknown.parent / ".streamscout-owned"):
        os.utime(item, (old_time, old_time))
    assert prune_abandoned_stages(tmp_path, max_age_seconds=10) == 1
    assert not old.parent.exists()
    assert recent.read_bytes() == b"active"
    assert unknown.with_name("notes.txt").read_text(encoding="ascii") == "keep"
    assert published.read_bytes() == b"published"


def test_prune_old_unpublished_sidecar_but_preserve_published_or_invalid_stage(tmp_path: Path):
    unpublished = make_output_stage(tmp_path)
    unpublished.write_bytes(b"incomplete")
    final_name = f"section-1000-2000-{'e' * 32}.mp4"
    unpublished.with_suffix(".json").write_text(
        json.dumps({"final_filename": final_name}), encoding="utf-8")

    published_stage = make_output_stage(tmp_path)
    published_name = f"section-1000-2000-{'f' * 32}.mp4"
    published_stage.with_suffix(".json").write_text(
        json.dumps({"final_filename": published_name}), encoding="utf-8")
    published = tmp_path / published_name
    published.write_bytes(b"completed")

    invalid = make_output_stage(tmp_path)
    invalid.with_suffix(".json").write_text("{invalid", encoding="utf-8")

    old_time = time.time() - 100
    for stage in (unpublished, published_stage, invalid):
        for item in stage.parent.iterdir():
            os.utime(item, (old_time, old_time))

    assert prune_abandoned_stages(tmp_path, max_age_seconds=10) == 1
    assert not unpublished.parent.exists()
    assert published.read_bytes() == b"completed"
    assert published_stage.with_suffix(".json").exists()
    assert invalid.with_suffix(".json").exists()


def test_reconciliation_ignores_unowned_or_missing_media(tmp_path: Path):
    staged = tmp_path / ".streamscout-untrusted.json"
    staged.write_text(json.dumps({"final_filename": "../outside.mp4"}), encoding="utf-8")
    missing = tmp_path / ".streamscout-missing.json"
    missing.write_text(json.dumps({
        "final_filename": f"section-1000-2000-{'b' * 32}.mp4",
    }), encoding="utf-8")
    assert reconcile_sidecars(tmp_path) == 0
    assert staged.exists()
    assert missing.exists()


def test_disk_reserve_boundary(tmp_path: Path, monkeypatch):
    monkeypatch.setattr("streamscout.media.shutil.disk_usage",
                        lambda _path: SimpleNamespace(free=DISK_RESERVE_BYTES - 1))
    with pytest.raises(ScoutError) as error:
        ensure_disk_reserve(tmp_path)
    assert error.value.code == "INSUFFICIENT_STORAGE"
    assert error.value.status == 507
    monkeypatch.setattr("streamscout.media.shutil.disk_usage",
                        lambda _path: SimpleNamespace(free=DISK_RESERVE_BYTES))
    ensure_disk_reserve(tmp_path)


def test_export_peak_estimate_is_checked_above_reserve(tmp_path: Path, monkeypatch):
    estimated = estimated_export_bytes(60_000, 1080)
    assert estimated == 187_500_000
    monkeypatch.setattr("streamscout.media.shutil.disk_usage",
                        lambda _path: SimpleNamespace(free=DISK_RESERVE_BYTES + estimated - 1))
    with pytest.raises(ScoutError) as error:
        ensure_disk_reserve(tmp_path, estimated)
    assert error.value.code == "INSUFFICIENT_STORAGE"
    monkeypatch.setattr("streamscout.media.shutil.disk_usage",
                        lambda _path: SimpleNamespace(free=DISK_RESERVE_BYTES + estimated))
    ensure_disk_reserve(tmp_path, estimated)


def test_export_rechecks_output_space_after_acquisition_and_cleans_source(
    tmp_path: Path, monkeypatch,
):
    copy_bytes = estimated_export_bytes(2000, 360)
    free_values = iter((DISK_RESERVE_BYTES + 2 * copy_bytes,
                        DISK_RESERVE_BYTES + copy_bytes - 1))
    monkeypatch.setattr("streamscout.media.shutil.disk_usage",
                        lambda _path: SimpleNamespace(free=next(free_values)))
    monkeypatch.setattr("streamscout.media.require_tools", lambda: ("ffmpeg", "ffprobe"))

    def acquire(_url, start, end, target, _selector, _progress, _hls_only,
                _duration, _limit):
        target.write_bytes(b"source")
        return AcquiredSection(target, start, end)

    monkeypatch.setattr("streamscout.media.get_section", acquire)
    work = tmp_path / "work"
    output = tmp_path / "out"
    with pytest.raises(ScoutError) as error:
        export_one("https://example.invalid/fixture", 0, 2000, 360, work, output)
    assert error.value.code == "INSUFFICIENT_STORAGE"
    assert not list(work.iterdir())
    assert not list(output.iterdir())
