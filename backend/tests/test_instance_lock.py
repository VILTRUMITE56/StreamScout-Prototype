"""Cross-process launcher lock regressions."""

import subprocess
import sys
from pathlib import Path

from streamscout.storage.instance_lock import single_instance


def test_second_process_cannot_acquire_same_output_root(tmp_path: Path):
    output = tmp_path / "output"
    output.mkdir()
    script = (
        "import sys; from pathlib import Path; "
        "from streamscout.errors import ScoutError; "
        "from streamscout.storage.instance_lock import single_instance; "
        "\ntry:\n with single_instance(Path(sys.argv[1])): sys.exit(0)"
        "\nexcept ScoutError as exc: sys.exit(7 if exc.code == 'INSTANCE_RUNNING' else 8)"
    )
    with single_instance(output):
        contender = subprocess.run([sys.executable, "-c", script, str(output)],
                                   check=False, timeout=15)
        assert contender.returncode == 7
    with single_instance(output):
        pass


def test_process_crash_releases_output_lock(tmp_path: Path):
    output = tmp_path / "output"
    output.mkdir()
    script = (
        "import os, sys; from pathlib import Path; "
        "from streamscout.storage.instance_lock import single_instance; "
        "\nwith single_instance(Path(sys.argv[1])): os._exit(9)"
    )
    crashed = subprocess.run([sys.executable, "-c", script, str(output)],
                             check=False, timeout=15)
    assert crashed.returncode == 9
    with single_instance(output):
        pass
