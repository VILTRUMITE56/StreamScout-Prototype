import os
import subprocess
import sys
import time
from pathlib import Path

import pytest


@pytest.mark.skipif(os.name != "nt", reason="Windows Job Object behavior")
def test_worker_job_closure_stops_descendant(tmp_path: Path):
    marker = tmp_path / "orphan-ran.txt"
    child = ("import sys,time; from pathlib import Path; "
             "time.sleep(3); Path(sys.argv[1]).write_text('orphan')")
    worker = ("import subprocess,sys,time; "
              "from streamscout.jobs.windows_job import own_process_tree; "
              "own_process_tree(); "
              f"subprocess.Popen([sys.executable,'-c',{child!r},sys.argv[1]]); "
              "print('READY',flush=True); time.sleep(20)")
    process = subprocess.Popen([sys.executable, "-c", worker, str(marker)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert process.stdout.readline().strip() == "READY"
        process.kill()
        process.wait(timeout=5)
        time.sleep(4)
        assert not marker.exists()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
