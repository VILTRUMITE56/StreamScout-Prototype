from pathlib import Path

import pytest

from streamscout.errors import ScoutError
from streamscout.storage import config


def test_default_roots_are_created_under_local_appdata(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("STREAMSCOUT_OUTPUT_DIR", raising=False)
    monkeypatch.delenv("STREAMSCOUT_WORK_DIR", raising=False)
    work, output, warnings = config.select_storage_roots()
    assert work == tmp_path / "StreamScout" / "work"
    assert output == tmp_path / "StreamScout" / "exports"
    assert work.is_dir() and output.is_dir()
    assert warnings == []


def test_unwritable_explicit_output_reports_error(tmp_path: Path, monkeypatch):
    blocked = tmp_path / "blocked"
    blocked.write_text("file", encoding="utf-8")
    monkeypatch.setenv("STREAMSCOUT_WORK_DIR", str(tmp_path / "work"))
    monkeypatch.setenv("STREAMSCOUT_OUTPUT_DIR", str(blocked))
    with pytest.raises(ScoutError, match="Configured output directory") as error:
        config.select_storage_roots()
    assert error.value.code == "WRITE_FAILED"
