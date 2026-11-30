"""Worker supervision regressions."""

import queue
import subprocess
import threading
import time
from types import SimpleNamespace

import pytest

from streamscout.errors import ScoutError
from streamscout.jobs.supervisor import Job, JobSupervisor


def test_worker_spawn_failure_ends_job_and_releases_queue():
    class FailingProcess:
        def __init__(self, **_kwargs):
            pass

        def start(self):
            raise OSError("synthetic spawn failure")

    finished = []
    supervisor = JobSupervisor(finished.append)
    context = supervisor.context
    supervisor.context = SimpleNamespace(Queue=context.Queue, Event=context.Event,
                                         Process=FailingProcess)
    first = supervisor.submit("inspect", "session", {})
    second = supervisor.submit("inspect", "session", {})
    assert [job.state for job in (first, second)] == ["failed", "failed"]
    assert all(job.error["code"] == "WORKER_START_FAILED" for job in (first, second))
    assert finished == [first, second]
    assert supervisor.active is None
    assert not supervisor.waiting


def test_cancel_race_preserves_published_export_result():
    class FinishedProcess:
        def is_alive(self):
            return False

        def join(self):
            pass

    finished = []
    supervisor = JobSupervisor(finished.append)
    job = Job("published", "export", "session", {}, state="cancelling")
    supervisor.jobs[job.id] = job
    supervisor.active = job.id
    results, progress = queue.Queue(), queue.Queue()
    results.put(("succeeded", {"path": "published.mp4", "bytes": 100}))
    supervisor._monitor(job.id, job.attempt_id, results, progress, FinishedProcess())
    assert job.state == "succeeded"
    assert job.result == {"path": "published.mp4", "bytes": 100}
    assert finished == [job]
    assert supervisor.active is None


def _send_large_result(results) -> None:
    results.put(("succeeded", {"data": "x" * 2_000_000}))


def _send_small_result(results) -> None:
    results.put(("succeeded", {"ok": True}))


def _crash_without_result() -> None:
    import os

    os._exit(7)


def test_crashed_worker_becomes_terminal_failure():
    finished = []
    supervisor = JobSupervisor(finished.append)
    job = Job("crashed-worker", "analysis", "session", {}, state="running")
    supervisor.jobs[job.id] = job
    supervisor.active = job.id
    results = supervisor.context.Queue(maxsize=1)
    progress = supervisor.context.Queue(maxsize=1)
    process = supervisor.context.Process(target=_crash_without_result)
    process.start()
    monitor = threading.Thread(target=supervisor._monitor,
                               args=(job.id, job.attempt_id, results, progress, process), daemon=True)
    monitor.start()
    try:
        monitor.join(timeout=10)
        assert not monitor.is_alive()
        assert job.state == "failed"
        assert job.error["code"] == "WORKER_EXITED"
        assert finished == [job]
        assert supervisor.active is None
    finally:
        if process.is_alive():
            process.kill()
        process.join(timeout=5)
        process.close()


def test_repeated_workers_close_parent_ipc_queues():
    supervisor = JobSupervisor(lambda _job: None)
    context = supervisor.context
    channels = []
    processes = []

    def make_queue(maxsize):
        channel = context.Queue(maxsize=maxsize)
        channels.append(channel)
        return channel

    def make_process(**kwargs):
        process = context.Process(target=_send_small_result, args=(kwargs["args"][2],))
        processes.append(process)
        return process

    supervisor.context = SimpleNamespace(
        Queue=make_queue, Event=context.Event,
        Process=make_process,
    )
    for _ in range(3):
        job = supervisor.submit("inspect", "session", {})
        until = time.monotonic() + 10
        while job.state == "running" and time.monotonic() < until:
            time.sleep(0.05)
        assert job.state == "succeeded"
    supervisor.monitor_thread.join(timeout=5)
    assert supervisor.active is None
    assert len(channels) == 6
    assert all(channel._closed for channel in channels)
    assert all(process._closed for process in processes)


def _wait_for_cancellation(results, cancel, progress) -> None:
    progress.put({"stage": "fixture-running"})
    cancel.wait(15)
    results.put(("cancelled", None))


def test_spawned_worker_cancellation_reaches_terminal_state():
    finished = []
    supervisor = JobSupervisor(finished.append)
    job = Job("cancel-worker", "export", "session", {}, state="running")
    supervisor.jobs[job.id] = job
    supervisor.active = job.id
    results = supervisor.context.Queue(maxsize=1)
    progress = supervisor.context.Queue(maxsize=1)
    supervisor.cancel_event = supervisor.context.Event()
    process = supervisor.context.Process(target=_wait_for_cancellation,
                                         args=(results, supervisor.cancel_event, progress))
    supervisor.process = process
    process.start()
    monitor = threading.Thread(target=supervisor._monitor,
                               args=(job.id, job.attempt_id, results, progress, process), daemon=True)
    supervisor.monitor_thread = monitor
    monitor.start()
    try:
        assert supervisor.cancel(job.id).state == "cancelling"
        monitor.join(timeout=15)
        assert not monitor.is_alive()
        assert process._closed
        assert job.state == "cancelled"
        assert finished == [job]
        assert supervisor.active is None
    finally:
        if not process._closed:
            if process.is_alive():
                process.kill()
            process.join(timeout=5)
            process.close()
        results.close()
        progress.close()


def test_monitor_drains_large_result_before_worker_exit():
    finished = []
    supervisor = JobSupervisor(finished.append)
    job = Job("large-result", "analysis", "session", {})
    job.state = "running"
    supervisor.jobs[job.id] = job
    supervisor.active = job.id
    results = supervisor.context.Queue(maxsize=1)
    progress = supervisor.context.Queue(maxsize=1)
    process = supervisor.context.Process(target=_send_large_result, args=(results,))
    process.start()
    monitor = threading.Thread(target=supervisor._monitor,
                               args=(job.id, job.attempt_id, results, progress, process), daemon=True)
    monitor.start()
    try:
        monitor.join(timeout=15)
        assert not monitor.is_alive(), "The supervisor did not drain the worker result."
        assert job.state == "succeeded"
        assert len(job.result["data"]) == 2_000_000
        assert finished == [job]
    finally:
        if process.is_alive():
            process.kill()
        process.join(timeout=5)
        process.close()
        results.close()
        progress.close()


def test_shutdown_refuses_cleanup_while_worker_is_alive():
    class StuckProcess:
        def join(self, timeout):
            assert timeout == 10

        def is_alive(self):
            return True

    supervisor = JobSupervisor(lambda _job: None)
    supervisor.process = StuckProcess()
    with pytest.raises(ScoutError) as error:
        supervisor.shutdown()
    assert error.value.code == "CLEANUP_PENDING"
    assert supervisor.closing


def test_force_stop_kills_worker_when_taskkill_fails(monkeypatch):
    class Worker:
        pid = 12345

        def __init__(self):
            self.alive = True
            self.killed = False

        def join(self, timeout):
            assert timeout == 5

        def is_alive(self):
            return self.alive

        def kill(self):
            self.killed = True
            self.alive = False

    worker = Worker()
    monkeypatch.setattr("streamscout.jobs.supervisor.subprocess.run",
                        lambda *_args, **_kwargs: (_ for _ in ()).throw(
                            subprocess.TimeoutExpired("taskkill", 5)))
    JobSupervisor(lambda _job: None)._force_stop("job", worker)
    assert worker.killed


def test_shutdown_waits_for_monitor_before_cleanup():
    class FinishedProcess:
        def join(self, timeout):
            assert timeout == 10

        def is_alive(self):
            return False

    class SlowMonitor:
        def join(self, timeout):
            assert timeout == 5

        def is_alive(self):
            return True

    supervisor = JobSupervisor(lambda _job: None)
    supervisor.process = FinishedProcess()
    supervisor.monitor_thread = SlowMonitor()
    with pytest.raises(ScoutError) as error:
        supervisor.shutdown()
    assert error.value.code == "CLEANUP_PENDING"
